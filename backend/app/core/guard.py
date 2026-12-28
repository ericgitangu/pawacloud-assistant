"""Spend guard for routes that call Gemini: origin, size cap and hourly limits.

Limits are per client address and global. Guest sign-in is free, so a login is
not a spend limit on its own.
"""

import logging
import os
import re
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings

logger = logging.getLogger(__name__)

PER_IP_PER_HOUR = 60
GLOBAL_PER_HOUR = 600

# Multipart framing on top of the file cap the route itself enforces.
_UPLOAD_SLACK_BYTES = 64 * 1024
_JSON_MAX_BYTES = 16 * 1024

_PAID = (
    ("POST", re.compile(r"/api/v1/chat/?")),
    ("GET", re.compile(r"/api/v1/chat/stream/?")),
    ("POST", re.compile(r"/api/v1/documents/upload/?")),
    ("GET", re.compile(r"/api/v1/documents/[^/]+/process/?")),
)

_memory: dict[str, int] = {}


def _count(key: str) -> int:
    """Increment an hourly counter in Redis, or in this process without it."""
    try:
        from app.services.history_service import get_redis

        redis = get_redis()
        if redis is not None:
            value = int(redis.incr(key))
            if value == 1:
                redis.expire(key, 3600)
            return value
    except Exception as exc:
        logger.warning("rate limit store unavailable: %s", exc)
    if len(_memory) > 5000:
        _memory.clear()
    _memory[key] = _memory.get(key, 0) + 1
    return _memory[key]


def client_ip(request: Request) -> str:
    # Fly sets Fly-Client-IP. On Cloud Run the last X-Forwarded-For entry is the
    # one Google appends; earlier entries come from the caller.
    # Fly-Client-IP is only trustworthy on Fly, which overwrites it.
    fly = request.headers.get("fly-client-ip")
    if fly and os.environ.get("FLY_APP_NAME"):
        return fly
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.rsplit(",", 1)[-1].strip()
    return request.client.host if request.client else "unknown"


def _reject(status: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=status)


class SpendGuardMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        if not any(
            request.method == method and pattern.fullmatch(path)
            for method, pattern in _PAID
        ):
            return await call_next(request)

        settings = get_settings()
        # Browsers send Origin on cross-origin calls; an unlisted one is refused.
        origin = request.headers.get("origin")
        if origin and origin not in settings.ALLOWED_ORIGINS:
            return _reject(403, "Origin not allowed")

        if request.method == "POST":
            cap = (
                settings.DOCUMENT_MAX_BYTES + _UPLOAD_SLACK_BYTES
                if path.rstrip("/").endswith("/upload")
                else _JSON_MAX_BYTES
            )
            length = request.headers.get("content-length", "")
            if not length.isdigit():
                return _reject(411, "Content-Length required")
            if int(length) > cap:
                return _reject(413, "Request too large")

        # A request the route will answer with 401 costs nothing, so it must not
        # use up anyone's budget.
        user = getattr(request.state, "user", None)
        if not user or not user.get("authenticated"):
            return await call_next(request)

        window = int(time.time() // 3600)
        if (
            _count(f"rl:{window}:{client_ip(request)}") > PER_IP_PER_HOUR
            or _count(f"rl:{window}:global") > GLOBAL_PER_HOUR
        ):
            return _reject(429, "Too many requests")
        return await call_next(request)

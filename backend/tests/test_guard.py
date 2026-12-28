"""Spend guard and auth contract for the Gemini routes."""

from fastapi.testclient import TestClient

from app.core import guard
from app.core.config import get_settings
from app.main import app
from app.routers.auth import _sign_token


def test_forged_flag_cookie_does_not_sign_in():
    client = TestClient(app)
    client.cookies.set("pawacloud_sid", "made-up")
    client.cookies.set("pawacloud_auth", "1")
    resp = client.post("/api/v1/chat", json={"query": "hello"})
    assert resp.status_code == 401


def test_unlisted_origin_is_refused():
    resp = TestClient(app).post(
        "/api/v1/chat",
        json={"query": "hello"},
        headers={"origin": "https://evil.example"},
    )
    assert resp.status_code == 403


def test_oversized_body_is_refused():
    resp = TestClient(app).post("/api/v1/chat", json={"query": "x" * 20_000})
    assert resp.status_code == 413


def _signed_in() -> TestClient:
    token = _sign_token(
        {"session_id": "guard-test", "authenticated": True},
        get_settings().SESSION_SECRET,
        ttl=60,
    )
    client = TestClient(app)
    client.headers["Authorization"] = f"Bearer {token}"
    return client


def test_anonymous_requests_are_not_counted(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(guard, "_count", lambda key: seen.append(key) or 1)
    TestClient(app).post("/api/v1/chat", json={"query": "hello"})
    assert seen == []


def test_hourly_limit_applies(monkeypatch):
    monkeypatch.setattr(guard, "_count", lambda key: guard.PER_IP_PER_HOUR + 1)
    resp = _signed_in().post("/api/v1/chat", json={"query": "hello"})
    assert resp.status_code == 429

#!/bin/bash
set -euo pipefail

# Frontend is deployed to Vercel.
echo "==> Deploying frontend to Vercel"
cd "$(dirname "$0")/../frontend"

# ensure lock file exists — remote builds need it for --frozen-lockfile
if [ ! -f pnpm-lock.yaml ]; then
  pnpm install
fi

vercel --prod

echo "==> Frontend deployed"

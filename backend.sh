#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Load .env if present
if [[ -f .env ]]; then
  set -o allexport
  source .env
  set +o allexport
fi

echo "▶ Starting GeoRilla backend on http://127.0.0.1:8001"
exec uv run uvicorn backend.app.main:app \
  --host 127.0.0.1 \
  --port 8001 \
  --reload \
  --reload-dir backend

#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/frontend"

echo "▶ Starting GeoRilla frontend on http://127.0.0.1:5174"
echo "  (proxying /api → http://127.0.0.1:8001)"
export VITE_API_PROXY=http://127.0.0.1:8001
exec npm run dev

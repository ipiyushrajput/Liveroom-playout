#!/usr/bin/env bash
# Liveroom Playout — start the app (Linux/macOS)
set -e
cd "$(dirname "$0")/.."

[ -x ./.venv/bin/python ] || { echo "venv missing — run scripts/setup.sh first"; exit 1; }

PORT="${LIVEROOM_PORT:-8080}"
echo "Liveroom Playout ->  http://localhost:${PORT}   (API docs: /docs)"
exec ./.venv/bin/python -m uvicorn app.main:app \
    --app-dir backend --host "${LIVEROOM_HOST:-0.0.0.0}" --port "$PORT"

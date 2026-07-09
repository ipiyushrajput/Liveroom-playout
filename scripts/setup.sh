#!/usr/bin/env bash
# Liveroom Playout — one-time setup (Linux/macOS)
set -e
cd "$(dirname "$0")/.."

echo "== checking prerequisites"
command -v python3 >/dev/null || { echo "python3 not found — install Python 3.10+"; exit 1; }
command -v node >/dev/null    || { echo "node not found — install Node.js 18+"; exit 1; }
command -v ffmpeg >/dev/null  || echo "WARNING: ffmpeg not on PATH (install: sudo apt install ffmpeg)"

echo "== python venv + backend deps"
python3 -m venv .venv
./.venv/bin/pip install --upgrade pip -q
./.venv/bin/pip install -r backend/requirements.txt -q

echo "== frontend deps + build"
cd frontend
npm install --no-fund --no-audit
npm run build
cd ..

echo
echo "Setup complete. Start the app with:  scripts/start.sh"

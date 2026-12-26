#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${PORT:-8086}"

export BRIEFCASE_STANDALONE=1
export CREDENZA_APP_SCOPE=briefcase

if [ ! -d "$ROOT_DIR/backend/.venv" ]; then
  echo "Creating Python virtual environment in backend/.venv..."
  python3 -m venv "$ROOT_DIR/backend/.venv"
  "$ROOT_DIR/backend/.venv/bin/python" -m pip install --upgrade pip >/dev/null
  "$ROOT_DIR/backend/.venv/bin/pip" install -r "$ROOT_DIR/backend/requirements.txt"
fi

if [ ! -f "$ROOT_DIR/frontend/dist-briefcase/index.html" ]; then
  echo "Building Briefcase standalone frontend..."
  (
    cd "$ROOT_DIR/frontend"
    if [ ! -d "node_modules" ]; then
      if [ -f "package-lock.json" ]; then
        npm ci
      else
        npm install
      fi
    fi
    npm run build:briefcase
  )
fi

cd "$ROOT_DIR/backend"
PYTHON_BIN="./.venv/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="python3"
fi

echo "Starting Briefcase Standalone on http://0.0.0.0:${PORT}"
exec "$PYTHON_BIN" -u -m uvicorn app.briefcase_main:app --host 0.0.0.0 --port "$PORT"

#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${PORT:-8085}"

export ALPHA_STANDALONE=1

if [ ! -d "$ROOT_DIR/backend/.venv" ]; then
  echo "Creating Python virtual environment in backend/.venv..."
  python3 -m venv "$ROOT_DIR/backend/.venv"
  "$ROOT_DIR/backend/.venv/bin/python" -m pip install --upgrade pip >/dev/null
  if [ -f "$ROOT_DIR/backend/requirements-alpha.txt" ]; then
    "$ROOT_DIR/backend/.venv/bin/pip" install -r "$ROOT_DIR/backend/requirements-alpha.txt"
  else
    "$ROOT_DIR/backend/.venv/bin/pip" install -r "$ROOT_DIR/backend/requirements.txt"
  fi
fi

if [ ! -f "$ROOT_DIR/frontend/dist-alpha/index.html" ]; then
  echo "Building Alpha standalone frontend..."
  (
    cd "$ROOT_DIR/frontend"
    if [ ! -d "node_modules" ]; then
      if [ -f "package-lock.json" ]; then
        npm ci
      else
        npm install
      fi
    fi
    npm run build:alpha
  )
fi

cd "$ROOT_DIR/backend"
PYTHON_BIN="./.venv/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then
  PYTHON_BIN="python3"
fi

echo "Starting Alpha Standalone on http://0.0.0.0:${PORT}"
exec "$PYTHON_BIN" -u -m uvicorn app.alpha_main:app --host 0.0.0.0 --port "$PORT"

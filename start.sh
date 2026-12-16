#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
VENV_DIR="$BACKEND_DIR/.venv"
PORT="${PORT:-8080}"

if [ ! -x "$VENV_DIR/bin/python" ]; then
  echo "Creating Python virtual environment..."
  python3 -m venv "$VENV_DIR"
  "$VENV_DIR/bin/pip" install --upgrade pip
  "$VENV_DIR/bin/pip" install -r "$BACKEND_DIR/requirements.txt"
  if [ -f "$BACKEND_DIR/requirements-private.txt" ]; then
    "$VENV_DIR/bin/pip" install -r "$BACKEND_DIR/requirements-private.txt"
  fi
fi

if [ ! -f "$FRONTEND_DIR/dist/index.html" ]; then
  echo "Building frontend bundle..."
  (
    cd "$FRONTEND_DIR"
    if [ ! -d node_modules ]; then
      npm ci
    fi
    npm run build
  )
fi

echo "Starting Credenza at http://127.0.0.1:$PORT"
cd "$BACKEND_DIR"
exec "$VENV_DIR/bin/uvicorn" app.main:app --host 0.0.0.0 --port "$PORT"

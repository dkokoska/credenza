#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SERVICE_USER="${SUDO_USER:-$USER}"

echo "==> Installing Credenza from $INSTALL_DIR (user: $SERVICE_USER)"

# 1. Python virtual environment + backend dependencies
if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 is required. Run: sudo apt install -y python3 python3-venv python3-pip"
  exit 1
fi

cd "$INSTALL_DIR/backend"
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
if [ -f "requirements-private.txt" ]; then
  .venv/bin/pip install -r requirements-private.txt
fi

# 2. Frontend production build
if ! command -v npm >/dev/null 2>&1; then
  echo "ERROR: npm is required to build the UI. Install Node.js 20+."
  exit 1
fi

MISSING_TOOLS=()
for tool in ffmpeg sqlite3; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    MISSING_TOOLS+=("$tool")
  fi
done
if [ "${#MISSING_TOOLS[@]}" -gt 0 ]; then
  echo "WARN: Optional Linux tool(s) missing (${MISSING_TOOLS[*]})."
  echo "      Install for video thumbnails & CLI DB checks: sudo apt install -y ${MISSING_TOOLS[*]}"
fi

cd "$INSTALL_DIR/frontend"
if [ -f "package-lock.json" ]; then
  npm ci
else
  npm install
fi
npm run build

# 3. Git hooks
git -C "$INSTALL_DIR" config core.hooksPath .githooks || true

# 4. Install & start systemd service
TMP_UNIT="$(mktemp)"
sed -e "s|__USER__|$SERVICE_USER|g" -e "s|__INSTALL_DIR__|$INSTALL_DIR|g" \
  "$INSTALL_DIR/deploy/credenza.service" > "$TMP_UNIT"
sudo cp "$TMP_UNIT" /etc/systemd/system/credenza.service
rm -f "$TMP_UNIT"

sudo systemctl daemon-reload
sudo systemctl enable credenza.service
sudo systemctl restart credenza.service

HOST_IP="$(hostname -I 2>/dev/null | awk '{print $1}' || echo '<atlas-ip>')"
echo ""
echo "==> Credenza is running!"
echo "    URL:         http://${HOST_IP}:8000"
echo "    Atlas Proxy: http://127.0.0.1:3000/proxy/credenza (set in Credenza Settings -> Local LLM URL)"
echo ""
echo "Optional firewall rule (adjust subnet):"
echo "    sudo ufw allow from 192.168.50.0/24 to any port 8000 proto tcp"

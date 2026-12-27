#!/usr/bin/env bash
# Restart server J.A.R.V.I.S. (stop lalu run) dan buka HUD.
# Penggunaan: scripts/restart_jarvis.sh [--kiosk]

set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$BASE_DIR/.venv/bin/python"
CLI="$BASE_DIR/scripts/jarvis_cli.py"

if [ -x "$PY" ] && [ -f "$CLI" ]; then
  exec "$PY" "$CLI" server restart "$@"
fi

bash "$BASE_DIR/scripts/stop_jarvis.sh"
exec bash "$BASE_DIR/scripts/run_jarvis.sh" "$@"

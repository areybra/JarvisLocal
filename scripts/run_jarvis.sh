#!/usr/bin/env bash
# Jalankan server J.A.R.V.I.S. di latar belakang (jika belum aktif) lalu buka HUD.
# Penggunaan: scripts/run_jarvis.sh [--kiosk] [--stop]

set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$BASE_DIR"

KIOSK=0
for arg in "$@"; do
  case "$arg" in
    --kiosk) KIOSK=1 ;;
    --stop) exec bash "$BASE_DIR/scripts/stop_jarvis.sh" ;;
    -h|--help)
      echo "Penggunaan: scripts/run_jarvis.sh [--kiosk] [--stop]"
      exit 0
      ;;
  esac
done

PY="$BASE_DIR/.venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "Virtual environment .venv belum ada. Jalankan ./install.sh terlebih dahulu." >&2
  exit 1
fi

PORT="$("$PY" - <<'PY' 2>/dev/null | tail -n 1
import sys
sys.path.insert(0, ".")
from utils import load_config
print(int(load_config().get("port", 8000)))
PY
)"
if ! [[ "$PORT" =~ ^[0-9]+$ ]]; then
  PORT=8000
fi

RUNTIME_DIR="$BASE_DIR/.jarvis"
mkdir -p "$RUNTIME_DIR"
PID_FILE="$RUNTIME_DIR/server.pid"
LOG_FILE="$RUNTIME_DIR/server.log"

server_healthy() {
  "$PY" - "$PORT" <<'PY' >/dev/null 2>&1
import json
import sys
import urllib.request

try:
    with urllib.request.urlopen(
        f"http://127.0.0.1:{sys.argv[1]}/api/health", timeout=2
    ) as response:
        payload = json.load(response)
    raise SystemExit(0 if payload.get("status") == "ok" else 1)
except Exception:
    raise SystemExit(1)
PY
}

if server_healthy; then
  echo "Server J.A.R.V.I.S. sudah berjalan di http://127.0.0.1:$PORT"
else
  if [ -f "$PID_FILE" ]; then
    OLD_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
      echo "Menunggu proses lama (PID $OLD_PID) berhenti ..."
      kill "$OLD_PID" 2>/dev/null || true
      sleep 1
    fi
    rm -f "$PID_FILE"
  fi

  echo "Menjalankan server J.A.R.V.I.S. ..."
  nohup "$PY" server.py >>"$LOG_FILE" 2>&1 </dev/null &
  SERVER_PID=$!
  echo "$SERVER_PID" >"$PID_FILE"

  READY=0
  for _ in $(seq 1 90); do
    if server_healthy; then
      READY=1
      break
    fi
    if ! kill -0 "$SERVER_PID" 2>/dev/null; then
      break
    fi
    sleep 1
  done

  if [ "$READY" != "1" ]; then
    echo "Server J.A.R.V.I.S. gagal siap. Cuplikan log terakhir:" >&2
    tail -n 20 "$LOG_FILE" >&2 || true
    exit 1
  fi
  echo "Server J.A.R.V.I.S. siap di http://127.0.0.1:$PORT"
fi

URL="http://localhost:$PORT"
if [ "$KIOSK" = "1" ]; then
  if ! bash "$BASE_DIR/scripts/start_kiosk.sh" "$URL"; then
    echo "Kiosk gagal dibuka. Buka manual: $URL" >&2
  fi
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$URL" >/dev/null 2>&1 &
elif command -v open >/dev/null 2>&1; then
  open "$URL" >/dev/null 2>&1 &
else
  echo "Buka browser di: $URL"
fi

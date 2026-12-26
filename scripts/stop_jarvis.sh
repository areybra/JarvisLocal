#!/usr/bin/env bash
# Hentikan server J.A.R.V.I.S. yang dijalankan lewat scripts/run_jarvis.sh.

set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PID_FILE="$BASE_DIR/.jarvis/server.pid"

if [ ! -f "$PID_FILE" ]; then
  echo "PID file tidak ditemukan; server mungkin tidak dijalankan lewat start.sh."
  exit 0
fi

PID="$(cat "$PID_FILE" 2>/dev/null || true)"
if [ -z "$PID" ] || ! kill -0 "$PID" 2>/dev/null; then
  echo "Tidak ada server J.A.R.V.I.S. berjalan dari PID file."
  rm -f "$PID_FILE"
  exit 0
fi

kill "$PID" 2>/dev/null || true
for _ in $(seq 1 20); do
  if ! kill -0 "$PID" 2>/dev/null; then
    break
  fi
  sleep 0.5
done
if kill -0 "$PID" 2>/dev/null; then
  kill -9 "$PID" 2>/dev/null || true
fi
rm -f "$PID_FILE"
echo "Server J.A.R.V.I.S. dihentikan (PID $PID)."

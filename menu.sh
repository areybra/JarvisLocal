#!/usr/bin/env bash
# Buka menu CLI J.A.R.V.I.S. (kontrol server, crawler daemon, dan dashboard).
# Tanpa argumen -> menu interaktif. Contoh: ./menu.sh status
set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$BASE_DIR/.venv/bin/python"
CLI="$BASE_DIR/scripts/jarvis_cli.py"

if [ ! -x "$PY" ]; then
  echo "Virtual environment .venv belum ada. Jalankan ./install.sh terlebih dahulu." >&2
  exit 1
fi

exec "$PY" "$CLI" "$@"

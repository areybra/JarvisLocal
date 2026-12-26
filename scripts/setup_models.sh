#!/usr/bin/env bash
# Unduh semua model AI yang dibutuhkan untuk operasi offline.
# Pembungkus lintas platform: gunakan scripts/setup_models.py (Linux/Windows).
# Usage: bash scripts/setup_models.sh
set -euo pipefail
cd "$(dirname "$0")/.."

PY=".venv/bin/python"
if [ ! -x "$PY" ]; then
  PY="python3"
fi

exec "$PY" scripts/setup_models.py "$@"

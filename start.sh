#!/usr/bin/env bash
# Shortcut menjalankan J.A.R.V.I.S. (server + browser). Opsi: --kiosk, --stop
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/scripts/run_jarvis.sh" "$@"

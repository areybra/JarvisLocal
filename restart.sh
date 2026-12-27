#!/usr/bin/env bash
# Shortcut me-restart server J.A.R.V.I.S. (stop lalu start). Opsi: --kiosk
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/scripts/restart_jarvis.sh" "$@"

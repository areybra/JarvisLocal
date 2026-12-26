#!/usr/bin/env bash
# Shortcut menghentikan server J.A.R.V.I.S.
set -euo pipefail
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/scripts/stop_jarvis.sh" "$@"

#!/usr/bin/env bash
# Launch a Chromium-family browser in kiosk mode against the local J.A.R.V.I.S. HUD.
# Usage: bash scripts/start_kiosk.sh [url]
set -euo pipefail

URL="${1:-http://localhost:${PORT:-8000}}"

if command -v chromium >/dev/null 2>&1; then
  BROWSER="chromium"
elif command -v chromium-browser >/dev/null 2>&1; then
  BROWSER="chromium-browser"
elif command -v google-chrome >/dev/null 2>&1; then
  BROWSER="google-chrome"
elif command -v google-chrome-stable >/dev/null 2>&1; then
  BROWSER="google-chrome-stable"
else
  echo "Chromium/Chrome tidak ditemukan. Pasang chromium atau google-chrome terlebih dahulu." >&2
  exit 1
fi

FLAGS=(
  --kiosk
  --no-first-run
  --no-default-browser-check
  --noerrdialogs
  --disable-infobars
  --disable-session-crashed-bubble
  --disable-translate
  --disable-features=Translate,MediaRouter
  --autoplay-policy=no-user-gesture-required
  --check-for-update-interval=31536000
  --password-store=basic
  --user-data-dir="${HOME}/.config/jarvis-kiosk"
)

# Kiosk booths often have no keyboard/mouse to answer the microphone prompt.
# Set JARVIS_KIOSK_MIC_AUTOCONFIRM=0 to require manual permission instead.
if [ "${JARVIS_KIOSK_MIC_AUTOCONFIRM:-1}" = "1" ]; then
  FLAGS+=(--use-fake-ui-for-media-stream)
fi

exec "$BROWSER" "${FLAGS[@]}" "$URL"

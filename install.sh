#!/usr/bin/env bash
# Instalasi otomatis J.A.R.V.I.S. untuk Linux (sekali jalan, siap offline).
# Penggunaan: ./install.sh [opsi]

set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$BASE_DIR"

NO_SHORTCUTS=0
SHORTCUTS_ONLY=0
AUTOSTART=0
SKIP_OLLAMA_INSTALL=0
VENV_PY="$BASE_DIR/.venv/bin/python"

if [ -t 1 ]; then
  C_CYAN="\033[1;36m"
  C_GREEN="\033[1;32m"
  C_YELLOW="\033[1;33m"
  C_RED="\033[1;31m"
  C_RESET="\033[0m"
else
  C_CYAN=""
  C_GREEN=""
  C_YELLOW=""
  C_RED=""
  C_RESET=""
fi

usage() {
  cat <<'EOF'
Instalasi otomatis J.A.R.V.I.S. (Linux)

Penggunaan:
  ./install.sh [opsi]

Opsi:
  -y, --yes                 Tidak menampilkan konfirmasi tambahan
      --no-shortcuts        Jangan buat ikon shortcut di Desktop / menu aplikasi
      --shortcuts-only      Hanya buat ulang shortcut, tanpa instal ulang model
      --autostart           Jalankan mode kiosk otomatis saat login (Linux desktop)
      --skip-ollama-install Jangan pasang Ollama otomatis; pasang manual lebih dulu
  -h, --help                Tampilkan bantuan ini

Yang dilakukan skrip:
  1. Menyiapkan Python 3.11+ dan virtual environment .venv
  2. Memasang dependensi dari requirements.txt
  3. Memasang Ollama dan menjalankan layanannya (jika belum ada)
  4. Mengunduh model STT faster-whisper, suara Piper, dan model Ollama
  5. Membuat shortcut Desktop "JARVIS", "JARVIS Kiosk", "JARVIS Restart",
     "JARVIS Stop", dan "JARVIS Menu"
EOF
}

step() { printf '%b\n' "${C_CYAN}==> $*${C_RESET}"; }
ok() { printf '%b\n' "${C_GREEN}    [OK] $*${C_RESET}"; }
warn() { printf '%b\n' "${C_YELLOW}    [!] $*${C_RESET}"; }
fail() { printf '%b\n' "${C_RED}    [X] $*${C_RESET}" >&2; }

for arg in "$@"; do
  case "$arg" in
    -y|--yes) ;;
    --no-shortcuts) NO_SHORTCUTS=1 ;;
    --shortcuts-only) SHORTCUTS_ONLY=1 ;;
    --autostart) AUTOSTART=1 ;;
    --skip-ollama-install) SKIP_OLLAMA_INSTALL=1 ;;
    -h|--help) usage; exit 0 ;;
    *) fail "Opsi tidak dikenal: $arg"; echo; usage; exit 2 ;;
  esac
done

run_as_root() {
  if [ "$(id -u)" -eq 0 ]; then
    "$@"
  elif command -v sudo >/dev/null 2>&1; then
    sudo "$@"
  else
    return 1
  fi
}

python_ok() {
  local py="$1"
  [ -x "$py" ] || return 1
  "$py" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) and sys.maxsize > 2**32 else 1)' >/dev/null 2>&1
}

find_python() {
  local candidate
  for candidate in python3.13 python3.12 python3.11 python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
      if python_ok "$(command -v "$candidate")"; then
        command -v "$candidate"
        return 0
      fi
    fi
  done
  return 1
}

ensure_uv() {
  if command -v uv >/dev/null 2>&1; then
    return 0
  fi
  if [ -x "$HOME/.local/bin/uv" ]; then
    export PATH="$HOME/.local/bin:$PATH"
    return 0
  fi
  if ! command -v curl >/dev/null 2>&1; then
    return 1
  fi
  step "Python 3.11+ tidak ditemukan; memasang uv untuk menyediakan Python 3.12 ..."
  if ! curl -LsSf https://astral.sh/uv/install.sh | sh; then
    return 1
  fi
  export PATH="$HOME/.local/bin:$PATH"
  command -v uv >/dev/null 2>&1
}

prepare_environment() {
  step "Menyiapkan Python dan virtual environment ..."

  if python_ok "$VENV_PY"; then
    ok "Virtual environment sudah ada: $VENV_PY"
  else
    local system_python=""
    system_python="$(find_python || true)"
    if [ -n "$system_python" ]; then
      if [ -d ".venv" ]; then
        warn "Virtual environment lama tidak kompatibel; membuat ulang .venv ..."
        rm -rf .venv
      fi
      if ! "$system_python" -m venv .venv >/dev/null 2>&1; then
        # Coba pasang paket venv bawaan distro lalu ulangi sekali.
        local pkg
        pkg="$(basename "$system_python")-venv"
        if command -v apt-get >/dev/null 2>&1; then
          run_as_root apt-get update >/dev/null 2>&1 || true
          run_as_root apt-get install -y "$pkg" >/dev/null 2>&1 || true
        elif command -v dnf >/dev/null 2>&1; then
          run_as_root dnf install -y python3 >/dev/null 2>&1 || true
        fi
        "$system_python" -m venv .venv >/dev/null 2>&1 || true
      fi
    fi

    if ! python_ok "$VENV_PY"; then
      if ensure_uv; then
        if [ -d ".venv" ]; then
          warn "Membuat ulang .venv dengan Python 3.12 via uv ..."
          rm -rf .venv
        fi
        if ! uv venv --python 3.12 .venv; then
          fail "Gagal membuat virtual environment dengan Python 3.12."
          exit 1
        fi
      else
        fail "Python 3.11+ (64-bit) tidak ditemukan dan uv gagal dipasang."
        echo "    Pasang Python 3.11/3.12 atau uv (https://docs.astral.sh/uv/), lalu jalankan ./install.sh lagi."
        exit 1
      fi
    fi
    ok "Virtual environment siap: $VENV_PY"
  fi

  step "Memasang dependensi Python dari requirements.txt ..."
  if command -v uv >/dev/null 2>&1; then
    if ! uv pip install --python "$VENV_PY" -r requirements.txt; then
      fail "Gagal memasang dependensi Python."
      exit 1
    fi
  else
    "$VENV_PY" -m pip install --upgrade pip >/dev/null 2>&1 || true
    if ! "$VENV_PY" -m pip install -r requirements.txt; then
      fail "Gagal memasang dependensi Python."
      exit 1
    fi
  fi
  ok "Dependensi Python terpasang."
}

ollama_ready() {
  "$VENV_PY" - <<'PY' >/dev/null 2>&1
import urllib.request
try:
    urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2).read()
except Exception:
    raise SystemExit(1)
PY
}

ensure_ollama() {
  step "Memeriksa Ollama ..."
  if ! command -v ollama >/dev/null 2>&1; then
    if [ "$SKIP_OLLAMA_INSTALL" = "1" ]; then
      warn "Ollama belum terpasang dan pemasangan otomatis dilewati (--skip-ollama-install)."
    else
      if ! command -v curl >/dev/null 2>&1; then
        warn "curl diperlukan untuk memasang Ollama otomatis; pasang manual dari https://ollama.com/download/linux"
      else
        step "Memasang Ollama dari installer resmi (mungkin meminta izin sudo) ..."
        if ! curl -fsSL https://ollama.com/install.sh | sh; then
          warn "Pemasangan otomatis Ollama gagal; pasang manual dari https://ollama.com/download/linux"
        fi
      fi
    fi
  fi

  if ! command -v ollama >/dev/null 2>&1; then
    warn "Ollama belum terpasang; model LLM belum bisa diunduh."
    return 1
  fi

  if ollama_ready; then
    ok "Layanan Ollama sudah berjalan."
    return 0
  fi

  step "Menjalankan layanan Ollama ..."
  if command -v systemctl >/dev/null 2>&1; then
    run_as_root systemctl start ollama >/dev/null 2>&1 || true
  fi
  local i
  for i in $(seq 1 10); do
    if ollama_ready; then
      ok "Layanan Ollama aktif."
      return 0
    fi
    sleep 1
  done

  nohup ollama serve >/dev/null 2>&1 &
  for i in $(seq 1 20); do
    if ollama_ready; then
      ok "Layanan Ollama aktif."
      return 0
    fi
    sleep 1
  done

  warn "Ollama belum merespons di http://127.0.0.1:11434. Jalankan 'ollama serve' lalu ulangi instalasi."
  return 1
}

setup_models() {
  step "Mengunduh model STT, TTS, dan LLM ..."
  local status=0
  if ! "$VENV_PY" scripts/setup_models.py; then
    status=1
    warn "Sebagian model belum siap. Periksa pesan di atas."
  fi
  if [ ! -f "$BASE_DIR/global_knowledge/global_knowledge.json" ]; then
    step "Membangun indeks pengetahuan global ..."
    if ! "$VENV_PY" scripts/train_global.py; then
      warn "Gagal membangun indeks global."
      status=1
    fi
  fi
  return "$status"
}

create_desktop_file() {
  local dest="$1"
  local name="$2"
  local exec_line="$3"
  local terminal="${4:-false}"
  local comment="${5:-Asisten suara lokal J.A.R.V.I.S. SMK Nurul Jadid}"
  mkdir -p "$(dirname "$dest")"
  cat > "$dest" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=$name
Comment=$comment
Path=$BASE_DIR
Exec=$exec_line
Icon=$BASE_DIR/static/favicon.svg
Terminal=$terminal
Categories=Utility;AudioVideo;
StartupNotify=true
EOF
  chmod +x "$dest"
  if command -v gio >/dev/null 2>&1; then
    gio set "$dest" metadata::trusted true >/dev/null 2>&1 || true
  fi
}

create_shortcuts() {
  step "Membuat shortcut aplikasi ..."
  local desktop_dir="${XDG_DESKTOP_DIR:-}"
  if command -v xdg-user-dir >/dev/null 2>&1; then
    local detected=""
    detected="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
    [ -n "$detected" ] && desktop_dir="$detected"
  fi
  [ -n "$desktop_dir" ] || desktop_dir="$HOME/Desktop"

  local run_exec="bash \"$BASE_DIR/scripts/run_jarvis.sh\""
  local kiosk_exec="bash \"$BASE_DIR/scripts/run_jarvis.sh\" --kiosk"
  local restart_exec="bash \"$BASE_DIR/scripts/restart_jarvis.sh\""
  local stop_exec="bash \"$BASE_DIR/scripts/stop_jarvis.sh\""
  local menu_exec="bash \"$BASE_DIR/menu.sh\""

  local apps_dir="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  create_desktop_file "$apps_dir/jarvis.desktop" "J.A.R.V.I.S." "$run_exec"
  create_desktop_file "$apps_dir/jarvis-kiosk.desktop" "J.A.R.V.I.S. Kiosk" "$kiosk_exec"
  create_desktop_file "$apps_dir/jarvis-restart.desktop" "J.A.R.V.I.S. Restart" "$restart_exec"
  create_desktop_file "$apps_dir/jarvis-stop.desktop" "J.A.R.V.I.S. Stop" "$stop_exec"
  create_desktop_file "$apps_dir/jarvis-menu.desktop" "J.A.R.V.I.S. Menu" "$menu_exec" "true" "Menu CLI kontrol server, crawler, dan dashboard J.A.R.V.I.S."
  if [ -d "$desktop_dir" ] || mkdir -p "$desktop_dir" 2>/dev/null; then
    create_desktop_file "$desktop_dir/JARVIS.desktop" "J.A.R.V.I.S." "$run_exec"
    create_desktop_file "$desktop_dir/JARVIS Kiosk.desktop" "J.A.R.V.I.S. Kiosk" "$kiosk_exec"
    create_desktop_file "$desktop_dir/JARVIS Restart.desktop" "J.A.R.V.I.S. Restart" "$restart_exec"
    create_desktop_file "$desktop_dir/JARVIS Stop.desktop" "J.A.R.V.I.S. Stop" "$stop_exec"
    create_desktop_file "$desktop_dir/JARVIS Menu.desktop" "J.A.R.V.I.S. Menu" "$menu_exec" "true" "Menu CLI kontrol server, crawler, dan dashboard J.A.R.V.I.S."
    ok "Shortcut Desktop dibuat di: $desktop_dir"
  else
    warn "Folder Desktop tidak dapat dibuat; shortcut tersedia di menu aplikasi."
  fi
  ok "Shortcut menu aplikasi: $apps_dir"

  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$apps_dir" >/dev/null 2>&1 || true
  fi

  if [ "$AUTOSTART" = "1" ]; then
    local autostart_dir="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
    create_desktop_file "$autostart_dir/jarvis-kiosk.desktop" "J.A.R.V.I.S. Kiosk" "$kiosk_exec"
    ok "Autostart login aktif (mode kiosk): $autostart_dir/jarvis-kiosk.desktop"
  fi
}

if [ "$SHORTCUTS_ONLY" = "1" ]; then
  create_shortcuts
  exit 0
fi

prepare_environment
MODELS_OK=1
if ensure_ollama; then
  if ! setup_models; then
    MODELS_OK=0
  fi
else
  MODELS_OK=0
  if ! "$VENV_PY" scripts/setup_models.py --skip-ollama; then
    MODELS_OK=0
  fi
fi

if [ "$NO_SHORTCUTS" != "1" ]; then
  create_shortcuts
fi

echo
if [ "$MODELS_OK" = "1" ]; then
  printf '%b\n' "${C_GREEN}Instalasi selesai.${C_RESET}"
else
  printf '%b\n' "${C_YELLOW}Instalasi selesai, tetapi model AI belum lengkap. Periksa pesan di atas.${C_RESET}"
fi
cat <<EOF

Cara menjalankan:
  - Klik ikon Desktop "JARVIS" atau jalankan: ./start.sh
  - Mode layar penuh: ./start.sh --kiosk
  - Restart server: ./restart.sh
  - Hentikan server: ./stop.sh
  - Menu kontrol (server, crawler, dashboard): ./menu.sh
  - Kesehatan server: curl -s http://127.0.0.1:8000/api/health
  - Log server: $BASE_DIR/.jarvis/server.log

Setelah semua model terunduh, cabut internet dan booth siap beroperasi offline.
EOF

[ "$MODELS_OK" = "1" ] || exit 1

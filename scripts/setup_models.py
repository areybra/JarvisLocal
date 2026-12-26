#!/usr/bin/env python3
"""Unduh semua model AI J.A.R.V.I.S. (Linux, Windows, macOS).

Model yang diunduh:
1. faster-whisper-small (STT) ke models/faster-whisper-small/
2. Suara Piper id_ID-news_tts-medium (TTS) ke voices/
3. Model Ollama dari config.json (default gemma3:4b) lewat ``ollama pull``

Contoh:
    .venv/bin/python scripts/setup_models.py
    .venv/bin/python scripts/setup_models.py --skip-ollama
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from utils import load_config, resolve_path  # noqa: E402

FASTER_WHISPER_REPO = "Systran/faster-whisper-small"
PIPER_BASE_URL = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/id/id_ID/news_tts/medium"
)
PIPER_VOICE_FILE = "id_ID-news_tts-medium.onnx"
PIPER_FILES = (PIPER_VOICE_FILE, f"{PIPER_VOICE_FILE}.json")


def log(message: str) -> None:
    print(message, flush=True)


def _is_nonempty_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def download_faster_whisper(target: Path) -> bool:
    if _is_nonempty_file(target / "model.bin"):
        log(f"[1/3] faster-whisper sudah tersedia: {target}")
        return True

    log(f"[1/3] Mengunduh faster-whisper small ke {target} ...")
    target.mkdir(parents=True, exist_ok=True)
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        log(
            "[X] Paket huggingface-hub belum terpasang. Jalankan dulu: "
            "pip install -r requirements.txt"
        )
        log(f"    Detail: {exc}")
        return False

    try:
        snapshot_download(
            repo_id=FASTER_WHISPER_REPO,
            local_dir=str(target),
            allow_patterns=["*.bin", "*.json", "*.txt"],
        )
    except Exception as exc:
        log(f"[X] Gagal mengunduh model faster-whisper: {exc}")
        return False

    if not _is_nonempty_file(target / "model.bin"):
        log(f"[X] Unduhan selesai tetapi model.bin tidak ditemukan di {target}")
        return False
    log("      faster-whisper selesai diunduh.")
    return True


def _download_to_file(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(
        url, headers={"User-Agent": "JarvisLocalSetup/1.0"}
    )
    with urllib.request.urlopen(request, timeout=60) as response, open(tmp, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        last_report = 0.0
        while True:
            chunk = response.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            now = time.monotonic()
            if now - last_report >= 2.0:
                if total:
                    percent = int(done * 100 / total)
                    log(
                        f"      {dest.name}: {percent}% "
                        f"({done / 1048576:.1f}/{total / 1048576:.1f} MB)"
                    )
                else:
                    log(f"      {dest.name}: {done / 1048576:.1f} MB")
                last_report = now
    tmp.replace(dest)


def download_piper_voice(config: dict) -> bool:
    voice_path = Path(
        resolve_path(config.get("voice", f"voices/{PIPER_VOICE_FILE}"))
    )
    if voice_path.name != PIPER_VOICE_FILE:
        # Konfigurasi memakai nama suara lain; unduh suara bawaan ke voices/.
        voice_path = ROOT / "voices" / PIPER_VOICE_FILE

    missing = [
        name
        for name in PIPER_FILES
        if not _is_nonempty_file(voice_path.parent / name)
    ]
    if not missing:
        log(f"[2/3] Suara Piper sudah tersedia: {voice_path.parent}")
        return True

    log(f"[2/3] Mengunduh suara Piper id_ID-news_tts-medium ke {voice_path.parent} ...")
    for name in missing:
        url = f"{PIPER_BASE_URL}/{name}"
        dest = voice_path.parent / name
        try:
            _download_to_file(url, dest)
        except (urllib.error.URLError, OSError) as exc:
            log(f"[X] Gagal mengunduh {name}: {exc}")
            return False
        if not _is_nonempty_file(dest):
            log(f"[X] Berkas {dest} kosong setelah diunduh.")
            return False
    log("      Suara Piper selesai diunduh.")
    return True


def find_ollama() -> str | None:
    found = shutil.which("ollama")
    if found:
        return found

    candidates: list[Path] = []
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        program_files = os.environ.get("ProgramFiles")
        if local_app_data:
            candidates.extend(
                [
                    Path(local_app_data) / "Programs" / "Ollama" / "ollama.exe",
                    Path(local_app_data) / "Ollama" / "ollama.exe",
                ]
            )
        if program_files:
            candidates.append(Path(program_files) / "Ollama" / "ollama.exe")
    else:
        candidates.extend(
            [
                Path.home() / ".local" / "bin" / "ollama",
                Path("/usr/local/bin/ollama"),
                Path("/usr/bin/ollama"),
            ]
        )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def setup_ollama(model: str) -> bool:
    log(f"[3/3] Model Ollama '{model}' ...")
    executable = find_ollama()
    if not executable:
        log(
            "      Ollama belum terpasang. Pasang dari https://ollama.com "
            "lalu jalankan ulang skrip ini."
        )
        return False

    try:
        listed = subprocess.run(
            [executable, "list"],
            capture_output=True,
            text=True,
            timeout=30,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log(f"      Gagal menjalankan Ollama: {exc}")
        return False

    if listed.returncode != 0:
        detail = (listed.stderr or listed.stdout or "").strip().splitlines()
        if detail:
            log(f"      Detail: {detail[-1]}")
        log(
            "      Ollama terpasang tetapi daemon belum merespons. "
            "Jalankan 'ollama serve' (Linux) atau buka aplikasi Ollama (Windows), "
            "lalu jalankan ulang skrip ini."
        )
        return False

    names: set[str] = set()
    for line in listed.stdout.splitlines()[1:]:
        parts = line.split()
        if parts:
            names.add(parts[0])
    if model in names or f"{model}:latest" in names:
        log(f"      Model '{model}' sudah tersedia.")
        return True

    log(f"      Mengunduh model '{model}' lewat 'ollama pull' ...")
    try:
        result = subprocess.run([executable, "pull", model])
    except (OSError, subprocess.SubprocessError) as exc:
        log(f"      Gagal menjalankan 'ollama pull': {exc}")
        return False
    if result.returncode != 0:
        log(f"      Gagal mengunduh model '{model}'.")
        return False
    log(f"      Model '{model}' selesai diunduh.")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Unduh model STT, TTS, dan LLM untuk J.A.R.V.I.S. (lintas platform)."
    )
    parser.add_argument(
        "--skip-ollama",
        action="store_true",
        help="Hanya unduh model STT dan TTS; lewati pengecekan model Ollama.",
    )
    args = parser.parse_args(argv)

    config = load_config()
    model_name = str(config.get("model_name", "gemma3:4b"))

    stt_ok = download_faster_whisper(
        Path(resolve_path(config.get("stt_model", "models/faster-whisper-small")))
    )
    if not stt_ok:
        return 1

    tts_ok = download_piper_voice(config)
    if not tts_ok:
        return 1

    if args.skip_ollama:
        log("[3/3] Model Ollama dilewati (--skip-ollama).")
        log("Model STT dan TTS sudah siap.")
        return 0

    ollama_ok = setup_ollama(model_name)
    if not ollama_ok:
        log(
            "\nModel STT dan TTS sudah siap, tetapi model Ollama belum siap. "
            "Perbaiki langkah di atas lalu jalankan ulang skrip ini."
        )
        return 1

    log("\nSemua model siap. Operasi booth dapat berjalan sepenuhnya offline.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

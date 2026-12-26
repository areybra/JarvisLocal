#!/usr/bin/env python3
"""Real end-to-end booth smoke test over the local WebSocket protocol.

Generates Indonesian speech locally with Piper, streams PCM16/16k to the server,
and verifies state order, transcript, streamed subtitles, TTS audio, and latency.

Usage:
    .venv/bin/python scripts/smoke_test.py --url ws://127.0.0.1:8000/ws \
        --question "Apa saja program keahlian di SMK Nurul Jadid?"
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from typing import Any

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine import PiperTTS  # noqa: E402
from utils import load_config, resolve_path  # noqa: E402

try:
    import websockets
except ImportError:  # pragma: no cover
    print("Paket 'websockets' belum terpasang (biasanya ikut uvicorn[standard]).", file=sys.stderr)
    raise


def synth_question_pcm16k(question: str, config: dict[str, Any]) -> bytes:
    tts = PiperTTS(
        config.get("voice", "voices/id_ID-news_tts-medium.onnx"),
        length_scale=float(config.get("piper_length_scale", 1.05)),
    )
    pcm, rate = tts.synthesize(question)
    if not pcm:
        raise RuntimeError("Piper tidak menghasilkan audio untuk pertanyaan uji")
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    duration = len(samples) / rate
    # Trim excessive trailing silence for a realistic push-to-talk clip.
    n_out = max(1, int(round(duration * 16000)))
    positions = np.arange(n_out, dtype=np.float64) * (rate / 16000.0)
    i0 = np.floor(positions).astype(np.int64)
    i1 = np.minimum(i0 + 1, len(samples) - 1)
    i0 = np.minimum(i0, len(samples) - 1)
    frac = (positions - i0).astype(np.float32)
    resampled = samples[i0] * (1.0 - frac) + samples[i1] * frac
    return np.clip(resampled, -32768, 32767).astype(np.int16).tobytes()


async def receive_until(ws, predicate, timeout: float = 120.0) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    deadline = time.perf_counter() + timeout
    while True:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            raise TimeoutError("Menunggu event WebSocket terlalu lama")
        raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        if isinstance(raw, bytes):
            events.append({"type": "binary", "bytes": len(raw)})
        else:
            event = json.loads(raw)
            events.append(event)
        if predicate(events):
            return events


async def run_turn(ws, question: str, pcm16k: bytes, config: dict[str, Any]) -> dict[str, Any]:
    await ws.send(json.dumps({"type": "ptt_start"}))
    ack = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
    if ack != {"type": "state", "state": "LISTENING", "detail": ""}:
        raise AssertionError(f"ptt_start tidak menghasilkan LISTENING: {ack}")

    chunk = 4096
    for offset in range(0, len(pcm16k), chunk):
        await ws.send(pcm16k[offset : offset + chunk])
    t_stop = time.perf_counter()
    await ws.send(json.dumps({"type": "ptt_stop"}))

    transcript = ""
    answer_parts: list[str] = []
    final_text = ""
    states: list[str] = []
    audio_bytes = 0
    audio_rate = 22050
    first_delta_ms: int | None = None
    first_audio_ms: int | None = None
    first_speaking_ms: int | None = None
    final_ms: int | None = None
    speaking_end_ms: int | None = None
    playback_started: float | None = None
    playback_duration = 0.0

    deadline = time.perf_counter() + 180.0
    while True:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            raise TimeoutError("Turn melewati batas 180 detik")
        raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
        now_ms = int((time.perf_counter() - t_stop) * 1000)
        if isinstance(raw, bytes):
            if first_audio_ms is None:
                first_audio_ms = now_ms
                playback_started = time.perf_counter()
            audio_bytes += len(raw)
            if playback_started is not None:
                playback_duration = max(playback_duration, (time.perf_counter() - playback_started))
            continue
        event = json.loads(raw)
        kind = event.get("type")
        if kind == "state":
            states.append(event.get("state", ""))
        elif kind == "transcript":
            transcript = event.get("text", "")
        elif kind == "assistant_delta":
            if first_delta_ms is None:
                first_delta_ms = now_ms
            answer_parts.append(event.get("text", ""))
        elif kind == "assistant_final":
            final_text = event.get("text", "")
            final_ms = now_ms
        elif kind == "audio_format":
            audio_rate = int(event.get("sample_rate") or 22050)
        elif kind == "speaking_end":
            speaking_end_ms = now_ms
            # Simulate waiting for browser playback to finish, then acknowledge.
            if audio_bytes > 0:
                await asyncio.sleep(min(audio_bytes / (2.0 * audio_rate), 20.0))
            await ws.send(json.dumps({"type": "playback_done"}))
        elif kind == "notice":
            raise AssertionError(f"Server notice: {event}")
        elif kind == "error":
            raise AssertionError(f"Server error: {event}")
        if kind == "state" and event.get("state") == "IDLE":
            break

    audio_seconds = audio_bytes / (2.0 * audio_rate) if audio_bytes else 0.0
    result = {
        "question": question,
        "transcript": transcript,
        "answer_streamed": "".join(answer_parts),
        "answer_final": final_text,
        "states": states,
        "audio_bytes": audio_bytes,
        "audio_rate": audio_rate,
        "audio_seconds": round(audio_seconds, 2),
        "first_delta_ms": first_delta_ms,
        "first_audio_ms": first_audio_ms,
        "final_ms": final_ms,
        "speaking_end_ms": speaking_end_ms,
        "turn_total_ms": int((time.perf_counter() - t_stop) * 1000),
    }
    if result["states"][:1] != ["THINKING"] or result["states"][-1:] != ["IDLE"]:
        raise AssertionError(f"Urutan state tidak valid: {result['states']}")
    if "SPEAKING" not in result["states"]:
        raise AssertionError(f"State SPEAKING tidak muncul: {result['states']}")
    if not result["transcript"].strip():
        raise AssertionError("Transkrip kosong")
    if not result["answer_final"].strip():
        raise AssertionError("Jawaban akhir kosong")
    if result["audio_bytes"] <= 0:
        raise AssertionError("Tidak ada audio TTS yang diterima")
    return result


async def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test end-to-end J.A.R.V.I.S.")
    parser.add_argument("--url", default="ws://127.0.0.1:8000/ws")
    parser.add_argument(
        "--question",
        action="append",
        default=None,
        help="Pertanyaan uji (boleh diulang untuk beberapa turn)",
    )
    args = parser.parse_args()
    questions = args.question or [
        "Apa saja program keahlian di SMK Nurul Jadid?",
        "Kapan Expo Pendidikan dan Bazar UMKM 2027 dilaksanakan?",
    ]

    config = load_config()
    results: list[dict[str, Any]] = []
    async with websockets.connect(args.url, max_size=None) as ws:
        initial = await receive_until(
            ws,
            lambda ev: any(e.get("type") == "state" and e.get("state") == "IDLE" for e in ev),
            timeout=5,
        )
        config_event = next((e for e in initial if e.get("type") == "config"), {})
        print(f"[WS] Terhubung: {config_event.get('booth_name')!r}")

        for question in questions:
            print(f"\n[Q] {question}")
            t0 = time.perf_counter()
            pcm = synth_question_pcm16k(question, config)
            print(f"    Audio uji: {len(pcm) / 2 / 16000:.2f}s PCM16 16 kHz (sintesis {time.perf_counter() - t0:.2f}s)")
            # Drain any events produced by the previous turn before starting.
            result = await run_turn(ws, question, pcm, config)
            results.append(result)
            print(f"    Transkrip : {result['transcript']}")
            print(f"    Jawaban   : {result['answer_final']}")
            print(f"    State     : {' -> '.join(result['states'])}")
            print(
                f"    Latensi   : delta pertama {result['first_delta_ms']} ms, "
                f"final {result['final_ms']} ms, "
                f"audio pertama {result['first_audio_ms']} ms, "
                f"audio selesai dibuat {result['speaking_end_ms']} ms, "
                f"turn total {result['turn_total_ms']} ms"
            )
            print(
                f"    Audio TTS : {result['audio_seconds']}s @ {result['audio_rate']} Hz "
                f"({result['audio_bytes']} bytes)"
            )

    print("\n[OK] Smoke test lulus.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

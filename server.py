"""J.A.R.V.I.S. local voice assistant server for the SMK Nurul Jadid expo booth.

Serves the fullscreen Web HUD and a localhost WebSocket endpoint that orchestrates
faster-whisper (STT), Ollama (LLM), and Piper (TTS) with push-to-talk input.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from engine import CachedResponse, CachedSentence, JarvisEngine, ResponseCache
from utils import (
    build_messages,
    clean_for_display,
    clean_for_speech,
    extract_sentence,
    initial_prompt_for_stt,
    load_all_knowledge,
    load_config,
    load_global_knowledge,
    load_knowledge,
    resolve_path,
    sanitize_stream_token,
)

log = logging.getLogger("jarvis.server")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
AUDIO_CHUNK_BYTES = 16384


def _rss_mb() -> float | None:
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024.0, 1)
    except Exception:
        return None
    return None


def _system_used_mb() -> float | None:
    try:
        values: dict[str, int] = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as handle:
            for line in handle:
                key, raw = line.split(":", 1)
                values[key] = int(raw.strip().split()[0])
        total_kb = values.get("MemTotal", 0)
        available_kb = values.get("MemAvailable", 0)
        if total_kb:
            return round((total_kb - available_kb) / 1024.0, 1)
    except Exception:
        return None
    return None


class JarvisSession:
    """One browser connection: push-to-talk capture and turn orchestration."""

    def __init__(self, app: FastAPI, websocket: WebSocket) -> None:
        self.app = app
        self.ws = websocket
        self.config: dict[str, Any] = app.state.config
        self.knowledge: dict[str, Any] = app.state.knowledge
        self.global_knowledge: dict[str, Any] = app.state.global_knowledge
        self.engine: JarvisEngine = app.state.engine
        self.turn_lock: asyncio.Lock = app.state.turn_lock
        self._send_lock = asyncio.Lock()
        self.state = "IDLE"
        self.listening = False
        self.audio = bytearray()
        self.too_long = False
        self.task: asyncio.Task | None = None
        self.playback_event = asyncio.Event()
        self.history: list[dict[str, str]] = []
        self.turn_count = 0
        self.max_audio_bytes = int(self.config.get("max_audio_seconds", 30)) * 16000 * 2

    # ---- sending helpers -------------------------------------------------
    async def send_json(self, payload: dict[str, Any]) -> None:
        async with self._send_lock:
            await self.ws.send_text(json.dumps(payload, ensure_ascii=False))

    async def send_bytes(self, data: bytes) -> None:
        async with self._send_lock:
            await self.ws.send_bytes(data)

    async def send_state(self, state: str, detail: str = "") -> None:
        self.state = state
        await self.send_json({"type": "state", "state": state, "detail": detail})

    async def send_notice(self, text: str) -> None:
        await self.send_json({"type": "notice", "message": text})

    # ---- connection lifecycle -------------------------------------------
    async def run(self) -> None:
        try:
            knowledge = getattr(self.app.state, "knowledge", self.knowledge)
            await self.send_json(
                {
                    "type": "config",
                    "booth_name": self.config.get("booth_name")
                    or knowledge.get("name", ""),
                    "knowledge_name": knowledge.get("name", ""),
                    "sample_rate": 16000,
                    "max_audio_seconds": int(self.config.get("max_audio_seconds", 30)),
                    "idle_caption": "SISTEM SIAGA — TAHAN SPASI UNTUK BERTANYA",
                }
            )
            await self.send_state("IDLE")
            while True:
                message = await self.ws.receive()
                msg_type = message.get("type")
                if msg_type == "websocket.disconnect":
                    break
                data = message.get("bytes")
                if data is not None:
                    await self._on_audio(data)
                    continue
                text = message.get("text")
                if text is not None:
                    await self._on_text(text)
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            log.debug("Session ended: %s", exc)
        finally:
            self.listening = False
            self.audio.clear()
            task = self.task
            if task is not None and not task.done():
                task.cancel()
                with contextlib.suppress(BaseException):
                    await task
            self.task = None

    def _task_active(self) -> bool:
        return self.task is not None and not self.task.done()

    async def _on_audio(self, data: bytes) -> None:
        if not self.listening or self._task_active():
            return
        if len(self.audio) < self.max_audio_bytes:
            remaining = self.max_audio_bytes - len(self.audio)
            self.audio.extend(data[:remaining])
            if len(data) > remaining:
                self.too_long = True
        else:
            self.too_long = True

    async def _on_text(self, raw: str) -> None:
        try:
            message = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return
        if not isinstance(message, dict):
            return
        kind = message.get("type")

        if kind == "ptt_start":
            if self._task_active() or self.state in ("THINKING", "SPEAKING"):
                await self.send_notice("Mohon tunggu, J.A.R.V.I.S. sedang menjawab.")
                return
            if self.listening:
                return
            self.audio.clear()
            self.too_long = False
            self.listening = True
            await self.send_state("LISTENING")

        elif kind == "ptt_stop":
            if not self.listening:
                return
            self.listening = False
            pcm = bytes(self.audio)
            self.audio.clear()
            too_long = self.too_long
            self.too_long = False
            await self.send_state("THINKING")
            self.task = asyncio.create_task(self._handle_turn(pcm, too_long))

        elif kind == "ptt_cancel":
            if self.listening and not self._task_active():
                self.listening = False
                self.audio.clear()
                self.too_long = False
                await self.send_state("IDLE")

        elif kind == "playback_done":
            self.playback_event.set()

        elif kind == "ping":
            await self.send_json({"type": "pong"})

    # ---- turn handling ---------------------------------------------------
    async def _handle_turn(self, pcm: bytes, too_long: bool) -> None:
        t_start = time.perf_counter()
        self.playback_event.clear()
        self.turn_count += 1
        try:
            async with self.turn_lock:
                await self._process_turn(pcm, too_long, t_start)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Unhandled turn error")
            with contextlib.suppress(Exception):
                await self.send_json(
                    {"type": "error", "message": "Terjadi kendala saat memproses. Silakan coba lagi."}
                )
            with contextlib.suppress(Exception):
                await self.send_state("IDLE")

    async def _process_turn(self, pcm: bytes, too_long: bool, t_start: float) -> None:
        speaking_started = False
        audio_format_sent = False
        audio_rate = 22050
        total_audio_bytes = 0
        first_token_ms: int | None = None
        first_audio_ms: int | None = None
        stt_ms: int | None = None
        user_text = ""
        full_text = ""
        emitted_display = False
        source = "fallback"
        llm_failed = False
        llm_cacheable = False
        cached_sentences: list[CachedSentence] = []

        async def emit_sentence(sentence: str, display_text: str) -> None:
            nonlocal speaking_started, audio_format_sent, audio_rate
            nonlocal total_audio_bytes, first_audio_ms, llm_cacheable
            speech = clean_for_speech(sentence)
            pcm_out = b""
            sample_rate = 22050
            if speech and any(ch.isalnum() for ch in speech):
                try:
                    pcm_out, sample_rate = await self.engine.synthesize(speech)
                except Exception as exc:
                    log.warning("TTS failed for %r: %s", speech[:60], exc)
                    pcm_out = b""
            if not pcm_out:
                if display_text:
                    if llm_cacheable:
                        llm_cacheable = False
                    await self.send_json({"type": "assistant_delta", "text": display_text})
                return
            if not speaking_started:
                speaking_started = True
                first_audio_ms = int((time.perf_counter() - t_start) * 1000)
                await self.send_state("SPEAKING")
            if not audio_format_sent:
                audio_format_sent = True
                audio_rate = int(sample_rate) or 22050
                await self.send_json(
                    {
                        "type": "audio_format",
                        "sample_rate": audio_rate,
                        "channels": 1,
                        "encoding": "pcm_s16le",
                    }
                )
            await self.send_json(
                {"type": "assistant_delta", "text": display_text, "sync_audio": True}
            )
            for offset in range(0, len(pcm_out), AUDIO_CHUNK_BYTES):
                await self.send_bytes(pcm_out[offset : offset + AUDIO_CHUNK_BYTES])
            total_audio_bytes += len(pcm_out)
            if display_text:
                cached_sentences.append(
                    CachedSentence(
                        display=display_text,
                        pcm=pcm_out,
                        sample_rate=int(sample_rate) or 22050,
                    )
                )

        async def emit_cached(response: CachedResponse) -> None:
            nonlocal speaking_started, audio_format_sent, audio_rate
            nonlocal total_audio_bytes, first_audio_ms, full_text
            full_text = response.text
            for item in response.sentences:
                if not item.pcm:
                    continue
                if not speaking_started:
                    speaking_started = True
                    first_audio_ms = int((time.perf_counter() - t_start) * 1000)
                    await self.send_state("SPEAKING")
                if not audio_format_sent:
                    audio_format_sent = True
                    audio_rate = int(item.sample_rate) or 22050
                    await self.send_json(
                        {
                            "type": "audio_format",
                            "sample_rate": audio_rate,
                            "channels": 1,
                            "encoding": "pcm_s16le",
                        }
                    )
                await self.send_json(
                    {"type": "assistant_delta", "text": item.display, "sync_audio": True}
                )
                for offset in range(0, len(item.pcm), AUDIO_CHUNK_BYTES):
                    await self.send_bytes(item.pcm[offset : offset + AUDIO_CHUNK_BYTES])
                total_audio_bytes += len(item.pcm)

        async def emit_fallback(text: str) -> None:
            nonlocal full_text, source
            source = "fallback"
            display = clean_for_display(text)
            full_text = display
            await emit_sentence(display, display)

        # 1. Speech-to-text -------------------------------------------------
        duration_s = len(pcm) / (2.0 * 16000.0)
        if duration_s < 0.25:
            user_text = ""
        else:
            try:
                stt_start = time.perf_counter()
                user_text = await self.engine.transcribe(pcm)
                stt_ms = int((time.perf_counter() - stt_start) * 1000)
            except Exception as exc:
                log.exception("STT failed: %s", exc)
                user_text = ""
        if too_long:
            log.warning("Utterance reached max length; audio truncated to %d bytes", self.max_audio_bytes)

        if not user_text.strip():
            fallback = (
                "Maaf, saya belum menangkap pertanyaan Anda dengan jelas. "
                "Silakan tahan tombol Spasi dan ulangi pertanyaan Anda."
            )
            await emit_fallback(fallback)
            await self.send_json({"type": "assistant_final", "text": full_text})
        else:
            log.info("[User] %s", user_text)
            await self.send_json({"type": "transcript", "role": "user", "text": user_text})
            speech_cache = getattr(self.app.state, "cache", None)
            cached_response: CachedResponse | None = None
            if speech_cache is not None:
                cached_response = speech_cache.lookup_answer(user_text)
                if cached_response is None and hasattr(speech_cache, "lookup_faq"):
                    cached_response = await speech_cache.lookup_faq(user_text)
            if cached_response is not None:
                source = cached_response.source
                await emit_cached(cached_response)
                full_text = clean_for_display(full_text)
                log.info("[AI] %s (cache %s)", full_text, source)
                await self.send_json({"type": "assistant_final", "text": full_text})
                self._remember(user_text, full_text)
            else:
                source = "llm"
                knowledge = getattr(self.app.state, "knowledge", self.knowledge)
                global_knowledge = getattr(
                    self.app.state, "global_knowledge", self.global_knowledge
                )
                messages = build_messages(
                    self.config,
                    knowledge,
                    user_text,
                    self.history,
                    global_knowledge,
                )
                sentence_queue: asyncio.Queue[str | None] = asyncio.Queue()

                async def tts_worker() -> None:
                    nonlocal emitted_display
                    while True:
                        sentence = await sentence_queue.get()
                        if sentence is None:
                            return
                        display_text = f" {sentence}" if emitted_display else sentence
                        emitted_display = True
                        await emit_sentence(sentence, display_text)

                buffer = ""
                display_parts: list[str] = []
                llm_start = time.perf_counter()
                llm_cacheable = True
                worker_task = asyncio.create_task(tts_worker())
                try:
                    try:
                        async for raw_token in self.engine.astream(messages):
                            token = sanitize_stream_token(raw_token)
                            if not token:
                                continue
                            if first_token_ms is None:
                                first_token_ms = int((time.perf_counter() - t_start) * 1000)
                            display_parts.append(token)
                            buffer += token
                            while True:
                                sentence, buffer = extract_sentence(buffer)
                                if not sentence:
                                    break
                                await sentence_queue.put(sentence)
                        # Flush the final sentence fragment.
                        while True:
                            sentence, buffer = extract_sentence(buffer, force=True)
                            if not sentence:
                                break
                            await sentence_queue.put(sentence)
                        full_text = "".join(display_parts).strip()
                    except Exception as exc:
                        llm_failed = True
                        log.exception("LLM stream failed: %s", exc)
                        if buffer.strip():
                            await sentence_queue.put(buffer.strip())
                        full_text = "".join(display_parts).strip()
                    await sentence_queue.put(None)
                    await worker_task
                except asyncio.CancelledError:
                    worker_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await worker_task
                    raise
                if not full_text:
                    fallback = (
                        "Maaf, sistem kognitif saya sedang tidak dapat dihubungi. "
                        "Silakan coba lagi beberapa saat lagi."
                    )
                    await emit_fallback(fallback)
                full_text = clean_for_display(full_text)
                if (
                    source == "llm"
                    and not llm_failed
                    and llm_cacheable
                    and cached_sentences
                    and speech_cache is not None
                ):
                    speech_cache.store_answer(user_text, full_text, cached_sentences)
                log.info("[AI] %s (%.2fs stream)", full_text, time.perf_counter() - llm_start)
                await self.send_json({"type": "assistant_final", "text": full_text})
                self._remember(user_text, full_text)

        # 2. Finish turn: wait for browser playback then return to IDLE ----
        await self.send_json({"type": "speaking_end"})
        if total_audio_bytes > 0:
            playback_s = total_audio_bytes / (2.0 * max(1, audio_rate))
            try:
                await asyncio.wait_for(
                    self.playback_event.wait(), timeout=min(playback_s + 3.0, 90.0)
                )
            except asyncio.TimeoutError:
                log.warning("playback_done timeout after %.1fs", playback_s + 3.0)
        await self.send_state("IDLE")

        total_ms = int((time.perf_counter() - t_start) * 1000)
        log.info(
            "[Perf] STT=%sms LLM_first=%sms first_audio=%sms total=%sms audio=%.2fs source=%s",
            stt_ms if stt_ms is not None else "-",
            first_token_ms if first_token_ms is not None else "-",
            first_audio_ms if first_audio_ms is not None else "-",
            total_ms,
            total_audio_bytes / (2.0 * max(1, audio_rate)),
            source,
        )

    def _remember(self, user_text: str, assistant_text: str) -> None:
        max_turns = max(0, int(self.config.get("history_length", 0) or 0))
        if max_turns <= 0:
            self.history.clear()
            return
        self.history.append({"role": "user", "content": user_text[:400]})
        self.history.append({"role": "assistant", "content": assistant_text[:500]})
        self.history = self.history[-max_turns * 2 :]


def _knowledge_paths(cfg: dict[str, Any]) -> list[str]:
    paths = [
        resolve_path(cfg.get("knowledge_file", "knowledge.json")),
        resolve_path(cfg.get("local_online_knowledge_file", "local_knowledge_online.json")),
    ]
    if cfg.get("global_knowledge_enabled", True):
        paths.append(
            resolve_path(cfg.get("global_knowledge_file", "global_knowledge/global_knowledge.json"))
        )
    return paths


def _knowledge_mtimes(cfg: dict[str, Any]) -> dict[str, int]:
    mtimes: dict[str, int] = {}
    for path in _knowledge_paths(cfg):
        try:
            mtimes[path] = os.stat(path).st_mtime_ns
        except OSError:
            mtimes[path] = 0
    return mtimes


def _apply_knowledge(
    app: FastAPI, knowledge: dict[str, Any], global_knowledge: dict[str, Any]
) -> None:
    app.state.knowledge = knowledge
    app.state.global_knowledge = global_knowledge
    eng = getattr(app.state, "engine", None)
    if eng is not None:
        if hasattr(eng, "knowledge"):
            eng.knowledge = knowledge
        if hasattr(eng, "global_knowledge"):
            eng.global_knowledge = global_knowledge
        stt = getattr(eng, "stt", None)
        if stt is not None and hasattr(stt, "initial_prompt"):
            with contextlib.suppress(Exception):
                stt.initial_prompt = initial_prompt_for_stt(knowledge, global_knowledge)
    cache = getattr(app.state, "cache", None)
    if cache is not None and hasattr(cache, "refresh"):
        cache.refresh(knowledge)
    if eng is not None and hasattr(eng, "cache") and eng.cache is not cache:
        with contextlib.suppress(Exception):
            eng.cache.refresh(knowledge)
    if eng is not None and hasattr(eng, "prepare_faqs"):
        old_task = getattr(app.state, "faq_task", None)
        if old_task is not None and not old_task.done():
            old_task.cancel()
        with contextlib.suppress(RuntimeError):
            app.state.faq_task = asyncio.create_task(eng.prepare_faqs())
    app.state.knowledge_updated_at = time.time()


async def _knowledge_reload_loop(app: FastAPI) -> None:
    """Hot-reload knowledge files updated by scripts/continuous_learn.py."""
    cfg = app.state.config
    interval = float(cfg.get("knowledge_reload_seconds", 15) or 0)
    if interval <= 0:
        return
    while True:
        await asyncio.sleep(interval)
        try:
            current = _knowledge_mtimes(cfg)
            if current == app.state.knowledge_mtimes:
                continue
            knowledge, global_knowledge = load_all_knowledge(cfg)
            _apply_knowledge(app, knowledge, global_knowledge)
            app.state.knowledge_mtimes = current
            log.info(
                "Knowledge reloaded — local_online=%d global_entries=%d",
                len(knowledge.get("online_entries") or []),
                len(global_knowledge.get("entries") or []),
            )
        except Exception as exc:
            log.warning("Knowledge reload failed: %s", exc)


def create_app(config: dict[str, Any] | None = None, engine: Any | None = None) -> FastAPI:
    """Create the FastAPI application. Tests may inject a fake engine."""
    cfg = config or load_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.config = cfg
        app.state.started_at = time.time()
        app.state.turn_lock = asyncio.Lock()
        knowledge, global_knowledge = load_all_knowledge(cfg)
        if engine is None:
            eng = JarvisEngine(cfg, knowledge, global_knowledge)
        else:
            eng = engine
            if hasattr(eng, "knowledge"):
                eng.knowledge = knowledge
            if hasattr(eng, "global_knowledge"):
                eng.global_knowledge = global_knowledge
        app.state.engine = eng
        app.state.knowledge = knowledge
        app.state.global_knowledge = global_knowledge
        cache = getattr(eng, "cache", None)
        if cache is None and hasattr(eng, "synthesize"):
            cache = ResponseCache(cfg, knowledge, eng.synthesize)
        app.state.cache = cache
        app.state.knowledge_mtimes = _knowledge_mtimes(cfg)
        app.state.knowledge_updated_at = time.time()
        await eng.load()
        warmup_task = asyncio.create_task(eng.warm_up()) if hasattr(eng, "warm_up") else None
        app.state.warmup_task = warmup_task
        faq_task = (
            asyncio.create_task(eng.prepare_faqs())
            if hasattr(eng, "prepare_faqs")
            else None
        )
        app.state.faq_task = faq_task
        reload_task = asyncio.create_task(_knowledge_reload_loop(app))
        app.state.reload_task = reload_task
        log.info(
            "J.A.R.V.I.S. ready — model=%s knowledge=%s local_online=%d global_entries=%d",
            cfg.get("model_name"),
            knowledge.get("name"),
            len(knowledge.get("online_entries") or []),
            len(global_knowledge.get("entries") or []),
        )
        try:
            yield
        finally:
            for task in (warmup_task, faq_task, reload_task):
                if task is not None and not task.done():
                    task.cancel()
                    with contextlib.suppress(BaseException):
                        await task
            with contextlib.suppress(Exception):
                await eng.aclose()

    app = FastAPI(title="J.A.R.V.I.S. — SMK Nurul Jadid Booth Assistant", lifespan=lifespan)

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        eng = app.state.engine
        try:
            engine_health = await eng.health()
        except Exception as exc:
            engine_health = {"error": str(exc)}
        knowledge = app.state.knowledge
        cache = getattr(app.state, "cache", None)
        return {
            "status": "ok",
            "uptime_s": round(time.time() - app.state.started_at, 1),
            "rss_mb": _rss_mb(),
            "system_used_mb": _system_used_mb(),
            "knowledge": knowledge.get("name"),
            "local_online_entries": len(knowledge.get("online_entries") or []),
            "knowledge_updated_at": app.state.knowledge_updated_at,
            "booth_name": cfg.get("booth_name"),
            "global_knowledge_entries": len(app.state.global_knowledge.get("entries") or []),
            **engine_health,
            "cache": cache.stats() if cache is not None else {},
        }

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(
            os.path.join(STATIC_DIR, "index.html"),
            headers={"Cache-Control": "no-store"},
        )

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        await websocket.accept()
        session = JarvisSession(app, websocket)
        await session.run()

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def main() -> None:
    parser = argparse.ArgumentParser(
        description="J.A.R.V.I.S. SMK Nurul Jadid expo booth voice assistant server"
    )
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    cfg = load_config()
    host = args.host or cfg.get("host", "0.0.0.0")
    port = args.port or int(cfg.get("port", 8000))
    app = create_app(cfg)
    import uvicorn

    uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()

"""Local AI engines for J.A.R.V.I.S.: faster-whisper STT, Ollama LLM, and Piper TTS."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, AsyncIterator, Awaitable, Callable, Iterable

import httpx
import numpy as np

from utils import (
    clean_for_display,
    clean_for_speech,
    get_voice_sample_rate,
    initial_prompt_for_stt,
    match_faq,
    question_cache_key,
    resolve_path,
    split_sentences,
)

log = logging.getLogger("jarvis.engine")

LOW_EFFORT_UTTERANCES = {
    "hmm", "hm", "eh", "em", "uh", "um", "erm", "mm", "mmm", "ah", "oh", "e", "emm",
}


class ThinkTagFilter:
    """Streaming filter that removes <think>...</think> blocks split across tokens."""

    _OPEN = "<think>"
    _CLOSE = "</think>"

    def __init__(self) -> None:
        self._buf = ""
        self._in_think = False

    def feed(self, chunk: str) -> str:
        self._buf += chunk
        out: list[str] = []
        while self._buf:
            if self._in_think:
                idx = self._buf.find(self._CLOSE)
                if idx == -1:
                    self._buf = self._buf[-(len(self._CLOSE) - 1):]
                    break
                self._buf = self._buf[idx + len(self._CLOSE):]
                self._in_think = False
                continue
            idx = self._buf.find(self._OPEN)
            if idx == -1:
                keep = len(self._OPEN) - 1
                if len(self._buf) > keep:
                    out.append(self._buf[:-keep])
                    self._buf = self._buf[-keep:]
                break
            out.append(self._buf[:idx])
            self._buf = self._buf[idx + len(self._OPEN):]
            self._in_think = True
        return "".join(out)

    def flush(self) -> str:
        if self._in_think:
            self._buf = ""
            self._in_think = False
            return ""
        out = self._buf.replace("<think>", "").replace("</think>", "")
        self._buf = ""
        return out


class WhisperSTT:
    """faster-whisper small (int8) running fully offline on CPU."""

    def __init__(
        self,
        model_path: str,
        compute_type: str = "int8",
        language: str = "id",
        cpu_threads: int = 4,
        beam_size: int = 1,
        initial_prompt: str | None = None,
    ) -> None:
        from faster_whisper import WhisperModel

        path = resolve_path(model_path)
        if not os.path.isdir(path):
            raise FileNotFoundError(f"faster-whisper model directory not found: {path}")
        self.language = language
        self.initial_prompt = initial_prompt
        self.beam_size = max(1, int(beam_size))
        self.model = WhisperModel(
            path,
            device="cpu",
            compute_type=compute_type,
            cpu_threads=cpu_threads,
            local_files_only=True,
        )

    def transcribe(self, audio: np.ndarray) -> str:
        """Transcribe mono float32 audio sampled at 16 kHz."""
        if audio is None or audio.size == 0:
            return ""
        rms = float(np.sqrt(np.mean(np.square(audio, dtype=np.float64))))
        if rms < 0.0015:
            return ""
        segments, _info = self.model.transcribe(
            audio.astype(np.float32, copy=False),
            language=self.language,
            beam_size=self.beam_size,
            best_of=1,
            temperature=0.0,
            vad_filter=False,
            condition_on_previous_text=False,
            without_timestamps=True,
            initial_prompt=self.initial_prompt,
        )
        text = " ".join(seg.text.strip() for seg in segments if seg.text)
        text = " ".join(text.split()).strip()
        if text.lower().strip(" .,!?") in LOW_EFFORT_UTTERANCES:
            return ""
        return text


class PiperTTS:
    """Piper Indonesian voice (id_ID-news_tts-medium) running in-process."""

    def __init__(
        self,
        model_path: str,
        length_scale: float = 1.05,
        noise_scale: float = 0.5,
        noise_w_scale: float = 0.333,
    ) -> None:
        from piper_tts import PiperVoice, SynthesisConfig

        self.model_path = resolve_path(model_path)
        if not os.path.isfile(self.model_path):
            raise FileNotFoundError(f"Piper voice model not found: {self.model_path}")
        config_path = self.model_path + ".json"
        if not os.path.isfile(config_path):
            config_path = None  # type: ignore[assignment]
        self.voice = PiperVoice.load(self.model_path, config_path=config_path)
        self.synth_config = SynthesisConfig(
            length_scale=length_scale,
            noise_scale=noise_scale,
            noise_w_scale=noise_w_scale,
            normalize_audio=True,
            sentence_silence=0.06,
        )
        self.sample_rate = get_voice_sample_rate(self.model_path)

    def synthesize(self, text: str) -> tuple[bytes, int]:
        """Return (PCM s16le mono bytes, sample_rate) for one sentence."""
        speech_text = clean_for_speech(text)
        if not speech_text or not any(ch.isalnum() for ch in speech_text):
            return b"", self.sample_rate
        chunks = list(self.voice.synthesize(speech_text, self.synth_config))
        if not chunks:
            return b"", self.sample_rate
        sample_rate = int(getattr(chunks[0], "sample_rate", self.sample_rate))
        pcm = b"".join(chunk.audio_int16_bytes for chunk in chunks)
        if not pcm:
            return b"", sample_rate
        # Peak-normalize each sentence so every answer has consistent loudness.
        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        peak = float(np.max(np.abs(samples))) if samples.size else 0.0
        if peak > 0:
            gain = min(29490.0 / peak, 4.0)
            samples = np.clip(samples * gain, -32768, 32767)
            pcm = samples.astype(np.int16).tobytes()
        return pcm, sample_rate


class OllamaLLM:
    """Streaming chat client for local Ollama HTTP API."""

    def __init__(
        self,
        base_url: str,
        model: str,
        num_ctx: int = 2048,
        temperature: float = 0.25,
        num_predict: int = 90,
        num_threads: int = 12,
        keep_alive: int | str = -1,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.num_ctx = int(num_ctx)
        self.temperature = float(temperature)
        self.num_predict = int(num_predict)
        self.num_threads = int(num_threads)
        self.keep_alive = keep_alive
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=5.0))

    def _payload(self, messages: list[dict[str, str]], stream: bool, num_predict: int | None = None) -> dict[str, Any]:
        options: dict[str, Any] = {
            "num_ctx": self.num_ctx,
            "temperature": self.temperature,
            "top_p": 0.9,
            "top_k": 40,
            "repeat_penalty": 1.05,
            "num_predict": num_predict if num_predict is not None else self.num_predict,
        }
        if self.num_threads > 0:
            options["num_thread"] = self.num_threads
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": stream,
            "keep_alive": self.keep_alive,
            "options": options,
        }
        if "qwen3" in self.model.lower():
            payload["think"] = False
        return payload

    async def astream(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        """Yield answer text tokens from Ollama's streaming /api/chat."""
        payload = self._payload(messages, stream=True)
        think_filter = ThinkTagFilter()
        async with self._client.stream("POST", f"{self.base_url}/api/chat", json=payload) as response:
            if response.status_code != 200:
                body = (await response.aread()).decode("utf-8", "replace")[:400]
                raise RuntimeError(f"Ollama HTTP {response.status_code}: {body}")
            async for line in response.aiter_lines():
                if not line:
                    continue
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if data.get("error"):
                    raise RuntimeError(f"Ollama error: {data['error']}")
                token = (data.get("message") or {}).get("content") or ""
                if token:
                    cleaned = think_filter.feed(token)
                    if cleaned:
                        yield cleaned
                if data.get("done"):
                    break
        tail = think_filter.flush()
        if tail:
            yield tail

    async def warm_up(self) -> None:
        """Load the model and KV cache so the first visitor gets a warm response."""
        payload = self._payload(
            [{"role": "user", "content": "Halo"}], stream=False, num_predict=4
        )
        response = await self._client.post(f"{self.base_url}/api/chat", json=payload)
        response.raise_for_status()

    async def ping(self) -> bool:
        try:
            response = await self._client.get(f"{self.base_url}/api/tags", timeout=2.0)
            return response.status_code == 200
        except Exception:
            return False

    async def aclose(self) -> None:
        await self._client.aclose()


@dataclass(frozen=True)
class CachedSentence:
    display: str
    pcm: bytes
    sample_rate: int


@dataclass
class CachedResponse:
    text: str
    sentences: list[CachedSentence]
    source: str = "answer"


class ResponseCache:
    """Pre-rendered FAQ audio plus a small LRU cache for repeated LLM answers."""

    def __init__(
        self,
        config: dict[str, Any],
        knowledge: dict[str, Any],
        synthesize: Callable[[str], Awaitable[tuple[bytes, int]]],
    ) -> None:
        self.config = config
        self.knowledge = knowledge
        self._synthesize = synthesize
        self.faq_enabled = bool(config.get("faq_cache_enabled", True))
        self.answer_enabled = bool(config.get("answer_cache_enabled", True))
        self.answer_max_entries = max(0, int(config.get("answer_cache_entries", 64) or 0))
        self.answer_ttl_s = float(config.get("answer_cache_ttl_s", 3600) or 0)
        self._faq_answers: dict[int, str] = {}
        if self.faq_enabled and isinstance(knowledge, dict):
            faqs = knowledge.get("faq")
            if isinstance(faqs, list):
                for idx, item in enumerate(faqs):
                    if not isinstance(item, dict):
                        continue
                    question = str(item.get("question") or "").strip()
                    answer = str(item.get("answer") or "").strip()
                    if question and answer:
                        self._faq_answers[idx] = answer
        self._faq_responses: dict[int, CachedResponse] = {}
        self._faq_locks: dict[int, asyncio.Lock] = {}
        self._answers: OrderedDict[str, tuple[float, CachedResponse]] = OrderedDict()
        self._faq_hits = 0
        self._answer_hits = 0
        self._answer_stores = 0

    async def _render_answer(self, answer: str, source: str) -> CachedResponse | None:
        text = clean_for_display(answer)
        if not text:
            return None
        sentences = split_sentences(text)
        rendered: list[CachedSentence] = []
        for idx, sentence in enumerate(sentences):
            try:
                pcm, sample_rate = await self._synthesize(sentence)
            except Exception as exc:
                log.warning("Cache TTS failed for %r: %s", sentence[:60], exc)
                return None
            if not pcm:
                log.warning("Cache TTS returned empty audio for %r", sentence[:60])
                return None
            display = sentence if idx == 0 else f" {sentence}"
            rendered.append(
                CachedSentence(
                    display=display,
                    pcm=pcm,
                    sample_rate=int(sample_rate) or 22050,
                )
            )
        if not rendered:
            return None
        return CachedResponse(text=text, sentences=rendered, source=source)

    async def _get_faq_response(self, idx: int, answer: str) -> CachedResponse | None:
        cached = self._faq_responses.get(idx)
        if cached is not None:
            return cached
        lock = self._faq_locks.setdefault(idx, asyncio.Lock())
        async with lock:
            cached = self._faq_responses.get(idx)
            if cached is not None:
                return cached
            rendered = await self._render_answer(answer, "faq")
            if rendered is not None:
                self._faq_responses[idx] = rendered
            return rendered

    def refresh(self, knowledge: dict[str, Any]) -> None:
        """Rebuild FAQ entries after a knowledge hot-reload."""
        self.knowledge = knowledge
        self._faq_answers = {}
        self._faq_responses.clear()
        self._faq_locks.clear()
        self._answers.clear()
        if self.faq_enabled and isinstance(knowledge, dict):
            faqs = knowledge.get("faq")
            if isinstance(faqs, list):
                for idx, item in enumerate(faqs):
                    if not isinstance(item, dict):
                        continue
                    question = str(item.get("question") or "").strip()
                    answer = str(item.get("answer") or "").strip()
                    if question and answer:
                        self._faq_answers[idx] = answer

    async def prepare_faqs(self) -> None:
        """Pre-synthesize all FAQ answers once so matching questions replay instantly."""
        if not self.faq_enabled or not self._faq_answers:
            return
        t0 = time.perf_counter()
        added = 0
        for idx, answer in self._faq_answers.items():
            if idx in self._faq_responses:
                continue
            if await self._get_faq_response(idx, answer) is not None:
                added += 1
        if added:
            log.info(
                "FAQ cache ready: %d/%d jawaban pra-sintesis dalam %.2fs",
                len(self._faq_responses),
                len(self._faq_answers),
                time.perf_counter() - t0,
            )

    async def lookup_faq(self, question: str) -> CachedResponse | None:
        if not self.faq_enabled or not self._faq_answers:
            return None
        matched = match_faq(question, self.knowledge)
        if matched is None:
            return None
        idx, _faq_question, answer = matched
        response = await self._get_faq_response(idx, self._faq_answers.get(idx, answer))
        if response is not None:
            self._faq_hits += 1
        return response

    def lookup_answer(self, question: str) -> CachedResponse | None:
        if not self.answer_enabled or self.answer_max_entries <= 0:
            return None
        key = question_cache_key(question)
        if not key:
            return None
        item = self._answers.get(key)
        if item is None:
            return None
        created_at, response = item
        if self.answer_ttl_s > 0 and time.monotonic() - created_at > self.answer_ttl_s:
            self._answers.pop(key, None)
            return None
        self._answers.move_to_end(key)
        self._answer_hits += 1
        return response

    def store_answer(
        self,
        question: str,
        text: str,
        sentences: list[CachedSentence],
    ) -> None:
        if not self.answer_enabled or self.answer_max_entries <= 0:
            return
        key = question_cache_key(question)
        display = clean_for_display(text)
        valid = [item for item in sentences if item.pcm]
        if not key or not display or not valid:
            return
        response = CachedResponse(text=display, sentences=valid, source="answer")
        self._answers[key] = (time.monotonic(), response)
        self._answers.move_to_end(key)
        self._answer_stores += 1
        while len(self._answers) > self.answer_max_entries:
            self._answers.popitem(last=False)

    def stats(self) -> dict[str, Any]:
        return {
            "faq_enabled": self.faq_enabled,
            "faq_total": len(self._faq_answers),
            "faq_cached": len(self._faq_responses),
            "faq_hits": self._faq_hits,
            "answer_cache_enabled": self.answer_enabled and self.answer_max_entries > 0,
            "answer_cache_max": self.answer_max_entries,
            "answer_cache_entries": len(self._answers),
            "answer_cache_hits": self._answer_hits,
            "answer_cache_stores": self._answer_stores,
        }


class JarvisEngine:
    """Owns the three local AI engines and serializes CPU-bound work."""

    def __init__(
        self,
        config: dict[str, Any],
        knowledge: dict[str, Any],
        global_knowledge: dict[str, Any] | None = None,
    ) -> None:
        self.config = config
        self.knowledge = knowledge
        self.global_knowledge = global_knowledge or {"name": "Pengetahuan Umum Global", "entries": []}
        self.stt: WhisperSTT | None = None
        self.tts: PiperTTS | None = None
        self.llm: OllamaLLM | None = None
        self.ready = False
        self.warmed_up = False
        self._load_error: str | None = None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="jarvis-cpu")
        self._cpu_lock: asyncio.Lock | None = None
        self.cache = ResponseCache(config, knowledge, self.synthesize)

    async def prepare_faqs(self) -> None:
        await self.cache.prepare_faqs()

    async def load(self) -> None:
        """Load STT and TTS models off the event loop."""
        self._cpu_lock = self._cpu_lock or asyncio.Lock()
        try:
            await asyncio.to_thread(self._load_sync)
            self.ready = True
        except Exception as exc:
            self._load_error = str(exc)
            log.exception("Engine load failed: %s", exc)
            raise

    def _load_sync(self) -> None:
        cfg = self.config
        t0 = time.perf_counter()
        stt_path = cfg.get("stt_model", "models/faster-whisper-small")
        initial_prompt = initial_prompt_for_stt(self.knowledge, self.global_knowledge)
        cpu_threads = max(
            1,
            min(
                int(cfg.get("stt_cpu_threads", 6) or 6),
                os.cpu_count() or 6,
            ),
        )
        self.stt = WhisperSTT(
            stt_path,
            compute_type=cfg.get("stt_compute_type", "int8"),
            language=cfg.get("stt_language", "id"),
            cpu_threads=cpu_threads,
            beam_size=int(cfg.get("stt_beam_size", 1) or 1),
            initial_prompt=initial_prompt,
        )
        log.info("faster-whisper loaded in %.2fs", time.perf_counter() - t0)
        t0 = time.perf_counter()
        self.tts = PiperTTS(
            cfg.get("voice", "voices/id_ID-news_tts-medium.onnx"),
            length_scale=float(cfg.get("piper_length_scale", 1.05)),
            noise_scale=float(cfg.get("piper_noise_scale", 0.5)),
            noise_w_scale=float(cfg.get("piper_noise_w_scale", 0.333)),
        )
        log.info("Piper voice loaded in %.2fs (sample_rate=%s)", time.perf_counter() - t0, self.tts.sample_rate)
        self.llm = OllamaLLM(
            base_url=cfg.get("ollama_url", "http://127.0.0.1:11434"),
            model=cfg.get("model_name", "gemma3:4b"),
            num_ctx=int(cfg.get("num_ctx", 2048)),
            temperature=float(cfg.get("temperature", 0.25)),
            num_predict=int(cfg.get("max_response_tokens", 60)),
            num_threads=int(cfg.get("num_threads", 12)),
            keep_alive=cfg.get("keep_alive", -1),
        )

    async def warm_up(self) -> None:
        if self.llm is None:
            return
        try:
            t0 = time.perf_counter()
            await self.llm.warm_up()
            self.warmed_up = True
            log.info("Ollama model '%s' warm in %.2fs", self.llm.model, time.perf_counter() - t0)
        except Exception as exc:
            log.warning("Ollama warm-up failed: %s", exc)

    async def transcribe(self, pcm16: bytes) -> str:
        """Transcribe raw 16 kHz mono int16 PCM bytes to Indonesian text."""
        if self.stt is None or not pcm16:
            return ""
        t0 = time.perf_counter()
        samples = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        loop = asyncio.get_running_loop()
        async with self._cpu_lock or _NullAsyncLock():
            text = await loop.run_in_executor(self._executor, self.stt.transcribe, samples)
        log.info("STT %.2fs: %r", time.perf_counter() - t0, text)
        return text

    async def synthesize(self, text: str) -> tuple[bytes, int]:
        """Synthesize one sentence to PCM bytes."""
        if self.tts is None:
            return b"", 22050
        t0 = time.perf_counter()
        loop = asyncio.get_running_loop()
        async with self._cpu_lock or _NullAsyncLock():
            pcm, sample_rate = await loop.run_in_executor(self._executor, self.tts.synthesize, text)
        log.info("TTS %.2fs: %r -> %d bytes", time.perf_counter() - t0, text[:60], len(pcm))
        return pcm, sample_rate

    async def astream(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        if self.llm is None:
            raise RuntimeError("LLM engine is not loaded")
        async for token in self.llm.astream(messages):
            yield token

    async def one_shot(self, messages: list[dict[str, str]]) -> str:
        parts: list[str] = []
        async for token in self.astream(messages):
            parts.append(token)
        return "".join(parts)

    async def health(self) -> dict[str, Any]:
        return {
            "stt_loaded": self.stt is not None,
            "tts_loaded": self.tts is not None,
            "llm_model": self.config.get("model_name"),
            "llm_warmed_up": self.warmed_up,
            "llm_reachable": await self.llm.ping() if self.llm else False,
            "load_error": self._load_error,
            "cache": self.cache.stats(),
        }

    async def aclose(self) -> None:
        if self.llm:
            await self.llm.aclose()
        self._executor.shutdown(wait=False, cancel_futures=True)


class _NullAsyncLock:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *exc_info: Any) -> None:
        return None

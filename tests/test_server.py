"""Protocol and HTTP tests for the J.A.R.V.I.S. FastAPI server."""

from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from fastapi.testclient import TestClient  # noqa: E402

from server import create_app  # noqa: E402
from utils import load_config, load_global_knowledge, load_knowledge  # noqa: E402


class FakeEngine:
    """In-memory engine double with deterministic text and tiny TTS audio."""

    def __init__(self) -> None:
        self.knowledge = load_knowledge(os.path.join(ROOT, "knowledge.json"))
        self.global_knowledge = load_global_knowledge(
            os.path.join(ROOT, "global_knowledge", "global_knowledge.json")
        )
        self.config = load_config(os.path.join(ROOT, "config.json"))
        self.loaded = False
        self.warmed = False
        self.closed = False
        self.stt_calls = 0
        self.astream_calls = 0
        self.question = "Apa itu Rekayasa Perangkat Lunak?"
        self.questions: list[str] = []
        self.synth_texts: list[str] = []
        self.last_messages: list[dict[str, str]] | None = None

    async def load(self) -> None:
        self.loaded = True

    async def warm_up(self) -> None:
        self.warmed = True

    async def transcribe(self, pcm16: bytes) -> str:
        self.stt_calls += 1
        if len(pcm16) < 2000:
            return ""
        if self.questions:
            return self.questions.pop(0)
        return self.question

    async def synthesize(self, text: str) -> tuple[bytes, int]:
        self.synth_texts.append(text)
        return b"\x10\x00" * 240, 22050

    async def astream(self, messages: list[dict[str, str]]):
        self.astream_calls += 1
        self.last_messages = messages
        for token in [
            "SMK ",
            "Nurul ",
            "Jadid ",
            "memiliki ",
            "enam ",
            "program keahlian. ",
            "Salah ",
            "satunya ",
            "Rekayasa Perangkat Lunak.",
        ]:
            yield token

    async def health(self) -> dict[str, object]:
        return {
            "stt_loaded": True,
            "tts_loaded": True,
            "llm_model": self.config["model_name"],
            "llm_warmed_up": self.warmed,
            "llm_reachable": True,
            "load_error": None,
        }

    async def aclose(self) -> None:
        self.closed = True


def collect_turn(
    ws, send_audio: bool = True, trace: list[tuple[str, object]] | None = None
) -> tuple[list[dict], int]:
    """Drive one PTT turn over the test WebSocket and collect events."""
    ws.send_json({"type": "ptt_start"})
    listening = ws.receive_json()
    assert listening == {"type": "state", "state": "LISTENING", "detail": ""}
    if send_audio:
        ws.send_bytes(b"\x00\x01" * 24000)  # 1.5 s of 16 kHz PCM
    ws.send_json({"type": "ptt_stop"})
    events: list[dict] = []
    audio_bytes = 0
    while True:
        message = ws.receive()
        if message.get("bytes") is not None:
            audio_bytes += len(message["bytes"])
            if trace is not None:
                trace.append(("audio", len(message["bytes"])))
            continue
        event = json.loads(message["text"])
        events.append(event)
        if trace is not None:
            trace.append(("event", event))
        if event.get("type") == "speaking_end":
            ws.send_json({"type": "playback_done"})
        if event.get("type") == "state" and event.get("state") == "IDLE":
            break
    return events, audio_bytes


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = FakeEngine()
        self.config = load_config(os.path.join(ROOT, "config.json"))
        self.app = create_app(config=self.config, engine=self.engine)

    def test_index_and_health(self) -> None:
        with TestClient(self.app) as client:
            page = client.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertIn("J.A.R.V.I.S.", page.text)
            self.assertIn("SMK NURUL JADID", page.text)
            self.assertIn("stateCaption", page.text)
            health = client.get("/api/health")
            self.assertEqual(health.status_code, 200)
            payload = health.json()
            self.assertTrue(payload["stt_loaded"])
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["knowledge"], "SMK Nurul Jadid")
            self.assertIn("global_knowledge_entries", payload)
            self.assertIn("cache", payload)
            self.assertGreaterEqual(payload["cache"]["faq_total"], 10)
        self.assertTrue(self.engine.closed)

    def test_full_voice_turn_protocol(self) -> None:
        with TestClient(self.app) as client:
            with client.websocket_connect("/ws") as ws:
                config_msg = ws.receive_json()
                self.assertEqual(config_msg["type"], "config")
                self.assertIn("SMK Nurul Jadid", config_msg["booth_name"])
                self.assertEqual(config_msg["knowledge_name"], "SMK Nurul Jadid")
                initial = ws.receive_json()
                self.assertEqual(initial, {"type": "state", "state": "IDLE", "detail": ""})

                events, audio_bytes = collect_turn(ws)
                types = [event["type"] for event in events]
                self.assertIn("transcript", types)
                self.assertIn("assistant_delta", types)
                self.assertIn("assistant_final", types)
                self.assertIn("speaking_end", types)
                self.assertGreater(audio_bytes, 0)
                self.assertEqual(self.engine.stt_calls, 1)

                states = [event["state"] for event in events if event["type"] == "state"]
                self.assertEqual(states[0], "THINKING")
                self.assertIn("SPEAKING", states)
                self.assertEqual(states[-1], "IDLE")

                transcript = next(e for e in events if e["type"] == "transcript")
                self.assertIn("rekayasa perangkat lunak", transcript["text"].lower())
                final = next(e for e in events if e["type"] == "assistant_final")
                self.assertEqual(
                    final["text"],
                    "SMK Nurul Jadid memiliki enam program keahlian. Salah satunya Rekayasa Perangkat Lunak.",
                )
                # Two sentences -> two Piper synthesis calls.
                self.assertEqual(len(self.engine.synth_texts), 2)
                # System prompt includes retrieved knowledge for the question.
                system_msg = self.engine.last_messages[0]["content"]
                self.assertIn("Rekayasa Perangkat Lunak", system_msg)

    def test_faq_question_uses_prepared_cache_without_llm(self) -> None:
        question = "Apa saja program keahlian di SMK Nurul Jadid?"
        self.engine.questions = [question, question]
        with TestClient(self.app) as client:
            with client.websocket_connect("/ws") as ws:
                ws.receive_json()
                ws.receive_json()
                first_events, first_audio = collect_turn(ws)
                first_final = next(
                    e for e in first_events if e["type"] == "assistant_final"
                )
                self.assertIn("Rekayasa Perangkat Lunak", first_final["text"])
                self.assertIn("Agribisnis Pengolahan Hasil Perikanan", first_final["text"])
                self.assertGreater(first_audio, 0)
                second_events, second_audio = collect_turn(ws)
                second_final = next(
                    e for e in second_events if e["type"] == "assistant_final"
                )
                self.assertEqual(second_final["text"], first_final["text"])
                self.assertGreater(second_audio, 0)
                self.assertEqual(self.engine.astream_calls, 0)
                self.assertEqual(
                    sum("enam program keahlian" in t for t in self.engine.synth_texts),
                    1,
                )

    def test_repeated_non_faq_question_uses_answer_cache(self) -> None:
        self.engine.questions = [
            "Apa itu teori relativitas?",
            "apa teori relativitas itu",
        ]
        with TestClient(self.app) as client:
            with client.websocket_connect("/ws") as ws:
                ws.receive_json()
                ws.receive_json()
                first_events, first_audio = collect_turn(ws)
                second_events, second_audio = collect_turn(ws)
                first_final = next(
                    e for e in first_events if e["type"] == "assistant_final"
                )
                second_final = next(
                    e for e in second_events if e["type"] == "assistant_final"
                )
                self.assertEqual(second_final["text"], first_final["text"])
                self.assertGreater(first_audio, 0)
                self.assertGreater(second_audio, 0)
                self.assertEqual(self.engine.astream_calls, 1)
                self.assertEqual(
                    sum(
                        t == "SMK Nurul Jadid memiliki enam program keahlian."
                        for t in self.engine.synth_texts
                    ),
                    1,
                )

    def test_answer_text_is_paired_with_its_audio_sentence(self) -> None:
        with TestClient(self.app) as client:
            with client.websocket_connect("/ws") as ws:
                ws.receive_json()
                ws.receive_json()
                trace: list[tuple[str, object]] = []
                collect_turn(ws, trace=trace)
                sync_positions = [
                    i
                    for i, (kind, value) in enumerate(trace)
                    if kind == "event"
                    and isinstance(value, dict)
                    and value.get("type") == "assistant_delta"
                    and value.get("sync_audio")
                ]
                self.assertEqual(len(sync_positions), 2)
                self.assertEqual(
                    trace[sync_positions[0]][1]["text"],
                    "SMK Nurul Jadid memiliki enam program keahlian.",
                )
                self.assertEqual(
                    trace[sync_positions[1]][1]["text"],
                    " Salah satunya Rekayasa Perangkat Lunak.",
                )
                for pos in sync_positions:
                    next_kind, _ = trace[pos + 1]
                    self.assertEqual(next_kind, "audio")
                between = trace[sync_positions[0] + 1 : sync_positions[1]]
                self.assertTrue(any(kind == "audio" for kind, _ in between))

    def test_empty_utterance_gets_polite_fallback(self) -> None:
        with TestClient(self.app) as client:
            with client.websocket_connect("/ws") as ws:
                ws.receive_json()
                ws.receive_json()
                events, audio_bytes = collect_turn(ws, send_audio=False)
                types = [event["type"] for event in events]
                self.assertNotIn("transcript", types)
                final = next(e for e in events if e["type"] == "assistant_final")
                self.assertIn("belum menangkap", final["text"])
                self.assertGreater(audio_bytes, 0)
                self.assertEqual(self.engine.stt_calls, 0)

    def test_ptt_cancel_returns_to_idle_and_ignores_audio(self) -> None:
        with TestClient(self.app) as client:
            with client.websocket_connect("/ws") as ws:
                ws.receive_json()
                ws.receive_json()
                ws.send_json({"type": "ptt_start"})
                self.assertEqual(ws.receive_json()["state"], "LISTENING")
                ws.send_bytes(b"\x00\x01" * 1000)
                ws.send_json({"type": "ptt_cancel"})
                self.assertEqual(ws.receive_json()["state"], "IDLE")
                # Subsequent audio must not start a turn.
                ws.send_bytes(b"\x00\x01" * 1000)
                ws.send_json({"type": "ptt_stop"})
                ws.send_json({"type": "ping"})
                self.assertEqual(ws.receive_json()["type"], "pong")
                self.assertEqual(self.engine.stt_calls, 0)


if __name__ == "__main__":
    unittest.main()

"""Tests for FAQ pre-rendering and answer caching."""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine import CachedSentence, ResponseCache  # noqa: E402
from utils import load_config, load_knowledge  # noqa: E402


class ResponseCacheTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.knowledge = load_knowledge(os.path.join(ROOT, "knowledge.json"))
        base = load_config(os.path.join(ROOT, "config.json"))
        self.config = dict(
            base,
            faq_cache_enabled=True,
            answer_cache_enabled=True,
            answer_cache_entries=2,
            answer_cache_ttl_s=3600,
        )
        self.synth_calls: list[str] = []

        async def fake_synthesize(text: str) -> tuple[bytes, int]:
            self.synth_calls.append(text)
            return b"\x01\x00" * 480, 22050

        self.cache = ResponseCache(self.config, self.knowledge, fake_synthesize)

    async def test_prepare_faqs_renders_all_then_lookup_reuses_audio(self) -> None:
        await self.cache.prepare_faqs()
        calls_after_prepare = len(self.synth_calls)
        stats = self.cache.stats()
        self.assertEqual(stats["faq_total"], 10)
        self.assertEqual(stats["faq_cached"], stats["faq_total"])
        self.assertGreaterEqual(calls_after_prepare, 10)

        hit = await self.cache.lookup_faq("apa saja jurusan di smk nurul jadid")
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.source, "faq")
        self.assertIn("Rekayasa Perangkat Lunak", hit.text)
        self.assertTrue(hit.sentences)
        self.assertTrue(all(sentence.pcm for sentence in hit.sentences))
        self.assertEqual(len(self.synth_calls), calls_after_prepare)
        self.assertEqual(self.cache.stats()["faq_hits"], 1)

        self.assertIsNone(await self.cache.lookup_faq("Apa ibu kota Prancis?"))
        await self.cache.prepare_faqs()
        self.assertEqual(len(self.synth_calls), calls_after_prepare)

    async def test_answer_cache_normalizes_key_and_evicts_lru(self) -> None:
        sentences = [
            CachedSentence(
                display="Jawaban uji.", pcm=b"\x01\x00" * 10, sample_rate=22050
            )
        ]
        self.cache.store_answer("Apa itu teori relativitas?", "Jawaban uji.", sentences)
        hit = self.cache.lookup_answer("apa teori relativitas itu")
        self.assertIsNotNone(hit)
        assert hit is not None
        self.assertEqual(hit.source, "answer")
        self.assertEqual(hit.text, "Jawaban uji.")

        self.cache.store_answer("Pertanyaan dua?", "Dua.", sentences)
        self.cache.store_answer("Pertanyaan tiga?", "Tiga.", sentences)
        self.assertEqual(self.cache.stats()["answer_cache_entries"], 2)
        self.assertIsNone(self.cache.lookup_answer("Apa itu teori relativitas?"))
        self.assertIsNotNone(self.cache.lookup_answer("Pertanyaan dua?"))
        self.assertIsNotNone(self.cache.lookup_answer("Pertanyaan tiga?"))

    async def test_disabled_caches_do_nothing(self) -> None:
        disabled = ResponseCache(
            dict(self.config, faq_cache_enabled=False, answer_cache_enabled=False),
            self.knowledge,
            self.cache._synthesize,
        )
        await disabled.prepare_faqs()
        self.assertEqual(self.cache.stats()["faq_total"], 10)
        self.assertIsNone(await disabled.lookup_faq("Apa saja program keahlian?"))
        disabled.store_answer(
            "Apa itu teori relativitas?",
            "Jawaban.",
            [CachedSentence(display="Jawaban.", pcm=b"\x01\x00", sample_rate=22050)],
        )
        self.assertIsNone(disabled.lookup_answer("Apa itu teori relativitas?"))
        self.assertEqual(disabled.stats()["faq_cached"], 0)
        self.assertEqual(disabled.stats()["answer_cache_entries"], 0)


if __name__ == "__main__":
    unittest.main()

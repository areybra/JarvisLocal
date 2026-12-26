"""Tests for the separate global knowledge training/indexing pipeline."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from utils import load_global_knowledge, retrieve_global_context  # noqa: E402


def _load_train_module():
    path = os.path.join(ROOT, "scripts", "train_global.py")
    spec = importlib.util.spec_from_file_location("train_global", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class GlobalKnowledgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.train = _load_train_module()

    def test_train_global_reads_supported_formats_and_dedupes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "sources"
            src.mkdir()
            (src / "geografi.md").write_text(
                "# Ibu Kota Prancis\n\nIbu kota Prancis adalah Paris.\n\n"
                "# Gunung Tertinggi\n\nGunung tertinggi di dunia adalah Everest.",
                encoding="utf-8",
            )
            (src / "biologi.txt").write_text(
                "Fotosintesis adalah proses tumbuhan mengubah cahaya matahari menjadi energi kimia.",
                encoding="utf-8",
            )
            (src / "sejarah.json").write_text(
                json.dumps(
                    {
                        "title": "Proklamasi Kemerdekaan Indonesia",
                        "text": "Proklamasi kemerdekaan Indonesia dibacakan pada 17 Agustus 1945.",
                        "keywords": ["sejarah", "indonesia"],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            (src / "fauna.jsonl").write_text(
                json.dumps(
                    {
                        "question": "Apa makanan panda?",
                        "answer": "Panda terutama memakan bambu.",
                    },
                    ensure_ascii=False,
                )
                + "\n"
                + "baris rusak\n",
                encoding="utf-8",
            )
            (src / "angkasa.csv").write_text(
                "title,text,keywords\n"
                "Planet Mars,\"Mars adalah planet keempat dari Matahari.\",planet;tata surya\n",
                encoding="utf-8",
            )
            (src / "duplikat.txt").write_text(
                "Ibu kota Prancis adalah Paris.",
                encoding="utf-8",
            )
            output = Path(tmp) / "global_knowledge.json"
            payload = self.train.train_global([str(src)], output, chunk_size=300)
            self.assertGreaterEqual(len(payload["entries"]), 5)
            texts = " ".join(entry["text"] for entry in payload["entries"])
            self.assertIn("Paris", texts)
            self.assertIn("Everest", texts)
            self.assertIn("Fotosintesis", texts)
            self.assertIn("Proklamasi", texts)
            self.assertIn("bambu", texts)
            self.assertIn("Mars", texts)
            # Duplicate Paris sentence should be deduplicated.
            paris_entries = [e for e in payload["entries"] if "Ibu kota Prancis adalah Paris" in e["text"]]
            self.assertEqual(len(paris_entries), 1)

            loaded = load_global_knowledge(str(output))
            self.assertEqual(loaded["name"], "Pengetahuan Umum Global")
            self.assertEqual(len(loaded["entries"]), len(payload["entries"]))
            context = retrieve_global_context(loaded, "Di mana ibu kota Prancis?")
            self.assertIn("Paris", context)

    def test_empty_index_is_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "sources"
            src.mkdir()
            output = Path(tmp) / "global_knowledge.json"
            payload = self.train.train_global([str(src)], output)
            self.assertEqual(payload["entries"], [])
            loaded = load_global_knowledge(str(output))
            self.assertEqual(loaded["entries"], [])


if __name__ == "__main__":
    unittest.main()

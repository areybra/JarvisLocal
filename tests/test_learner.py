"""Tests for the continuous online knowledge harvester daemon."""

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

from utils import (  # noqa: E402
    build_system_prompt,
    load_config,
    load_local_online_knowledge,
    merge_local_online_knowledge,
    retrieve_context,
)


def _load_learner_module():
    path = os.path.join(ROOT, "scripts", "continuous_learn.py")
    spec = importlib.util.spec_from_file_location("continuous_learn", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class FakeHttpClient:
    """In-memory HTTP double returning canned pages/feeds by exact URL."""

    def __init__(self, responses):
        self.responses = dict(responses)
        self.requested: list[str] = []

    def get(self, url):
        self.requested.append(url)
        return self.responses.get(url)


class LearnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.learner = _load_learner_module()

    def test_extract_page_returns_clean_text_title_and_links(self) -> None:
        html = """
        <html><head>
          <title>Beranda - SMK Nurul Jadid</title>
          <meta name="description" content="Situs resmi SMK Nurul Jadid">
          <script>var hidden = "jangan diambil";</script>
          <style>.x { color: red; }</style>
        </head><body>
          <nav><a href="/berita/">Berita</a></nav>
          <main>
            <h1>Berita Terbaru SMK Nurul Jadid</h1>
            <p>SMK Nurul Jadid meraih dua penghargaan dalam Gempita Awards Jawa Timur 2026.</p>
            <p><a href="/berita/detail/">Baca selengkapnya</a></p>
          </main>
          <footer>Hak cipta sekolah</footer>
        </body></html>
        """
        page = self.learner.extract_page(html)
        self.assertEqual(page["title"], "Berita Terbaru SMK Nurul Jadid")
        self.assertIn("Gempita Awards", page["text"])
        self.assertIn("Situs resmi SMK Nurul Jadid", page["text"])
        self.assertNotIn("jangan diambil", page["text"])
        self.assertNotIn("color: red", page["text"])
        self.assertNotIn("Hak cipta", page["text"])
        self.assertIn("/berita/", page["links"])
        self.assertIn("/berita/detail/", page["links"])

    def test_parse_rss_and_atom_feeds(self) -> None:
        rss = """<?xml version="1.0"?>
        <rss version="2.0"><channel><title>Contoh</title>
          <item>
            <title>Berita Satu</title>
            <link>https://example.test/satu</link>
            <description><![CDATA[<p>Ringkasan <b>berita</b> pertama hari ini.</p>]]></description>
            <pubDate>Sat, 26 Dec 2026 10:00:00 +0700</pubDate>
          </item>
        </channel></rss>"""
        items = self.learner.parse_feed(rss)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Berita Satu")
        self.assertEqual(items[0]["link"], "https://example.test/satu")
        self.assertEqual(items[0]["description"], "Ringkasan berita pertama hari ini.")
        self.assertEqual(self.learner._normalize_date(items[0]["published"]), "2026-12-26")

        atom = """<?xml version="1.0" encoding="utf-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>Artikel Atom</title>
            <link href="https://example.test/atom" />
            <summary>Isi ringkas artikel atom.</summary>
            <updated>2026-12-25T08:00:00Z</updated>
          </entry>
        </feed>"""
        atom_items = self.learner.parse_feed(atom)
        self.assertEqual(len(atom_items), 1)
        self.assertEqual(atom_items[0]["link"], "https://example.test/atom")
        self.assertEqual(atom_items[0]["title"], "Artikel Atom")

    def test_cycle_harvests_local_and_global_dedupes_and_rebuilds_index(self) -> None:
        local_root = "https://smk.test/"
        local_news = "https://smk.test/berita/1/"
        local_profile = "https://smk.test/profil-sekolah/"
        local_blocked = "https://smk.test/jadwal-kelas/"
        local_rss = "https://pesantren.test/feed"
        global_rss = "https://news.test/rss"
        global_page = "https://wiki.test/peristiwa"

        root_html = """
        <html><head><title>SMK Nurul Jadid</title></head><body><main>
        <h1>SMK Nurul Jadid</h1>
        <p>SMK Nurul Jadid berada di lingkungan Pondok Pesantren Nurul Jadid Paiton Probolinggo.</p>
        <a href="/berita/1/">Berita</a><a href="/profil-sekolah/">Profil</a>
        <a href="/jadwal-kelas/">Jadwal</a><a href="/static/logo.png">Logo</a>
        </main></body></html>
        """
        news_html = """
        <html><head><title>Penghargaan</title></head><body><main>
        <p>SMK Nurul Jadid meraih dua penghargaan dalam Gempita Awards Jawa Timur 2026 sebagai bukti mutu pendidikan.</p>
        </main></body></html>
        """
        profile_html = """
        <html><head><title>Profil Sekolah</title></head><body><main>
        <p>SMK Nurul Jadid memiliki enam program keahlian unggulan dan terakreditasi B dengan nilai sembilan puluh.</p>
        </main></body></html>
        """
        pesantren_rss = """<?xml version="1.0"?><rss version="2.0"><channel>
          <item><title>Haul dan Harlah</title><link>https://pesantren.test/20499</link>
          <description>Pondok Pesantren Nurul Jadid mengumumkan informasi Haul Masyayikh dan Harlah ke-78.</description>
          <pubDate>Fri, 25 Dec 2026 09:00:00 +0700</pubDate></item>
        </channel></rss>"""
        news_rss = """<?xml version="1.0"?><rss version="2.0"><channel>
          <item><title>Berita Global Pertama</title><link>https://news.test/1</link>
          <description>Pemerintah mengumumkan kebijakan baru terkait transportasi umum di kota besar.</description></item>
          <item><title>Berita Global Kedua</title><link>https://news.test/2</link>
          <description>Tim nasional memenangkan pertandingan persahabatan dengan skor dua satu.</description></item>
        </channel></rss>"""
        wiki_html = """
        <html><head><title>Peristiwa Terkini</title></head><body><main>
        <p>Desember 2026: Konferensi iklim internasional menyepakati pendanaan energi terbarukan bagi negara berkembang.</p>
        </main></body></html>
        """

        class MutableFake(FakeHttpClient):
            def set(self, url, text, content_type="text/html"):
                self.responses[url] = self.learner.FetchResult(
                    url=url, status=200, content_type=content_type, text=text
                )

        fake = MutableFake({})
        fake.learner = self.learner
        fake.set(local_root, root_html)
        fake.set(local_news, news_html)
        fake.set(local_profile, profile_html)
        fake.set(local_blocked, "<html><body><main><p>Jadwal kelas yang tidak boleh diambil karena dikecualikan.</p></main></body></html>")
        fake.set(local_rss, pesantren_rss, "application/rss+xml")
        fake.set(global_rss, news_rss, "application/rss+xml")
        fake.set(global_page, wiki_html)

        sources_cfg = {
            "settings": {
                "request_delay_seconds": 0,
                "chunk_chars": 300,
                "min_text_chars": 30,
                "page_refresh_hours": 12,
            },
            "local": [
                {
                    "name": "SMK Test",
                    "type": "crawl",
                    "url": local_root,
                    "max_pages": 6,
                    "include": ["/berita/", "/profil-sekolah"],
                    "exclude": ["/jadwal-kelas"],
                    "keywords": ["smk nurul jadid"],
                },
                {
                    "name": "Pesantren Test",
                    "type": "rss",
                    "url": local_rss,
                    "max_items": 5,
                    "keywords": ["nurul jadid"],
                },
            ],
            "global": [
                {"name": "News Test", "type": "rss", "url": global_rss, "max_items": 5},
                {"name": "Wiki Test", "type": "page", "url": global_page, "refresh_hours": 0},
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            sources_dir = tmp_path / "global" / "sources"
            sources_dir.mkdir(parents=True)
            (sources_dir / "kurasi.txt").write_text(
                "Ibu kota Prancis adalah Paris dan dikenal dengan Menara Eiffel.",
                encoding="utf-8",
            )
            state_path = tmp_path / "state.json"
            local_file = tmp_path / "local_knowledge_online.json"
            index_file = tmp_path / "global" / "global_knowledge.json"
            config = load_config(os.path.join(ROOT, "config.json"))
            now = [1_800_000_000.0]
            learner = self.learner.KnowledgeLearner(
                config,
                sources_cfg,
                http=fake,
                state_path=state_path,
                local_file=local_file,
                global_index_file=index_file,
                global_sources_dir=sources_dir,
                now_fn=lambda: now[0],
            )

            summary = learner.run_cycle()
            self.assertEqual(summary["errors"], 0)
            self.assertGreater(summary["new_local_entries"], 0)
            self.assertGreater(summary["new_global_entries"], 0)
            self.assertTrue(summary["global_index_rebuilt"])
            self.assertGreaterEqual(summary["global_indexed_entries"], 4)
            self.assertNotIn(local_blocked, fake.requested)
            self.assertTrue(state_path.exists())

            # Local online entries are stored and retrievable by local retrieval.
            local_data = json.loads(local_file.read_text(encoding="utf-8"))
            local_texts = " ".join(entry["text"] for entry in local_data["entries"])
            self.assertIn("Gempita Awards", local_texts)
            self.assertIn("Haul Masyayikh", local_texts)
            self.assertNotIn("Jadwal kelas", local_texts)

            loaded_online = load_local_online_knowledge(str(local_file))
            merged = merge_local_online_knowledge(
                {"name": "SMK Nurul Jadid", "programs": []}, loaded_online
            )
            context = retrieve_context(merged, "Apa prestasi terbaru SMK Nurul Jadid?")
            self.assertIn("Gempita Awards", context)
            prompt = build_system_prompt(
                config, merged, "Apa kabar terbaru Pondok Pesantren Nurul Jadid?"
            )
            self.assertIn("Haul Masyayikh", prompt)

            # Global index contains curated + harvested global entries.
            index_payload = json.loads(index_file.read_text(encoding="utf-8"))
            all_global = " ".join(entry["text"] for entry in index_payload["entries"])
            self.assertIn("Paris", all_global)
            self.assertIn("transportasi umum", all_global)
            self.assertIn("Konferensi iklim", all_global)
            web_lines = (sources_dir / "web_global.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertGreaterEqual(len(web_lines), 3)

            # Second cycle immediately: no new entries, no rebuild.
            summary2 = learner.run_cycle()
            self.assertEqual(summary2["new_local_entries"], 0)
            self.assertEqual(summary2["new_global_entries"], 0)
            self.assertFalse(summary2["global_index_rebuilt"])

            # New feed item later gets harvested and added to the index.
            later_rss = news_rss.replace(
                "</channel>",
                "<item><title>Berita Global Ketiga</title><link>https://news.test/3</link>"
                "<description>Penemuan planet baru di luar tata surya diumumkan oleh tim astronom internasional.</description>"
                "</item></channel>",
            )
            fake.set(global_rss, later_rss, "application/rss+xml")
            now[0] += 3600
            summary3 = learner.run_cycle()
            self.assertEqual(summary3["new_global_entries"], 1)
            self.assertTrue(summary3["global_index_rebuilt"])
            index_payload = json.loads(index_file.read_text(encoding="utf-8"))
            all_global = " ".join(entry["text"] for entry in index_payload["entries"])
            self.assertIn("planet baru", all_global)
            learner.close()

    def test_link_filtering_rules(self) -> None:
        source = {
            "include": ["/berita/", "/profil"],
            "exclude": ["/jadwal"],
            "same_host": True,
        }
        allowed = self.learner._link_allowed
        self.assertTrue(allowed("https://smk.test/berita/1/", "https://smk.test/", source))
        self.assertFalse(allowed("https://smk.test/berita/foto.jpg", "https://smk.test/", source))
        self.assertFalse(allowed("https://smk.test/jadwal-kelas/", "https://smk.test/", source))
        self.assertFalse(allowed("https://other.test/berita/1/", "https://smk.test/", source))


if __name__ == "__main__":
    unittest.main()

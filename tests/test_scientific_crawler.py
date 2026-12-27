"""Tests for continuous / no-delay modes of the scientific crawler."""

from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _path in (ROOT, SCRIPTS):
    if _path not in sys.path:
        sys.path.insert(0, _path)


def _load_crawler_module():
    path = os.path.join(SCRIPTS, "scientific_crawler.py")
    spec = importlib.util.spec_from_file_location("scientific_crawler", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


crawler_mod = _load_crawler_module()


class _FakeResponse:
    def __init__(self, payload: str) -> None:
        self.text = payload
        self.url = "https://example.test/result"
        self.status_code = 200
        self.headers = {"content-type": "application/json"}


class _FakeAsyncHttp:
    """Minimal async HTTP client used to avoid network calls in tests."""

    def __init__(self, payload: str) -> None:
        self.payload = payload
        self.calls = 0

    async def get(self, url: str):
        self.calls += 1
        return crawler_mod.FetchResult(
            url=url,
            status=200,
            content_type="application/json",
            text=self.payload,
        )

    async def close(self) -> None:
        return None


def _sample_sources() -> dict:
    return {
        "settings": {
            "request_delay_seconds": 0.0,
            "crawl_interval_hours": 24,
        },
        "sources": [
            {
                "source_id": "example_source",
                "name": "Example Source",
                "source_type": "api_json",
                "base_url": "https://example.test/search",
                "query_template": "?q={query}&limit={limit}",
                "path_to_items": "items",
                "field_map": {"title": "title", "text": "text"},
                "queries": ["alpha"],
                "rate_min_delay": 0.3,
                "max_items_per_cycle": 10,
                "enabled": True,
            }
        ],
    }


class ScientificCrawlerContinuousTests(unittest.TestCase):
    def test_ignore_schedule_returns_future_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = crawler_mod.CrawlerDB(Path(tmp) / "state.db")
            db.upsert_source("example_source", "Example", "api_json", 1.0, 10)
            db.update_source_stats("example_source", 0, 0, 0, 0)

            self.assertEqual(db.due_sources(), [])
            forced = db.due_sources(ignore_schedule=True)
            self.assertEqual([item["source_id"] for item in forced], ["example_source"])

    def test_force_cycle_crawls_source_scheduled_in_future(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            payload = (
                '{"items": [{"title": "Alpha", "text": '
                '"Alpha adalah sebuah pengetahuan yang cukup panjang untuk disimpan."}]}'
            )
            http = _FakeAsyncHttp(payload)
            crawler = crawler_mod.ScientificCrawler(
                {
                    "global_knowledge_file": str(Path(tmp) / "global.json"),
                    "global_knowledge_sources_dir": str(Path(tmp) / "sources"),
                },
                _sample_sources(),
                db_path=Path(tmp) / "state.db",
                output_dir=Path(tmp) / "sources",
                http=http,
                ignore_schedule=True,
            )
            crawler.db.upsert_source("example_source", "Example", "api_json", 0.3, 10)
            crawler.db.update_source_stats("example_source", 0, 0, 0, 0)

            summary = asyncio.run(crawler.run_cycle(retrain=False))

            self.assertEqual(summary["sources_crawled"], 1)
            self.assertEqual(summary["new_entries"], 1)
            self.assertEqual(http.calls, 1)

    def test_no_delay_removes_rate_limit_between_requests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = _sample_sources()["sources"][0]
            http = _FakeAsyncHttp("{}")
            crawler = crawler_mod.ScientificCrawler(
                {
                    "global_knowledge_file": str(Path(tmp) / "global.json"),
                    "global_knowledge_sources_dir": str(Path(tmp) / "sources"),
                },
                _sample_sources(),
                db_path=Path(tmp) / "state.db",
                output_dir=Path(tmp) / "sources",
                http=http,
                no_delay=True,
            )

            async def fetch_twice() -> None:
                await crawler._fetch_with_rate(source, "https://example.test/1")
                await crawler._fetch_with_rate(source, "https://example.test/2")

            started = time.monotonic()
            asyncio.run(fetch_twice())
            elapsed = time.monotonic() - started

            self.assertLess(elapsed, 0.15)
            self.assertEqual(http.calls, 2)

    def test_no_delay_disables_http_retry_sleep(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            crawler = crawler_mod.ScientificCrawler(
                {
                    "global_knowledge_file": str(Path(tmp) / "global.json"),
                    "global_knowledge_sources_dir": str(Path(tmp) / "sources"),
                },
                _sample_sources(),
                db_path=Path(tmp) / "state.db",
                output_dir=Path(tmp) / "sources",
                no_delay=True,
            )

            class _FlakyClient:
                def __init__(self) -> None:
                    self.calls = 0

                async def get(self, url: str):
                    self.calls += 1
                    if self.calls == 1:
                        raise RuntimeError("transient")
                    return _FakeResponse("{}")

            flaky = _FlakyClient()

            async def run_get():
                client = crawler.http
                client._client = flaky
                try:
                    return await client.get("https://example.test/retry")
                finally:
                    client._client = None

            started = time.monotonic()
            result = asyncio.run(run_get())
            elapsed = time.monotonic() - started

            self.assertIsNotNone(result)
            self.assertEqual(flaky.calls, 2)
            self.assertLess(elapsed, 0.2)

    def test_cli_interval_zero_loops_without_sleeping(self) -> None:
        calls = {"cycles": 0, "sleeps": 0, "init": {}}

        class _FakeCrawler:
            def __init__(self, *args, **kwargs) -> None:
                calls["init"] = kwargs

            async def run_cycle(self, retrain: bool = True) -> dict:
                calls["cycles"] += 1
                return {
                    "duration_s": 0.0,
                    "sources_crawled": 1,
                    "urls_fetched": 1,
                    "new_entries": 0,
                    "duplicates_skipped": 0,
                    "errors": 0,
                    "global_indexed_entries": 0,
                }

            async def close(self) -> None:
                return None

        original_crawler = crawler_mod.ScientificCrawler
        original_sleep = crawler_mod.asyncio.sleep

        async def _fake_sleep(_seconds: float) -> None:
            calls["sleeps"] += 1

        crawler_mod.ScientificCrawler = _FakeCrawler
        crawler_mod.asyncio.sleep = _fake_sleep
        try:
            exit_code = asyncio.run(
                crawler_mod._async_main(
                    ["--interval", "0", "--cycles", "2", "--force", "--no-delay"]
                )
            )
        finally:
            crawler_mod.ScientificCrawler = original_crawler
            crawler_mod.asyncio.sleep = original_sleep

        self.assertEqual(exit_code, 0)
        self.assertEqual(calls["cycles"], 2)
        self.assertEqual(calls["sleeps"], 0)
        self.assertTrue(calls["init"].get("ignore_schedule"))
        self.assertTrue(calls["init"].get("no_delay"))


if __name__ == "__main__":
    unittest.main()

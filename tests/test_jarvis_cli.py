"""Tests for the J.A.R.V.I.S. control menu CLI (scripts/jarvis_cli.py)."""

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


def _load_cli_module():
    path = os.path.join(ROOT, "scripts", "jarvis_cli.py")
    spec = importlib.util.spec_from_file_location("jarvis_cli", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cli = _load_cli_module()


class JarvisCliHelperTests(unittest.TestCase):
    def test_parse_interval_units(self) -> None:
        self.assertEqual(cli.parse_interval("3600"), 3600.0)
        self.assertEqual(cli.parse_interval("30m"), 1800.0)
        self.assertEqual(cli.parse_interval("1h"), 3600.0)
        self.assertEqual(cli.parse_interval("1.5h"), 5400.0)
        self.assertEqual(cli.parse_interval("1d"), 86400.0)
        self.assertEqual(cli.parse_interval(" 45 s "), 45.0)

    def test_parse_interval_rejects_invalid(self) -> None:
        for value in ("", " ", "0", "-5", "abc", "1w", "h", "1h30m"):
            with self.subTest(value=value):
                self.assertIsNone(cli.parse_interval(value))

    def test_format_duration(self) -> None:
        self.assertEqual(cli.format_duration(86400), "1 hari")
        self.assertEqual(cli.format_duration(7200), "2 jam")
        self.assertEqual(cli.format_duration(300), "5 menit")
        self.assertEqual(cli.format_duration(45), "45 detik")

    def test_format_interval_arg(self) -> None:
        self.assertEqual(cli.format_interval_arg(3600.0), "3600")
        self.assertEqual(cli.format_interval_arg(1.5), "1.5")
        self.assertEqual(cli.format_interval_arg(0.25), "0.25")

    def test_describe_crawler_args(self) -> None:
        self.assertEqual(cli.describe_crawler_args(["--once"]), "sekali (--once)")
        with_interval = cli.describe_crawler_args(["--interval", "3600"])
        self.assertIn("interval", with_interval)
        self.assertIn("1 jam", with_interval)
        self.assertIn("3600", with_interval)
        default = cli.describe_crawler_args([])
        self.assertIn("tanpa --interval", default)

    def test_classify_args_project_scripts(self) -> None:
        root = Path(cli.ROOT)
        self.assertEqual(cli._classify_args(["server.py"], root), "server")
        self.assertEqual(
            cli._classify_args(["scripts/scientific_crawler.py"], root), "crawler"
        )
        self.assertEqual(
            cli._classify_args(
                ["scripts/scientific_crawler.py", "--dashboard"], root
            ),
            "dashboard",
        )
        self.assertEqual(cli._classify_args(["scripts/continuous_learn.py"], root), None)
        self.assertEqual(
            cli._classify_args(["/opt/lain/server.py"], root), None
        )

    def test_read_write_json_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            payload = {"pid": 1234, "args": ["--interval", "60"], "label": "uji"}
            cli._write_json(path, payload)
            self.assertEqual(cli._read_json(path), payload)
            self.assertFalse((Path(tmp) / "state.json.tmp").exists())
            path.write_text("{bukan json", encoding="utf-8")
            self.assertEqual(cli._read_json(path), {})

    def test_as_int(self) -> None:
        self.assertEqual(cli._as_int("42"), 42)
        self.assertEqual(cli._as_int(42), 42)
        self.assertIsNone(cli._as_int("0"))
        self.assertIsNone(cli._as_int("-3"))
        self.assertIsNone(cli._as_int("abc"))
        self.assertIsNone(cli._as_int(None))

    def test_project_python_exists(self) -> None:
        python = Path(cli.project_python())
        self.assertTrue(python.is_file(), f"interpreter tidak ditemukan: {python}")

    def test_crawler_default_interval_from_config(self) -> None:
        config = json.loads(
            (Path(ROOT) / "crawler_sources.json").read_text(encoding="utf-8")
        )
        hours = float(config.get("settings", {}).get("crawl_interval_hours", 24))
        self.assertEqual(cli.crawler_default_interval_seconds(), max(1.0, hours * 3600.0))

    def test_parser_accepts_control_commands(self) -> None:
        parser = cli.build_parser()
        self.assertEqual(
            parser.parse_args(["crawler", "run", "--interval", "60"]).action, "run"
        )
        self.assertEqual(
            parser.parse_args(["crawler", "dashboard", "--no-browser"]).no_browser,
            True,
        )
        self.assertEqual(
            parser.parse_args(["crawler", "dashboard-restart"]).action,
            "dashboard-restart",
        )
        self.assertEqual(
            parser.parse_args(["server", "restart", "--kiosk"]).kiosk, True
        )
        self.assertEqual(parser.parse_args(["status"]).command, "status")


if __name__ == "__main__":
    unittest.main()

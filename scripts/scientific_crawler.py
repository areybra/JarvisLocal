#!/usr/bin/env python3
"""Crawler ilmiah & ensiklopedia untuk J.A.R.V.I.S.

Panen konten dari puluhan sumber (Wikipedia, OpenAlex, arXiv, PubMed, dst.)
ke dalam berkas JSONL yang bisa dilatih oleh scripts/train_global.py.
Fitur:
- Async HTTP (httpx) dengan rate limit per sumber
- SQLite WAL untuk state crawl, dedup konten, dan resume saat terputus
- Output JSONL ke global_knowledge/sources/web_crawl.jsonl
- Cocok untuk berjalan berjam-jam dan jutaan record

Contoh:
    .venv/bin/python scripts/scientific_crawler.py --once
    .venv/bin/python scripts/scientific_crawler.py --interval 3600
    .venv/bin/python scripts/scientific_crawler.py --dashboard
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import html as html_lib
import json
import logging
import os
import re
import sqlite3
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse, quote, urlencode

import httpx

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
for _path in (str(ROOT), str(SCRIPTS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from train_global import chunk_text, normalize_text, train_global  # noqa: E402
from utils import load_config, resolve_path  # noqa: E402

log = logging.getLogger("jarvis.crawler")

DEFAULT_SETTINGS: dict[str, Any] = {
    "request_delay_seconds": 1.0,
    "timeout_seconds": 30.0,
    "max_retries": 3,
    "user_agent": "JarvisKnowledgeBot/1.0 (SMK Nurul Jadid; crawler sopan untuk pelatihan AI)",
    "respect_robots": True,
    "max_items_per_source": 200,
    "chunk_chars": 600,
    "min_text_chars": 80,
    "crawl_interval_hours": 24,
    "max_concurrent_per_source": 3,
}

_ASSET_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".bmp", ".tiff",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".rar",
    ".7z", ".gz", ".tar", ".mp3", ".mp4", ".webm", ".ogg", ".wav", ".avi", ".mkv",
    ".css", ".js", ".map", ".json", ".xml", ".rss", ".atom", ".woff", ".woff2",
    ".ttf", ".eot", ".otf",
}

# ---------------------------------------------------------------------------
# SQLite state database (WAL mode) — semua operasi dijalankan di thread executor
# ---------------------------------------------------------------------------

class CrawlerDB:
    """Wrapper SQLite untuk state crawl, dedup, dan progres."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS sources (
                        source_id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        source_type TEXT NOT NULL,
                        enabled INTEGER DEFAULT 1,
                        rate_min_delay REAL DEFAULT 1.0,
                        max_items_per_cycle INTEGER DEFAULT 50,
                        last_crawled TEXT,
                        next_crawl TEXT,
                        total_fetched INTEGER DEFAULT 0,
                        total_new INTEGER DEFAULT 0,
                        total_duplicates INTEGER DEFAULT 0,
                        total_errors INTEGER DEFAULT 0,
                        status TEXT DEFAULT 'idle'
                    );
                    CREATE TABLE IF NOT EXISTS crawled_urls (
                        url_hash TEXT PRIMARY KEY,
                        url TEXT NOT NULL,
                        source_id TEXT NOT NULL,
                        fetched_at TEXT NOT NULL,
                        content_hash TEXT,
                        status TEXT DEFAULT 'ok',
                        entry_count INTEGER DEFAULT 0,
                        error_message TEXT
                    );
                    CREATE TABLE IF NOT EXISTS entries (
                        entry_id TEXT PRIMARY KEY,
                        source_id TEXT NOT NULL,
                        title TEXT,
                        text TEXT NOT NULL,
                        keywords TEXT,
                        source_url TEXT,
                        fetched_at TEXT NOT NULL,
                        content_hash TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS crawl_sessions (
                        session_id TEXT PRIMARY KEY,
                        started_at TEXT NOT NULL,
                        ended_at TEXT,
                        sources_planned INTEGER DEFAULT 0,
                        urls_fetched INTEGER DEFAULT 0,
                        entries_new INTEGER DEFAULT 0,
                        entries_duplicate INTEGER DEFAULT 0,
                        errors INTEGER DEFAULT 0,
                        status TEXT DEFAULT 'running'
                    );
                    CREATE TABLE IF NOT EXISTS progress (
                        key TEXT PRIMARY KEY,
                        value TEXT,
                        updated_at TEXT
                    );
                    """
                )
            finally:
                conn.close()

    def _now_iso(self) -> str:
        return datetime.now(tz=timezone.utc).isoformat(timespec="seconds")

    def _execute_many(self, statements: list[tuple[str, tuple[Any, ...]]]) -> None:
        with self._lock:
            conn = self._connect()
            try:
                for sql, params in statements:
                    conn.execute(sql, params)
            finally:
                conn.close()

    def upsert_source(self, source_id: str, name: str, source_type: str,
                      rate_delay: float, max_items: int) -> None:
        now = self._now_iso()
        self._execute_many([
            (
                """INSERT OR IGNORE INTO sources (source_id, name, source_type,
                   rate_min_delay, max_items_per_cycle, next_crawl, status)
                   VALUES (?, ?, ?, ?, ?, ?, 'idle')""",
                (source_id, name, source_type, rate_delay, max_items, now),
            ),
        ])

    def due_sources(self, limit: int = 50, ignore_schedule: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                if ignore_schedule:
                    rows = conn.execute(
                        """SELECT source_id, name, source_type, rate_min_delay,
                                  max_items_per_cycle, total_fetched, total_new,
                                  total_duplicates, total_errors, status
                           FROM sources
                           WHERE enabled = 1
                           ORDER BY source_id ASC
                           LIMIT ?""",
                        (limit,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """SELECT source_id, name, source_type, rate_min_delay,
                                  max_items_per_cycle, total_fetched, total_new,
                                  total_duplicates, total_errors, status
                           FROM sources
                           WHERE enabled = 1
                             AND (next_crawl IS NULL OR next_crawl <= ?)
                           ORDER BY next_crawl IS NULL DESC, next_crawl ASC
                           LIMIT ?""",
                        (self._now_iso(), limit),
                    ).fetchall()
                return [
                    {
                        "source_id": r[0], "name": r[1], "source_type": r[2],
                        "rate_min_delay": r[3], "max_items_per_cycle": r[4],
                        "total_fetched": r[5], "total_new": r[6],
                        "total_duplicates": r[7], "total_errors": r[8],
                        "status": r[9],
                    }
                    for r in rows
                ]
            finally:
                conn.close()

    def is_url_crawled(self, url_hash: str) -> bool | None:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT 1 FROM crawled_urls WHERE url_hash = ?", (url_hash,)
                ).fetchone()
                return row is not None
            finally:
                conn.close()

    def record_crawled_url(self, url_hash: str, url: str, source_id: str,
                           status: str, content_hash: str | None = None,
                           entry_count: int = 0, error_message: str | None = None) -> None:
        now = self._now_iso()
        self._execute_many([
            (
                """INSERT OR REPLACE INTO crawled_urls
                   (url_hash, url, source_id, fetched_at, content_hash, status,
                    entry_count, error_message)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (url_hash, url, source_id, now, content_hash, status, entry_count, error_message),
            ),
        ])

    def is_entry_dup(self, content_hash: str) -> str | None:
        """Kembalikan entry_id jika content_hash sudah ada, else None."""
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT entry_id FROM entries WHERE content_hash = ? LIMIT 1",
                    (content_hash,),
                ).fetchone()
                return row[0] if row else None
            finally:
                conn.close()

    def insert_entry(self, entry_id: str, source_id: str, title: str, text: str,
                     keywords: str, source_url: str, content_hash: str) -> None:
        now = self._now_iso()
        self._execute_many([
            (
                """INSERT OR IGNORE INTO entries
                   (entry_id, source_id, title, text, keywords, source_url,
                    fetched_at, content_hash)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (entry_id, source_id, title, text, keywords, source_url, now, content_hash),
            ),
        ])

    def update_source_stats(self, source_id: str, fetched: int, new_entries: int,
                            duplicates: int, errors: int, status: str = "idle") -> None:
        now = self._now_iso()
        self._execute_many([
            (
                """UPDATE sources
                   SET last_crawled = ?, next_crawl = ?,
                       total_fetched = total_fetched + ?,
                       total_new = total_new + ?,
                       total_duplicates = total_duplicates + ?,
                       total_errors = total_errors + ?,
                       status = ?
                   WHERE source_id = ?""",
                (
                    now,
                    (datetime.now(tz=timezone.utc) + timedelta(
                        hours=24)).isoformat(timespec="seconds"),
                    fetched, new_entries, duplicates, errors, status, source_id,
                ),
            ),
        ])

    def create_session(self, session_id: str, sources_planned: int) -> None:
        self._execute_many([
            (
                """INSERT INTO crawl_sessions
                   (session_id, started_at, sources_planned, status)
                   VALUES (?, ?, ?, 'running')""",
                (session_id, self._now_iso(), sources_planned),
            ),
        ])

    def end_session(self, session_id: str, urls_fetched: int, entries_new: int,
                    entries_dup: int, errors: int) -> None:
        self._execute_many([
            (
                """UPDATE crawl_sessions
                   SET ended_at = ?, urls_fetched = ?, entries_new = ?,
                       entries_duplicate = ?, errors = ?, status = 'done'
                   WHERE session_id = ?""",
                (self._now_iso(), urls_fetched, entries_new, entries_dup, errors, session_id),
            ),
        ])

    def set_progress(self, key: str, value: str) -> None:
        now = self._now_iso()
        self._execute_many([
            (
                """INSERT INTO progress (key, value, updated_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET
                   value = excluded.value, updated_at = excluded.updated_at""",
                (key, value, now),
            ),
        ])

    def get_progress(self) -> dict[str, str]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute("SELECT key, value FROM progress").fetchall()
                return {r[0]: r[1] for r in rows}
            finally:
                conn.close()

    def get_stats(self) -> dict[str, Any]:
        with self._lock:
            conn = self._connect()
            try:
                total_entries = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
                total_urls = conn.execute("SELECT COUNT(*) FROM crawled_urls").fetchone()[0]
                by_source = conn.execute(
                    """SELECT source_id, total_fetched, total_new, total_duplicates,
                              total_errors, status FROM sources ORDER BY total_new DESC"""
                ).fetchall()
                return {
                    "total_entries": total_entries,
                    "total_urls": total_urls,
                    "by_source": [
                        {
                            "source_id": r[0], "total_fetched": r[1], "total_new": r[2],
                            "total_duplicates": r[3], "total_errors": r[4], "status": r[5],
                        }
                        for r in by_source
                    ],
                }
            finally:
                conn.close()

    def get_recent_entries(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """SELECT source_id, title, text, keywords, source_url, fetched_at
                       FROM entries
                       ORDER BY fetched_at DESC
                       LIMIT ?""",
                    (limit,),
                ).fetchall()
                return [
                    {
                        "source_id": r[0], "title": r[1], "text": r[2],
                        "keywords": r[3], "source_url": r[4], "fetched_at": r[5],
                    }
                    for r in rows
                ]
            finally:
                conn.close()

    def close(self) -> None:
        pass


# ---------------------------------------------------------------------------
# Utilitas
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="seconds")


def _text_id(text: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()
    if not normalized:
        return hashlib.sha1(b"").hexdigest()[:12]
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]


def _content_hash(text: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _canonical_url(url: str) -> str:
    parsed = urlparse(url)
    return parsed._replace(fragment="").geturl()


def _host_of(url: str) -> str:
    return urlparse(url).netloc.lower().replace("www.", "")


def _clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _truncate(text: str, limit: int) -> str:
    text = _clean_text(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut + "..."


def _openalex_abstract_to_text(inv_index: Any) -> str:
    """OpenAlex abstract_inverted_index -> teks biasa."""
    if not inv_index:
        return ""
    if isinstance(inv_index, str):
        return inv_index
    if isinstance(inv_index, dict):
        # inverted_index: {word: [positions]}
        words: list[tuple[int, str]] = []
        for word, positions in inv_index.items():
            if isinstance(positions, list):
                for pos in positions:
                    words.append((int(pos), word))
        words.sort(key=lambda x: x[0])
        return " ".join(w for _, w in words)
    return ""


def _dot_get(obj: Any, path: str) -> Any:
    """Ambil nilai bertingkat via path titik, mis. 'volumeInfo.title'."""
    cur: Any = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (IndexError, ValueError):
                return None
        else:
            return None
        if cur is None:
            return None
    return cur


def _build_url_from_template(base_url: str, template: str, context: dict[str, str]) -> str:
    """Isi placeholder {key} dalam template query."""
    result = template
    for key, value in context.items():
        result = result.replace("{" + key + "}", quote(str(value), safe=""))
    return base_url + result


def _looks_like_html(result: Any) -> bool:
    ct = (result.content_type or "").lower()
    if "html" in ct or "xhtml" in ct:
        return True
    if not ct and result.text.lstrip().startswith("<"):
        return True
    return False


# ---------------------------------------------------------------------------
# Rate limiter per sumber
# ---------------------------------------------------------------------------

class RateLimiter:
    """Token sederhana: jeda minimum antara dua permintaan ke sumber yang sama."""

    def __init__(self, min_delay: float) -> None:
        self.min_delay = min_delay
        self._last = 0.0
        self._lock = threading.Lock()

    async def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last
            if elapsed < self.min_delay:
                await asyncio.sleep(self.min_delay - elapsed)
            self._last = time.monotonic()


# ---------------------------------------------------------------------------
# Crawler per sumber
# ---------------------------------------------------------------------------

@dataclass
class FetchResult:
    url: str
    status: int
    content_type: str
    text: str


class HttpClient:
    """Klien HTTP polite dengan timeout, retry, dan ukuran respons terbatas."""

    def __init__(self, settings: dict[str, Any]) -> None:
        self.settings = settings
        self.user_agent = str(settings.get("user_agent") or DEFAULT_SETTINGS["user_agent"])
        self.timeout = float(settings.get("timeout_seconds", 30.0))
        self.max_retries = int(settings.get("max_retries", 3))
        self.max_bytes = int(settings.get("max_bytes", 2_000_000))
        self._client: httpx.AsyncClient | None = None

    async def _client_instance(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects=True,
                headers={
                    "User-Agent": self.user_agent,
                    "Accept-Language": "id-ID,id;q=0.9,en;q=0.6",
                },
            )
        return self._client

    async def get(self, url: str) -> FetchResult | None:
        client = await self._client_instance()
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                response = await client.get(url)
                text = response.text
                if len(text) > self.max_bytes:
                    text = text[: self.max_bytes]
                return FetchResult(
                    url=str(response.url),
                    status=response.status_code,
                    content_type=response.headers.get("content-type", ""),
                    text=text,
                )
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries - 1:
                    retry_delay = float(self.settings.get("retry_delay_seconds", 1.0))
                    if retry_delay > 0:
                        await asyncio.sleep(retry_delay * (1 + attempt))
        log.warning("Gagal mengambil %s setelah %d percobaan: %s",
                    url, self.max_retries, last_exc)
        return None

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


def _entry_from_item(
    item: dict[str, Any],
    field_map: dict[str, str],
    source_url: str,
    source_name: str,
    now_iso: str,
    url_builder: str | None = None,
    abstract_handler: str | None = None,
) -> dict[str, Any] | None:
    """Bangun entri entri dari item JSON sesuai field_map."""
    title = ""
    text = ""
    source = source_url

    for out_field, in_path in field_map.items():
        value = _dot_get(item, in_path)
        if value is None:
            continue
        if isinstance(value, list):
            value = " ".join(str(v) for v in value if v is not None)
        value = _clean_text(str(value))

        if out_field == "title" and value:
            title = _truncate(value, 200)
        elif out_field == "text" and value:
            text += (" " + value) if text else value
        elif out_field == "source_url" and value:
            source = value

    # Handler khusus abstract OpenAlex (inverted index)
    if abstract_handler == "openalex_inverted_index" and not text:
        inv = _dot_get(item, "abstract_inverted_index")
        text = _openalex_abstract_to_text(inv)

    if not title:
        title = _clean_text(source_name) or "Dokumen"
    if not text:
        text = title

    # URL sumber yang stabil
    if url_builder:
        try:
            source = url_builder.format(**{k: str(v) for k, v in item.items()})
        except Exception:
            pass

    text = _clean_text(text)
    if len(text) < 20:
        return None

    content_hash = _content_hash(text)
    entry_id = _text_id(text)
    keywords = ", ".join(dict.fromkeys([source_name]))

    return {
        "id": entry_id,
        "title": title,
        "text": text,
        "keywords": keywords,
        "source": source_url,
        "source_url": source,
        "fetched_at": now_iso,
        "content_hash": content_hash,
    }


def _entries_from_api_json(
    response_text: str,
    source: dict[str, Any],
    now_iso: str,
) -> list[dict[str, Any]]:
    """Parse respons JSON API menjadi daftar entri."""
    try:
        data = json.loads(response_text)
    except json.JSONDecodeError:
        return []

    path = source.get("path_to_items") or ""
    items: list[Any] = []
    if path:
        cur: Any = data
        for part in path.split("."):
            if isinstance(cur, dict):
                cur = cur.get(part)
            elif isinstance(cur, list):
                try:
                    cur = cur[int(part)]
                except (IndexError, ValueError):
                    cur = None
            else:
                cur = None
            if cur is None:
                break
        if isinstance(cur, list):
            items = cur
    elif isinstance(data, list):
        items = data

    entries: list[dict[str, Any]] = []
    field_map = source.get("field_map") or {}
    url_builder = source.get("url_builder")
    abstract_handler = source.get("abstract_handler")

    for item in items:
        if not isinstance(item, dict):
            continue
        entry = _entry_from_item(
            item, field_map,
            source_url=source.get("base_url", ""),
            source_name=source.get("name", ""),
            now_iso=now_iso,
            url_builder=url_builder,
            abstract_handler=abstract_handler,
        )
        if entry:
            entries.append(entry)
    return entries


def _entries_from_rss_feed(
    xml_text: str,
    source: dict[str, Any],
    now_iso: str,
) -> list[dict[str, Any]]:
    """Parse feed RSS/Atom (menggunakan logika parse_feed dari continuous_learn)."""
    import xml.etree.ElementTree as ET

    text = (xml_text or "").lstrip("\ufeff").strip()
    if not text:
        return []
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []

    def local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1].lower()

    entries: list[dict[str, Any]] = []
    for node in root.iter():
        if local(node.tag) not in ("item", "entry"):
            continue
        fields: dict[str, str] = {}
        for child in list(node):
            name = local(child.tag)
            if name == "link":
                href = (child.get("href") or "").strip()
                if href:
                    fields.setdefault("link", href)
                elif child.text and child.text.strip():
                    fields.setdefault("link", child.text.strip())
            elif name in ("title", "description", "summary", "content",
                          "pubdate", "published", "updated", "date"):
                value = "".join(child.itertext()).strip()
                if value:
                    fields.setdefault(name, value)

        title = _clean_text(fields.get("title") or "")
        description = _clean_text(
            fields.get("description")
            or fields.get("summary")
            or fields.get("content")
            or ""
        )
        if not title and not description:
            continue
        text = description or title
        link = fields.get("link") or source.get("base_url", "")
        published = fields.get("pubdate") or fields.get("published") or fields.get("updated") or ""
        if published:
            text = f"{text} Tanggal: {published}."

        text = _clean_text(text)
        if len(text) < 20:
            continue

        content_hash = _content_hash(text)
        entry_id = _text_id(text)
        keywords = ", ".join(dict.fromkeys([source.get("name", ""), published]))

        entries.append({
            "id": entry_id,
            "title": title or _clean_text(source.get("name")) or "Feed Item",
            "text": text,
            "keywords": keywords,
            "source": source.get("base_url", ""),
            "source_url": link,
            "fetched_at": now_iso,
            "content_hash": content_hash,
        })
    return entries


def _extract_html_text(html_text: str) -> str:
    """Ekstrak teks terbaca dari HTML (sederhana, tanpa BeautifulSoup)."""
    # Hapus script/style
    text = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", html_text, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_lib.unescape(text)
    return _clean_text(text)


# ---------------------------------------------------------------------------
# Orkesrerasi crawler utama
# ---------------------------------------------------------------------------

class ScientificCrawler:
    """Orkesrerasi crawler untuk semua sumber terdaftar."""

    def __init__(
        self,
        config: dict[str, Any],
        sources_cfg: dict[str, Any],
        *,
        db_path: str | Path | None = None,
        output_dir: str | Path | None = None,
        http: HttpClient | None = None,
        now_fn: Any = time.time,
        ignore_schedule: bool = False,
        no_delay: bool = False,
    ) -> None:
        self.config = config or {}
        self.sources_cfg = sources_cfg or {}
        settings = dict(DEFAULT_SETTINGS)
        raw_settings = self.sources_cfg.get("settings") or {}
        if isinstance(raw_settings, dict):
            settings.update({k: v for k, v in raw_settings.items() if v is not None})
        self.ignore_schedule = bool(ignore_schedule)
        self.no_delay = bool(no_delay)
        if self.no_delay:
            settings["request_delay_seconds"] = 0.0
            settings["retry_delay_seconds"] = 0.0
            settings["page_delay_seconds"] = 0.0
        self.settings = settings

        self.db_path = Path(
            db_path or resolve_path("crawler_state.db")
        )
        self.db = CrawlerDB(self.db_path)

        self.output_dir = Path(
            output_dir or resolve_path(
                self.config.get("global_knowledge_sources_dir", "global_knowledge/sources")
            )
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.jsonl_path = self.output_dir / "web_crawl.jsonl"

        self.http = http or HttpClient(self.settings)
        self._owns_http = http is None
        self.now_fn = now_fn

        # Rate limiter per sumber
        self._limiters: dict[str, RateLimiter] = {}

    def _limiter_for(self, source: dict[str, Any]) -> RateLimiter:
        sid = source["source_id"]
        if sid not in self._limiters:
            if self.no_delay:
                delay = 0.0
            else:
                delay = float(source.get("rate_min_delay") or self.settings.get("request_delay_seconds", 1.0))
            self._limiters[sid] = RateLimiter(delay)
        return self._limiters[sid]

    def _load_sources(self) -> list[dict[str, Any]]:
        sources = []
        for src in self.sources_cfg.get("sources") or []:
            if not isinstance(src, dict):
                continue
            if not src.get("source_id"):
                src["source_id"] = hashlib.sha1(
                    str(src.get("name", src.get("base_url", ""))).encode()
                ).hexdigest()[:12]
            self.db.upsert_source(
                src["source_id"], src.get("name", ""), src.get("source_type", "api_json"),
                float(src.get("rate_min_delay") or self.settings.get("request_delay_seconds", 1.0)),
                int(src.get("max_items_per_cycle") or self.settings.get("max_items_per_source", 200)),
            )
            sources.append(src)
        return sources

    def _append_jsonl(self, entries: list[dict[str, Any]]) -> None:
        if not entries:
            return
        self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.jsonl_path, "a", encoding="utf-8") as handle:
            for entry in entries:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")

    async def _fetch_with_rate(self, source: dict[str, Any], url: str) -> FetchResult | None:
        limiter = self._limiter_for(source)
        await limiter.wait()
        return await self.http.get(url)

    async def crawl_source(self, source: dict[str, Any]) -> dict[str, Any]:
        """Crawl satu sumber; kembalikan statistik."""
        sid = source["source_id"]
        source_type = str(source.get("source_type") or "api_json")
        max_items = int(source.get("max_items_per_cycle") or self.settings.get("max_items_per_source", 200))
        now_ts = float(self.now_fn())
        now_iso = _now_iso()

        fetched = 0
        new_entries = 0
        duplicates = 0
        errors = 0
        entries: list[dict[str, Any]] = []

        try:
            if source_type == "api_json":
                fetched, new_entries, duplicates, errors, entries = await self._crawl_api_json(source, max_items, now_iso)
            elif source_type == "api_feed":
                fetched, new_entries, duplicates, errors, entries = await self._crawl_api_feed(source, max_items, now_iso)
            elif source_type in ("page_html", "crawl"):
                fetched, new_entries, duplicates, errors, entries = await self._crawl_html(source, max_items, now_iso)
            else:
                log.warning("Tipe sumber tidak dikenal: %s (%s)", source_type, source.get("base_url"))
                errors += 1
        except Exception as exc:
            errors += 1
            log.exception("Sumber %s gagal: %s", sid, exc)

        # Simpan entri baru ke JSONL dan DB
        if entries:
            self._append_jsonl(entries)
            for entry in entries:
                self.db.insert_entry(
                    entry["id"], sid, entry.get("title", ""), entry.get("text", ""),
                    entry.get("keywords", ""), entry.get("source_url", ""),
                    entry.get("content_hash", ""),
                )

        self.db.update_source_stats(sid, fetched, new_entries, duplicates, errors)
        self.db.set_progress(f"last_{sid}", now_iso)
        self.db.set_progress(f"stats_{sid}", json.dumps({
            "fetched": fetched, "new": new_entries, "dup": duplicates, "errors": errors,
        }, ensure_ascii=False))

        return {
            "source_id": sid,
            "name": source.get("name", ""),
            "fetched": fetched,
            "new_entries": new_entries,
            "duplicates": duplicates,
            "errors": errors,
        }

    async def _crawl_api_json(
        self, source: dict[str, Any], max_items: int, now_iso: str
    ) -> tuple[int, int, int, int, list[dict[str, Any]]]:
        base_url = source.get("base_url", "")
        query_template = source.get("query_template") or ""
        queries = source.get("queries") or []
        limit_per_query = min(max_items, 50)
        fetched = 0
        new_entries = 0
        duplicates = 0
        errors = 0
        all_entries: list[dict[str, Any]] = []

        for query in queries:
            if len(all_entries) >= max_items:
                break
            cursor = ""
            page = 0
            while len(all_entries) < max_items:
                context = {
                    "query": quote(query),
                    "limit": limit_per_query,
                    "per_page": limit_per_query,
                    "cursor": cursor,
                    "start": page * limit_per_query,
                    "offset": page * limit_per_query,
                    "page": page + 1,
                }
                url = _build_url_from_template(base_url, query_template, context)
                result = await self._fetch_with_rate(source, url)
                fetched += 1
                if result is None or result.status != 200:
                    if result is not None:
                        log.warning("API %s HTTP %s", url, result.status)
                    errors += 1
                    break

                page_entries = _entries_from_api_json(result.text, source, now_iso)
                if not page_entries:
                    break

                for entry in page_entries:
                    if len(all_entries) >= max_items:
                        break
                    content_hash = entry.get("content_hash", "")
                    existing = self.db.is_entry_dup(content_hash)
                    if existing:
                        duplicates += 1
                        continue
                    url_hash = hashlib.sha1(
                        (entry.get("source_url") or entry.get("source") or "").encode()
                    ).hexdigest()[:16]
                    already = self.db.is_url_crawled(url_hash)
                    if already:
                        duplicates += 1
                        continue
                    all_entries.append(entry)
                    self.db.record_crawled_url(url_hash, entry.get("source_url") or entry.get("source") or "", source["source_id"], status="ok", content_hash=content_hash, entry_count=1)
                    new_entries += 1

                # Pagination: coba ambil cursor/halaman berikutnya
                try:
                    data = json.loads(result.text)
                except json.JSONDecodeError:
                    break
                # Deteksi cursor umum
                next_cursor = (
                    data.get("meta", {}).get("next_cursor")
                    or data.get("next_cursor")
                    or data.get("continuation_token")
                )
                if next_cursor:
                    cursor = str(next_cursor)
                    page += 1
                    page_delay = float(self.settings.get("page_delay_seconds", 0.2))
                    if page_delay > 0:
                        await asyncio.sleep(page_delay)
                else:
                    # Untuk offset-based, cek apakah ada halaman berikutnya
                    page += 1
                    if len(page_entries) < limit_per_query:
                        break
                    if page > 10:  # batas aman per query
                        break
                    page_delay = float(self.settings.get("page_delay_seconds", 0.2))
                    if page_delay > 0:
                        await asyncio.sleep(page_delay)

        return fetched, new_entries, duplicates, errors, all_entries

    async def _crawl_api_feed(
        self, source: dict[str, Any], max_items: int, now_iso: str
    ) -> tuple[int, int, int, int, list[dict[str, Any]]]:
        base_url = source.get("base_url", "")
        query_template = source.get("query_template") or ""
        queries = source.get("queries") or ["all"]
        fetched = 0
        new_entries = 0
        duplicates = 0
        errors = 0
        all_entries: list[dict[str, Any]] = []

        for query in queries:
            if len(all_entries) >= max_items:
                break
            context = {
                "query": quote(query),
                "limit": max_items,
                "start": 0,
                "start_index": 0,
            }
            url = _build_url_from_template(base_url, query_template, context)
            result = await self._fetch_with_rate(source, url)
            fetched += 1
            if result is None or result.status != 200:
                if result is not None:
                    log.warning("Feed %s HTTP %s", url, result.status)
                errors += 1
                continue

            entries = _entries_from_rss_feed(result.text, source, now_iso)
            for entry in entries:
                if len(all_entries) >= max_items:
                    break
                content_hash = entry.get("content_hash", "")
                if self.db.is_entry_dup(content_hash):
                    duplicates += 1
                    continue
                url_hash = hashlib.sha1(
                    (entry.get("source_url") or "").encode()
                ).hexdigest()[:16]
                if self.db.is_url_crawled(url_hash):
                    duplicates += 1
                    continue
                all_entries.append(entry)
                self.db.record_crawled_url(url_hash, entry.get("source_url") or "", source["source_id"], status="ok", content_hash=content_hash, entry_count=1)
                new_entries += 1

        return fetched, new_entries, duplicates, errors, all_entries

    async def _crawl_html(
        self, source: dict[str, Any], max_items: int, now_iso: str
    ) -> tuple[int, int, int, int, list[dict[str, Any]]]:
        base_url = source.get("base_url", "")
        crawl_pages = source.get("crawl_pages") or []
        fetched = 0
        new_entries = 0
        duplicates = 0
        errors = 0
        all_entries: list[dict[str, Any]] = []

        for path in crawl_pages:
            if len(all_entries) >= max_items:
                break
            url = urljoin(base_url, path)
            result = await self._fetch_with_rate(source, url)
            fetched += 1
            if result is None or result.status != 200:
                if result is not None:
                    log.warning("Halaman %s HTTP %s", url, result.status)
                errors += 1
                continue
            if not _looks_like_html(result):
                continue

            text = _extract_html_text(result.text)
            if len(text) < int(self.settings.get("min_text_chars", 80)):
                continue

            # Pecah menjadi chunk
            chunks = chunk_text(text, int(self.settings.get("chunk_chars", 600)))
            title = path.rsplit("/", 1)[-1].replace("-", " ").title() or "Halaman"

            for chunk in chunks:
                if len(all_entries) >= max_items:
                    break
                chunk = _clean_text(chunk)
                if len(chunk) < int(self.settings.get("min_text_chars", 80)):
                    continue
                content_hash = _content_hash(chunk)
                if self.db.is_entry_dup(content_hash):
                    duplicates += 1
                    continue
                url_hash = hashlib.sha1(url.encode()).hexdigest()[:16]
                if self.db.is_url_crawled(url_hash):
                    duplicates += 1
                    continue
                all_entries.append({
                    "id": _text_id(chunk),
                    "title": title,
                    "text": chunk,
                    "keywords": ", ".join(dict.fromkeys([source.get("name", "")])),
                    "source": base_url,
                    "source_url": url,
                    "fetched_at": now_iso,
                    "content_hash": content_hash,
                })
                self.db.record_crawled_url(url_hash, url, source["source_id"], status="ok", content_hash=content_hash, entry_count=1)
                new_entries += 1

        return fetched, new_entries, duplicates, errors, all_entries

    async def run_cycle(self, retrain: bool = True, ignore_schedule: bool | None = None) -> dict[str, Any]:
        """Jalankan satu siklus crawl semua sumber yang jadwalnya sudah tiba."""
        started_ts = float(self.now_fn())
        perf_start = time.perf_counter()
        now_iso = _now_iso()
        session_id = hashlib.sha1(now_iso.encode()).hexdigest()[:16]

        sources = self._load_sources()
        force_all = self.ignore_schedule if ignore_schedule is None else bool(ignore_schedule)
        due = self.db.due_sources(limit=len(sources), ignore_schedule=force_all)
        due_map = {s["source_id"]: s for s in due}

        self.db.create_session(session_id, len(due))
        self.db.set_progress("session_id", session_id)
        self.db.set_progress("session_started", now_iso)
        self.db.set_progress("status", "running")

        total_fetched = 0
        total_new = 0
        total_dup = 0
        total_errors = 0

        for source in sources:
            sid = source["source_id"]
            if sid not in due_map:
                continue
            try:
                summary = await self.crawl_source(source)
                total_fetched += summary["fetched"]
                total_new += summary["new_entries"]
                total_dup += summary["duplicates"]
                total_errors += summary["errors"]
                log.info(
                    "Sumber %s: fetched=%d baru=%d duplikat=%d error=%d",
                    sid, summary["fetched"], summary["new_entries"],
                    summary["duplicates"], summary["errors"],
                )
            except Exception:
                total_errors += 1
                log.exception("Siklus sumber %s gagal", sid)

        self.db.end_session(session_id, total_fetched, total_new, total_dup, total_errors)
        self.db.set_progress("status", "done")
        self.db.set_progress("session_ended", _now_iso())
        self.db.set_progress("session_total_new", str(total_new))
        self.db.set_progress("session_total_fetched", str(total_fetched))

        global_indexed: int | None = None
        if retrain and (total_new > 0 or not self._index_exists()):
            try:
                payload = train_global(
                    [str(self.output_dir)],
                    Path(resolve_path(self.config.get("global_knowledge_file", "global_knowledge/global_knowledge.json"))),
                    chunk_size=int(self.settings.get("chunk_chars", 600)),
                    name="Pengetahuan Umum Global",
                )
                global_indexed = len(payload.get("entries") or [])
                self.db.set_progress("global_indexed", str(global_indexed))
                log.info("Indeks global dibangun ulang: %d entri", global_indexed)
            except Exception as exc:
                total_errors += 1
                log.exception("Gagal melatih ulang indeks global: %s", exc)

        if global_indexed is None:
            global_indexed = self._count_index()

        summary = {
            "session_id": session_id,
            "started_at": now_iso,
            "duration_s": round(time.perf_counter() - perf_start, 2),
            "sources_crawled": len(due),
            "urls_fetched": total_fetched,
            "new_entries": total_new,
            "duplicates_skipped": total_dup,
            "errors": total_errors,
            "global_indexed_entries": global_indexed,
        }
        log.info("Siklus crawl selesai: %s", json.dumps(summary, ensure_ascii=False))
        return summary

    def _index_exists(self) -> bool:
        return Path(resolve_path(self.config.get("global_knowledge_file", "global_knowledge/global_knowledge.json"))).exists()

    def _count_index(self) -> int:
        path = Path(resolve_path(self.config.get("global_knowledge_file", "global_knowledge/global_knowledge.json")))
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            return len(payload.get("entries", []))
        except Exception:
            return 0

    async def close(self) -> None:
        await self.http.close()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

async def _async_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Crawler ilmiah & ensiklopedia untuk J.A.R.V.I.S. (RAG knowledge)"
    )
    parser.add_argument("--sources", default="crawler_sources.json", help="Berkas definisi sumber")
    parser.add_argument("--once", action="store_true", help="Satu siklus lalu keluar")
    parser.add_argument("--interval", type=float, default=None, help="Jeda antarsiklus (detik); 0 = tanpa jeda")
    parser.add_argument("--force", action="store_true", help="Crawl semua sumber tiap siklus (abaikan jadwal)")
    parser.add_argument("--no-delay", action="store_true", help="Hilangkan semua jeda rate limit dan tidur antarsiklus")
    parser.add_argument("--cycles", type=int, default=None, help="Batas jumlah siklus")
    parser.add_argument("--db", default=None, help="Lokasi berkas state SQLite")
    parser.add_argument("--output-dir", default=None, help="Folder output JSONL")
    parser.add_argument("--no-retrain", action="store_true", help="Jangan latih ulang indeks global")
    parser.add_argument("--log-file", default=None, help="Tulis log ke berkas ini juga")
    parser.add_argument("--verbose", action="store_true", help="Log debug")
    parser.add_argument("--dashboard", action="store_true", help="Jalankan dashboard FastAPI")
    parser.add_argument("--dashboard-port", type=int, default=8001, help="Port dashboard")
    args = parser.parse_args(argv)

    config = load_config()
    sources_path = Path(resolve_path(args.sources)) if args.sources else Path(resolve_path("crawler_sources.json"))
    try:
        sources_cfg = json.loads(sources_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SystemExit(f"Berkas sumber tidak ditemukan: {sources_path}")
    except Exception as exc:
        raise SystemExit(f"Gagal membaca berkas sumber: {exc}")

    level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=level, format="%(asctime)s [%(levelname)s] %(message)s")
    if args.log_file:
        fh = logging.FileHandler(args.log_file, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logging.getLogger().addHandler(fh)

    crawler = ScientificCrawler(
        config, sources_cfg,
        db_path=args.db,
        output_dir=args.output_dir,
        ignore_schedule=args.force,
        no_delay=args.no_delay,
    )

    if args.dashboard:
        from crawler_dashboard import build_dashboard_app
        app = build_dashboard_app(crawler.db)
        import uvicorn
        config_uv = uvicorn.Config(app, host="0.0.0.0", port=args.dashboard_port, log_level="warning")
        server = uvicorn.Server(config_uv)
        await server.serve()
        return 0

    cycles_done = 0
    try:
        while True:
            try:
                summary = await crawler.run_cycle(retrain=not args.no_retrain)
                log.info(
                    "Siklus %d selesai (%.1f dtk): sumber=%d url=%d baru=%d duplikat=%d error=%d indeks=%d",
                    cycles_done + 1, summary["duration_s"], summary["sources_crawled"],
                    summary["urls_fetched"], summary["new_entries"], summary["duplicates_skipped"],
                    summary["errors"], summary["global_indexed_entries"],
                )
            except Exception:
                log.exception("Siklus crawl gagal; mencoba lagi pada jadwal berikutnya")
            cycles_done += 1
            if args.once or (args.cycles is not None and cycles_done >= args.cycles):
                break
            if args.no_delay:
                interval = 0.0
            else:
                interval = float(args.interval if args.interval is not None else crawler.settings.get("crawl_interval_hours", 24) * 3600.0)
            if interval > 0:
                await asyncio.sleep(interval)
            # interval <= 0: lanjut siklus berikutnya tanpa jeda
    finally:
        await crawler.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(_async_main(argv))


if __name__ == "__main__":
    raise SystemExit(main())

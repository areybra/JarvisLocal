#!/usr/bin/env python3
"""Daemon pembelajar terus-menerus untuk J.A.R.V.I.S.

Program ini berjalan tanpa henti (loop) dan setiap siklus:
1. Scraping sumber lokal online seputar SMK Nurul Jadid dan Pondok Pesantren
   Nurul Jadid  -> disimpan ke ``local_knowledge_online.json`` dan otomatis
   dipakai sebagai bagian pengetahuan lokal (tanpa restart server).
2. Scraping sumber global terkini (RSS berita, halaman peristiwa terkini)
   -> disimpan ke ``global_knowledge/sources/web_global.jsonl`` lalu indeks
   ``global_knowledge/global_knowledge.json`` dilatih ulang.
3. Menyimpan state (item/URL yang sudah dilihat) agar tidak mengulang data
   dan hemat bandwidth.

Model LLM tidak diubah bobotnya (tanpa GPU, tetap cepat di CPU booth); yang
"dilatih" adalah indeks pengetahuan retrieval (RAG) yang dipakai J.A.R.V.I.S.

Contoh:
    .venv/bin/python scripts/continuous_learn.py             # loop selamanya
    .venv/bin/python scripts/continuous_learn.py --once      # satu siklus lalu keluar
    .venv/bin/python scripts/continuous_learn.py --interval 300
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import html as html_lib
import json
import logging
import os
import re
import signal
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib import robotparser
from urllib.parse import urljoin, urlparse

import httpx

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
for _path in (str(ROOT), str(SCRIPTS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from train_global import chunk_text, normalize_text, train_global  # noqa: E402
from utils import load_config, resolve_path  # noqa: E402

log = logging.getLogger("jarvis.learner")

DEFAULT_SETTINGS: dict[str, Any] = {
    "interval_seconds": 900,
    "request_delay_seconds": 1.0,
    "timeout_seconds": 20.0,
    "user_agent": "JarvisKnowledgeBot/1.0 (asisten booth SMK Nurul Jadid; crawler sopan)",
    "respect_robots": True,
    "max_pages_per_source": 8,
    "max_items_per_feed": 8,
    "max_chunks_per_page": 12,
    "chunk_chars": 600,
    "max_local_entries": 400,
    "max_global_entries": 1500,
    "page_refresh_hours": 12,
    "seen_retention_days": 45,
    "max_seen_keys": 20000,
    "min_text_chars": 80,
}

_ASSET_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".bmp", ".tiff",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".rar",
    ".7z", ".gz", ".tar", ".mp3", ".mp4", ".webm", ".ogg", ".wav", ".avi", ".mkv",
    ".css", ".js", ".map", ".json", ".xml", ".rss", ".atom", ".woff", ".woff2",
    ".ttf", ".eot", ".otf",
}

_SKIP_TAGS = {
    "script", "style", "noscript", "svg", "template", "iframe", "canvas", "form",
    "button", "select", "textarea", "nav", "footer",
}
_BLOCK_TAGS = {
    "p", "div", "br", "li", "ul", "ol", "article", "section", "h1", "h2", "h3",
    "h4", "h5", "h6", "tr", "td", "th", "blockquote", "main", "aside", "figure",
    "figcaption", "pre", "hr", "table", "title",
}
_VOID_TAGS = {"br", "hr", "img", "meta", "link", "input", "source", "wbr", "area", "base", "col", "embed", "param", "track"}


class _PageParser(HTMLParser):
    """Extract readable text, title, meta description, and links from HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.h1_parts: list[str] = []
        self.og_title = ""
        self.description = ""
        self.og_description = ""
        self.all_parts: list[str] = []
        self.main_parts: list[str] = []
        self.links: list[str] = []
        self._skip_depth = 0
        self._main_depth = 0
        self._in_title = False
        self._in_h1 = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = {key.lower(): (value or "") for key, value in attrs}
        if tag == "meta":
            name = (attr_map.get("name") or attr_map.get("property") or "").lower()
            content = attr_map.get("content", "").strip()
            if content:
                if name == "description" and not self.description:
                    self.description = content
                elif name == "og:description" and not self.og_description:
                    self.og_description = content
                elif name == "og:title" and not self.og_title:
                    self.og_title = content
            return
        if tag == "a":
            href = attr_map.get("href", "").strip()
            if href:
                self.links.append(href)
        if tag == "title":
            self._in_title = True
            return
        if tag == "h1":
            self._in_h1 = True
        if tag in _VOID_TAGS:
            if tag in _BLOCK_TAGS and not self._skip_depth:
                self._append_newline()
            return
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag in ("main", "article"):
            self._main_depth += 1
        if tag in _BLOCK_TAGS:
            self._append_newline()

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        self.handle_starttag(tag, attrs)
        if tag not in _VOID_TAGS and tag != "meta":
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self._in_title = False
            return
        if tag == "h1":
            self._in_h1 = False
        if tag in _VOID_TAGS:
            return
        if tag in _SKIP_TAGS:
            if self._skip_depth:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag in ("main", "article"):
            if self._main_depth:
                self._main_depth -= 1
        if tag in _BLOCK_TAGS:
            self._append_newline()

    def handle_data(self, data: str) -> None:
        if not data or self._skip_depth:
            return
        if self._in_title:
            self.title_parts.append(data)
        if self._in_h1:
            self.h1_parts.append(data)
        self.all_parts.append(data)
        if self._main_depth > 0:
            self.main_parts.append(data)

    def _append_newline(self) -> None:
        self.all_parts.append("\n")
        if self._main_depth > 0:
            self.main_parts.append("\n")


def _clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _truncate(text: str, limit: int) -> str:
    text = _clean_text(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut + "..."


_SCRIPT_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(value: str | None) -> str:
    text = value or ""
    if "<" in text or "&" in text:
        text = _SCRIPT_RE.sub(" ", text)
        text = _TAG_RE.sub(" ", text)
        text = html_lib.unescape(text)
    return _clean_text(text)


def extract_page(html_text: str) -> dict[str, Any]:
    """Parse one HTML page into title, description, visible text, and links."""
    parser = _PageParser()
    try:
        parser.feed(html_text or "")
        parser.close()
    except Exception:  # pragma: no cover - defensive against broken markup
        pass
    main_text = normalize_text("".join(parser.main_parts))
    all_text = normalize_text("".join(parser.all_parts))
    text = main_text if len(main_text) >= 200 else (all_text or main_text)
    title = ""
    for candidate in (
        _clean_text("".join(parser.h1_parts)),
        _clean_text(parser.og_title),
        _clean_text("".join(parser.title_parts)),
    ):
        if candidate:
            title = candidate
            break
    description = _clean_text(parser.description or parser.og_description)
    if description and description not in text:
        text = f"{description}\n\n{text}".strip()
    if len(text) > 30000:
        text = text[:30000]
    return {"title": title, "description": description, "text": text, "links": parser.links}


def parse_feed(xml_text: str) -> list[dict[str, str]]:
    """Parse RSS 2.0 / Atom / RDF feed XML into plain item dictionaries."""
    import xml.etree.ElementTree as ET

    text = (xml_text or "").lstrip("\ufeff").strip()
    if not text:
        return []
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        log.warning("Gagal parse feed XML: %s", exc)
        return []

    def local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1].lower()

    items: list[dict[str, str]] = []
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
            elif name in (
                "title", "description", "summary", "content", "encoded",
                "pubdate", "published", "updated", "date",
            ):
                value = "".join(child.itertext()).strip()
                if value:
                    fields.setdefault(name, value)
        title = _clean_text(_strip_html(fields.get("title")))
        description = _clean_text(
            _strip_html(
                fields.get("description")
                or fields.get("summary")
                or fields.get("content")
                or fields.get("encoded")
                or ""
            )
        )
        if not title and not description:
            continue
        items.append(
            {
                "title": title,
                "link": fields.get("link", ""),
                "description": description,
                "published": fields.get("pubdate")
                or fields.get("published")
                or fields.get("updated")
                or fields.get("date")
                or "",
            }
        )
    return items


def _normalize_date(raw: str | None) -> str:
    raw = (raw or "").strip()
    if not raw:
        return ""
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        pass
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
    return match.group(0) if match else ""


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def _iso_to_ts(value: Any) -> float | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def _text_id(text: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()
    if not normalized:
        return ""
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]


def _canonical_url(url: str) -> str:
    parsed = urlparse(url)
    return parsed._replace(fragment="").geturl()


def _host_of(url: str) -> str:
    return urlparse(url).netloc.lower().replace("www.", "")


def _matches_patterns(url: str, patterns: list[str]) -> bool:
    low = url.lower()
    return any(pattern.lower() in low for pattern in patterns if pattern)


def _link_allowed(url: str, base_url: str, source: dict[str, Any]) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    if source.get("same_host", True) and _host_of(url) != _host_of(base_url):
        return False
    extension = os.path.splitext(parsed.path.lower())[1]
    if extension in _ASSET_EXTS:
        return False
    include = source.get("include")
    if include and not _matches_patterns(url, include):
        return False
    exclude = source.get("exclude")
    if exclude and _matches_patterns(url, exclude):
        return False
    return True


@dataclass
class FetchResult:
    url: str
    status: int
    content_type: str
    text: str


class HttpClient:
    """Polite HTTP client with robots.txt checks, timeouts, and response size cap."""

    def __init__(self, settings: dict[str, Any], client: httpx.Client | None = None) -> None:
        self.settings = settings
        self.user_agent = str(settings.get("user_agent") or DEFAULT_SETTINGS["user_agent"])
        self.timeout = float(settings.get("timeout_seconds", 20.0))
        self.max_bytes = int(settings.get("max_bytes", 2_000_000))
        self.respect_robots = bool(settings.get("respect_robots", True))
        self._owns_client = client is None
        self.client = client or httpx.Client(
            timeout=self.timeout,
            follow_redirects=True,
            headers={
                "User-Agent": self.user_agent,
                "Accept-Language": "id-ID,id;q=0.9,en;q=0.6",
            },
        )
        self._robots: dict[str, Any] = {}

    def _raw_get(self, url: str) -> FetchResult | None:
        try:
            response = self.client.get(url)
        except Exception as exc:
            log.warning("Gagal mengambil %s: %s", url, exc)
            return None
        content_type = response.headers.get("content-type", "").lower()
        text = response.text
        if len(text) > self.max_bytes:
            text = text[: self.max_bytes]
        return FetchResult(
            url=str(response.url),
            status=response.status_code,
            content_type=content_type,
            text=text,
        )

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False
        base = f"{parsed.scheme}://{parsed.netloc}"
        if base not in self._robots:
            robots_url = base + "/robots.txt"
            result = self._raw_get(robots_url)
            if result is None:
                self._robots[base] = False
            elif result.status in (401, 403) or result.status >= 500:
                self._robots[base] = False
            elif result.status == 200 and "html" not in result.content_type:
                parser = robotparser.RobotFileParser()
                parser.parse(result.text.splitlines())
                self._robots[base] = parser
            else:
                self._robots[base] = True
        entry = self._robots[base]
        if isinstance(entry, bool):
            return entry
        try:
            return bool(entry.can_fetch(self.user_agent, url))
        except Exception:
            return True

    def get(self, url: str) -> FetchResult | None:
        if not self.allowed(url):
            log.info("Dilewati oleh robots.txt: %s", url)
            return None
        return self._raw_get(url)

    def close(self) -> None:
        if self._owns_client:
            with contextlib.suppress(Exception):
                self.client.close()


def _looks_like_html(result: FetchResult) -> bool:
    if "html" in result.content_type or "xhtml" in result.content_type:
        return True
    if not result.content_type and result.text.lstrip().startswith("<"):
        return True
    return False


def _source_keywords(source: dict[str, Any]) -> list[str]:
    raw = source.get("keywords") or []
    if isinstance(raw, str):
        raw = re.split(r"[,;]", raw)
    keywords = [str(item).strip() for item in raw if str(item).strip()]
    name = _clean_text(source.get("name"))
    if name and name not in keywords:
        keywords.append(name)
    return keywords


def _entry_from_feed_item(
    item: dict[str, str],
    source: dict[str, Any],
    now_iso: str,
    settings: dict[str, Any],
) -> dict[str, Any] | None:
    title = _truncate(item.get("title") or "", 160)
    description = _truncate(item.get("description") or "", 700)
    if not title and not description:
        return None
    if len(description) < 20 and len(title) < 20:
        return None
    date = _normalize_date(item.get("published"))
    text = description or title
    if date:
        text = f"{text} Tanggal berita: {date}."
    keywords = _source_keywords(source)
    if "berita terkini" not in keywords:
        keywords.append("berita terkini")
    if date:
        keywords.append(date)
    return {
        "title": title or _clean_text(source.get("name")) or "Berita",
        "text": text,
        "keywords": ", ".join(dict.fromkeys(keywords)),
        "source": source.get("url", ""),
        "url": item.get("link", ""),
        "fetched_at": now_iso,
    }


def _entries_from_page(
    page: dict[str, Any],
    url: str,
    source: dict[str, Any],
    settings: dict[str, Any],
    now_iso: str,
) -> list[dict[str, Any]]:
    title = _truncate(page.get("title") or "", 160) or _clean_text(source.get("name")) or "Halaman web"
    text = page.get("text") or ""
    if len(text) < int(settings.get("min_text_chars", 80)):
        return []
    chunk_chars = int(source.get("chunk_chars") or settings.get("chunk_chars", 600))
    max_chunks = int(source.get("max_chunks_per_page") or settings.get("max_chunks_per_page", 12))
    keywords = ", ".join(_source_keywords(source))
    entries: list[dict[str, Any]] = []
    for chunk in chunk_text(text, chunk_chars):
        chunk = _clean_text(chunk)
        if len(chunk) < int(settings.get("min_text_chars", 80)):
            continue
        entries.append(
            {
                "title": title,
                "text": chunk,
                "keywords": keywords,
                "source": url,
                "fetched_at": now_iso,
            }
        )
        if len(entries) >= max_chunks:
            break
    return entries


def harvest_rss(
    source: dict[str, Any],
    state: dict[str, Any],
    http: Any,
    settings: dict[str, Any],
    now_ts: float,
) -> tuple[list[dict[str, Any]], int]:
    result = http.get(source["url"])
    if result is None or result.status != 200:
        if result is not None:
            log.warning("Feed %s HTTP %s", source["url"], result.status)
        return [], 0
    items = parse_feed(result.text)
    if not items:
        log.info("Feed %s tidak berisi item yang bisa dibaca", source["url"])
        return [], 0
    max_items = max(1, int(source.get("max_items") or settings.get("max_items_per_feed", 8)))
    seen = state.setdefault("seen_items", {})
    now_iso = _iso(now_ts)
    entries: list[dict[str, Any]] = []
    for item in items:
        if len(entries) >= max_items:
            break
        key_raw = item.get("link") or item.get("title") or item.get("description") or ""
        if not key_raw:
            continue
        key = "rss:" + hashlib.sha1(key_raw.encode("utf-8")).hexdigest()[:16]
        if key in seen:
            continue
        entry = _entry_from_feed_item(item, source, now_iso, settings)
        if entry is None:
            continue
        entries.append(entry)
        seen[key] = now_iso
    return entries, len(items)


def harvest_pages(
    source: dict[str, Any],
    state: dict[str, Any],
    http: Any,
    settings: dict[str, Any],
    now_ts: float,
) -> tuple[list[dict[str, Any]], int]:
    start = _canonical_url(source["url"])
    source_type = str(source.get("type") or "page").lower()
    max_pages = max(1, int(source.get("max_pages") or settings.get("max_pages_per_source", 8)))
    refresh_hours = source.get("refresh_hours")
    if refresh_hours is None:
        refresh_hours = settings.get("page_refresh_hours", 12)
    refresh_sec = max(0.0, float(refresh_hours)) * 3600.0
    visited = state.setdefault("visited_pages", {})
    now_iso = _iso(now_ts)
    queue = [start]
    queued = {start}
    entries: list[dict[str, Any]] = []
    fetched = 0

    while queue and fetched < max_pages:
        url = queue.pop(0)
        is_start = url == start
        last_ts = _iso_to_ts(visited.get(url))
        if last_ts is not None and refresh_sec > 0:
            skip = (source_type == "page" or not is_start) and (now_ts - last_ts) < refresh_sec
            if skip:
                continue
        result = http.get(url)
        if result is None or result.status != 200:
            if result is not None:
                log.warning("Halaman %s HTTP %s", url, result.status)
            continue
        if not _looks_like_html(result):
            continue
        fetched += 1
        visited[url] = now_iso
        page = extract_page(result.text)
        entries.extend(_entries_from_page(page, url, source, settings, now_iso))
        if source_type == "crawl" and fetched < max_pages:
            for href in page.get("links") or []:
                if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")):
                    continue
                absolute = _canonical_url(urljoin(result.url, href))
                if absolute in queued:
                    continue
                if not _link_allowed(absolute, result.url, source):
                    continue
                queued.add(absolute)
                queue.append(absolute)
                if len(queue) >= max_pages * 4:
                    break
    return entries, fetched


def harvest_source(
    source: dict[str, Any],
    state: dict[str, Any],
    http: Any,
    settings: dict[str, Any],
    now_ts: float,
) -> tuple[list[dict[str, Any]], int]:
    source_type = str(source.get("type") or "page").lower()
    if source_type == "rss":
        return harvest_rss(source, state, http, settings, now_ts)
    if source_type in ("page", "crawl"):
        return harvest_pages(source, state, http, settings, now_ts)
    log.warning("Tipe sumber tidak dikenal: %s (%s)", source_type, source.get("url"))
    return [], 0


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _atomic_write_json(path: Path, payload: Any) -> None:
    _atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def _load_json_file(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def merge_local_entries(
    path: Path,
    new_entries: list[dict[str, Any]],
    max_entries: int,
    now_iso: str,
) -> tuple[int, int]:
    """Merge harvested local web entries into the local online knowledge JSON."""
    existing_payload = _load_json_file(path)
    payload: dict[str, Any] = {
        "name": "Pengetahuan Online SMK Nurul Jadid",
        "description": (
            "Pengetahuan lokal hasil scraping situs SMK Nurul Jadid dan Pondok Pesantren "
            "Nurul Jadid oleh scripts/continuous_learn.py."
        ),
        "updated_at": now_iso,
        "entries": [],
    }
    raw_entries: Any = []
    if isinstance(existing_payload, dict):
        if existing_payload.get("name"):
            payload["name"] = existing_payload["name"]
        raw_entries = existing_payload.get("entries") or []
    elif isinstance(existing_payload, list):
        raw_entries = existing_payload

    by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for entry in raw_entries if isinstance(raw_entries, list) else []:
        if not isinstance(entry, dict) or not entry.get("text"):
            continue
        entry_id = str(entry.get("id") or _text_id(entry.get("text", "")))
        if not entry_id or entry_id in by_id:
            continue
        entry["id"] = entry_id
        by_id[entry_id] = entry
        order.append(entry_id)

    new_count = 0
    for entry in new_entries:
        text = _clean_text(entry.get("text"))
        if not text:
            continue
        entry_id = str(entry.get("id") or _text_id(text))
        if not entry_id:
            continue
        if entry_id in by_id:
            existing = by_id[entry_id]
            fetched_at = str(entry.get("fetched_at") or "")
            if fetched_at > str(existing.get("fetched_at") or ""):
                existing["fetched_at"] = fetched_at
            if entry.get("title") and not existing.get("title"):
                existing["title"] = entry["title"]
            if entry.get("keywords") and not existing.get("keywords"):
                existing["keywords"] = entry["keywords"]
            continue
        item = {
            "id": entry_id,
            "title": entry.get("title") or "",
            "text": text,
            "keywords": entry.get("keywords") or "",
            "source": entry.get("source") or "",
            "fetched_at": entry.get("fetched_at") or now_iso,
        }
        by_id[entry_id] = item
        order.append(entry_id)
        new_count += 1

    entries = [by_id[entry_id] for entry_id in order if entry_id in by_id]
    if max_entries > 0 and len(entries) > max_entries:
        entries.sort(key=lambda item: str(item.get("fetched_at") or ""), reverse=True)
        entries = entries[:max_entries]
        entries.sort(key=lambda item: str(item.get("fetched_at") or ""))
    payload["entries"] = entries
    payload["updated_at"] = now_iso
    _atomic_write_json(path, payload)
    return new_count, len(entries)


def merge_global_entries(
    path: Path,
    new_entries: list[dict[str, Any]],
    max_entries: int,
    now_iso: str,
) -> tuple[int, int]:
    """Merge harvested global entries into the JSONL source used by train_global.py."""
    existed = path.exists()
    existing: list[dict[str, Any]] = []
    changed = not existed
    if existed:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except Exception:
            lines = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict) and item.get("text"):
                existing.append(item)

    by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for entry in existing:
        entry_id = str(entry.get("id") or _text_id(entry.get("text", "")))
        if not entry_id or entry_id in by_id:
            continue
        entry["id"] = entry_id
        by_id[entry_id] = entry
        order.append(entry_id)

    new_count = 0
    for entry in new_entries:
        text = _clean_text(entry.get("text"))
        if not text:
            continue
        entry_id = str(entry.get("id") or _text_id(text))
        if not entry_id:
            continue
        if entry_id in by_id:
            existing_entry = by_id[entry_id]
            fetched_at = str(entry.get("fetched_at") or "")
            if fetched_at > str(existing_entry.get("fetched_at") or ""):
                existing_entry["fetched_at"] = fetched_at
                changed = True
            continue
        item = {
            "id": entry_id,
            "title": entry.get("title") or "",
            "text": text,
            "keywords": entry.get("keywords") or "",
            "source": entry.get("source") or "",
            "fetched_at": entry.get("fetched_at") or now_iso,
        }
        by_id[entry_id] = item
        order.append(entry_id)
        new_count += 1
        changed = True

    entries = [by_id[entry_id] for entry_id in order if entry_id in by_id]
    if max_entries > 0 and len(entries) > max_entries:
        entries.sort(key=lambda item: str(item.get("fetched_at") or ""), reverse=True)
        entries = entries[:max_entries]
        entries.sort(key=lambda item: str(item.get("fetched_at") or ""))
        changed = True
    if changed:
        text_out = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in entries)
        _atomic_write_text(path, text_out)
    return new_count, len(entries)


def _index_is_stale(sources_dir: Path, index_file: Path) -> bool:
    if not index_file.exists():
        return True
    try:
        index_mtime = index_file.stat().st_mtime
    except OSError:
        return True
    if not sources_dir.exists():
        return False
    for path in sources_dir.rglob("*"):
        if not path.is_file() or path.name == ".gitkeep":
            continue
        try:
            if path.stat().st_mtime > index_mtime:
                return True
        except OSError:
            continue
    return False


def _read_index_count(index_file: Path) -> int:
    payload = _load_json_file(index_file)
    if isinstance(payload, dict) and isinstance(payload.get("entries"), list):
        return len(payload["entries"])
    return 0


def _count_local_entries(path: Path) -> int:
    payload = _load_json_file(path)
    if isinstance(payload, dict) and isinstance(payload.get("entries"), list):
        return len(payload["entries"])
    return 0


class KnowledgeLearner:
    """One-cycle harvester/trainer; reusable by the daemon loop and tests."""

    def __init__(
        self,
        config: dict[str, Any],
        sources_cfg: dict[str, Any],
        *,
        http: Any | None = None,
        state_path: str | Path | None = None,
        local_file: str | Path | None = None,
        global_index_file: str | Path | None = None,
        global_sources_dir: str | Path | None = None,
        now_fn: Any = time.time,
    ) -> None:
        self.config = config or {}
        self.sources_cfg = sources_cfg or {}
        settings = dict(DEFAULT_SETTINGS)
        raw_settings = self.sources_cfg.get("settings") or {}
        if isinstance(raw_settings, dict):
            settings.update({key: value for key, value in raw_settings.items() if value is not None})
        self.settings = settings
        self.http = http if http is not None else HttpClient(self.settings)
        self._owns_http = http is None
        self.state_path = Path(
            state_path
            or resolve_path(self.config.get("learner_state_file", "global_knowledge/harvester_state.json"))
        )
        self.local_file = Path(
            local_file
            or resolve_path(self.config.get("local_online_knowledge_file", "local_knowledge_online.json"))
        )
        self.global_index_file = Path(
            global_index_file
            or resolve_path(self.config.get("global_knowledge_file", "global_knowledge/global_knowledge.json"))
        )
        self.global_sources_dir = Path(
            global_sources_dir
            or resolve_path(self.config.get("global_knowledge_sources_dir", "global_knowledge/sources"))
        )
        self.global_web_file = self.global_sources_dir / "web_global.jsonl"
        self.now_fn = now_fn
        self.state = self._load_state()

    def _load_state(self) -> dict[str, Any]:
        payload = _load_json_file(self.state_path)
        if not isinstance(payload, dict):
            payload = {}
        state: dict[str, Any] = {
            "seen_items": payload.get("seen_items") if isinstance(payload.get("seen_items"), dict) else {},
            "visited_pages": payload.get("visited_pages") if isinstance(payload.get("visited_pages"), dict) else {},
            "cycles": int(payload.get("cycles") or 0),
            "updated_at": payload.get("updated_at"),
            "last_summary": payload.get("last_summary") if isinstance(payload.get("last_summary"), dict) else {},
        }
        return state

    def _prune_state(self, now_ts: float) -> None:
        retention_days = float(self.settings.get("seen_retention_days", 45))
        cutoff = now_ts - retention_days * 86400.0
        pruned: dict[str, Any] = {}
        for key, stamp in (self.state.get("seen_items") or {}).items():
            ts = _iso_to_ts(stamp)
            if ts is None or ts >= cutoff:
                pruned[key] = stamp
        max_keys = int(self.settings.get("max_seen_keys", 20000))
        if max_keys > 0 and len(pruned) > max_keys:
            ordered = sorted(pruned.items(), key=lambda kv: str(kv[1] or ""))
            pruned = dict(ordered[-max_keys:])
        self.state["seen_items"] = pruned

        visited_cutoff = now_ts - 30 * 86400.0
        visited = self.state.get("visited_pages") or {}
        self.state["visited_pages"] = {
            url: stamp
            for url, stamp in visited.items()
            if _iso_to_ts(stamp) is None or _iso_to_ts(stamp) >= visited_cutoff
        }

    def run_cycle(self, retrain: bool = True) -> dict[str, Any]:
        started_ts = float(self.now_fn())
        perf_start = time.perf_counter()
        now_iso = _iso(started_ts)
        state = self.state
        settings = self.settings
        delay = max(0.0, float(settings.get("request_delay_seconds", 1.0)))
        errors = 0
        pages_fetched = 0
        items_scanned = 0
        local_entries: list[dict[str, Any]] = []
        global_entries: list[dict[str, Any]] = []
        request_made = False

        def pace() -> None:
            nonlocal request_made
            if request_made and delay > 0:
                time.sleep(delay)
            request_made = True

        for source in self.sources_cfg.get("local") or []:
            if not isinstance(source, dict) or not source.get("url"):
                continue
            pace()
            try:
                entries, fetched = harvest_source(source, state, self.http, settings, started_ts)
            except Exception as exc:
                errors += 1
                log.warning("Sumber lokal gagal %s: %s", source.get("url"), exc)
                continue
            local_entries.extend(entries)
            if str(source.get("type") or "page").lower() == "rss":
                items_scanned += fetched
            else:
                pages_fetched += fetched

        for source in self.sources_cfg.get("global") or []:
            if not isinstance(source, dict) or not source.get("url"):
                continue
            pace()
            try:
                entries, fetched = harvest_source(source, state, self.http, settings, started_ts)
            except Exception as exc:
                errors += 1
                log.warning("Sumber global gagal %s: %s", source.get("url"), exc)
                continue
            global_entries.extend(entries)
            if str(source.get("type") or "page").lower() == "rss":
                items_scanned += fetched
            else:
                pages_fetched += fetched

        new_local = 0
        if local_entries:
            new_local, local_total = merge_local_entries(
                self.local_file,
                local_entries,
                int(settings.get("max_local_entries", 400)),
                now_iso,
            )
        else:
            local_total = _count_local_entries(self.local_file)

        new_global = 0
        if global_entries:
            new_global, _ = merge_global_entries(
                self.global_web_file,
                global_entries,
                int(settings.get("max_global_entries", 1500)),
                now_iso,
            )

        global_indexed: int | None = None
        should_retrain = retrain and (
            new_global > 0
            or not self.global_index_file.exists()
            or _index_is_stale(self.global_sources_dir, self.global_index_file)
        )
        if should_retrain:
            try:
                self.global_sources_dir.mkdir(parents=True, exist_ok=True)
                payload = train_global(
                    [str(self.global_sources_dir)],
                    self.global_index_file,
                    chunk_size=int(settings.get("chunk_chars", 600)),
                    name="Pengetahuan Umum Global",
                )
                global_indexed = len(payload.get("entries") or [])
            except Exception as exc:
                errors += 1
                log.exception("Gagal melatih ulang indeks global: %s", exc)
        if global_indexed is None:
            global_indexed = _read_index_count(self.global_index_file)

        state["cycles"] = int(state.get("cycles") or 0) + 1
        state["updated_at"] = now_iso
        self._prune_state(started_ts)
        summary = {
            "started_at": now_iso,
            "duration_s": round(time.perf_counter() - perf_start, 2),
            "pages_fetched": pages_fetched,
            "feed_items_scanned": items_scanned,
            "new_local_entries": new_local,
            "local_total_entries": local_total,
            "new_global_entries": new_global,
            "global_indexed_entries": global_indexed,
            "global_index_rebuilt": bool(should_retrain and global_indexed is not None),
            "errors": errors,
        }
        state["last_summary"] = summary
        try:
            _atomic_write_json(self.state_path, state)
        except Exception as exc:
            log.warning("Gagal menyimpan state %s: %s", self.state_path, exc)
        return summary

    def close(self) -> None:
        close = getattr(self.http, "close", None)
        if callable(close):
            with contextlib.suppress(Exception):
                close()


def load_sources_file(path: str | Path) -> dict[str, Any]:
    source_path = Path(path)
    try:
        payload = json.loads(source_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SystemExit(f"Berkas sumber tidak ditemukan: {source_path}")
    except Exception as exc:
        raise SystemExit(f"Gagal membaca berkas sumber {source_path}: {exc}")
    if not isinstance(payload, dict):
        raise SystemExit(f"Format berkas sumber tidak valid (harus objek JSON): {source_path}")
    payload.setdefault("settings", {})
    payload.setdefault("local", [])
    payload.setdefault("global", [])
    return payload


def _setup_logging(verbose: bool, log_file: str | None) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    root = logging.getLogger()
    root.setLevel(level)
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    root.addHandler(stream)
    if log_file:
        file_path = Path(log_file)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(file_path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Daemon pembelajar J.A.R.V.I.S.: scraping online SMK Nurul Jadid / Nurul Jadid "
            "dan berita global, lalu melatih ulang indeks pengetahuan tanpa henti."
        )
    )
    parser.add_argument("--sources", default="learning_sources.json", help="Berkas definisi sumber online")
    parser.add_argument("--interval", type=float, default=None, help="Jeda antarsiklus (detik)")
    parser.add_argument("--once", action="store_true", help="Jalankan satu siklus lalu keluar")
    parser.add_argument("--cycles", type=int, default=None, help="Batasi jumlah siklus (default: tanpa batas)")
    parser.add_argument("--state", default=None, help="Lokasi berkas state harvester")
    parser.add_argument("--local-file", default=None, help="Lokasi local_knowledge_online.json")
    parser.add_argument("--global-index", default=None, help="Lokasi indeks global_knowledge.json")
    parser.add_argument("--global-sources-dir", default=None, help="Folder sumber global_knowledge/sources")
    parser.add_argument("--no-retrain", action="store_true", help="Jangan latih ulang indeks global")
    parser.add_argument("--skip-local", action="store_true", help="Lewati sumber lokal SMK/Nurul Jadid")
    parser.add_argument("--skip-global", action="store_true", help="Lewati sumber global")
    parser.add_argument("--log-file", default=None, help="Tulis log juga ke berkas ini")
    parser.add_argument("--verbose", action="store_true", help="Log debug")
    args = parser.parse_args(argv)

    config = load_config()
    sources_path = Path(resolve_path(args.sources)) if args.sources else Path(resolve_path("learning_sources.json"))
    sources_cfg = load_sources_file(sources_path)
    if args.skip_local:
        sources_cfg["local"] = []
    if args.skip_global:
        sources_cfg["global"] = []
    settings = dict(DEFAULT_SETTINGS)
    raw_settings = sources_cfg.get("settings")
    if isinstance(raw_settings, dict):
        settings.update({key: value for key, value in raw_settings.items() if value is not None})
    interval = float(args.interval if args.interval is not None else settings.get("interval_seconds", 900))
    _setup_logging(args.verbose, args.log_file)

    log.info(
        "Pembelajar J.A.R.V.I.S. dimulai — sumber lokal=%d global=%d interval=%.0f dtk",
        len(sources_cfg.get("local") or []),
        len(sources_cfg.get("global") or []),
        interval,
    )
    learner = KnowledgeLearner(
        config,
        sources_cfg,
        state_path=args.state,
        local_file=args.local_file,
        global_index_file=args.global_index,
        global_sources_dir=args.global_sources_dir,
    )

    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: Any) -> None:
        log.info("Sinyal %s diterima; menghentikan pembelajar setelah siklus berjalan...", signum)
        stop_event.set()

    try:
        signal.signal(signal.SIGINT, _handle_signal)
        signal.signal(signal.SIGTERM, _handle_signal)
    except ValueError:  # pragma: no cover - bukan main thread
        pass

    cycles_done = 0
    try:
        while not stop_event.is_set():
            try:
                summary = learner.run_cycle(retrain=not args.no_retrain)
                log.info(
                    "Siklus %d selesai (%.1f dtk): halaman=%d item_feed=%d "
                    "lokal_baru=%d lokal_total=%d global_baru=%d indeks_global=%d galat=%d",
                    learner.state.get("cycles", cycles_done + 1),
                    summary["duration_s"],
                    summary["pages_fetched"],
                    summary["feed_items_scanned"],
                    summary["new_local_entries"],
                    summary["local_total_entries"],
                    summary["new_global_entries"],
                    summary["global_indexed_entries"],
                    summary["errors"],
                )
            except Exception:
                log.exception("Siklus pembelajar gagal; akan mencoba lagi pada jadwal berikutnya")
            cycles_done += 1
            if args.once or (args.cycles is not None and cycles_done >= args.cycles):
                break
            if interval > 0 and stop_event.wait(interval):
                break
            elif interval <= 0:
                break
    finally:
        learner.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

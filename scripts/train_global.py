#!/usr/bin/env python3
"""Latih pengetahuan umum global untuk J.A.R.V.I.S. dari dokumen lokal.

Skrip ini membangun indeks retrieval global yang TERPISAH dari knowledge.json
(profil SMK Nurul Jadid). Model tidak diubah bobotnya; data global disiapkan,
dipecah menjadi potongan, diduplikasi, lalu dimuat sebagai konteks tambahan
saat pertanyaan pengunjung membutuhkannya.

Format sumber yang didukung: .txt, .md, .json, .jsonl, .csv.
Contoh:
    .venv/bin/python scripts/train_global.py
    .venv/bin/python scripts/train_global.py global_knowledge/sources/geografi.txt
    .venv/bin/python scripts/train_global.py --source data_lain/ --chunk-size 500
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from utils import load_config, resolve_path  # noqa: E402

SUPPORTED_SUFFIXES = {".txt", ".md", ".markdown", ".json", ".jsonl", ".csv"}
SPACE_RE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ")
    lines = [SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    paragraphs: list[str] = []
    current: list[str] = []
    for line in lines:
        if not line:
            if current:
                paragraphs.append(" ".join(current).strip())
                current = []
        else:
            current.append(line)
    if current:
        paragraphs.append(" ".join(current).strip())
    return "\n\n".join(p for p in paragraphs if p)


def _split_long_block(block: str, max_chars: int) -> list[str]:
    block = block.strip()
    if len(block) <= max_chars:
        return [block] if block else []
    sentences = re.split(r"(?<=[.!?])\s+", block)
    pieces: list[str] = []
    current = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            words = sentence.split()
            part = ""
            for word in words:
                candidate = f"{part} {word}".strip()
                if len(candidate) > max_chars and part:
                    pieces.append(part)
                    part = word
                else:
                    part = candidate
            if part:
                pieces.append(part)
            continue
        candidate = f"{current} {sentence}".strip()
        if len(candidate) > max_chars and current:
            pieces.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def chunk_text(text: str, max_chars: int = 600) -> list[str]:
    """Split plain text or markdown into paragraph-sized chunks <= max_chars."""
    text = normalize_text(text)
    if not text:
        return []
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    merged: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if current:
                merged.append(current)
                current = ""
            merged.extend(_split_long_block(paragraph, max_chars))
            continue
        candidate = f"{current}\n\n{paragraph}".strip()
        if len(candidate) > max_chars and current:
            merged.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        merged.append(current)
    return [p for p in merged if p]


def _keyword_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = re.split(r"[,;]", value)
    elif isinstance(value, (list, tuple)):
        parts = [str(item) for item in value]
    else:
        parts = [str(value)]
    return [part.strip() for part in parts if part.strip()]


def _entry_from_mapping(data: dict[str, Any], source: str) -> dict[str, Any] | None:
    title = ""
    for key in ("title", "judul", "topic", "topik", "question", "pertanyaan"):
        value = data.get(key)
        if value:
            title = SPACE_RE.sub(" ", str(value)).strip()
            break
    text = ""
    for key in ("text", "content", "isi", "answer", "jawaban", "description", "deskripsi"):
        value = data.get(key)
        if value:
            text = SPACE_RE.sub(" ", str(value)).strip()
            break
    question = data.get("question") or data.get("pertanyaan")
    answer = data.get("answer") or data.get("jawaban")
    if question and answer:
        if not title:
            title = SPACE_RE.sub(" ", str(question)).strip()
        text = f"Pertanyaan: {SPACE_RE.sub(' ', str(question)).strip()} Jawaban: {SPACE_RE.sub(' ', str(answer)).strip()}"
    if not text:
        return None
    if not title:
        title = source.rsplit("/", 1)[-1].rsplit(".", 1)[0].replace("_", " ").replace("-", " ").strip()
    entry: dict[str, Any] = {
        "title": title,
        "text": text,
        "keywords": _keyword_list(data.get("keywords") or data.get("kata_kunci")),
        "source": str(data.get("source") or source),
    }
    return entry


def _read_json_file(path: Path, source_label: str) -> list[dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items: list[Any]
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict) and isinstance(raw.get("entries"), list):
        items = raw["entries"]
    elif isinstance(raw, dict):
        items = [raw]
    else:
        items = []
    entries: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, dict):
            entry = _entry_from_mapping(item, source_label)
        elif isinstance(item, str) and item.strip():
            entry = {
                "title": path.stem.replace("_", " ").replace("-", " "),
                "text": SPACE_RE.sub(" ", item).strip(),
                "keywords": [],
                "source": source_label,
            }
        else:
            entry = None
        if entry:
            entries.append(entry)
    return entries


def _read_jsonl_file(path: Path, source_label: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            print(f"[Train] Lewati {source_label}:{line_no} (JSON tidak valid: {exc})", file=sys.stderr)
            continue
        if isinstance(item, dict):
            entry = _entry_from_mapping(item, source_label)
        elif isinstance(item, str) and item.strip():
            entry = {
                "title": path.stem.replace("_", " ").replace("-", " "),
                "text": SPACE_RE.sub(" ", item).strip(),
                "keywords": [],
                "source": source_label,
            }
        else:
            entry = None
        if entry:
            entries.append(entry)
    return entries


def _read_csv_file(path: Path, source_label: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            cleaned = {(key or "").strip().lower(): value for key, value in row.items()}
            entry = _entry_from_mapping(cleaned, source_label)
            if entry:
                entries.append(entry)
    return entries


def _read_markdown_file(path: Path, source_label: str, chunk_size: int) -> list[dict[str, Any]]:
    raw = normalize_text(path.read_text(encoding="utf-8"))
    if not raw:
        return []
    default_title = path.stem.replace("_", " ").replace("-", " ").strip()
    sections: list[tuple[str, str]] = []
    title = default_title
    body: list[str] = []
    for line in raw.split("\n"):
        if line.startswith("#"):
            if body:
                sections.append((title, "\n".join(body).strip()))
                body = []
            heading = line.lstrip("#").strip()
            if heading:
                title = heading
        else:
            body.append(line)
    if body:
        sections.append((title, "\n".join(body).strip()))
    if not sections:
        sections = [(default_title, raw)]
    entries: list[dict[str, Any]] = []
    for section_title, section_body in sections:
        for chunk in chunk_text(section_body, chunk_size):
            if len(chunk) < 12:
                continue
            entries.append(
                {
                    "title": section_title,
                    "text": chunk,
                    "keywords": [],
                    "source": source_label,
                }
            )
    return entries


def _read_text_file(path: Path, source_label: str, chunk_size: int) -> list[dict[str, Any]]:
    raw = normalize_text(path.read_text(encoding="utf-8"))
    default_title = path.stem.replace("_", " ").replace("-", " ").strip()
    entries: list[dict[str, Any]] = []
    for chunk in chunk_text(raw, chunk_size):
        if len(chunk) < 12:
            continue
        title = default_title
        entries.append(
            {
                "title": title,
                "text": chunk,
                "keywords": [],
                "source": source_label,
            }
        )
    return entries


def discover_files(inputs: Iterable[str]) -> list[Path]:
    paths: list[Path] = []
    for raw in inputs:
        path = Path(resolve_path(raw))
        if not path.exists():
            print(f"[Train] Sumber tidak ditemukan, dilewati: {path}", file=sys.stderr)
            continue
        if path.is_file():
            paths.append(path)
        elif path.is_dir():
            for candidate in sorted(path.rglob("*")):
                if not candidate.is_file():
                    continue
                if any(part.startswith(".") for part in candidate.relative_to(path).parts):
                    continue
                if candidate.suffix.lower() in SUPPORTED_SUFFIXES:
                    paths.append(candidate)
    return paths


def collect_entries(paths: Iterable[Path], chunk_size: int = 600) -> tuple[list[dict[str, Any]], int]:
    entries: list[dict[str, Any]] = []
    skipped_files = 0
    for path in paths:
        suffix = path.suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            skipped_files += 1
            continue
        try:
            source_label = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)
        except ValueError:
            source_label = str(path)
        try:
            if suffix == ".json":
                raw_entries = _read_json_file(path, source_label)
            elif suffix == ".jsonl":
                raw_entries = _read_jsonl_file(path, source_label)
            elif suffix == ".csv":
                raw_entries = _read_csv_file(path, source_label)
            elif suffix in {".md", ".markdown"}:
                raw_entries = _read_markdown_file(path, source_label, chunk_size)
            else:
                raw_entries = _read_text_file(path, source_label, chunk_size)
        except Exception as exc:
            print(f"[Train] Gagal membaca {source_label}: {exc}", file=sys.stderr)
            skipped_files += 1
            continue
        for entry in raw_entries:
            base_text = normalize_text(entry["text"])
            if not base_text:
                continue
            for chunk in chunk_text(base_text, chunk_size):
                if len(chunk) < 3:
                    continue
                item = dict(entry)
                item["text"] = chunk
                entries.append(item)
    return entries, skipped_files


def dedupe_entries(entries: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    duplicates = 0
    for entry in entries:
        normalized = re.sub(r"[^a-z0-9]+", " ", entry["text"].lower()).strip()
        if not normalized:
            continue
        digest = hashlib.sha1(normalized.encode("utf-8")).hexdigest()
        if digest in seen:
            duplicates += 1
            continue
        seen.add(digest)
        entry["id"] = digest[:12]
        unique.append(entry)
    return unique, duplicates


def train_global(
    inputs: Iterable[str],
    output: Path,
    chunk_size: int = 600,
    name: str = "Pengetahuan Umum Global",
) -> dict[str, Any]:
    paths = discover_files(inputs)
    raw_entries, skipped_files = collect_entries(paths, chunk_size)
    entries, duplicates = dedupe_entries(raw_entries)
    sources = sorted({entry.get("source", "") for entry in entries if entry.get("source")})
    payload = {
        "name": name,
        "description": (
            "Pengetahuan umum global yang terpisah dari profil SMK Nurul Jadid; "
            "dibangun oleh scripts/train_global.py."
        ),
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "chunk_size": chunk_size,
        "sources": sources,
        "entries": entries,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, output)
    print(f"[Train] Sumber diperiksa : {len(paths)} file")
    print(f"[Train] Entri unik       : {len(entries)}")
    print(f"[Train] Duplikat dilewati: {duplicates}")
    if skipped_files:
        print(f"[Train] File dilewati    : {skipped_files}")
    print(f"[Train] Indeks global    : {output}")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Latih indeks pengetahuan umum global terpisah dari profil SMK Nurul Jadid."
    )
    parser.add_argument(
        "inputs",
        nargs="*",
        help="File atau folder sumber (default: global_knowledge/sources)",
    )
    parser.add_argument(
        "--source",
        action="append",
        default=[],
        help="Tambahkan file/folder sumber (boleh diulang)",
    )
    parser.add_argument("--output", default=None, help="Lokasi file indeks global")
    parser.add_argument("--chunk-size", type=int, default=600, help="Batas karakter per potongan (default: 600)")
    parser.add_argument("--name", default="Pengetahuan Umum Global", help="Nama indeks global")
    args = parser.parse_args()

    config = load_config()
    output = Path(
        resolve_path(
            args.output
            or config.get("global_knowledge_file")
            or "global_knowledge/global_knowledge.json"
        )
    )
    inputs = list(args.inputs) + list(args.source)
    if not inputs:
        default_dir = Path(resolve_path("global_knowledge/sources"))
        default_dir.mkdir(parents=True, exist_ok=True)
        inputs = [str(default_dir)]
    if args.chunk_size < 80:
        parser.error("--chunk-size minimal 80 karakter")
    payload = train_global(inputs, output, chunk_size=args.chunk_size, name=args.name)
    if not payload["entries"]:
        print(
            "[Train] Belum ada entri. Tambahkan file .txt/.md/.json/.jsonl/.csv ke "
            "global_knowledge/sources lalu jalankan ulang skrip ini."
        )
    else:
        print("[Train] Selesai. Restart server J.A.R.V.I.S. agar indeks global dimuat.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

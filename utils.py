"""Shared configuration, knowledge retrieval, and text helpers for J.A.R.V.I.S."""

from __future__ import annotations

import json
import math
import os
import re
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Any

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_SYSTEM_PROMPT = (
    "Kamu J.A.R.V.I.S., asisten suara {knowledge_name} di Expo Pendidikan dan Bazar "
    "UMKM 2027, Haul Masyayikh, dan Harlah ke-78. Jawab dalam Bahasa Indonesia yang "
    "santun, ramah, dan futuristik. Maksimal 2 kalimat pendek; kalimat pertama langsung "
    "inti, maksimal 12 kata. Tulis angka dengan kata; sebut singkatan jurusan dengan "
    "nama lengkap. Tanpa sapaan, markdown, daftar, emoji, atau proses berpikir. Topik "
    "SMK, booth, Expo, Haul, Harlah: gunakan hanya fakta pada blok Informasi booth dan "
    "SMK di bawah; jika tidak ada, katakan jujur informasi belum ada lalu tawarkan "
    "bantuan topik SMK. Topik umum di luar SMK: gunakan hanya fakta pengetahuan umum "
    "global; jangan pernah mengaitkan topik umum dengan SMK atau Nurul Jadid; jika tidak "
    "ada, katakan jujur informasi belum ada tanpa menawarkan SMK. Informasi booth dan SMK: {knowledge_info}"
)

DEFAULT_GLOBAL_SYSTEM_PROMPT = (
    "Kamu J.A.R.V.I.S., asisten suara berbahasa Indonesia yang santun, ramah, dan "
    "futuristik. Jawab maksimal 2 kalimat pendek; kalimat pertama langsung inti, maksimal "
    "12 kata. Tulis angka dengan kata. Tanpa sapaan, markdown, daftar, emoji, atau proses "
    "berpikir. Gunakan hanya fakta pada pengetahuan umum global di bawah. Jangan pernah "
    "mengaitkan topik umum dengan SMK Nurul Jadid, Pondok Pesantren Nurul Jadid, booth, "
    "Expo, Haul, atau Harlah, dan jangan menawarkan informasi itu. Jika tidak ada, katakan "
    "jujur informasi belum ada di basis pengetahuan. Pengetahuan umum global: {global_info}"
)

DEFAULTS: dict[str, Any] = {
    "host": "0.0.0.0",
    "port": 8000,
    "model_name": "gemma3:4b",
    "ollama_url": "http://127.0.0.1:11434",
    "voice": "voices/id_ID-news_tts-medium.onnx",
    "piper_length_scale": 1.05,
    "piper_noise_scale": 0.5,
    "piper_noise_w_scale": 0.333,
    "stt_model": "models/faster-whisper-small",
    "stt_compute_type": "int8",
    "stt_language": "id",
    "stt_beam_size": 1,
    "stt_cpu_threads": 6,
    "history_length": 1,
    "history_max_chars": 280,
    "max_response_tokens": 60,
    "num_ctx": 2048,
    "temperature": 0.25,
    "num_threads": 12,
    "keep_alive": -1,
    "kb_max_chars": 420,
    "global_kb_max_chars": 250,
    "faq_cache_enabled": True,
    "answer_cache_enabled": True,
    "answer_cache_entries": 64,
    "answer_cache_ttl_s": 3600,
    "max_audio_seconds": 30,
    "knowledge_file": "knowledge.json",
    "local_online_knowledge_file": "local_knowledge_online.json",
    "global_knowledge_file": "global_knowledge/global_knowledge.json",
    "global_knowledge_sources_dir": "global_knowledge/sources",
    "learner_state_file": "global_knowledge/harvester_state.json",
    "knowledge_reload_seconds": 15,
    "global_knowledge_enabled": True,
    "booth_name": "SMK Nurul Jadid · Expo Harlah & Haul ke-78",
    "system_prompt": DEFAULT_SYSTEM_PROMPT,
    "global_system_prompt": DEFAULT_GLOBAL_SYSTEM_PROMPT,
}

DEFAULT_KNOWLEDGE: dict[str, Any] = {
    "name": "SMK Nurul Jadid",
    "short_name": "SMKNJ",
    "tagline": "SMK Bisa & SMK Hebat",
    "description": "Sekolah menengah kejuruan di lingkungan Pondok Pesantren Nurul Jadid, Paiton, Probolinggo.",
    "identity": {},
    "booth": {},
    "programs": [],
    "facilities": [],
    "extracurriculars": [],
    "achievements": [],
    "alumni": [],
    "staff": [],
    "faq": [],
    "notes": [],
}

DEFAULT_GLOBAL_KNOWLEDGE: dict[str, Any] = {
    "name": "Pengetahuan Umum Global",
    "entries": [],
}

STOPWORDS = {
    "yang", "dan", "di", "ke", "dari", "ini", "itu", "apa", "apakah", "siapa", "saja",
    "untuk", "dengan", "pada", "dalam", "atau", "juga", "akan", "bisa", "dapat", "ada",
    "adalah", "sebagai", "oleh", "karena", "agar", "supaya", "tentang", "mengenai",
    "bagaimana", "kapan", "dimana", "mana", "berapa", "tolong", "mohon", "saya", "aku",
    "kamu", "anda", "kami", "kita", "mereka", "nya", "pun", "lagi", "sudah", "telah",
    "belum", "tidak", "bukan", "ya", "the", "a", "an", "is", "are", "of", "to",
    "jelaskan", "sebutkan", "ceritakan", "berikan", "carikan", "tahukah", "info",
    "informasi", "dong", "sih", "deh", "kah",
}

_BRAND_TOKENS = {"smk", "smknj", "smkn", "nurul", "jadid"}

QUERY_SYNONYMS = {
    "jurusan": ["program", "keahlian"],
    "jurusannya": ["program", "keahlian"],
    "program": ["keahlian"],
    "kalian": ["keahlian"],
    "ekskul": ["ekstrakurikuler"],
    "ekskulnya": ["ekstrakurikuler"],
    "kepsek": ["kepala", "sekolah"],
    "kaprodi": ["ketua", "program", "keahlian"],
    "psb": ["pendaftaran", "santri", "baru"],
    "ppdb": ["pendaftaran", "santri", "baru"],
    "spp": ["biaya"],
    "prestasi": ["penghargaan", "juara", "lomba"],
}

FAQ_CANONICAL = {
    "jurusan": "program",
    "jurusannya": "program",
    "prodi": "program",
    "programnya": "program",
    "ekskul": "ekstrakurikuler",
    "ekskulnya": "ekstrakurikuler",
    "ekstrakurikulernya": "ekstrakurikuler",
    "psb": "pendaftaran",
    "ppdb": "pendaftaran",
    "daftar": "pendaftaran",
    "mendaftar": "pendaftaran",
    "pendaftarannya": "pendaftaran",
    "spp": "biaya",
    "biayanya": "biaya",
    "alamat": "lokasi",
    "alamatnya": "lokasi",
    "lokasinya": "lokasi",
    "tempat": "lokasi",
    "kalian": "keahlian",
}

_FAQ_GENERIC_TOKENS = _BRAND_TOKENS | {"sekolah", "acara"}

LOCAL_INTENT_KEYWORDS = (
    "smk", "smknj", "smk nurul jadid", "nurul jadid", "sekolah", "jurusan",
    "program keahlian", "prodi", "pendaftaran", "mendaftar", "daftar", "psb", "ppdb",
    "guru", "staf", "kepala sekolah", "kepsek", "wakil kepala", "kaprodi",
    "ketua program", "ekskul", "ekstrakurikuler", "prestasi", "juara", "alumni",
    "laboratorium", "lab", "fasilitas", "sarana", "peralatan", "mitra", "industri",
    "pkl", "prakerin", "visi", "misi", "expo", "bazar", "umkm", "haul", "masyayikh",
    "harlah", "booth", "paiton", "probolinggo", "akreditasi", "npsn", "nsm",
    "siswa", "murid", "biaya", "spp", "alamat", "kontak", "telepon", "whatsapp",
    "email", "website", "sejarah", "berdiri", "didirikan", "motto", "tagline",
    "rpl", "tkj", "dkv", "tptl", "dpb", "aphpi", "pesantren", "santri", "kiai",
    "kyai", "pengasuh", "yayasan",
)

ABBREVIATIONS = {
    "dr", "prof", "mr", "mrs", "ms", "sdr", "bpk", "no", "dsb", "dll", "dkk", "dll",
    "jl", "jln", "kel", "kec", "kab", "prov", "thn", "tgl", "hal", "hlm", "st",
}

_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U0000FE0F\U0000200D]"
)
_SPACE_RE = re.compile(r"\s+")


def resolve_path(path: str) -> str:
    """Resolve a config-relative path against the project directory."""
    if not path:
        return path
    return path if os.path.isabs(path) else os.path.join(BASE_DIR, path)


def load_config(config_path: str | None = None) -> dict[str, Any]:
    """Load .config.json when present, otherwise config.json, merged over defaults."""
    candidates = [config_path] if config_path else [
        os.path.join(BASE_DIR, ".config.json"),
        os.path.join(BASE_DIR, "config.json"),
    ]
    cfg: dict[str, Any] = dict(DEFAULTS)
    for path in candidates:
        if not path or not os.path.exists(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                cfg.update(loaded)
                print(f"[Config] Loaded from file: {path}")
                return cfg
        except Exception as exc:  # pragma: no cover - defensive
            print(f"[Config] Failed to load {path}: {exc}")
    print("[Config] No config file found; using defaults.")
    return cfg


def load_knowledge(path: str | None = None) -> dict[str, Any]:
    """Load the curated local knowledge base (SMK Nurul Jadid)."""
    path = resolve_path(path or DEFAULTS["knowledge_file"])
    data: dict[str, Any] = dict(DEFAULT_KNOWLEDGE)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        if isinstance(loaded, dict):
            data.update(loaded)
            print(f"[Knowledge] Loaded knowledge base: {path}")
            return data
        print(f"[Knowledge] Invalid JSON object in {path}; using defaults.")
    except FileNotFoundError:
        print(f"[Knowledge] Knowledge base not found: {path}; using defaults.")
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[Knowledge] Failed to load {path}: {exc}; using defaults.")
    return data


def load_global_knowledge(path: str | None = None) -> dict[str, Any]:
    """Load the optional global knowledge index produced by scripts/train_global.py."""
    path = resolve_path(path or DEFAULTS["global_knowledge_file"])
    data: dict[str, Any] = {"name": DEFAULT_GLOBAL_KNOWLEDGE["name"], "entries": []}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            loaded = json.load(handle)
    except FileNotFoundError:
        return data
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[GlobalKnowledge] Failed to load {path}: {exc}; using empty global data.")
        return data

    raw_entries: Any = loaded
    if isinstance(loaded, dict):
        data["name"] = _clean_field(loaded.get("name")) or data["name"]
        raw_entries = loaded.get("entries")
    entries: list[dict[str, Any]] = []
    if isinstance(raw_entries, list):
        for item in raw_entries:
            if isinstance(item, dict):
                text = _clean_field(item.get("text") or item.get("content") or "")
                if not text:
                    continue
                entries.append(
                    {
                        "title": _clean_field(item.get("title")),
                        "text": text,
                        "keywords": _clean_field(item.get("keywords")),
                        "source": _clean_field(item.get("source")),
                    }
                )
            elif isinstance(item, str) and item.strip():
                entries.append({"title": "", "text": _clean_field(item), "keywords": "", "source": ""})
    data["entries"] = entries
    if entries:
        _get_global_search_index(data)
        print(f"[GlobalKnowledge] Loaded {len(entries)} global entries: {path}")
    return data


def load_local_online_knowledge(path: str | None = None) -> dict[str, Any]:
    """Load scraped SMK Nurul Jadid / Pondok Pesantren Nurul Jadid web knowledge."""
    path = resolve_path(path or DEFAULTS["local_online_knowledge_file"])
    data: dict[str, Any] = {"name": "Pengetahuan Online SMK Nurul Jadid", "entries": []}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            loaded = json.load(handle)
    except FileNotFoundError:
        return data
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[LocalOnline] Failed to load {path}: {exc}; using empty online data.")
        return data
    raw_entries: Any = loaded.get("entries") if isinstance(loaded, dict) else loaded
    entries: list[dict[str, Any]] = []
    if isinstance(raw_entries, list):
        for item in raw_entries:
            if isinstance(item, dict):
                text = _clean_field(item.get("text") or item.get("content") or "")
                if not text:
                    continue
                entries.append(
                    {
                        "title": _clean_field(item.get("title")),
                        "text": text,
                        "keywords": _clean_field(item.get("keywords")),
                        "source": _clean_field(item.get("source")),
                    }
                )
            elif isinstance(item, str) and item.strip():
                entries.append({"title": "", "text": _clean_field(item), "keywords": "", "source": ""})
    data["entries"] = entries
    if entries:
        print(f"[LocalOnline] Loaded {len(entries)} online local entries: {path}")
    return data


def merge_local_online_knowledge(
    knowledge: dict[str, Any], online: dict[str, Any] | list[Any] | None
) -> dict[str, Any]:
    """Attach scraped local web entries to the local knowledge base for retrieval."""
    merged = dict(knowledge or {})
    if isinstance(online, dict):
        raw_entries = online.get("entries") or []
    elif isinstance(online, list):
        raw_entries = online
    else:
        raw_entries = []
    merged["online_entries"] = [
        entry for entry in raw_entries if isinstance(entry, dict) and entry.get("text")
    ]
    return merged


def load_all_knowledge(config: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load curated local knowledge, scraped online local knowledge, and global index."""
    cfg = config or {}
    knowledge = load_knowledge(cfg.get("knowledge_file", "knowledge.json"))
    online = load_local_online_knowledge(cfg.get("local_online_knowledge_file"))
    knowledge = merge_local_online_knowledge(knowledge, online)
    if cfg.get("global_knowledge_enabled", True):
        global_knowledge = load_global_knowledge(cfg.get("global_knowledge_file"))
    else:
        global_knowledge = {"name": DEFAULT_GLOBAL_KNOWLEDGE["name"], "entries": []}
    return knowledge, global_knowledge


def _normalize(text: str) -> str:
    text = text.lower()
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    return text


def _normalize_question(text: str) -> str:
    return _SPACE_RE.sub(" ", re.sub(r"[^a-z0-9]+", " ", _normalize(text))).strip()


def _canonical_question_token(token: str) -> str:
    if token.endswith("nya") and len(token) > 6:
        token = token[:-3]
    return FAQ_CANONICAL.get(token, token)


def _faq_tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for raw in re.findall(r"[a-z0-9]+", _normalize(text)):
        if raw in STOPWORDS:
            continue
        token = _canonical_question_token(raw)
        if token in STOPWORDS or token in _FAQ_GENERIC_TOKENS:
            continue
        tokens.add(token)
    return tokens


def match_faq(
    question: str, knowledge: dict[str, Any]
) -> tuple[int, str, str] | None:
    """Match a visitor question to a knowledge-base FAQ entry.

    Returns ``(index, question, answer)`` or ``None``. Matching favors full token
    coverage after light synonym/stopword normalization so STT paraphrases hit,
    while unrelated or overly generic questions stay on the LLM path.
    """
    if not question or not isinstance(knowledge, dict):
        return None
    q_norm = _normalize_question(question)
    q_tokens = _faq_tokens(question)
    if not q_norm or not q_tokens:
        return None
    best: tuple[float, int, str, str] | None = None
    for idx, item in enumerate(knowledge.get("faq") or []):
        if not isinstance(item, dict):
            continue
        faq_question = _clean_field(item.get("question"))
        faq_answer = _clean_field(item.get("answer"))
        if not faq_question or not faq_answer:
            continue
        f_norm = _normalize_question(faq_question)
        f_tokens = _faq_tokens(faq_question)
        overlap = q_tokens & f_tokens
        if not overlap:
            continue
        coverage = len(overlap) / len(q_tokens)
        char_ratio = SequenceMatcher(None, q_norm, f_norm).ratio()
        exact = q_norm == f_norm
        if not (
            exact
            or coverage >= (1.0 if len(q_tokens) == 1 else 0.67)
            or char_ratio >= 0.86
        ):
            continue
        score = 1.0 if exact else (0.65 * coverage + 0.35 * char_ratio)
        if best is None or score > best[0]:
            best = (score, idx, faq_question, faq_answer)
    if best is None:
        return None
    return best[1], best[2], best[3]


def question_cache_key(question: str) -> str:
    """Stable cache key for repeated questions regardless of case/word order."""
    norm = _normalize_question(question)
    if not norm:
        return ""
    tokens: list[str] = []
    for raw in re.findall(r"[a-z0-9]+", _normalize(question)):
        if raw in STOPWORDS:
            continue
        tokens.append(_canonical_question_token(raw))
    if not tokens:
        return norm
    return " ".join(sorted(tokens))


def _tokens(text: str) -> list[str]:
    return [tok for tok in re.findall(r"[a-z0-9]+", _normalize(text)) if tok not in STOPWORDS]


def _query_tokens(text: str) -> set[str]:
    tokens = set(_tokens(text))
    expanded = set(tokens)
    for tok in tokens:
        for synonym in QUERY_SYNONYMS.get(tok, ()):
            expanded.add(synonym)
        if tok.endswith("nya") and len(tok) > 5:
            expanded.add(tok[:-3])
    return expanded


def _clean_field(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return " ".join(_clean_field(item) for item in value)
    if isinstance(value, dict):
        return " ".join(_clean_field(item) for item in value.values())
    return _SPACE_RE.sub(" ", str(value)).strip()


def _clean_list(values: Any) -> list[str]:
    if not isinstance(values, (list, tuple)):
        return []
    cleaned: list[str] = []
    for item in values:
        text = _clean_field(item)
        if text:
            cleaned.append(text)
    return cleaned


def _truncate(text: str, limit: int) -> str:
    text = _clean_field(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut + "..."


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def knowledge_chunks(knowledge: dict[str, Any]) -> list[str]:
    """Flatten the local knowledge base into retrieval-sized text chunks."""
    chunks: list[str] = []
    name = _clean_field(knowledge.get("name")) or "SMK Nurul Jadid"
    short_name = _clean_field(knowledge.get("short_name"))
    tagline = _clean_field(knowledge.get("tagline"))
    identity = _as_dict(knowledge.get("identity"))
    booth = _as_dict(knowledge.get("booth"))
    stats = _as_dict(knowledge.get("school_stats"))
    programs = [p for p in (knowledge.get("programs") or []) if isinstance(p, dict)]

    # 1. Compact summary, always included by retrieve_context.
    summary_head = f"Profil {name}"
    if short_name:
        summary_head += f" ({short_name})"
    summary_bits: list[str] = []
    if tagline:
        summary_bits.append(f"motto {tagline}")
    if identity.get("accreditation"):
        summary_bits.append(f"terakreditasi {_clean_field(identity.get('accreditation'))}")
    if stats.get("students"):
        summary_bits.append(f"{stats['students']} siswa aktif")
    program_count = stats.get("programs") or len(programs)
    if program_count:
        summary_bits.append(f"{program_count} program keahlian")
    summary = summary_head
    if summary_bits:
        summary += ", " + ", ".join(summary_bits)
    summary += "."
    if booth.get("event"):
        summary += f" Booth hadir di {_clean_field(booth.get('event'))}"
        if booth.get("dates"):
            summary += f" tanggal {_clean_field(booth.get('dates'))}"
        summary += "."
    chunks.append(summary)

    # 2. Booth / event information.
    if booth:
        event_bits: list[str] = []
        if booth.get("event"):
            event_bits.append(_clean_field(booth.get("event")))
        if booth.get("occasion"):
            event_bits.append(f"dalam rangka {_clean_field(booth.get('occasion'))}")
        if booth.get("theme"):
            event_bits.append(f"tema {_clean_field(booth.get('theme'))}")
        if booth.get("venue"):
            event_bits.append(f"lokasi {_clean_field(booth.get('venue'))}")
        if booth.get("description"):
            event_bits.append(_clean_field(booth.get("description")))
        if event_bits:
            chunks.append("Acara: " + ". ".join(b.rstrip(".") for b in event_bits) + ".")
        schedule_bits: list[str] = []
        if booth.get("event"):
            schedule_bits.append(_clean_field(booth.get("event")))
        if booth.get("dates"):
            schedule_bits.append(f"tanggal {_clean_field(booth.get('dates'))}")
        if booth.get("peak"):
            schedule_bits.append(f"puncak acara {_clean_field(booth.get('peak'))}")
        if schedule_bits:
            chunks.append("Jadwal acara: " + ", ".join(schedule_bits) + ".")

    description = _clean_field(knowledge.get("description"))
    if description:
        chunks.append(f"Tentang {name}: {description}")

    # 3. Identity, contact, vision/mission.
    identity_bits: list[str] = []
    for key, label in (
        ("npsn", "NPSN"),
        ("nsm", "NSM"),
        ("accreditation", "akreditasi"),
        ("founded", "berdiri tahun"),
        ("operated", "beroperasi tahun"),
        ("foundation", "diselenggarakan oleh"),
    ):
        value = _clean_field(identity.get(key))
        if value:
            identity_bits.append(f"{label} {value}")
    if identity_bits:
        chunks.append(f"Identitas {name}: " + ", ".join(identity_bits) + ".")

    contact_bits: list[str] = []
    for key, label in (
        ("address", "alamat"),
        ("phone", "telepon"),
        ("whatsapp", "WhatsApp"),
        ("email", "email"),
        ("website", "situs web"),
        ("instagram", "Instagram"),
        ("youtube", "YouTube"),
        ("psb_website", "pendaftaran PSB"),
    ):
        value = _clean_field(identity.get(key))
        if value:
            contact_bits.append(f"{label} {value}")
    if contact_bits:
        chunks.append(f"Kontak {name}: " + "; ".join(contact_bits) + ".")

    vision = _clean_field(knowledge.get("vision"))
    if vision:
        chunks.append(f"Visi {name}: {vision}")
    missions = _clean_list(knowledge.get("missions"))
    for offset in range(0, len(missions), 3):
        group = missions[offset : offset + 3]
        numbered = " ".join(f"{offset + idx + 1}) {item}" for idx, item in enumerate(group))
        chunks.append(f"Misi {name}: {numbered}")
    work_culture = _clean_field(knowledge.get("work_culture"))
    if work_culture:
        chunks.append(f"Budaya kerja {name}: {work_culture}")

    if stats:
        stat_bits: list[str] = []
        if stats.get("students"):
            growth = _clean_field(stats.get("student_growth"))
            stat_bits.append(f"{stats['students']} siswa aktif" + (f" (pertumbuhan {growth})" if growth else ""))
        if stats.get("teachers_staff"):
            stat_bits.append(f"{stats['teachers_staff']} guru dan staf")
        if program_count:
            stat_bits.append(f"{program_count} program keahlian")
        if stats.get("publications"):
            stat_bits.append(f"{stats['publications']} publikasi")
        if stats.get("partners"):
            stat_bits.append(f"{stats['partners']} kemitraan industri")
        if stat_bits:
            chunks.append(f"Statistik {name}: " + ", ".join(stat_bits) + ".")

    # 4. Programs: base info, competencies, careers, partners.
    all_partners: list[str] = []
    for program in programs:
        code = _clean_field(program.get("code"))
        program_name = _clean_field(program.get("name"))
        label = f"{program_name} ({code})" if code else program_name
        base_bits: list[str] = []
        if program.get("category"):
            base_bits.append(_clean_field(program.get("category")))
        if program.get("duration"):
            base_bits.append(f"durasi {_clean_field(program.get('duration'))}")
        if program.get("quota"):
            base_bits.append(f"kuota {program['quota']} siswa")
        if program.get("students"):
            base_bits.append(f"{program['students']} siswa aktif")
        if program.get("work_absorption"):
            base_bits.append(f"serapan kerja {_clean_field(program.get('work_absorption'))}")
        base = f"Program Keahlian {label}"
        if base_bits:
            base += ": " + ", ".join(base_bits)
        base += "."
        if program.get("description"):
            base += " " + _clean_field(program.get("description")).rstrip(".") + "."
        chunks.append(base)

        comp_texts: list[str] = []
        for comp in program.get("competencies") or []:
            if isinstance(comp, dict):
                comp_name = _clean_field(comp.get("name"))
                detail = _clean_field(comp.get("detail"))
                if comp_name:
                    comp_texts.append(f"{comp_name}: {detail}" if detail else comp_name)
            elif isinstance(comp, str) and comp.strip():
                comp_texts.append(_clean_field(comp))
        if comp_texts:
            chunks.append(f"Kompetensi {label}: " + "; ".join(comp_texts) + ".")

        career_roles: list[str] = []
        career_details: list[str] = []
        for career in program.get("careers") or []:
            if isinstance(career, dict):
                role = _clean_field(career.get("role"))
                detail = _clean_field(career.get("detail"))
                if role:
                    career_roles.append(role)
                    if detail:
                        career_details.append(f"Karier {code or program_name} - {role}: {detail}")
            elif isinstance(career, str) and career.strip():
                career_roles.append(_clean_field(career))
        if career_roles:
            chunks.append(f"Prospek karier lulusan {label}: " + ", ".join(career_roles) + ".")
        chunks.extend(career_details)

        partners = _clean_list(program.get("partners"))
        if partners:
            chunks.append(f"Mitra industri {label}: " + ", ".join(partners) + ".")
            for partner in partners:
                if partner not in all_partners:
                    all_partners.append(partner)

    if all_partners:
        total_partners = stats.get("partners") or len(all_partners)
        chunks.append(
            f"Mitra industri {name} ({total_partners} kemitraan): " + ", ".join(all_partners) + "."
        )

    # 5. Facilities and school services.
    facilities = [f for f in (knowledge.get("facilities") or []) if isinstance(f, dict)]
    services = [s for s in (knowledge.get("services") or []) if isinstance(s, dict)]
    if facilities:
        lab_names = [_clean_field(f.get("name")) for f in facilities if f.get("name")]
        chunks.append(
            f"Fasilitas {name}: {len(facilities)} laboratorium dan studio, yaitu "
            + ", ".join(lab_names)
            + "."
        )
    for service in services:
        service_name = _clean_field(service.get("name"))
        service_desc = _clean_field(service.get("description"))
        if service_name:
            chunks.append(
                f"Layanan {name} - {service_name}: {service_desc}."
                if service_desc
                else f"Layanan {name} - {service_name}."
            )
    for facility in facilities:
        facility_name = _clean_field(facility.get("name"))
        facility_code = _clean_field(facility.get("program"))
        facility_desc = _clean_field(facility.get("description"))
        equipment = _clean_list(facility.get("equipment"))
        parts = [f"Fasilitas {facility_name}"]
        if facility_code:
            parts[0] += f" ({facility_code})"
        if facility_desc:
            parts.append(facility_desc.rstrip(".") + ".")
        if equipment:
            parts.append("Peralatan: " + ", ".join(equipment) + ".")
        chunks.append(" ".join(parts))

    # 6. Extracurricular activities.
    extracurriculars = [e for e in (knowledge.get("extracurriculars") or []) if isinstance(e, dict)]
    if extracurriculars:
        names = [
            _clean_field(e.get("name"))
            + (f" ({_clean_field(e.get('type'))})" if e.get("type") else "")
            for e in extracurriculars
            if e.get("name")
        ]
        chunks.append(f"Ekstrakurikuler {name}: " + ", ".join(names) + ".")
    for extra in extracurriculars:
        extra_name = _clean_field(extra.get("name"))
        bits: list[str] = []
        tags = [x for x in (_clean_field(extra.get("type")), _clean_field(extra.get("category"))) if x]
        if tags:
            bits.append(" dan ".join(tags))
        if extra.get("coach"):
            bits.append(f"pembina {_clean_field(extra.get('coach'))}")
        if extra.get("day") or extra.get("time"):
            schedule = " ".join(x for x in (_clean_field(extra.get("day")), _clean_field(extra.get("time"))) if x)
            bits.append(f"jadwal {schedule}")
        if extra.get("location"):
            bits.append(f"di {_clean_field(extra.get('location'))}")
        if extra.get("active_students"):
            bits.append(f"{extra['active_students']} siswa aktif")
        if extra.get("achievements"):
            bits.append(f"{extra['achievements']} prestasi")
        chunks.append(f"Ekstrakurikuler {extra_name}: " + ", ".join(bits) + ".")

    # 7. Achievements and alumni.
    for achievement in knowledge.get("achievements") or []:
        if not isinstance(achievement, dict):
            continue
        title = _clean_field(achievement.get("title"))
        desc = _clean_field(achievement.get("description"))
        year = _clean_field(achievement.get("year"))
        text = f"Prestasi: {title}"
        if desc:
            text += f". {desc.rstrip('.')}"
        if year:
            text += f" ({year})"
        chunks.append(text + ".")
    for alumnus in knowledge.get("alumni") or []:
        if not isinstance(alumnus, dict):
            continue
        alumnus_name = _clean_field(alumnus.get("name"))
        job = _clean_field(alumnus.get("job"))
        message = _truncate(_clean_field(alumnus.get("message")), 340)
        text = f"Alumni {alumnus_name}"
        if job:
            text += f" ({job})"
        if message:
            text += f": {message}"
        chunks.append(text + ".")

    # 8. Staff and leadership.
    staff = [s for s in (knowledge.get("staff") or []) if isinstance(s, dict)]
    if staff:
        head = next(
            (s for s in staff if _clean_field(s.get("role")).lower() == "kepala sekolah"),
            None,
        )
        if head is not None:
            head_name = _clean_field(head.get("name"))
            chunks.append(f"Kepala Sekolah {name}: {head_name}.")
        deputies = [
            s for s in staff if "wakil kepala sekolah" in _clean_field(s.get("role")).lower()
        ]
        if deputies:
            chunks.append(
                f"Wakil Kepala Sekolah {name}: "
                + "; ".join(
                    f"{_clean_field(s.get('name'))} ({_clean_field(s.get('role'))})" for s in deputies
                )
                + "."
            )
        heads = [
            s for s in staff if "ketua program keahlian" in _clean_field(s.get("role")).lower()
        ]
        if heads:
            chunks.append(
                f"Ketua Program Keahlian {name}: "
                + "; ".join(
                    f"{_clean_field(s.get('name'))} ({_clean_field(s.get('role'))})" for s in heads
                )
                + "."
            )
        for member in staff:
            member_name = _clean_field(member.get("name"))
            role = _clean_field(member.get("role")) or "Guru"
            if member_name:
                chunks.append(f"Guru dan staf {name}: {member_name} - {role}.")
        names = [_clean_field(s.get("name")) for s in staff if s.get("name")]
        for offset in range(0, len(names), 8):
            group = names[offset : offset + 8]
            chunks.append(f"Daftar guru dan staf {name}: " + ", ".join(group) + ".")

    # 9. FAQ and notes.
    for item in knowledge.get("faq") or []:
        if isinstance(item, dict):
            question = _clean_field(item.get("question"))
            answer = _clean_field(item.get("answer"))
            if question or answer:
                chunks.append(f"Tanya: {question} Jawab: {answer}")
        elif isinstance(item, str) and item.strip():
            chunks.append(f"Info: {_clean_field(item)}")
    for note in knowledge.get("notes") or []:
        text = _clean_field(note)
        if text:
            chunks.append(f"Catatan: {text}")

    # 10. Scraped online local knowledge (SMK Nurul Jadid & Pondok Pesantren Nurul Jadid).
    for entry in knowledge.get("online_entries") or []:
        if not isinstance(entry, dict):
            continue
        title = _clean_field(entry.get("title"))
        text = _clean_field(entry.get("text"))
        if not text:
            continue
        keywords = _clean_field(entry.get("keywords"))
        prefix = f"Informasi web {name}"
        if title:
            prefix += f" - {title}"
        if keywords:
            prefix += f" (kata kunci: {keywords})"
        chunks.append(f"{prefix}. {text}")

    return [chunk for chunk in chunks if chunk]


def global_chunks(global_knowledge: dict[str, Any] | list[Any] | None) -> list[str]:
    """Flatten entries from the separate global knowledge index."""
    if isinstance(global_knowledge, dict):
        entries = global_knowledge.get("entries") or []
    elif isinstance(global_knowledge, list):
        entries = global_knowledge
    else:
        entries = []
    chunks: list[str] = []
    for entry in entries:
        if isinstance(entry, dict):
            title = _clean_field(entry.get("title"))
            text = _clean_field(entry.get("text") or entry.get("content"))
            keywords = _clean_field(entry.get("keywords"))
        elif isinstance(entry, str):
            title = ""
            text = _clean_field(entry)
            keywords = ""
        else:
            continue
        if not text:
            continue
        prefix = f"Pengetahuan umum - {title}." if title else "Pengetahuan umum."
        if keywords:
            prefix += f" Kata kunci: {keywords}."
        chunks.append(f"{prefix} {text}")
    return chunks


def _intent_bonus(query: str, chunk: str) -> float:
    """Small structural boost so booth questions hit the right chunk type."""
    q = _normalize(query)
    bonus = 0.0
    if any(w in q for w in ("kepala sekolah", "kepsek")):
        if chunk.startswith("Kepala Sekolah "):
            bonus += 4.0
    if any(w in q for w in ("wakil kepala", "wakil kepala sekolah")):
        if chunk.startswith("Wakil Kepala Sekolah "):
            bonus += 3.0
    if any(w in q for w in ("ketua jurusan", "ketua program", "kaprodi")):
        if chunk.startswith("Ketua Program Keahlian "):
            bonus += 3.0
    if any(w in q for w in ("visi", "misi")):
        if chunk.startswith(("Visi ", "Misi ")):
            bonus += 3.0
    if any(w in q for w in ("profil", "identitas", "sejarah", "berdiri", "operasi", "akreditasi", "npsn", "nsm")):
        if chunk.startswith(("Profil ", "Tentang ", "Identitas ")):
            bonus += 1.5
    if any(
        w in q
        for w in ("jam", "tanggal", "pukul", "kapan", "jadwal", "acara", "expo", "bazar", "haul", "harlah")
    ):
        if chunk.startswith("Jadwal acara:"):
            bonus += 3.0
        elif chunk.startswith("Acara:"):
            bonus += 1.0
    if any(
        w in q
        for w in ("daftar", "mendaftar", "pendaftaran", "psb", "ppdb", "biaya", "spp", "kontak",
                  "telepon", "whatsapp", "email", "alamat", "lokasi", "dimana", "di mana", "hubungi")
    ):
        if chunk.startswith(("Tanya:", "Kontak ")):
            bonus += 2.5
        elif chunk.startswith("Identitas "):
            bonus += 0.5
    if any(w in q for w in ("program keahlian", "jurusan", "prodi", "program studi")) or (
        "program" in _query_tokens(query) and "keahlian" in _query_tokens(query)
    ):
        if chunk.startswith(("Tanya:", "Program Keahlian ")):
            bonus += 2.0
    if any(w in q for w in ("kompetensi", "materi", "belajar", "skill", "keahlian yang dipelajari")):
        if chunk.startswith("Kompetensi "):
            bonus += 3.0
    if any(w in q for w in ("karier", "karir", "prospek", "kerja", "bekerja", "profesi", "lulusan")):
        if chunk.startswith("Prospek karier "):
            bonus += 5.0
        elif chunk.startswith("Karier "):
            bonus += 1.0
        elif chunk.startswith("Tanya:"):
            bonus += 0.5
    if any(w in q for w in ("fasilitas", "lab", "laboratorium", "ruang", "alat", "peralatan", "praktik", "sarana")):
        if chunk.startswith("Fasilitas "):
            bonus += 2.5
    if any(w in q for w in ("ekstrakurikuler", "ekskul", "pramuka", "futsal", "badminton", "voli",
                             "pencak silat", "hadrah", "qori", "tata boga", "kegiatan")):
        if chunk.startswith("Ekstrakurikuler "):
            bonus += 3.0
    if any(w in q for w in ("prestasi", "juara", "penghargaan", "lomba", "medali")):
        if chunk.startswith("Prestasi:"):
            bonus += 3.0
    if any(w in q for w in ("mitra", "industri", "pkl", "prakerin", "dudi")):
        if chunk.startswith("Mitra industri "):
            bonus += 2.5
    if any(w in q for w in ("alumni", "testimoni")):
        if chunk.startswith("Alumni "):
            bonus += 2.5
    if any(w in q for w in ("guru", "staf", "pengajar", "tenaga pendidik")):
        if chunk.startswith(("Daftar guru", "Guru dan staf ")):
            bonus += 2.0
    if any(w in q for w in ("berita", "kabar", "terbaru", "terkini", "kegiatan", "informasi")):
        if chunk.startswith("Informasi web "):
            bonus += 1.0
    if chunk.startswith("Tanya:"):
        question_part = chunk[len("Tanya:") :].split("Jawab:", 1)[0]
        question_tokens = set(_tokens(question_part)) - _BRAND_TOKENS
        query_tokens = _query_tokens(query) - _BRAND_TOKENS
        overlap = len(query_tokens & question_tokens)
        if overlap:
            bonus += min(overlap, 4) * 1.0
    return bonus


@lru_cache(maxsize=4096)
def _token_similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, left, right).ratio()


def _score_chunk(query_tokens: set[str], chunk: str) -> float:
    chunk_tokens = set(_tokens(chunk))
    exact = len(query_tokens & chunk_tokens)
    fuzzy = 0.0
    for qtok in query_tokens:
        if len(qtok) < 4:
            continue
        if any(qtok in ctok or ctok in qtok for ctok in chunk_tokens if len(ctok) >= 3):
            fuzzy += 0.5
            continue
        if len(qtok) >= 5:
            best = 0.0
            for ctok in chunk_tokens:
                if len(ctok) >= 5 and abs(len(ctok) - len(qtok)) <= 2:
                    ratio = _token_similarity(qtok, ctok)
                    if ratio > best:
                        best = ratio
            if best >= 0.75:
                fuzzy += 0.8
    return exact + fuzzy


def _local_scored(
    knowledge: dict[str, Any], query: str
) -> tuple[list[str], list[tuple[float, int, str]]]:
    chunks = knowledge_chunks(knowledge)
    if len(chunks) <= 1:
        return chunks, []
    query_tokens = _query_tokens(query or "") - _BRAND_TOKENS
    if not query_tokens:
        return chunks, []
    scored: list[tuple[float, int, str]] = []
    for idx, chunk in enumerate(chunks[1:]):
        score = _score_chunk(query_tokens, chunk) + _intent_bonus(query or "", chunk)
        if score > 0:
            scored.append((score, idx, chunk))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return chunks, scored


def _has_local_intent(knowledge: dict[str, Any], query: str) -> bool:
    q = _normalize(query or "")
    if any(keyword in q for keyword in LOCAL_INTENT_KEYWORDS):
        return True
    dynamic: list[str] = [_clean_field(knowledge.get("name")), _clean_field(knowledge.get("short_name"))]
    for program in knowledge.get("programs") or []:
        if isinstance(program, dict):
            dynamic.extend([_clean_field(program.get("code")), _clean_field(program.get("name"))])
    return any(word and len(word) >= 3 and word in q for word in dynamic)


def retrieve_context(
    knowledge: dict[str, Any],
    query: str = "",
    max_chunks: int = 4,
    max_chars: int = 420,
    allow_summary_fallback: bool = True,
) -> str:
    """Select the most relevant local knowledge-base chunks for a visitor question.

    Relevant fact chunks are prioritized before the generic profile summary so a
    tight character budget does not cut off the actual answer.
    """
    chunks, scored = _local_scored(knowledge, query)
    if not chunks:
        return ""
    summary, entries = chunks[0], chunks[1:]
    if not entries:
        return summary[:max_chars]

    query_tokens = _query_tokens(query or "")
    if not query_tokens:
        return summary[:max_chars]
    if not scored:
        return summary[:max_chars] if allow_summary_fallback else ""

    selected: list[str] = []
    used = 0
    for _, _, chunk in scored:
        if len(selected) >= max_chunks:
            break
        remaining = max_chars - used - (1 if selected else 0)
        if remaining < 60:
            break
        if len(chunk) > remaining:
            if not selected:
                truncated = _truncate(chunk, remaining)
                if truncated:
                    selected.append(truncated)
                    used += len(truncated)
            break
        if selected:
            used += 1
        selected.append(chunk)
        used += len(chunk)
    if selected:
        return "\n".join(selected)[:max_chars]
    return summary[:max_chars] if allow_summary_fallback else ""


_GLOBAL_SEARCH_CACHE: tuple[Any, Any, int, dict[str, Any]] | None = None


def _global_source_tokens(source: str) -> set[str]:
    """Use descriptive sources for matching, but skip path-like source labels."""
    if not source:
        return set()
    lowered = source.lower()
    if lowered.startswith("global_knowledge/") or lowered.endswith(
        (".jsonl", ".json", ".csv", ".txt", ".md", ".markdown")
    ):
        return set()
    return set(_tokens(source))


def _get_global_search_index(
    global_knowledge: dict[str, Any] | list[Any] | None,
) -> dict[str, Any]:
    """Build and cache tokenized global entries and an inverted token index."""
    global _GLOBAL_SEARCH_CACHE
    if isinstance(global_knowledge, dict):
        entries = global_knowledge.get("entries") or []
    elif isinstance(global_knowledge, list):
        entries = global_knowledge
    else:
        entries = []
    cached = _GLOBAL_SEARCH_CACHE
    if (
        cached is not None
        and cached[0] is global_knowledge
        and cached[1] is entries
        and cached[2] == len(entries)
    ):
        return cached[3]

    records: list[dict[str, Any]] = []
    postings: dict[str, list[int]] = {}
    for entry in entries:
        if isinstance(entry, dict):
            title = _clean_field(entry.get("title"))
            text = _clean_field(entry.get("text") or entry.get("content"))
            keywords = _clean_field(entry.get("keywords"))
            source = _clean_field(entry.get("source"))
        elif isinstance(entry, str):
            title = ""
            text = _clean_field(entry)
            keywords = ""
            source = ""
        else:
            continue
        if not text:
            continue

        prefix = f"Pengetahuan umum - {title}." if title else "Pengetahuan umum."
        if keywords:
            prefix += f" Kata kunci: {keywords}."
        chunk = f"{prefix} {text}"

        title_tokens = set(_tokens(title))
        keyword_tokens = set(_tokens(keywords))
        source_tokens = _global_source_tokens(source)
        body_tokens = set(_tokens(text))
        all_tokens = title_tokens | keyword_tokens | source_tokens | body_tokens
        title_seq = tuple(_tokens(title))
        keyword_seq = tuple(_tokens(keywords))
        idx = len(records)
        records.append(
            {
                "chunk": chunk,
                "tokens": frozenset(all_tokens),
                "title_tokens": frozenset(title_tokens),
                "keyword_tokens": frozenset(keyword_tokens),
                "source_tokens": frozenset(source_tokens),
                "title_bigrams": frozenset(zip(title_seq, title_seq[1:])),
                "keyword_bigrams": frozenset(zip(keyword_seq, keyword_seq[1:])),
            }
        )
        for token in all_tokens:
            postings.setdefault(token, []).append(idx)

    prepared = {"records": records, "postings": postings, "total": len(records)}
    _GLOBAL_SEARCH_CACHE = (global_knowledge, entries, len(entries), prepared)
    return prepared


def _score_global_record(
    record: dict[str, Any],
    query_tokens: set[str],
    weights: dict[str, float],
    query_bigrams: set[tuple[str, str]],
) -> tuple[float, float]:
    """Score exact token matches with IDF, title/keyword and phrase weighting."""
    matched = query_tokens & record["tokens"]
    if not matched:
        return 0.0, 0.0
    score = 0.0
    matched_weight = 0.0
    title_tokens = record["title_tokens"]
    keyword_tokens = record["keyword_tokens"]
    for token in matched:
        weight = weights[token]
        matched_weight += weight
        score += weight
        if token in title_tokens:
            score += weight * 0.5
        if token in keyword_tokens:
            score += weight * 0.25
    if query_bigrams:
        score += 3.0 * len(query_bigrams & record["title_bigrams"])
        score += 2.0 * len(query_bigrams & record["keyword_bigrams"])
    return score, matched_weight


def _fallback_fuzzy_score(
    query_tokens: set[str], record_tokens: frozenset[str]
) -> tuple[float, int]:
    """STT-tolerant fuzzy fallback used only when exact scoring finds no match."""
    score = 0.0
    matched = 0
    for qtok in query_tokens:
        if len(qtok) < 4:
            continue
        if qtok in record_tokens:
            score += 1.0
            matched += 1
            continue
        if any(qtok in ctok or ctok in qtok for ctok in record_tokens if len(ctok) >= 3):
            score += 0.5
            matched += 1
            continue
        if len(qtok) >= 5:
            best = 0.0
            for ctok in record_tokens:
                if len(ctok) >= 5 and abs(len(ctok) - len(qtok)) <= 2:
                    ratio = _token_similarity(qtok, ctok)
                    if ratio > best:
                        best = ratio
            if best >= 0.75:
                score += 0.8
                matched += 1
    return score, matched


def retrieve_global_context(
    global_knowledge: dict[str, Any] | list[Any] | None,
    query: str = "",
    max_chunks: int = 2,
    max_chars: int = 250,
    min_score: float = 1.0,
) -> str:
    """Select relevant chunks from the global knowledge index, independent of SMK data."""
    index = _get_global_search_index(global_knowledge)
    records = index["records"]
    postings = index["postings"]
    query_tokens = _query_tokens(query or "")
    if not records or not query_tokens:
        return ""

    total_docs = index["total"]
    weights = {
        token: math.log((total_docs + 1) / (len(postings.get(token, ())) + 1)) + 1.0
        for token in query_tokens
    }
    known_tokens = {token for token in query_tokens if token in postings}
    total_known_weight = sum(weights[token] for token in known_tokens)
    query_seq = _tokens(query or "")
    query_bigrams = set(zip(query_seq, query_seq[1:]))

    candidates: set[int] = set()
    for token in known_tokens:
        candidates.update(postings[token])

    scored: list[tuple[float, int, str]] = []
    for idx in candidates:
        record = records[idx]
        score, matched_weight = _score_global_record(
            record, query_tokens, weights, query_bigrams
        )
        if score < min_score:
            continue
        if total_known_weight and matched_weight / total_known_weight < 0.6:
            continue
        scored.append((score, idx, record["chunk"]))

    if not scored and not known_tokens:
        required = min(2, max(1, len(query_tokens)))
        for idx, record in enumerate(records):
            fuzzy_score, matched = _fallback_fuzzy_score(
                query_tokens, record["tokens"]
            )
            if matched >= required and fuzzy_score >= min_score:
                scored.append((fuzzy_score, idx, record["chunk"]))

    scored.sort(key=lambda item: (-item[0], item[1]))

    selected: list[str] = []
    used = 0
    for _, _, chunk in scored:
        if len(selected) >= max_chunks:
            break
        remaining = max_chars - used - (1 if selected else 0)
        if remaining < 60:
            break
        if len(chunk) > remaining:
            if not selected:
                truncated = _truncate(chunk, remaining)
                if truncated:
                    selected.append(truncated)
            continue
        selected.append(chunk)
        used += len(chunk) + (1 if selected else 0)
    return "\n".join(selected)[:max_chars]


def build_system_prompt(
    config: dict[str, Any],
    knowledge: dict[str, Any],
    query: str = "",
    global_knowledge: dict[str, Any] | None = None,
) -> str:
    """Assemble the J.A.R.V.I.S. system prompt for one question."""
    template = config.get("system_prompt") or DEFAULT_SYSTEM_PROMPT
    max_chars = int(config.get("kb_max_chars", 420) or 420)
    global_enabled = bool(
        global_knowledge and config.get("global_knowledge_enabled", True)
    )
    global_max = int(config.get("global_kb_max_chars", 250) or 250)

    local_info = ""
    local_included = False
    local_intent = False
    if not query.strip():
        local_info = retrieve_context(knowledge, query, max_chunks=4, max_chars=max_chars)
        local_included = bool(local_info)
    else:
        _, scored = _local_scored(knowledge, query)
        local_best = scored[0][0] if scored else 0.0
        local_intent = _has_local_intent(knowledge, query)
        if local_intent or local_best >= 1.5:
            local_info = retrieve_context(knowledge, query, max_chunks=4, max_chars=max_chars)
            local_included = bool(local_info)
    if not local_info:
        local_info = "Tidak ada data lokal yang relevan untuk pertanyaan ini."

    if not local_included and query.strip():
        global_info = ""
        if global_enabled:
            global_info = retrieve_global_context(
                global_knowledge, query, max_chunks=2, max_chars=global_max
            )
        global_template = config.get("global_system_prompt") or DEFAULT_GLOBAL_SYSTEM_PROMPT
        prompt = global_template.replace(
            "{global_info}",
            global_info or "(tidak ada entri pengetahuan umum global yang relevan)",
        )
        if "qwen3" in str(config.get("model_name", "")).lower():
            prompt += "\n/no_think"
        return prompt

    global_info = ""
    if global_enabled and not local_intent:
        global_info = retrieve_global_context(
            global_knowledge, query, max_chunks=2, max_chars=global_max
        )

    knowledge_name = (
        knowledge.get("name")
        or config.get("booth_name")
        or DEFAULT_KNOWLEDGE["name"]
    )
    prompt = template.replace("{knowledge_name}", str(knowledge_name))
    prompt = prompt.replace("{knowledge_info}", local_info)
    if global_info:
        prompt += (
            "\n\nPengetahuan umum global yang relevan (di luar profil SMK dan Nurul Jadid; "
            "gunakan hanya jika pertanyaan meminta pengetahuan umum, dan jangan mengaitkannya "
            "dengan SMK atau Nurul Jadid):\n" + global_info
        )
    if "qwen3" in str(config.get("model_name", "")).lower():
        prompt += "\n/no_think"
    return prompt


def _trim_history(
    history: list[dict[str, str]], history_len: int, max_chars: int
) -> list[dict[str, str]]:
    if history_len <= 0 or not history:
        return []
    trimmed: list[dict[str, str]] = []
    for msg in history[-history_len * 2 :]:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        content = str(msg.get("content") or "")[:max_chars]
        if role in ("user", "assistant") and content:
            trimmed.append({"role": role, "content": content})
    return trimmed


def build_messages(
    config: dict[str, Any],
    knowledge: dict[str, Any],
    question: str,
    history: list[dict[str, str]] | None = None,
    global_knowledge: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Build Ollama chat messages: system prompt + capped short history + new question."""
    history_len = max(0, int(config.get("history_length", 0) or 0))
    history_max = max(40, int(config.get("history_max_chars", 280) or 280))
    recent = _trim_history(history or [], history_len, history_max)
    recent_user_text = " ".join(
        msg.get("content", "") for msg in recent if msg.get("role") == "user"
    )
    query = f"{recent_user_text} {question}".strip()
    system_prompt = build_system_prompt(config, knowledge, query, global_knowledge)
    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    messages.extend(recent)
    messages.append({"role": "user", "content": question})
    return messages


def initial_prompt_for_stt(
    knowledge: dict[str, Any],
    global_knowledge: dict[str, Any] | None = None,
) -> str:
    """Vocabulary hint for faster-whisper so school and topic terms are recognized."""
    words: list[str] = []

    def add(value: Any) -> None:
        text = _clean_field(value)
        if text and text not in words:
            words.append(text)

    add("SMK Nurul Jadid")
    add("SMKNJ")
    add("Pondok Pesantren Nurul Jadid")
    add("Paiton")
    add("Probolinggo")
    add("program keahlian")
    add("Expo Pendidikan dan Bazar UMKM 2027")
    add("Haul Masyayikh")
    add("Harlah ke-78")
    if global_knowledge:
        if isinstance(global_knowledge, dict):
            entries = global_knowledge.get("entries") or []
        elif isinstance(global_knowledge, list):
            entries = global_knowledge
        else:
            entries = []
        for entry in entries[:6]:
            if isinstance(entry, dict):
                add(entry.get("title"))
    for entry in (knowledge.get("online_entries") or [])[:4]:
        if isinstance(entry, dict):
            add(entry.get("title"))
    for program in knowledge.get("programs") or []:
        if isinstance(program, dict):
            add(program.get("name"))
            add(program.get("code"))
    identity = _as_dict(knowledge.get("identity"))
    add(identity.get("whatsapp"))
    hint = "SMK Nurul Jadid. " + ", ".join(words)
    return hint[:600]


def get_voice_sample_rate(voice_path: str) -> int:
    """Read Piper's sample rate from the voice's .json sidecar."""
    try:
        with open(voice_path + ".json", "r", encoding="utf-8") as handle:
            meta = json.load(handle)
        return int(meta.get("audio", {}).get("sample_rate", 22050))
    except Exception:
        return 22050


def strip_think_tags(text: str) -> str:
    """Remove any leaked reasoning blocks from an LLM response."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S | re.I)
    text = re.sub(r"<think>.*\Z", "", text, flags=re.S | re.I)
    return re.sub(r"</?think>", "", text, flags=re.I)

def clean_for_speech(text: str) -> str:
    """Normalize text so Piper reads it naturally."""
    if not text:
        return ""
    text = strip_think_tags(text)
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = text.replace("`", "'").replace("**", "").replace("__", "")
    text = _EMOJI_RE.sub("", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\([^)]*\)", "", text)
    text = re.sub(r"[*_#>|~^]", "", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = text.strip(" -–—")
    return text


def clean_for_display(text: str) -> str:
    """Normalize a full answer for on-screen subtitles."""
    if not text:
        return ""
    text = strip_think_tags(text)
    text = text.replace("**", "").replace("__", "").replace("`", "")
    text = _EMOJI_RE.sub("", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^\s*[-*•]\s+", "", text, flags=re.M)
    text = text.replace("\r", " ").replace("\n", " ")
    text = re.sub(r"[*_#>|~^]", "", text)
    return _SPACE_RE.sub(" ", text).strip()


def sanitize_stream_token(token: str) -> str:
    """Keep spacing in streamed tokens while removing markdown/emoji noise."""
    if not token:
        return ""
    token = _EMOJI_RE.sub("", token)
    token = token.replace("**", "").replace("__", "").replace("`", "")
    token = re.sub(r"[*_#>|~^]", "", token)
    token = token.replace("\r", " ").replace("\n", " ")
    return token


def extract_sentence(buffer: str, force: bool = False) -> tuple[str | None, str]:
    """Pop the first complete sentence from a streaming buffer.

    Returns (sentence, remainder). When force is True, the remaining text is
    flushed as a sentence even without terminal punctuation.
    """
    if not buffer:
        return None, ""
    n = len(buffer)
    for i, ch in enumerate(buffer):
        if ch not in ".!?…\n":
            continue
        j = i
        while j + 1 < n and buffer[j + 1] in ".!?…":
            j += 1
        if ch == "\n":
            sentence = buffer[:i].strip()
            rest = buffer[i + 1 :]
            if sentence:
                return sentence, rest.lstrip()
            buffer = buffer[i + 1 :]
            return extract_sentence(buffer, force=force)
        # A period inside a decimal or abbreviation is not a boundary.
        if ch == ".":
            prev_char = buffer[i - 1] if i > 0 else ""
            next_char = buffer[j + 1] if j + 1 < n else ""
            if prev_char.isdigit() and (next_char.isdigit() or not next_char):
                if next_char.isdigit():
                    continue
            if j == i:
                match = re.search(r"([A-Za-z]+)$", buffer[:i])
                if match and match.group(1).lower() in ABBREVIATIONS:
                    continue
        # Need whitespace after the punctuation, or force at end of stream.
        if j + 1 < n:
            if not buffer[j + 1].isspace():
                continue
            sentence = buffer[: j + 1].strip()
            rest = buffer[j + 1 :].lstrip()
            if sentence:
                return sentence, rest
        elif force:
            sentence = buffer[: j + 1].strip()
            if sentence:
                return sentence, ""
    if force:
        remainder = buffer.strip()
        return (remainder, "") if remainder else (None, "")
    if n > 220:
        cut = buffer.rfind(" ", 0, 190)
        if cut > 0:
            return buffer[:cut].strip(), buffer[cut + 1 :].lstrip()
    return None, buffer


def split_sentences(text: str) -> list[str]:
    """Split a full text into sentences using the streaming splitter."""
    sentences: list[str] = []
    buffer = text or ""
    while True:
        sentence, remainder = extract_sentence(buffer)
        if not sentence:
            buffer = remainder
            break
        sentences.append(sentence)
        buffer = remainder
    tail, _ = extract_sentence(buffer, force=True)
    if tail:
        sentences.append(tail)
    return [s for s in sentences if s.strip()]

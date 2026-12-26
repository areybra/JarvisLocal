"""Unit tests for configuration, knowledge retrieval, prompt building, and text helpers."""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from utils import (  # noqa: E402
    build_messages,
    build_system_prompt,
    clean_for_display,
    clean_for_speech,
    extract_sentence,
    initial_prompt_for_stt,
    load_config,
    load_global_knowledge,
    load_knowledge,
    match_faq,
    question_cache_key,
    retrieve_context,
    retrieve_global_context,
    sanitize_stream_token,
    split_sentences,
    strip_think_tags,
)


SAMPLE_GLOBAL = {
    "name": "Pengetahuan Umum Global",
    "entries": [
        {
            "title": "Ibu Kota Prancis",
            "text": "Ibu kota Prancis adalah Paris, kota yang dikenal dengan Menara Eiffel.",
            "keywords": "prancis, paris, eropa",
            "source": "uji",
        },
        {
            "title": "Fotosintesis",
            "text": "Fotosintesis adalah proses tumbuhan mengubah cahaya matahari menjadi energi kimia.",
            "keywords": "biologi, tumbuhan",
            "source": "uji",
        },
    ],
}


class UtilsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = load_config(os.path.join(ROOT, "config.json"))
        cls.knowledge = load_knowledge(os.path.join(ROOT, "knowledge.json"))
        cls.global_knowledge = load_global_knowledge(
            os.path.join(ROOT, "global_knowledge", "global_knowledge.json")
        )

    def test_config_defaults(self) -> None:
        self.assertEqual(self.config["model_name"], "gemma3:4b")
        self.assertEqual(self.config["piper_length_scale"], 1.05)
        self.assertEqual(self.config["stt_compute_type"], "int8")
        self.assertEqual(self.config["voice"], "voices/id_ID-news_tts-medium.onnx")
        self.assertEqual(self.config["knowledge_file"], "knowledge.json")
        self.assertEqual(
            self.config["global_knowledge_file"],
            "global_knowledge/global_knowledge.json",
        )
        self.assertEqual(self.config["history_length"], 1)
        self.assertEqual(self.config["history_max_chars"], 280)
        self.assertEqual(self.config["max_response_tokens"], 60)
        self.assertEqual(self.config["kb_max_chars"], 420)
        self.assertEqual(self.config["global_kb_max_chars"], 250)
        self.assertEqual(self.config["stt_beam_size"], 1)
        self.assertEqual(self.config["stt_cpu_threads"], 6)
        self.assertTrue(self.config["faq_cache_enabled"])
        self.assertTrue(self.config["answer_cache_enabled"])
        self.assertEqual(self.config["answer_cache_entries"], 64)
        self.assertEqual(self.config["answer_cache_ttl_s"], 3600)

    def test_retrieval_finds_programs(self) -> None:
        context = retrieve_context(
            self.knowledge, "Apa saja program keahlian di SMK Nurul Jadid?"
        )
        self.assertIn("Rekayasa Perangkat Lunak", context)
        self.assertIn("Agribisnis Pengolahan Hasil Perikanan", context)
        self.assertLessEqual(len(context), self.config["kb_max_chars"])

    def test_retrieval_handles_stt_variant(self) -> None:
        context = retrieve_context(
            self.knowledge, "Apa saja program kalian di SMKN Nurul Jadid?"
        )
        self.assertIn("Rekayasa Perangkat Lunak", context)
        self.assertIn("Agribisnis Pengolahan Hasil Perikanan", context)

    def test_retrieval_finds_schedule_facility_and_headmaster(self) -> None:
        schedule = retrieve_context(
            self.knowledge, "Kapan Expo Pendidikan dan Bazar UMKM 2027 dilaksanakan?"
        )
        self.assertIn("1 sampai 4 Januari 2027", schedule)
        self.assertIn("Haul Masyayikh", schedule)
        facility = retrieve_context(self.knowledge, "Apa saja peralatan laboratorium TKJ?")
        self.assertIn("MikroTik", facility)
        headmaster = retrieve_context(self.knowledge, "Siapa kepala sekolah SMK Nurul Jadid?")
        self.assertIn("Ahmad Iqbal Yuliansyah", headmaster)

    def test_system_prompt_has_persona_guardrails_and_kb(self) -> None:
        prompt = build_system_prompt(
            self.config,
            self.knowledge,
            "Apa saja program keahlian di SMK Nurul Jadid?",
        )
        self.assertIn("J.A.R.V.I.S.", prompt)
        self.assertIn("Bahasa Indonesia", prompt)
        self.assertIn("SMK Nurul Jadid", prompt)
        self.assertIn("Rekayasa Perangkat Lunak", prompt)
        self.assertNotIn("{knowledge_name}", prompt)
        self.assertNotIn("{knowledge_info}", prompt)

    def test_prompts_are_compact_with_guardrails(self) -> None:
        local = build_system_prompt(
            self.config,
            self.knowledge,
            "Apa saja program keahlian di SMK Nurul Jadid?",
        )
        global_prompt = build_system_prompt(
            self.config,
            self.knowledge,
            "Apa ibu kota Prancis?",
            SAMPLE_GLOBAL,
        )
        self.assertLessEqual(len(self.config["system_prompt"]), 900)
        self.assertLessEqual(len(self.config["global_system_prompt"]), 700)
        self.assertLessEqual(len(local), 1300)
        self.assertLessEqual(len(global_prompt), 850)
        self.assertIn("12 kata", local)
        self.assertIn("jangan pernah mengaitkan topik umum", local.lower())
        self.assertIn("jangan pernah mengaitkan topik umum", global_prompt.lower())

    def test_global_question_uses_global_knowledge_without_local_profile(self) -> None:
        prompt = build_system_prompt(
            self.config,
            self.knowledge,
            "Apa ibu kota Prancis?",
            SAMPLE_GLOBAL,
        )
        self.assertIn("Pengetahuan umum global:", prompt)
        self.assertIn("Paris", prompt)
        self.assertNotIn("Profil SMK Nurul Jadid", prompt)
        self.assertNotIn("Informasi booth dan SMK", prompt)
        self.assertIn("Jangan pernah mengaitkan topik umum dengan SMK Nurul Jadid", prompt)

    def test_local_question_does_not_include_unrelated_global_entry(self) -> None:
        prompt = build_system_prompt(
            self.config,
            self.knowledge,
            "Apa saja program keahlian di SMK Nurul Jadid?",
            SAMPLE_GLOBAL,
        )
        self.assertIn("Rekayasa Perangkat Lunak", prompt)
        self.assertNotIn("Paris", prompt)

    def test_local_question_skips_global_block_with_expanded_index(self) -> None:
        prompt = build_system_prompt(
            self.config,
            self.knowledge,
            "Apa saja program keahlian di SMK Nurul Jadid?",
            self.global_knowledge,
        )
        self.assertIn("Rekayasa Perangkat Lunak", prompt)
        self.assertNotIn("Pengetahuan umum global yang relevan", prompt)
        self.assertNotIn("Pengetahuan umum - Komputer", prompt)

    def test_global_question_uses_expanded_index_without_local_profile(self) -> None:
        prompt = build_system_prompt(
            self.config,
            self.knowledge,
            "Apa ibu kota negara Jepang?",
            self.global_knowledge,
        )
        self.assertIn("Pengetahuan umum global:", prompt)
        self.assertIn("Tokyo", prompt)
        self.assertNotIn("Profil SMK Nurul Jadid", prompt)

    def test_global_retrieval_is_separate_from_local(self) -> None:
        global_text = retrieve_global_context(
            SAMPLE_GLOBAL, "Jelaskan proses fotosintesis."
        )
        self.assertIn("Fotosintesis", global_text)
        self.assertNotIn("SMK", global_text)
        mangled = retrieve_global_context(SAMPLE_GLOBAL, "Apai Bukota Pantis.")
        self.assertIn("Paris", mangled)

    def test_expanded_global_index_ranks_specific_entries(self) -> None:
        ww2 = retrieve_global_context(
            self.global_knowledge, "Kapan Perang Dunia II berakhir?", max_chunks=1
        )
        self.assertIn("Perang Dunia II", ww2)
        self.assertNotIn("Perang Dunia I.", ww2)
        security = retrieve_global_context(
            self.global_knowledge,
            "Apa itu NIST Cybersecurity Framework?",
            max_chunks=1,
        )
        self.assertIn("Keamanan siber", security)
        cpu = retrieve_global_context(
            self.global_knowledge, "Apa fungsi CPU?", max_chunks=1
        )
        self.assertIn("Komputer", cpu)

    def test_global_retrieval_returns_empty_for_unknown_topic(self) -> None:
        self.assertEqual(
            retrieve_global_context(
                self.global_knowledge, "Apa makanan utama panda?", max_chunks=1
            ),
            "",
        )

    def test_out_of_scope_question_does_not_inject_local_profile(self) -> None:
        prompt = build_system_prompt(
            self.config, self.knowledge, "Apa itu teori relativitas?"
        )
        self.assertNotIn("Profil SMK Nurul Jadid", prompt)
        self.assertNotIn("Informasi booth dan SMK", prompt)
        self.assertIn("Pengetahuan umum global:", prompt)
        self.assertIn("Jangan pernah mengaitkan topik umum dengan SMK Nurul Jadid", prompt)

    def test_faq_intent_prefers_costs_over_programs(self) -> None:
        context = retrieve_context(self.knowledge, "Berapa SPP di SMK Nurul Jadid?")
        self.assertIn("biaya", context.lower())
        self.assertNotIn("enam program keahlian: Rekayasa", context)

    def test_global_knowledge_disabled_by_config(self) -> None:
        cfg = dict(self.config, global_knowledge_enabled=False)
        prompt = build_system_prompt(cfg, self.knowledge, "Apa ibu kota Prancis?", SAMPLE_GLOBAL)
        self.assertNotIn("Paris", prompt)
        self.assertNotIn("Profil SMK Nurul Jadid", prompt)
        self.assertIn("tidak ada entri pengetahuan umum global", prompt)

    def test_build_messages_caps_history_and_uses_followup_context(self) -> None:
        history = [
            {"role": "user", "content": "Apa itu program Rekayasa Perangkat Lunak?"},
            {"role": "assistant", "content": "RPL adalah program pengembangan perangkat lunak."},
            {"role": "user", "content": "old question"},
            {"role": "assistant", "content": "old answer"},
        ]
        cfg = dict(self.config, history_length=2)
        messages = build_messages(
            cfg, self.knowledge, "Apa saja prospek kariernya?", history
        )
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[-1], {"role": "user", "content": "Apa saja prospek kariernya?"})
        self.assertLessEqual(len(messages), 1 + 2 * 2 + 1)
        self.assertIn("Rekayasa Perangkat Lunak", messages[0]["content"])
        self.assertIn("Prospek karier", messages[0]["content"])

    def test_build_messages_defaults_to_one_short_history_turn(self) -> None:
        history = [
            {"role": "user", "content": "Apa itu Rekayasa Perangkat Lunak?"},
            {"role": "assistant", "content": "A" * 600},
            {"role": "user", "content": "Apa itu Teknik Komputer dan Jaringan?"},
            {"role": "assistant", "content": "B" * 600},
        ]
        messages = build_messages(self.config, self.knowledge, "Apa contohnya?", history)
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "user"])
        self.assertEqual(messages[1]["content"], "Apa itu Teknik Komputer dan Jaringan?")
        self.assertEqual(len(messages[2]["content"]), self.config["history_max_chars"])
        self.assertIn("Teknik Komputer", messages[0]["content"])
        self.assertNotIn("Rekayasa Perangkat Lunak", messages[1]["content"] + messages[2]["content"])

    def test_match_faq_exact_and_paraphrase_variants(self) -> None:
        cases = [
            ("Apa saja program keahlian di SMK Nurul Jadid?", 0),
            ("apa saja jurusan di smk nurul jadid", 0),
            ("Kapan Expo Pendidikan dan Bazar UMKM 2027 dilaksanakan?", 1),
            ("kapan expo dilaksanakan?", 1),
            ("Kapan acara Haul Masyayikh dan Harlah ke-78?", 2),
            ("Di mana lokasi SMK Nurul Jadid?", 3),
            ("dimana lokasi smk nurul jadid", 3),
            ("Bagaimana cara mendaftar atau menghubungi SMK Nurul Jadid?", 4),
            ("cara daftar smk", 4),
            ("Apa saja ekstrakurikuler di SMK Nurul Jadid?", 6),
            ("ekskul apa saja di smk?", 6),
            ("Berapa biaya pendaftaran atau biaya sekolah?", 8),
            ("berapa spp sekolah?", 8),
            ("Di mana lokasi booth SMK Nurul Jadid di Expo?", 9),
            ("lokasi booth?", 9),
        ]
        for question, expected_index in cases:
            with self.subTest(question=question):
                matched = match_faq(question, self.knowledge)
                self.assertIsNotNone(matched)
                assert matched is not None
                self.assertEqual(matched[0], expected_index)
                self.assertTrue(matched[2].strip())

    def test_match_faq_rejects_unrelated_and_general_questions(self) -> None:
        for question in (
            "Apa ibu kota Prancis?",
            "Siapa kepala sekolah SMK Nurul Jadid?",
            "Apa itu teori relativitas?",
            "Siapa presiden pertama Indonesia?",
            "Ceritakan tentang SMK Nurul Jadid.",
            "Apa itu sekolah?",
        ):
            with self.subTest(question=question):
                self.assertIsNone(match_faq(question, self.knowledge))

    def test_question_cache_key_normalizes_order_and_case(self) -> None:
        first = question_cache_key("Apa itu teori relativitas?")
        second = question_cache_key("apa teori relativitas itu")
        self.assertTrue(first)
        self.assertEqual(first, second)
        self.assertNotEqual(first, question_cache_key("Apa itu fotosintesis?"))
        self.assertEqual(question_cache_key("  "), "")

    def test_initial_prompt_for_stt_contains_school_vocabulary(self) -> None:
        hint = initial_prompt_for_stt(self.knowledge, SAMPLE_GLOBAL)
        self.assertIn("SMK Nurul Jadid", hint)
        self.assertIn("Expo Pendidikan", hint)
        self.assertIn("Rekayasa Perangkat Lunak", hint)
        self.assertIn("Ibu Kota Prancis", hint)
        self.assertLessEqual(len(hint), 600)

    def test_clean_for_speech(self) -> None:
        raw = "**SMK Nurul Jadid** (di Paiton) memiliki *enam* jurusan 😊 — lihat https://contoh.id"
        cleaned = clean_for_speech(raw)
        self.assertNotIn("*", cleaned)
        self.assertNotIn("http", cleaned)
        self.assertNotIn("(", cleaned)
        self.assertNotIn("😊", cleaned)
        self.assertIn("enam", cleaned)

    def test_clean_for_display(self) -> None:
        cleaned = clean_for_display("# Jawaban\n**SMK** ini *unggul*.")
        self.assertEqual(cleaned, "Jawaban SMK ini unggul.")

    def test_strip_think_tags(self) -> None:
        open_tag = "<" + "think" + ">"
        close_tag = "<" + "/think" + ">"
        self.assertEqual(strip_think_tags("A " + open_tag + "reasoning" + close_tag + " B"), "A  B")
        self.assertEqual(strip_think_tags("A " + open_tag + "cut off"), "A ")
        self.assertEqual(strip_think_tags("A " + close_tag + "B"), "A B")
        self.assertEqual(strip_think_tags(open_tag + "x" + close_tag + "ok"), "ok")

    def test_extract_sentence_streaming(self) -> None:
        buffer = "SMK Nurul Jadid "
        sentence, buffer = extract_sentence(buffer)
        self.assertIsNone(sentence)
        buffer += "memiliki enam jurusan. Jurusan itu "
        sentence, buffer = extract_sentence(buffer)
        self.assertEqual(sentence, "SMK Nurul Jadid memiliki enam jurusan.")
        self.assertEqual(buffer, "Jurusan itu ")
        sentence, buffer = extract_sentence(buffer)
        self.assertIsNone(sentence)
        sentence, buffer = extract_sentence(buffer, force=True)
        self.assertEqual(sentence, "Jurusan itu")
        self.assertEqual(buffer, "")

    def test_extract_sentence_abbreviation_and_decimal(self) -> None:
        buffer = "Dr. Ahmad menilai 3.5 dari 5. "
        sentence, buffer = extract_sentence(buffer)
        self.assertEqual(sentence, "Dr. Ahmad menilai 3.5 dari 5.")
        self.assertEqual(buffer, "")

    def test_split_sentences(self) -> None:
        self.assertEqual(
            split_sentences("Satu. Dua! Tiga?"),
            ["Satu.", "Dua!", "Tiga?"],
        )

    def test_sanitize_stream_token(self) -> None:
        self.assertEqual(sanitize_stream_token("**Halo**\n"), "Halo ")


if __name__ == "__main__":
    unittest.main()

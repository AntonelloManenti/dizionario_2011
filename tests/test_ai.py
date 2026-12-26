"""Unit tests for AI discovery, fallback chain, and stelle protection."""

import threading
import unittest

from unittest.mock import patch

from app.ai.discovery import discover_cloud_models, discover_local_environment, find_new_local_models
from app.ai.hardware import evaluate_hardware_gate, get_recommended_profile
from app.ai.prompts import (
    build_chat_system_prompt,
    build_query_reformulation_prompts,
    build_text_to_sql_prompts,
    parse_and_sanitize_ai_proposals,
)
from app.ai.providers import ProviderError, call_single_provider_meta, call_with_fallback, resolve_role_provider_id
from app.db import get_schema_for_text_to_sql


class TestAI(unittest.TestCase):
    def test_find_new_local_models_respects_known_and_ignored(self) -> None:
        discovered = [
            {"id": "local:ollama:llama3", "name": "Ollama (llama3)"},
            {"id": "local:ollama:qwen2", "name": "Ollama (qwen2)"},
            {"id": "local:ollama:mistral", "name": "Ollama (mistral)"},
        ]
        settings = {
            "providers": [{"id": "local:ollama:llama3"}],
            "ignored_local_models": ["local:ollama:qwen2"],
        }
        new_ones = find_new_local_models(discovered, settings)
        self.assertEqual([m["id"] for m in new_ones], ["local:ollama:mistral"])

    def test_call_with_fallback_switches_on_failure(self) -> None:
        settings = {
            "providers": [
                {"id": "p1", "name": "Cloud Primary", "model": "gpt-4o", "enabled": True},
                {"id": "p2", "name": "Ollama Local", "model": "llama3", "enabled": True},
            ],
            "fallback_order": ["p1", "p2"],
        }

        def fake_caller(prov, messages, system_prompt=""):
            if prov["id"] == "p1":
                raise ProviderError("Quota esaurita")
            return "Risposta dal modello locale"

        res = call_with_fallback(settings, "p1", [{"role": "user", "content": "ciao"}], caller=fake_caller)
        self.assertTrue(res["ok"])
        self.assertTrue(res["used_fallback"])
        self.assertEqual(res["used_provider_id"], "p2")
        self.assertEqual(res["fallback_from"], "Cloud Primary")

    def test_sanitize_ai_proposals_blocks_stelle_and_recensione_by_default(self) -> None:
        raw = '{"proposals": {"stelle": 2.0, "anno": 1963, "recensione": "Nuovo testo"}}'
        film = {"anno": 1962, "stelle": 4.0, "recensione": "Originale"}
        out = parse_and_sanitize_ai_proposals(raw, film, check_ocr_typos=False)
        self.assertEqual(out["proposals"], {"anno": 1963})

        out_ocr = parse_and_sanitize_ai_proposals(raw, film, check_ocr_typos=True)
        self.assertIn("recensione", out_ocr["proposals"])
        self.assertNotIn("stelle", out_ocr["proposals"])

    def test_cancel_event_stops_without_fallback(self) -> None:
        settings = {
            "providers": [
                {"id": "p1", "name": "Primary", "model": "m1", "enabled": True},
                {"id": "p2", "name": "Fallback", "model": "m2", "enabled": True},
            ],
            "fallback_order": ["p1", "p2"],
        }
        cancel_ev = threading.Event()
        calls = []

        def fake_caller(prov, messages, system_prompt=""):
            calls.append(prov["id"])
            cancel_ev.set()
            raise ProviderError("Aborted")

        res = call_with_fallback(
            settings, "p1", [{"role": "user", "content": "ciao"}], caller=fake_caller, cancel_event=cancel_ev
        )
        self.assertFalse(res["ok"])
        self.assertTrue(res["cancelled"])
        self.assertEqual(calls, ["p1"])  # Must NOT fall back to p2

    def test_build_chat_system_prompt_includes_three_sources(self) -> None:
        prompt = build_chat_system_prompt(
            db_matches=[{"id": 1, "titolo_it": "Taxi Driver", "stelle": 4.0}],
            tmdb_context={"items": [{"titolo_it": "Killers of the Flower Moon", "tmdb_vote": 7.5}]},
            web_search_enabled=True,
        )
        self.assertIn("[Mereghetti]", prompt)
        self.assertIn("[TMDB]", prompt)
        self.assertIn("[Web]", prompt)
        self.assertIn("Killers of the Flower Moon", prompt)

    def test_gemini_google_search_grounding_payload_and_sources(self) -> None:
        captured: dict = {}

        def fake_post(url: str, payload: dict, headers: dict, timeout: float = 45.0) -> dict:
            captured["url"] = url
            captured["payload"] = payload
            return {
                "candidates": [
                    {
                        "content": {"parts": [{"text": "Risposta [Web]"}]},
                        "groundingMetadata": {
                            "groundingChunks": [
                                {"web": {"uri": "https://example.com/news", "title": "Notizia"}}
                            ]
                        },
                    }
                ]
            }

        prov = {"engine": "gemini", "model": "gemini-2.5-flash", "api_key": "k"}
        with patch("app.ai.providers._post_json", side_effect=fake_post):
            res = call_single_provider_meta(
                prov, [{"role": "user", "content": "ultime uscite"}], enable_web_search=True
            )
        self.assertEqual(captured["payload"]["tools"], [{"google_search": {}}])
        self.assertEqual(res["web_sources"], [{"title": "Notizia", "url": "https://example.com/news"}])

    def test_discover_cloud_models_gemini_ranks_hydrogen_and_flash(self) -> None:
        fake_payload = {
            "models": [
                {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]},
                {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-4-hydrogen", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-4-tts", "supportedGenerationMethods": ["generateContent"]},
            ]
        }

        class FakeResp:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self):
                import json
                return json.dumps(fake_payload).encode("utf-8")

        with patch("urllib.request.urlopen", return_value=FakeResp()):
            res = discover_cloud_models("gemini", "fake-gemini-key")

        self.assertTrue(res["ok"])
        self.assertEqual(res["models"][0], "gemini-4-hydrogen")
        self.assertEqual(res["models"][1], "gemini-3.8-flash")
        self.assertNotIn("gemini-embedding-001", res["models"])
        self.assertNotIn("gemini-4-tts", res["models"])

    def test_hardware_gate_and_profiles(self) -> None:
        low_hw = {"total_ram_gb": 4.0, "available_ram_gb": 1.0, "cpu_cores": 2, "is_apple_silicon": False, "is_windows": True}
        low_gate = evaluate_hardware_gate(low_hw)
        self.assertFalse(low_gate["passed"])

        win_hw = {"total_ram_gb": 8.0, "available_ram_gb": 4.0, "cpu_cores": 4, "is_apple_silicon": False, "is_windows": True}
        win_gate = evaluate_hardware_gate(win_hw)
        self.assertTrue(win_gate["passed"])
        win_rec = get_recommended_profile(win_hw, win_gate)
        self.assertEqual(win_rec["sql_primary"]["ollama_tag"], "qwen2.5-coder:3b")
        self.assertEqual(win_rec["constraints"]["context_length"], 2048)
        self.assertTrue(win_rec["constraints"]["compact_schema"])

        mac_hw = {"total_ram_gb": 16.0, "available_ram_gb": 10.0, "cpu_cores": 10, "is_apple_silicon": True, "is_windows": False}
        mac_gate = evaluate_hardware_gate(mac_hw)
        mac_rec = get_recommended_profile(mac_hw, mac_gate)
        self.assertEqual(mac_rec["sql_primary"]["ollama_tag"], "qwen2.5-coder:14b")

    def test_discover_local_environment_deduplicates_and_supports_colibri(self) -> None:
        def fake_fetch(url: str, timeout: float = 1.5) -> dict:
            if "11434" in url:
                return {"models": [{"name": "qwen2.5-coder:3b"}, {"name": "qwen2.5-coder:3b"}]}
            if "1234" in url:
                return {"data": [{"id": "llama-3.2-3b"}]}
            if "8000" in url:
                return {"data": [{"id": "colibri-sql"}]}
            return {}

        with patch("app.ai.discovery._fetch_json", side_effect=fake_fetch), patch(
            "app.ai.discovery.list_standalone_gguf_models", return_value=[]
        ):
            env = discover_local_environment(settings={"local_engines": {"colibri_url": "http://127.0.0.1:8000"}})
        ids = [m["id"] for m in env["models"]]
        self.assertEqual(len(ids), 3)
        self.assertIn("local:ollama:qwen2.5-coder:3b", ids)
        self.assertIn("local:colibri:colibri-sql", ids)

    def test_role_provider_resolution_and_prompts(self) -> None:
        settings = {
            "providers": [
                {"id": "p_sql", "role": "sql", "enabled": True},
                {"id": "p_txt", "role": "text", "enabled": True},
            ],
            "sql_provider_id": "p_sql",
            "text_provider_id": "p_txt",
        }
        self.assertEqual(resolve_role_provider_id(settings, "sql"), "p_sql")
        self.assertEqual(resolve_role_provider_id(settings, "text"), "p_txt")

        from pathlib import Path
        schema = get_schema_for_text_to_sql(Path("nonexistent.db"), compact=True)
        self.assertIn("CREATE TABLE films", schema)
        sys_p, usr_p = build_text_to_sql_prompts("film di Kubrick", schema)
        self.assertIn("Sei un esperto DBA", sys_p)
        self.assertIn("CREATE TABLE films", usr_p)
        ref_sys, _ = build_query_reformulation_prompts("film di Kubrick", schema)
        self.assertIn("Riformula", ref_sys)

    def test_per_role_enablement_is_independent(self) -> None:
        from app.ai.providers import is_provider_enabled_for_role, resolve_role_provider_id

        settings = {
            "providers": [
                {"id": "p_llama", "role": "both", "enabled": True, "enabled_sql": False, "enabled_text": True},
                {"id": "p_coder", "role": "both", "enabled": True, "enabled_sql": True, "enabled_text": False},
            ],
            "sql_provider_id": "",
            "text_provider_id": "",
        }
        self.assertFalse(is_provider_enabled_for_role(settings["providers"][0], "sql"))
        self.assertTrue(is_provider_enabled_for_role(settings["providers"][0], "text"))
        self.assertEqual(resolve_role_provider_id(settings, "sql"), "p_coder")
        self.assertEqual(resolve_role_provider_id(settings, "text"), "p_llama")

    def test_unload_all_ollama_models(self) -> None:
        from app.ai.standalone import unload_all_ollama_models

        with (
            patch("app.ai.standalone.list_running_ollama_models", return_value=[{"name": "llama3.2:3b", "size_gb": 2.0}]),
            patch("app.ai.standalone.unload_ollama_model", return_value={"ok": True, "model": "llama3.2:3b"}) as mock_unload,
        ):
            res = unload_all_ollama_models()
        self.assertTrue(res["ok"])
        self.assertEqual(res["unloaded"], ["llama3.2:3b"])
        mock_unload.assert_called_once_with("llama3.2:3b", base_url="http://127.0.0.1:11434")

    def test_recommended_profile_includes_fits_hardware_on_primaries(self) -> None:
        hw = {"total_ram_gb": 8.0, "is_apple_silicon": False, "is_windows": True}
        gate = {"passed": True}
        rec = get_recommended_profile(hw, gate)
        for key in ("sql_primary", "sql_alternative", "text_primary", "text_alternative"):
            self.assertIsNotNone(rec[key])
            self.assertTrue(rec[key]["fits_hardware"], f"{key} should have fits_hardware=True")

    def test_download_cancellation_for_ollama_and_gguf(self) -> None:
        from app.ai.standalone import DownloadCancelledError, download_gguf_model, pull_ollama_model

        cancel_ev = threading.Event()
        cancel_ev.set()
        res = pull_ollama_model("qwen2.5-coder:1.5b", cancel_event=cancel_ev)
        self.assertFalse(res["ok"])
        self.assertTrue(res.get("cancelled"))

        with self.assertRaises(DownloadCancelledError):
            download_gguf_model("https://example.invalid/model.gguf", "model.gguf", cancel_event=cancel_ev)

    def test_load_ollama_model_calls_generate_with_keep_alive(self) -> None:
        from app.ai.standalone import load_ollama_model

        captured: dict = {}

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"done":true}'

        def fake_urlopen(req, timeout=0, context=None):
            captured["url"] = req.full_url
            captured["body"] = req.data.decode("utf-8")
            return FakeResp()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            res = load_ollama_model("qwen2.5-coder:3b")
        self.assertTrue(res["ok"])
        self.assertEqual(captured["url"], "http://127.0.0.1:11434/api/generate")
        self.assertIn('"keep_alive": "10m"', captured["body"])

    def test_two_step_plain_italian_prompts(self) -> None:
        from app.ai.prompts import build_text_operation_plan_prompts

        ref_sys, _ = build_query_reformulation_prompts("durata minima e massima", "CREATE TABLE films (durata_min INT);")
        self.assertIn("NON usare MAI sintassi o parole SQL", ref_sys)

        plan_sys, plan_usr = build_text_operation_plan_prompts("confronta i film", 5, [{"titolo_it": "Gozu", "anno": 2003}])
        self.assertIn("1-2 frasi semplici e naturali", plan_sys)
        self.assertIn("5 elementi", plan_usr)
        self.assertIn("Gozu", plan_usr)

    def test_orchestrator_prompts_parser_and_answer_sanitizer(self) -> None:
        from app.ai.prompts import (
            build_orchestrator_prompts,
            parse_orchestrator_response,
            sanitize_ai_answer_text,
        )
        from app.main import _compute_numeric_metrics

        sys_p, usr_p = build_orchestrator_prompts("differenza durata?", ["Mereghetti 2011", "TMDB"])
        self.assertIn("Mereghetti 2011, TMDB", sys_p)
        self.assertNotIn("OMDb", sys_p)
        self.assertIn("differenza durata?", usr_p)

        clarify = parse_orchestrator_response('{"stato": "chiarimento", "domanda_utente": "Quale regista?"}', "x")
        self.assertEqual(clarify["stato"], "chiarimento")
        self.assertEqual(clarify["domanda_utente"], "Quale regista?")

        placeholder_res = parse_orchestrator_response(
            '{"stato": "chiarimento", "domanda_utente": "domanda sintetica e chiara per chiedere conferma"}', "ciao"
        )
        self.assertEqual(placeholder_res["stato"], "chiarimento")
        self.assertEqual(placeholder_res["domanda_utente"], "Ciao! Cosa vorresti cercare o chiedere sui film?")

        ok_res = parse_orchestrator_response(
            '```json\n{"stato": "ok", "sorgenti": ["mereghetti"], "istruzioni_sql": "estrai titolo e durata", "richiede_calcolo": true, "cerca_web_se_manca": false}\n```',
            "x",
        )
        self.assertEqual(ok_res["stato"], "ok")
        self.assertTrue(ok_res["richiede_calcolo"])

        self.assertEqual(sanitize_ai_answer_text("Risposta utente: Il film più lungo è Gozu."), "Il film più lungo è Gozu.")
        self.assertEqual(sanitize_ai_answer_text("**Ecco la risposta:** Testo"), "Testo")

        metrics = _compute_numeric_metrics([{"durata_min": 60}, {"durata_min": 180}])
        self.assertEqual(metrics["durata_min"]["differenza"], 120)

    def test_check_free_disk_space(self) -> None:
        from pathlib import Path
        from app.ai.standalone import check_free_disk_space

        ok, free_gb = check_free_disk_space(0.01, target_dir=Path("."))
        self.assertTrue(ok)
        self.assertGreater(free_gb, 0.0)

    def test_deterministic_superlative_word_and_title_queries(self) -> None:
        import sqlite3
        import tempfile
        from pathlib import Path
        from app.main import _try_deterministic_superlative_query

        with tempfile.TemporaryDirectory() as td:
            db_p = Path(td) / "test.db"
            conn = sqlite3.connect(str(db_p))
            conn.execute(
                "CREATE TABLE films (id INTEGER PRIMARY KEY, titolo_it TEXT, titolo_orig TEXT, anno INTEGER, regista TEXT, recensione TEXT)"
            )
            conn.execute(
                "INSERT INTO films (titolo_it, titolo_orig, anno, regista, recensione) VALUES (?, ?, ?, ?, ?)",
                ("Gozu", "Gozu", 2003, "Takashi Miike", "Film surrealista straordinariamente inquietante."),
            )
            conn.execute(
                "INSERT INTO films (titolo_it, titolo_orig, anno, regista, recensione) VALUES (?, ?, ?, ?, ?)",
                ("Un titolo molto lungo davvero incredibile", "Long", 2000, "Regista", "Breve."),
            )
            conn.commit()
            conn.close()

            w_res = _try_deterministic_superlative_query(db_p, "cerca la recensione con la parola più lunga")
            self.assertIsNotNone(w_res)
            self.assertEqual(w_res["rows"][0]["parola_trovata"], "straordinariamente")
            self.assertEqual(w_res["rows"][0]["titolo_it"], "Gozu")

            t_res = _try_deterministic_superlative_query(db_p, "e il titolo più lungo?")
            self.assertIsNotNone(t_res)
            self.assertEqual(t_res["rows"][0]["titolo_it"], "Un titolo molto lungo davvero incredibile")

    def test_rewriter_sql_guardrail_and_relevant_external_hits(self) -> None:
        from app.ai.prompts import (
            build_orchestrator_prompts,
            contains_sql_keywords,
            parse_orchestrator_response,
            sanitize_rewritten_question,
        )
        from app.main import _has_relevant_external_hits

        sys_p, _ = build_orchestrator_prompts("i 10 migliori film koreani del 2009", ["Mereghetti 2011"])
        self.assertIn("i 10 migliori film koreani del 2009", sys_p)
        self.assertIn("Elenca i 10 film del 2009 con paese di produzione Corea", sys_p)

        leaked_sql = "SELECT titolo, anno FROM film WHERE paese LIKE '%Corea%' AND anno = 2009 LIMIT 10"
        self.assertTrue(contains_sql_keywords(leaked_sql))
        self.assertEqual(
            sanitize_rewritten_question(leaked_sql, "i 10 migliori film koreani del 2009"),
            "i 10 migliori film koreani del 2009",
        )
        parsed = parse_orchestrator_response(
            f'{{"stato": "ok", "sorgenti": ["mereghetti"], "istruzioni_sql": "{leaked_sql}"}}',
            "i 10 migliori film koreani del 2009",
        )
        self.assertEqual(parsed["istruzioni_sql"], "i 10 migliori film koreani del 2009")

        clean_it = "Elenca i 10 film del 2009 con paese di produzione Corea, ordinati per valutazione decrescente."
        self.assertFalse(contains_sql_keywords(clean_it))
        self.assertEqual(sanitize_rewritten_question(clean_it, "fallback"), clean_it)

        off_topic_ext = {
            "tmdb_items": [],
            "omdb_items": [],
            "wiki_items": [],
            "web_results": [
                {"title": "Kramer contro Kramer", "snippet": "Film drammatico del 1979."},
                {"title": "Oasis", "snippet": "Gruppo musicale britannico."},
                {"title": "KPop Demon Hunters", "snippet": "Film d'animazione musicale del 2025."},
            ],
        }
        self.assertFalse(_has_relevant_external_hits(off_topic_ext, "i 10 migliori film koreani del 2009"))

        on_topic_ext = {
            "tmdb_items": [],
            "omdb_items": [],
            "wiki_items": [],
            "web_results": [
                {"title": "Madre (2009)", "snippet": "Film sudcoreano del 2009 diretto da Bong Joon-ho."},
            ],
        }
        self.assertTrue(_has_relevant_external_hits(on_topic_ext, "Elenca i 10 film del 2009 con paese di produzione Corea"))

    def test_engine_three_states_listening_stopped_missing(self) -> None:
        import urllib.error
        from app.ai.discovery import detect_engine_installation

        # 1) All missing (no binary, no app, no model dir, HTTP unreachable)
        with (
            patch("app.ai.discovery._fetch_json", side_effect=urllib.error.URLError("refused")),
            patch("app.ai.discovery.detect_engine_installation", return_value={"installed": False, "bin_path": "", "app_path": "", "model_dirs": []}),
            patch("app.ai.discovery.find_llama_cpp_binary", return_value=None),
            patch("app.ai.discovery.list_standalone_gguf_models", return_value=[]),
        ):
            env_missing = discover_local_environment()
        by_id_missing = {e["id"]: e for e in env_missing["engines"]}
        self.assertEqual(by_id_missing["ollama"]["state"], "missing")
        self.assertEqual(by_id_missing["lmstudio"]["state"], "missing")

        # 2) LM Studio installed but stopped (e.g. Mac .app present, port 1234 closed), Ollama missing
        def fake_install_stopped(engine_id: str, bin_names=()):
            if engine_id == "lmstudio":
                return {"installed": True, "bin_path": "", "app_path": "/Applications/LM Studio.app", "model_dirs": []}
            return {"installed": False, "bin_path": "", "app_path": "", "model_dirs": []}

        with (
            patch("app.ai.discovery._fetch_json", side_effect=urllib.error.URLError("refused")),
            patch("app.ai.discovery.detect_engine_installation", side_effect=fake_install_stopped),
            patch("app.ai.discovery.find_llama_cpp_binary", return_value=None),
            patch("app.ai.discovery.list_standalone_gguf_models", return_value=[]),
        ):
            env_stopped = discover_local_environment()
        by_id_stopped = {e["id"]: e for e in env_stopped["engines"]}
        self.assertEqual(by_id_stopped["lmstudio"]["state"], "stopped")
        self.assertTrue(by_id_stopped["lmstudio"]["installed"])
        self.assertFalse(by_id_stopped["lmstudio"]["reachable"])
        self.assertEqual(by_id_stopped["ollama"]["state"], "missing")

        # 3) Ollama listening
        def fake_fetch_listening(url: str, timeout: float = 0.6):
            if "11434" in url:
                return {"models": [{"name": "qwen2.5-coder:3b", "size": 2000}]}
            raise urllib.error.URLError("refused")

        with (
            patch("app.ai.discovery._fetch_json", side_effect=fake_fetch_listening),
            patch("app.ai.discovery.list_running_ollama_models", return_value=[{"name": "qwen2.5-coder:3b", "size_gb": 2.0}]),
            patch("app.ai.discovery.detect_engine_installation", return_value={"installed": False, "bin_path": "", "app_path": "", "model_dirs": []}),
            patch("app.ai.discovery.find_llama_cpp_binary", return_value=None),
            patch("app.ai.discovery.list_standalone_gguf_models", return_value=[]),
        ):
            env_listening = discover_local_environment()
        by_id_listening = {e["id"]: e for e in env_listening["engines"]}
        self.assertEqual(by_id_listening["ollama"]["state"], "listening")
        self.assertEqual(by_id_listening["ollama"]["model_count"], 1)
        self.assertTrue(env_listening["models"][0]["in_ram"])
        self.assertEqual(by_id_listening["lmstudio"]["state"], "missing")

    def test_darwin_and_win32_candidate_paths(self) -> None:
        from app.ai.discovery import _get_engine_candidate_paths, find_engine_binary

        with patch("app.ai.discovery.sys.platform", "darwin"):
            ol_bins, ol_apps, _ = _get_engine_candidate_paths("ollama")
            lm_bins, lm_apps, lm_models = _get_engine_candidate_paths("lmstudio")
        self.assertTrue(any(p.as_posix().endswith("/opt/homebrew/bin/ollama") for p in ol_bins))
        self.assertTrue(any(p.as_posix().endswith("/usr/local/bin/ollama") for p in ol_bins))
        self.assertTrue(any(p.as_posix().endswith("/Applications/Ollama.app") for p in ol_apps))
        self.assertTrue(any(p.as_posix().endswith("/Applications/LM Studio.app") for p in lm_apps))
        self.assertTrue(any(p.as_posix().endswith(".lmstudio/bin/lms") for p in lm_bins))
        self.assertTrue(any(".lmstudio/models" in p.as_posix() for p in lm_models))
        self.assertTrue(any(".cache/lm-studio/models" in p.as_posix() for p in lm_models))

        with (
            patch("app.ai.discovery.sys.platform", "win32"),
            patch.dict("os.environ", {"LOCALAPPDATA": "D:\\FakeLocal"}),
        ):
            ol_bins_w, _, _ = _get_engine_candidate_paths("ollama")
            _, lm_apps_w, lm_models_w = _get_engine_candidate_paths("lmstudio")
        self.assertTrue(any("Programs" in str(p) and "ollama.exe" in str(p) for p in ol_bins_w))
        self.assertTrue(any("Programs" in str(p) and "LM Studio" in str(p) for p in lm_apps_w))
        self.assertTrue(any(".lmstudio" in str(p) and "models" in str(p) for p in lm_models_w))

        with (
            patch("app.ai.discovery.shutil.which", return_value=None),
            patch("app.ai.discovery._get_engine_candidate_paths", return_value=([], [], [])),
        ):
            self.assertIsNone(find_engine_binary("lmstudio"))

    def test_ensure_local_engine_ready_lmstudio_stopped_no_cli(self) -> None:
        from app.ai.providers import ensure_local_engine_ready

        prov = {"kind": "local", "engine": "openai_compat", "id": "local:lmstudio:x", "name": "LM Studio", "endpoint": "http://127.0.0.1:1234", "model": "x"}
        with (
            patch("app.ai.providers._is_http_reachable", return_value=False),
            patch("app.ai.discovery.detect_engine_installation", return_value={"installed": True, "bin_path": "", "app_path": "/Applications/LM Studio.app", "model_dirs": []}),
        ):
            ok, err = ensure_local_engine_ready(prov)
        self.assertFalse(ok)
        self.assertIn("1234", err)
        self.assertIn("installato ma spento", err)

    def test_lmstudio_in_ram_from_v0_models_and_can_pull(self) -> None:
        import urllib.error

        def fake_fetch(url: str, timeout: float = 0.6):
            if "1234/v1/models" in url:
                return {"data": [{"id": "qwen2.5-coder-7b"}, {"id": "llama-3.2-3b"}]}
            if "1234/api/v0/models" in url:
                return {
                    "data": [
                        {"id": "qwen2.5-coder-7b", "state": "loaded"},
                        {"id": "llama-3.2-3b", "state": "not-loaded"},
                    ]
                }
            raise urllib.error.URLError("refused")

        def fake_install(engine_id: str, bin_names=()):
            if engine_id == "lmstudio":
                return {"installed": True, "bin_path": "/Users/test/.lmstudio/bin/lms", "app_path": "/Applications/LM Studio.app", "model_dirs": []}
            return {"installed": False, "bin_path": "", "app_path": "", "model_dirs": []}

        with (
            patch("app.ai.discovery._fetch_json", side_effect=fake_fetch),
            patch("app.ai.discovery.detect_engine_installation", side_effect=fake_install),
            patch("app.ai.discovery.find_llama_cpp_binary", return_value=None),
            patch("app.ai.discovery.list_standalone_gguf_models", return_value=[]),
        ):
            env = discover_local_environment()

        by_id = {e["id"]: e for e in env["engines"]}
        self.assertEqual(by_id["lmstudio"]["state"], "listening")
        self.assertTrue(by_id["lmstudio"]["can_pull"])
        self.assertTrue(by_id["lmstudio"]["ram_supported"])
        self.assertEqual(by_id["lmstudio"]["running_models"], ["qwen2.5-coder-7b"])
        models_by_id = {m["model"]: m for m in env["models"]}
        self.assertTrue(models_by_id["qwen2.5-coder-7b"]["in_ram"])
        self.assertFalse(models_by_id["llama-3.2-3b"]["in_ram"])

    def test_fallback_attempts_contains_error_detail(self) -> None:
        settings = {
            "providers": [
                {"id": "g1", "name": "Gemini", "model": "gemini-2.5-flash", "enabled": True},
                {"id": "o1", "name": "Ollama", "model": "qwen2.5-coder:3b", "enabled": True},
            ],
            "fallback_order": ["g1", "o1"],
        }

        def fake_caller(prov, messages, system_prompt=""):
            if prov["id"] == "g1":
                raise ProviderError("HTTP 429: quota exceeded")
            return "ok"

        res = call_with_fallback(settings, "g1", [{"role": "user", "content": "ciao"}], caller=fake_caller)
        self.assertTrue(res["ok"])
        self.assertTrue(res["used_fallback"])
        self.assertEqual(res["attempts"][0]["status"], "errore: HTTP 429: quota exceeded")
        self.assertEqual(res["attempts"][1]["status"], "ok")

    def test_engine_categories_and_hardware_compatibility(self) -> None:
        import urllib.error

        hw_cpu_8gb = {"total_ram_gb": 8.0, "gpu_name": "CPU-only (nessuna GPU dedicata rilevata)", "unified_memory": False}
        hw_mac_16gb = {"total_ram_gb": 16.0, "gpu_name": "Apple Silicon GPU (Memoria unificata)", "unified_memory": True}

        def fake_fetch(url: str, timeout: float = 0.6):
            if "11434" in url:
                return {"models": [{"name": "qwen2.5-coder:3b", "size": 2000}]}
            raise urllib.error.URLError("refused")

        with (
            patch("app.ai.discovery._fetch_json", side_effect=fake_fetch),
            patch("app.ai.discovery.list_running_ollama_models", return_value=[]),
            patch("app.ai.discovery.detect_engine_installation", return_value={"installed": False, "bin_path": "", "app_path": "", "model_dirs": []}),
            patch("app.ai.discovery.find_llama_cpp_binary", return_value=None),
            patch("app.ai.discovery.list_standalone_gguf_models", return_value=[]),
        ):
            env_win = discover_local_environment(
                settings={"providers": [{"id": "g1", "kind": "cloud", "engine": "gemini", "api_key": "k"}]},
                hardware=hw_cpu_8gb,
            )
            env_mac = discover_local_environment(hardware=hw_mac_16gb)

        by_id_win = {e["id"]: e for e in env_win["engines"]}
        for rid in ("ollama", "lmstudio", "colibri", "vllm", "koboldcpp", "llamacpp_server", "llama_cpp"):
            self.assertEqual(by_id_win[rid]["category"], "runtime")
        for hid in ("jan", "oobabooga", "localai", "gpt4all"):
            self.assertEqual(by_id_win[hid]["category"], "app_harness")
        for tid in ("tesseract", "rapidocr", "docling", "ddgs", "wikipedia_api", "trafilatura"):
            self.assertEqual(by_id_win[tid]["category"], "tool_extractor")
        for rgid in ("sqlite_fts5", "mcp_connector"):
            self.assertEqual(by_id_win[rgid]["category"], "rag_mcp")
        for cid in ("cloud:gemini", "cloud:openai", "cloud:anthropic"):
            self.assertEqual(by_id_win[cid]["category"], "cloud")
        self.assertTrue(by_id_win["cloud:gemini"]["installed"])
        self.assertFalse(by_id_win["cloud:openai"]["installed"])
        self.assertTrue(by_id_win["wikipedia_api"]["installed"])
        self.assertTrue(by_id_win["sqlite_fts5"]["installed"])
        self.assertEqual(env_win["models"][0]["category"], "model")

        self.assertEqual(by_id_win["ollama"]["hw_status"], "recommended")
        self.assertEqual(by_id_win["colibri"]["hw_status"], "not_recommended")
        self.assertFalse(by_id_win["colibri"]["hw_compatible"])
        self.assertEqual(by_id_win["vllm"]["hw_status"], "not_recommended")
        self.assertEqual(by_id_win["oobabooga"]["hw_status"], "heavy")

        by_id_mac = {e["id"]: e for e in env_mac["engines"]}
        self.assertEqual(by_id_mac["vllm"]["hw_status"], "recommended")
        self.assertTrue(by_id_mac["vllm"]["hw_compatible"])

    def test_recommended_setup_evaluates_uninstalled_compatible_models(self) -> None:
        hw = {"total_ram_gb": 8.0, "available_ram_gb": 5.0, "cpu_cores": 4, "is_apple_silicon": False, "is_windows": True}
        gate = evaluate_hardware_gate(hw)
        rec = get_recommended_profile(hw, gate)
        # Even with zero installed models, full catalog is evaluated with fits_hardware flag
        self.assertTrue(len(rec["alternatives"]) >= 5)
        fits = [m for m in rec["alternatives"] if m["fits_hardware"]]
        heavy = [m for m in rec["alternatives"] if not m["fits_hardware"]]
        self.assertTrue(any(m["id"] == "qwen2.5-coder:3b" for m in fits))
        self.assertTrue(any(m["id"] == "qwen2.5-coder:14b" for m in heavy))


if __name__ == "__main__":
    unittest.main()

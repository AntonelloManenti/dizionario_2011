"""Unit tests for AI discovery, fallback chain, and stelle protection."""

import threading
import unittest

from unittest.mock import patch

from app.ai.discovery import find_new_local_models
from app.ai.prompts import build_chat_system_prompt, parse_and_sanitize_ai_proposals
from app.ai.providers import ProviderError, call_single_provider_meta, call_with_fallback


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


if __name__ == "__main__":
    unittest.main()

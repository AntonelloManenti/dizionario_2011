"""Offline unit tests for central Source Registry, ID-first merge, and per-source timeouts."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import patch

from app.source_registry import (
    CATEGORY_META,
    VALID_CATEGORIES,
    VALID_MEDIA_TYPES,
    SourceSpec,
    list_sources,
    ordered_sources_for_field,
    register_source,
    restore_registry,
    serialize_registry_for_ui,
    snapshot_registry,
)
from app.unified_search import (
    compute_match_categories,
    reset_network_cache_for_tests,
    search_all_sources,
    unify_source_results,
)


class SourceRegistryTests(unittest.TestCase):
    def test_builtin_registry_integrity_across_media_types(self) -> None:
        self.assertEqual(len(VALID_CATEGORIES), 4)
        self.assertEqual(set(CATEGORY_META.keys()), set(VALID_CATEGORIES))

        all_specs = list_sources()
        self.assertGreaterEqual(len(all_specs), 4)
        seen_ids: set[str] = set()
        for spec in all_specs:
            self.assertTrue(spec.id)
            self.assertNotIn(spec.id, seen_ids)
            seen_ids.add(spec.id)
            self.assertTrue(spec.label)
            self.assertTrue(spec.short_label)
            self.assertIn(spec.category, VALID_CATEGORIES)
            self.assertGreater(spec.timeout_sec, 0)
            for mt in spec.media_types:
                self.assertIn(mt, VALID_MEDIA_TYPES)

        for mt in VALID_MEDIA_TYPES:
            specs = list_sources(media_type=mt)
            self.assertGreaterEqual(len(specs), 1, f"Expected at least 1 source for {mt}")

        ui_payload = serialize_registry_for_ui({"tmdb_api_key": "k"})
        self.assertEqual(set(ui_payload["categories"].keys()), set(VALID_CATEGORIES))
        self.assertIn("local", ui_payload["by_media"]["movie"])
        self.assertIn("tmdb", ui_payload["by_media"]["tv"])
        self.assertIn("tmdb", ui_payload["by_media"]["anime"])

        # Collision & validation guards
        with self.assertRaises(ValueError):
            register_source(
                SourceSpec(
                    id="local",
                    label="Dup",
                    short_label="Dup",
                    category="editorial_local",
                    media_types=("movie",),
                    role="editorial_local",
                )
            )
        with self.assertRaises(ValueError):
            SourceSpec(
                id="bad_cat",
                label="Bad",
                short_label="Bad",
                category="not_a_category",
                media_types=("movie",),
                role="primary_catalog",
            )

    def test_dynamic_mock_source_executes_merges_and_respects_supports_discover(self) -> None:
        snap = snapshot_registry()
        reset_network_cache_for_tests(online=True)
        calls: list[dict[str, object]] = []

        def _mock_handler(*, query, filters, settings, media_type, db_path, timeout):
            calls.append({"query": query, "media_type": media_type, "timeout": timeout})
            return (
                [
                    {
                        "id": "mock-99",
                        "source": "mock_db",
                        "titolo_it": "Solyaris (Edizione Mock)",
                        "anno": 1972,
                        "regista": "Andrej Tarkovskij",
                        "recensione": "Sinossi mock ad alta priorità.",
                        "poster_url": "https://example.org/mock-poster.jpg",
                        "external_ids": {"imdb_id": "tt0069293", "anilist_id": "777"},
                        "ratings": [{"label": "MockDB", "kind": "score", "display": "9.1/10"}],
                    }
                ],
                {"active": True, "count": 1},
            )

        try:
            register_source(
                SourceSpec(
                    id="mock_db",
                    label="Mock Cinema DB",
                    short_label="MockDB",
                    category="catalog_general",
                    media_types=("movie", "anime"),
                    role="primary_catalog",
                    supports_text_search=True,
                    supports_discover=False,
                    supports_fields=("titolo_it", "anno"),
                    filter_capabilities=("year",),
                    timeout_sec=2.5,
                    merge_priority=15,
                    field_priorities={"poster": 5},
                    handler=_mock_handler,
                )
            )

            # 1) Empty query -> automatically skipped because supports_discover=False
            with patch("app.unified_search.search_films", return_value=[]), \
                 patch("app.unified_search.search_tmdb", return_value={"groups": []}), \
                 patch("app.unified_search.search_omdb", return_value={"groups": []}), \
                 patch("app.unified_search.search_wikipedia_entries", return_value={"items": []}):
                empty_res = search_all_sources(
                    Path("dummy.db"),
                    "",
                    {"year_min": "1970"},
                    {"tmdb_api_key": "tk", "omdb_api_key": "ok"},
                    media_type="movie",
                )
            self.assertEqual(len(calls), 0)
            self.assertEqual(empty_res["sources_status"]["mock_db"]["status"], "skipped_no_query")
            self.assertEqual(empty_res["sources_status"]["mock_db"]["reason"], "requires_query")

            # 2) Text query -> executes automatically, merges ID-first with OMDb on tt0069293, wins poster via field_priorities
            omdb_stub = {
                "groups": [
                    {
                        "field": "title",
                        "items": [
                            {
                                "id": "tt0069293",
                                "source": "omdb",
                                "titolo_it": "Solaris",
                                "anno": 1972,
                                "regista": "Andrei Tarkovsky",
                                "recensione": "Plot OMDb.",
                                "poster_url": "https://example.org/omdb-poster.jpg",
                                "imdb_rating": "8.0",
                            }
                        ],
                    }
                ]
            }
            with patch("app.unified_search.search_films", return_value=[]), \
                 patch("app.unified_search.search_tmdb", return_value={"groups": []}), \
                 patch("app.unified_search.search_omdb", return_value=omdb_stub), \
                 patch("app.unified_search.search_wikipedia_entries", return_value={"items": []}):
                res = search_all_sources(
                    Path("dummy.db"),
                    "Solaris",
                    {},
                    {"tmdb_api_key": "tk", "omdb_api_key": "ok"},
                    media_type="movie",
                )

            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["timeout"], 2.5)
            self.assertEqual(res["sources_status"]["mock_db"]["status"], "ok")
            self.assertEqual(len(res["items"]), 1)
            card = res["items"][0]
            # Backward-compatible flat sources (list[str]) + structured source_entries + external_ids
            self.assertIn("mock_db", card["sources"])
            self.assertIn("omdb", card["sources"])
            self.assertEqual(card["poster_url"], "https://example.org/mock-poster.jpg")
            self.assertEqual(card["external_ids"]["imdb_id"], "tt0069293")
            self.assertEqual(card["external_ids"]["anilist_id"], "777")
            entry_ids = [e["id"] for e in card["source_entries"]]
            self.assertIn("mock_db", entry_ids)
            self.assertIn("MockDB", card["source_labels"])

            # 3) Media scoping: mock_db runs on anime, NOT on tv
            calls.clear()
            with patch("app.unified_search.search_tv_sources", return_value={"groups": []}):
                tv_res = search_all_sources(Path("dummy.db"), "Solaris", {}, {"tmdb_api_key": "tk"}, media_type="tv")
                anime_res = search_all_sources(Path("dummy.db"), "Solaris", {}, {"tmdb_api_key": "tk"}, media_type="anime")
            self.assertNotIn("mock_db", tv_res["sources_status"])
            self.assertIn("mock_db", anime_res["sources_status"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["media_type"], "anime")
        finally:
            restore_registry(snap)
            reset_network_cache_for_tests(online=None)

    def test_id_first_conflict_guard_blocks_fuzzy_false_merge(self) -> None:
        item_a = {
            "id": 593,
            "source": "tmdb",
            "titolo_it": "Solaris",
            "anno": 1972,
            "imdb_id": "tt0069293",
        }
        item_b = {
            "id": "tt0307479",
            "source": "omdb",
            "titolo_it": "Solaris",
            "anno": 1972,
            "imdb_id": "tt0307479",
        }
        cards = unify_source_results("Solaris", {"tmdb": [item_a], "omdb": [item_b]})
        self.assertEqual(len(cards), 2)
        imdb_ids = {c["external_ids"].get("imdb_id") for c in cards}
        self.assertEqual(imdb_ids, {"tt0069293", "tt0307479"})

    def test_partial_failure_and_real_per_source_timeout_do_not_block_fast_source(self) -> None:
        snap = snapshot_registry()
        reset_network_cache_for_tests(online=True)
        slow_release = threading.Event()

        def _fast_handler(**kwargs):
            return ([{"id": "f1", "titolo_it": "Fast Film", "anno": 2020}], {"active": True, "count": 1})

        def _slow_handler(**kwargs):
            slow_release.wait(timeout=0.8)
            return ([{"id": "s1", "titolo_it": "Slow Film", "anno": 2020}], {"active": True, "count": 1})

        def _broken_handler(**kwargs):
            raise RuntimeError("upstream 503")

        try:
            register_source(
                SourceSpec(
                    id="fast_mock",
                    label="Fast Mock",
                    short_label="Fast",
                    category="catalog_general",
                    media_types=("movie",),
                    role="primary_catalog",
                    timeout_sec=1.5,
                    handler=_fast_handler,
                )
            )
            register_source(
                SourceSpec(
                    id="slow_mock",
                    label="Slow Mock",
                    short_label="Slow",
                    category="ratings_meta",
                    media_types=("movie",),
                    role="enrichment",
                    timeout_sec=0.12,
                    handler=_slow_handler,
                )
            )
            register_source(
                SourceSpec(
                    id="broken_mock",
                    label="Broken Mock",
                    short_label="Broken",
                    category="encyclopedia",
                    media_types=("movie",),
                    role="encyclopedia",
                    timeout_sec=1.5,
                    handler=_broken_handler,
                )
            )

            t0 = time.monotonic()
            res = search_all_sources(
                Path("dummy.db"),
                "Fast Film",
                {},
                {},
                media_type="movie",
                selected_sources=["fast_mock", "slow_mock", "broken_mock"],
            )
            elapsed = time.monotonic() - t0

            self.assertLess(elapsed, 0.55, f"Per-source timeout blocked too long: {elapsed:.2f}s")
            self.assertEqual(len(res["items"]), 1)
            self.assertEqual(res["items"][0]["titolo_it"], "Fast Film")
            self.assertEqual(res["sources_status"]["fast_mock"]["status"], "ok")
            self.assertEqual(res["sources_status"]["slow_mock"]["status"], "timeout")
            self.assertEqual(res["sources_status"]["broken_mock"]["status"], "error")
            self.assertIn("upstream 503", res["sources_status"]["broken_mock"]["error"])
        finally:
            slow_release.set()
            restore_registry(snap)
            reset_network_cache_for_tests(online=None)

    def test_role_based_match_categories_and_dynamic_field_priority(self) -> None:
        snap = snapshot_registry()
        try:
            register_source(
                SourceSpec(
                    id="editorial_alt",
                    label="Dizionario Alt",
                    short_label="Alt",
                    category="editorial_local",
                    media_types=("movie",),
                    role="editorial_local",
                    merge_priority=5,
                )
            )
            ordered = ordered_sources_for_field("titolo_it", ["local", "tmdb", "editorial_alt"])
            self.assertEqual(ordered[0], "editorial_alt")

            card = {
                "titolo_it": "Senza Match",
                "reviews": [
                    {"source": "editorial_alt", "text": "Un capolavoro di Kubrick."},
                ],
            }
            cats = compute_match_categories(card, "kubrick")
            self.assertIn("recensione", cats)
            self.assertNotIn("trama", cats)
        finally:
            restore_registry(snap)

    def test_api_search_sources_and_startup_expose_registry(self) -> None:
        from http.server import ThreadingHTTPServer
        from app.main import AppContext, make_handler

        ctx = AppContext(db_path=Path("dummy.db"))
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ctx))
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                conn.request("GET", "/api/search/sources?media_type=movie")
                resp = conn.getresponse()
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
            finally:
                conn.close()
            self.assertTrue(data["ok"])
            self.assertEqual(set(data["categories"].keys()), set(VALID_CATEGORIES))
            ids = [s["id"] for s in data["sources"]]
            self.assertIn("local", ids)
            self.assertIn("tmdb", ids)
            self.assertIn("omdb", ids)

            conn2 = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                conn2.request("GET", "/api/startup")
                resp2 = conn2.getresponse()
                self.assertEqual(resp2.status, 200)
                startup = json.loads(resp2.read().decode("utf-8"))
            finally:
                conn2.close()
            self.assertIn("search_sources", startup)
            self.assertIn("by_media", startup["search_sources"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()

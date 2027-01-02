"""Unit tests for streaming source CRUD, hub link extraction, and health checks."""

import unittest
import urllib.error
from unittest.mock import patch

from app.streaming import (
    DEFAULT_STREAMING_HUB_URL,
    _DOMAIN_CACHE,
    check_streaming_source,
    default_streaming_sources,
    extract_hub_target_url,
    find_film_on_streaming,
    resolve_live_streaming_search,
    upsert_streaming_source,
    validate_streaming_url,
)


class TestStreaming(unittest.TestCase):
    def setUp(self) -> None:
        from app.tmdb import clear_tmdb_watch_providers_cache

        _DOMAIN_CACHE.clear()
        clear_tmdb_watch_providers_cache()

    def test_validate_and_crud_sources(self) -> None:
        self.assertTrue(validate_streaming_url("https://example.com/")[0])
        self.assertFalse(validate_streaming_url("ftp://bad.example/")[0])
        self.assertFalse(validate_streaming_url("not-a-url")[0])

        sources = default_streaming_sources()
        self.assertEqual(sources[0]["url"], DEFAULT_STREAMING_HUB_URL)
        self.assertTrue(sources[0]["is_hub"])

        # Add custom source
        ok, sources, err = upsert_streaming_source(
            sources, {"action": "save", "name": "Altro Sito", "url": "https://altro.example/", "is_hub": False}
        )
        self.assertTrue(ok, err)
        self.assertEqual(len(sources), 2)
        custom_id = sources[1]["id"]

        # Edit custom source
        ok, sources, err = upsert_streaming_source(
            sources, {"action": "save", "id": custom_id, "name": "Altro V2", "url": "https://altrov2.example/", "is_hub": True}
        )
        self.assertTrue(ok, err)
        self.assertEqual(sources[1]["name"], "Altro V2")
        self.assertEqual(sources[1]["url"], "https://altrov2.example/")
        self.assertTrue(sources[1]["is_hub"])

        # Edit default source and then reset_default
        ok, sources, err = upsert_streaming_source(
            sources,
            {"action": "save", "id": "streamingcommunity", "name": "StreamingCommunity", "url": "https://nuovo.example/", "is_hub": True},
        )
        self.assertTrue(ok, err)
        self.assertEqual(sources[0]["url"], "https://nuovo.example/")

        ok, sources, err = upsert_streaming_source(sources, {"action": "reset_default"})
        self.assertTrue(ok, err)
        self.assertEqual(sources[0]["url"], DEFAULT_STREAMING_HUB_URL)

        # Cannot delete default
        ok, _, _ = upsert_streaming_source(sources, {"action": "delete", "id": "streamingcommunity"})
        self.assertFalse(ok)

        # Delete custom
        ok, sources, err = upsert_streaming_source(sources, {"action": "delete", "id": custom_id})
        self.assertTrue(ok, err)
        self.assertEqual(len(sources), 1)

    def test_extract_hub_target_url(self) -> None:
        html_page = (
            '<div class="btns">'
            '<a class="green" href="https://streamingcommunity.newdomain/">StreamingCommunity</a>'
            '<a class="green" href="https://streamingunity.example/">StreamingUnity</a>'
            '</div>'
        )
        resolved = extract_hub_target_url(html_page, DEFAULT_STREAMING_HUB_URL, "StreamingCommunity")
        self.assertEqual(resolved, "https://streamingcommunity.newdomain/")

    def test_check_streaming_source_online_offline_timeout(self) -> None:
        src = default_streaming_sources()[0]

        # Online hub resolving target
        def fake_ok(url: str, timeout: float = 8.0):
            if "meme" in url:
                return 200, url, '<a href="https://sc-active.example/">StreamingCommunity</a>'
            return 200, "https://sc-active.example/", "<html>ok</html>"

        with patch("app.streaming._http_get_text", side_effect=fake_ok):
            r_ok = check_streaming_source(src)
        self.assertEqual(r_ok["last_status"], "ok")
        self.assertEqual(r_ok["last_resolved_url"], "https://sc-active.example/")
        self.assertFalse(r_ok["needs_update"])

        # Offline / DNS error
        with patch("app.streaming._http_get_text", side_effect=urllib.error.URLError("getaddrinfo failed")):
            r_off = check_streaming_source(src)
        self.assertEqual(r_off["last_status"], "offline")
        self.assertTrue(r_off["needs_update"])
        self.assertIn("non risponde", r_off["message"])
        self.assertIn("DNS", r_off["detail"])

        # Timeout
        with patch("app.streaming._http_get_text", side_effect=TimeoutError("timed out")):
            r_to = check_streaming_source(src)
        self.assertEqual(r_to["last_status"], "offline")
        self.assertEqual(r_to["detail"], "Timeout")
        self.assertTrue(r_to["needs_update"])

    def test_find_film_on_streaming_three_states(self) -> None:
        _DOMAIN_CACHE.clear()
        sources = default_streaming_sources()

        # 1) Found
        def fake_found(url: str, timeout: float = 8.0):
            if "meme" in url:
                return 200, url, '<a href="https://sc-live.example/">StreamingCommunity</a>'
            return 200, url, '<a href="/watch/taxi-driver-1976">Taxi Driver (1976)</a>'

        with patch("app.streaming._http_get_text", side_effect=fake_found):
            r1 = find_film_on_streaming("Taxi Driver", "Taxi Driver", 1976, sources=sources)
        self.assertEqual(r1["status"], "found")
        self.assertTrue(r1["found"])
        self.assertEqual(r1["url"], "https://sc-live.example/watch/taxi-driver-1976")
        self.assertEqual(r1["domain"], "https://sc-live.example/")

        # 2) Not found (uses cached domain!)
        def fake_missing(url: str, timeout: float = 8.0):
            return 200, url, '<a href="/watch/other-film-1999">Altro Film (1999)</a>'

        with patch("app.streaming._http_get_text", side_effect=fake_missing):
            r2 = find_film_on_streaming("Film Inesistente", "", 2020, sources=sources)
        self.assertEqual(r2["status"], "not_found")
        self.assertFalse(r2["found"])
        self.assertIn("non è presente", r2["message"])

        # 3) Hub offline / DNS error
        _DOMAIN_CACHE.clear()
        with patch("app.streaming._http_get_text", side_effect=urllib.error.URLError("getaddrinfo failed")):
            r3 = find_film_on_streaming("Taxi Driver", "Taxi Driver", 1976, sources=sources)
        self.assertEqual(r3["status"], "offline")
        self.assertTrue(r3["needs_update"])
        self.assertIn("non raggiungibile", r3["message"])

    def test_find_film_inertia_and_blocked_states(self) -> None:
        import html as html_lib
        import json

        _DOMAIN_CACHE.clear()
        sources = default_streaming_sources()

        payload = {
            "component": "Titles/Browse",
            "props": {
                "locale": "it",
                "titles": [
                    {"id": 999, "slug": "gran-torino-serie", "name": "Gran Torino", "type": "tv", "last_air_date": "2008-01-01"},
                    {"id": 5526, "slug": "gran-torino", "name": "Gran Torino", "type": "movie", "last_air_date": "2008-12-09"},
                    {"id": 55733, "slug": "gran-bollito", "name": "Gran bollito", "type": "movie", "last_air_date": "1977-11-24"},
                ],
            },
        }
        inertia_html = f'<div id="app" data-page="{html_lib.escape(json.dumps(payload), quote=True)}"></div>'

        def fake_inertia(url: str, timeout: float = 8.0):
            if "meme" in url:
                return 200, url, '<a href="https://streamingcommunityz.phd">StreamingCommunity</a>'
            self.assertIn("/it/search?q=", url)
            return 200, url, inertia_html

        with patch("app.streaming._http_get_text", side_effect=fake_inertia):
            res = find_film_on_streaming("Gran Torino", "Gran Torino", 2008, sources=sources)
        self.assertEqual(res["status"], "found")
        self.assertEqual(res["url"], "https://streamingcommunityz.phd/it/titles/5526-gran-torino")

        # Empty Inertia search -> genuine not_found
        empty_payload = {"component": "Titles/Browse", "props": {"locale": "it", "titles": []}}
        empty_html = f'<div id="app" data-page="{html_lib.escape(json.dumps(empty_payload), quote=True)}"></div>'
        with patch("app.streaming._http_get_text", return_value=(200, "https://streamingcommunityz.phd/it/search?q=Xyz", empty_html)):
            res_empty = find_film_on_streaming("Film Che Non Esiste", "", 2022, sources=sources)
        self.assertEqual(res_empty["status"], "not_found")
        self.assertFalse(res_empty["found"])

        # Cloudflare / JS challenge page (HTTP 200) -> blocked, NOT not_found
        cf_html = "<html><title>Just a moment...</title><body>cf-browser-verification</body></html>"
        with patch("app.streaming._http_get_text", return_value=(200, "https://streamingcommunityz.phd/it/search?q=Gran%20Torino", cf_html)):
            res_cf = find_film_on_streaming("Gran Torino", "Gran Torino", 2008, sources=sources)
        self.assertEqual(res_cf["status"], "blocked")
        self.assertFalse(res_cf["found"])
        self.assertIn("anti-bot", res_cf["message"])
        self.assertIn("/it/search?q=Gran%20Torino", res_cf["search_url"])

        # HTTP 403 -> blocked, NOT not_found
        err_403 = urllib.error.HTTPError("https://streamingcommunityz.phd/it/search?q=Gran%20Torino", 403, "Forbidden", {}, None)
        with patch("app.streaming._http_get_text", side_effect=err_403):
            res_403 = find_film_on_streaming("Gran Torino", "Gran Torino", 2008, sources=sources)
        self.assertEqual(res_403["status"], "blocked")
        self.assertEqual(res_403["detail"], "HTTP 403")
        self.assertIn("/it/search?q=Gran%20Torino", res_403["search_url"])

    def test_resolve_live_streaming_search_primary_fallback_and_unreachable(self) -> None:
        meme_html = (
            '<div class="btns">'
            '<a href="https://streamingcommunity.real/">StreamingCommunity</a>'
            '<a href="https://streamingunity.example/">StreamingUnity</a>'
            '</div>'
        )
        events = []

        # 1) Primary .meme bridge page -> extracts real href, follows redirect, verifies final search URL
        def fake_hub_primary(url: str, timeout: float = 3.5):
            if url == "https://www.streaming-community.meme/":
                return True, 200, url, meme_html
            if url == "https://streamingcommunity.final/it/search?q=Inside%20Out":
                return True, 200, url, "<html></html>"
            return False, 404, url, "HTTP 404"

        def fake_probe_primary(url: str, timeout: float = 3.0):
            if url == "https://streamingcommunity.real/":
                return True, 200, "https://streamingcommunity.final/"
            return False, 404, "HTTP 404"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_hub_primary) as mock_hub, \
             patch("app.streaming._probe_url_status", side_effect=fake_probe_primary) as mock_probe, \
             patch("app.streaming._fetch_stream4me_channels_live") as mock_fetch:
            res_ok = resolve_live_streaming_search("Inside Out", "Inside Out", progress_cb=events.append)
        self.assertTrue(res_ok["ok"])
        self.assertEqual(res_ok["status"], "ok")
        self.assertFalse(res_ok["fallback"])
        self.assertNotIn("streaming-community.meme", res_ok["search_url"])
        self.assertEqual(res_ok["search_url"], "https://streamingcommunity.final/it/search?q=Inside%20Out")
        self.assertEqual(res_ok["skipped"], [])
        self.assertEqual(mock_hub.call_count, 2)
        mock_fetch.assert_not_called()
        probed_primary = [call.args[0] for call in mock_probe.call_args_list]
        self.assertEqual(probed_primary, ["https://streamingcommunity.real/"])
        self.assertEqual(events[0]["source_name"], "StreamingCommunity")

        # 2) Bridge extraction fails -> live no-cache fallback skips .meme and opens Cineblog01
        channels_direct = {
            "streamingcommunity": "https://streaming-community.meme/",
            "cineblog001": "https://cb01.example/",
            "ilgeniodellostreaming_cam": "https://igds.example/",
            "altadefinizione01": "https://ad01.example/",
        }
        fb_events = []

        def fake_hub_fb(url: str, timeout: float = 3.5):
            if url == "https://www.streaming-community.meme/":
                return True, 200, url, "<html>no links</html>"
            if url == "https://cb01.example/?s=Taxi%20Driver":
                return True, 200, url, "<html></html>"
            return False, 403, url, "HTTP 403"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_hub_fb), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value=channels_direct) as mock_fetch_fb:
            res_fb = resolve_live_streaming_search("", "Taxi Driver", progress_cb=fb_events.append)
        self.assertTrue(res_fb["ok"])
        self.assertEqual(res_fb["status"], "fallback")
        self.assertTrue(res_fb["fallback"])
        self.assertEqual(res_fb["source_name"], "Cineblog01")
        self.assertEqual(res_fb["search_url"], "https://cb01.example/?s=Taxi%20Driver")
        self.assertEqual(res_fb["message"], "Aperto su Cineblog01")
        self.assertGreaterEqual(len(res_fb["skipped"]), 1)
        self.assertEqual(res_fb["skipped"][0]["source_name"], "StreamingCommunity (.meme)")
        self.assertIn("link non estratto", res_fb["skipped"][0]["reason"])
        mock_fetch_fb.assert_called_once()
        event_names = [e["source_name"] for e in fb_events]
        self.assertEqual(event_names[:3], ["StreamingCommunity", "Stream4Me JSON", "Cineblog01"])

        # 3) Search URL returns 404 on real SC domain -> falls back to Cineblog01 (timeout) -> IGDS (403) -> Altadefinizione (200)
        channels_all = {
            "streamingcommunity": "https://sc-alt.example/",
            "cineblog001": "https://cb01.example/",
            "ilgeniodellostreaming_cam": "https://igds.example/",
            "altadefinizione01": "https://ad01.example/",
        }

        def fake_hub_chain(url: str, timeout: float = 3.5):
            if url == "https://www.streaming-community.meme/":
                return True, 200, url, meme_html
            if url == "https://streamingcommunity.real/it/search?q=Roma":
                return False, 404, url, "HTTP 404"
            if "sc-alt.example" in url:
                return False, 404, url, "HTTP 404"
            if "cb01.example" in url:
                return False, 0, url, "Timeout"
            if "igds.example" in url:
                return False, 403, url, "HTTP 403"
            if url == "https://ad01.example/?s=Roma":
                return True, 200, url, "<html></html>"
            return False, 0, url, "Timeout"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_hub_chain), \
             patch("app.streaming._probe_url_status", return_value=(True, 200, "https://streamingcommunity.real/")), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value=channels_all):
            res_chain = resolve_live_streaming_search("Roma", "")
        self.assertTrue(res_chain["ok"])
        self.assertEqual(res_chain["source_name"], "Altadefinizione")
        self.assertEqual(len(res_chain["skipped"]), 3)
        skipped_reasons = " | ".join(s["reason"] for s in res_chain["skipped"])
        self.assertIn("404", skipped_reasons)
        self.assertIn("timeout", skipped_reasons)
        self.assertIn("403", skipped_reasons)
        self.assertIn("Cloudflare", skipped_reasons)

        # 4) All domains fail with RaiPlay disabled -> clear DNS guidance message + full attempts list
        with patch("app.streaming._http_get_html_probe", return_value=(False, 0, "", "DNS / Dominio offline")), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value=channels_direct):
            res_none = resolve_live_streaming_search("La dolce vita", raiplay_enabled=False)
        self.assertFalse(res_none["ok"])
        self.assertEqual(res_none["status"], "unreachable")
        self.assertIn("1.1.1.1", res_none["message"])
        self.assertIn("8.8.8.8", res_none["message"])
        self.assertGreaterEqual(len(res_none["attempts"]), 4)
        self.assertIn("DNS", res_none["attempts"][0]["reason"])

        # 5) Single-word / short title or short film (<30') includes year & warning
        def fake_hub_short(url: str, timeout: float = 3.5):
            if url == "https://www.streaming-community.meme/":
                return True, 200, url, meme_html
            if url == "https://streamingcommunity.real/it/search?q=Amici%201985":
                return True, 200, url, "<html></html>"
            return False, 404, url, "HTTP 404"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_hub_short), \
             patch("app.streaming._probe_url_status", return_value=(True, 200, "https://streamingcommunity.real/")):
            res_short = resolve_live_streaming_search("Amici", "Amici", year=1985, duration_min=20)
        self.assertTrue(res_short["ok"])
        self.assertEqual(res_short["query_used"], "Amici 1985")
        self.assertEqual(res_short["search_url"], "https://streamingcommunity.real/it/search?q=Amici%201985")
        self.assertTrue(res_short["warning"])

    def test_resolve_direct_streaming_url_univocal_and_ambiguous(self) -> None:
        import html as html_lib
        import json
        from app.streaming import _resolve_direct_streaming_url

        def make_inertia(titles: list[dict]) -> str:
            payload = {"props": {"locale": "it", "titles": titles}}
            return f'<div id="app" data-page="{html_lib.escape(json.dumps(payload), quote=True)}"></div>'

        # 1) Single exact title match within ±1 year -> direct URL
        page_single = make_inertia([
            {"id": 10, "slug": "the-matrix", "name": "Matrix", "release_date": "1999-03-31"},
            {"id": 11, "slug": "matrix-reloaded", "name": "Matrix Reloaded", "release_date": "2003-05-15"},
        ])
        direct, notice = _resolve_direct_streaming_url(
            page_single, "https://sc.example/it/search?q=Matrix", ["The Matrix"], year=2000
        )
        self.assertEqual(direct, "https://sc.example/it/titles/10-the-matrix")
        self.assertEqual(notice, "")

        # 2) Multi-word title with two exact matches -> disambiguated by year (±1)
        page_multi = make_inertia([
            {"id": 1, "slug": "alice-in-wonderland", "name": "Alice in Wonderland", "release_date": "1951-07-26"},
            {"id": 2, "slug": "alice-in-wonderland-2010", "name": "Alice in Wonderland", "release_date": "2010-03-03"},
        ])
        direct2, notice2 = _resolve_direct_streaming_url(
            page_multi, "https://sc.example/it/search?q=Alice", ["Alice in Wonderland"], year=2010
        )
        self.assertEqual(direct2, "https://sc.example/it/titles/2-alice-in-wonderland-2010")
        self.assertEqual(notice2, "")

        # 3) Ambiguous single-word title with multiple exact matches -> fallback to search + notice
        page_amb = make_inertia([
            {"id": 1, "slug": "alice-1990", "name": "Alice", "release_date": "1990-12-25"},
            {"id": 2, "slug": "alice-2009", "name": "Alice", "release_date": "2009-12-06"},
        ])
        direct3, notice3 = _resolve_direct_streaming_url(
            page_amb, "https://sc.example/it/search?q=Alice", ["Alice"], year=2009
        )
        self.assertIsNone(direct3)
        self.assertIn("Più titoli trovati", notice3)

    def test_exact_title_and_year_matching_rejects_partial_hits(self) -> None:
        from app.streaming import _extract_inertia_film_link, _extract_matching_film_link
        import html as html_lib
        import json

        # HTML anchor: "Bigfoot e i suoi amici (1985)" must NOT match "Amici" (1985)
        html_page = '<a href="/watch/bigfoot-e-i-suoi-amici-1985">Bigfoot e i suoi amici (1985)</a>'
        self.assertIsNone(_extract_matching_film_link(html_page, "https://sc.example/", ["Amici"], year=1985))

        # Wrong year must NOT match even if title is exact
        html_wrong_year = '<a href="/watch/amici-1992">Amici (1992)</a>'
        self.assertIsNone(_extract_matching_film_link(html_wrong_year, "https://sc.example/", ["Amici"], year=1985))

        # Exact title + exact year matches
        html_exact = '<a href="/watch/amici-1985">Amici (1985)</a>'
        self.assertEqual(
            _extract_matching_film_link(html_exact, "https://sc.example/", ["Amici"], year=1985),
            "https://sc.example/watch/amici-1985",
        )

        # Inertia JSON: reject partial match and wrong year
        payload = {
            "props": {
                "locale": "it",
                "titles": [
                    {"id": 1, "slug": "bigfoot-e-i-suoi-amici", "name": "Bigfoot e i suoi amici", "type": "movie", "release_date": "1985-05-01"},
                    {"id": 2, "slug": "amici", "name": "Amici", "type": "movie", "release_date": "1992-01-01"},
                ],
            }
        }
        inertia_html = f'<div id="app" data-page="{html_lib.escape(json.dumps(payload), quote=True)}"></div>'
        parsed, match_url = _extract_inertia_film_link(inertia_html, "https://sc.example/", ["Amici"], year=1985)
        self.assertTrue(parsed)
        self.assertIsNone(match_url)

    def test_dynamic_json_skips_streamingcommunity_and_loads_all_others(self) -> None:
        import io
        import json
        from app.streaming import fetch_stream4me_domains_report

        payload = {
            "direct": {
                "streamingcommunity": "https://sc-from-json.example/",
                "cineblog001": "https://cb01.example/",
                "sito_nuovo_xyz": "https://nuovo.example/",
                "altro_canale": "https://altro.example/",
            }
        }

        class FakeResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, n=-1):
                return json.dumps(payload).encode("utf-8")

        with patch("urllib.request.urlopen", return_value=FakeResp()):
            report = fetch_stream4me_domains_report("https://raw.example/channels.json")
        self.assertTrue(report["ok"])
        self.assertNotIn("streamingcommunity", report["domains"])
        self.assertIn("cineblog001", report["domains"])
        self.assertIn("sito_nuovo_xyz", report["domains"])
        self.assertIn("altro_canale", report["domains"])
        self.assertEqual(report["count"], 3)

    def test_unknown_site_opens_homepage_and_raiplay_fallback(self) -> None:
        # Unknown site without search template must open verified homepage (not ?s= or /search?q=)
        channels = {"sito_sconosciuto": "https://sconosciuto.example/"}

        def fake_probe(url: str, timeout: float = 2.5):
            if "streaming-community.meme" in url:
                return False, 0, "", "Timeout"
            self.assertEqual(url, "https://sconosciuto.example/")
            return True, 200, url, "<html>home</html>"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_probe), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value=channels):
            res = resolve_live_streaming_search(
                "Roma",
                enabled_domains={"streamingcommunity": True, "sito_sconosciuto": True},
                raiplay_enabled=False,
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["match_mode"], "homepage")
        self.assertEqual(res["open_url"], "https://sconosciuto.example/")

        # All stream sites fail -> free cascade returns unreachable (RaiPlay is now dedicated, NOT in free cascade)
        with patch("app.streaming._http_get_html_probe", return_value=(False, 0, "", "Timeout")), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value={}):
            res_rp = resolve_live_streaming_search(
                "La grande bellezza",
                year=2013,
                raiplay_enabled=True,
                tmdb_api_key="fake-key",
            )
        self.assertFalse(res_rp["ok"])
        self.assertEqual(res_rp["status"], "unreachable")

    def test_check_paid_provider_availability(self) -> None:
        from app.streaming import check_paid_provider_availability

        # 1) Available on Netflix in Italy (local title resolved via TMDB lookup)
        with patch("app.tmdb.find_tmdb_id_for_title", return_value=603), \
             patch("app.tmdb.get_tmdb_watch_providers_it", return_value={"ok": True, "it": {"flatrate": [{"provider_id": 8, "provider_name": "Netflix"}]}}):
            res_ok = check_paid_provider_availability(
                "netflix", "Matrix", title_orig="The Matrix", year=1999, media_type="movie", api_key="fake-key"
            )
        self.assertTrue(res_ok["ok"])
        self.assertTrue(res_ok["available"])
        self.assertIn("https://www.netflix.com/search?q=Matrix", res_ok["search_url"])

        # 2) Not available on Disney+ in Italy
        with patch("app.tmdb.get_tmdb_watch_providers_it", return_value={"ok": True, "it": {"flatrate": [{"provider_id": 8, "provider_name": "Netflix"}]}}):
            res_no = check_paid_provider_availability(
                "disney_plus", "Matrix", year=1999, media_type="movie", tmdb_id=603, api_key="fake-key"
            )
        self.assertTrue(res_no["ok"])
        self.assertFalse(res_no["available"])
        self.assertEqual(res_no["search_url"], "")
        self.assertIn("Non disponibile su Disney+ in Italia", res_no["message"])

        # 3) Title not found on TMDB
        with patch("app.tmdb.find_tmdb_id_for_title", return_value=None):
            res_miss = check_paid_provider_availability(
                "prime_video", "Titolo Inesistente", year=1950, media_type="movie", api_key="fake-key"
            )
        self.assertFalse(res_miss["ok"])
        self.assertFalse(res_miss["available"])
        self.assertEqual(res_miss["status"], "not_found_on_tmdb")
        self.assertIn("titolo non trovato su TMDB", res_miss["message"])

    def test_raiplay_direct_slug_and_always_fallback(self) -> None:
        from app.streaming import open_raiplay_for_title

        # 1) Direct slug found on RaiPlay (e.g. "Elf Me" -> /programmi/elfme)
        def fake_elf_me(url: str, timeout: float = 2.5):
            if url == "https://www.raiplay.it/programmi/elfme":
                return True, 200, url, "<html><title>Elf Me - RaiPlay</title><body>Film streaming</body></html>"
            return False, 404, "", "HTTP 404"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_elf_me):
            res = open_raiplay_for_title("Elf Me")
        self.assertTrue(res["ok"])
        self.assertEqual(res["service_key"], "raiplay")
        self.assertEqual(res["match_mode"], "direct")
        self.assertEqual(res["open_url"], "https://www.raiplay.it/programmi/elfme")

        # 2) Direct slug returns 404 or network error -> STILL opens RaiPlay search URL
        with patch("app.streaming._http_get_html_probe", return_value=(False, 404, "", "HTTP 404")):
            res_fb = open_raiplay_for_title("Qualsiasi Titolo")
        self.assertTrue(res_fb["ok"])
        self.assertEqual(res_fb["service_key"], "raiplay")
        self.assertEqual(res_fb["match_mode"], "search")
        self.assertEqual(res_fb["open_url"], "https://www.raiplay.it/ricerca?q=Qualsiasi%20Titolo")

    def test_parked_and_expired_domains_rejected(self) -> None:
        channels = {
            "cineblog001": "https://scaduto-sedo.example/",
            "ilgeniodellostreaming_cam": "https://redirect-generico.example/",
            "tantifilm": "https://domainname-park.example/",
            "altadefinizione01": "https://ad01-ok.example/",
        }

        def fake_probe(url: str, timeout: float = 2.5):
            if "streaming-community.meme" in url:
                return False, 0, "", "Timeout"
            if "scaduto-sedo.example" in url:
                return True, 200, url, "<html><title>Buy this domain - Sedo</title><body>Domain for sale</body></html>"
            if "redirect-generico.example" in url:
                return True, 200, "https://totally-unrelated-shop.example/", "<html><title>Shoes</title><body>Buy sneakers online</body></html>"
            if "domainname-park.example" in url:
                return True, 200, "https://domainname.de/brokerage", "<html><title>Domain Brokerage</title><body>Buy domains and sell domains</body></html>"
            if "ad01-ok.example" in url:
                return True, 200, url, "<html><title>Altadefinizione - Film streaming</title><body>Guarda film e serie</body></html>"
            return False, 404, url, "HTTP 404"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_probe), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value=channels):
            res = resolve_live_streaming_search(
                "Roma",
                domain_order=[
                    "streamingcommunity",
                    "cineblog001",
                    "ilgeniodellostreaming_cam",
                    "tantifilm",
                    "altadefinizione01",
                ],
                enabled_domains={
                    "streamingcommunity": True,
                    "cineblog001": True,
                    "ilgeniodellostreaming_cam": True,
                    "tantifilm": True,
                    "altadefinizione01": True,
                },
                raiplay_enabled=False,
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source_name"], "Altadefinizione")
        reasons = [s["reason"] for s in res["skipped"]]
        self.assertIn("dominio scaduto o parcheggiato", reasons)
        self.assertEqual(reasons.count("dominio scaduto o parcheggiato"), 3)

    def test_only_selected_json_sites_are_probed(self) -> None:
        channels = {
            "sito_attivo": "https://attivo.example/",
            "sito_disattivo": "https://disattivo.example/",
            "sito_non_spuntato": "https://nonspuntato.example/",
        }
        probed_urls: list[str] = []

        def fake_probe(url: str, timeout: float = 2.5):
            probed_urls.append(url)
            if "streaming-community.meme" in url:
                return False, 0, "", "Timeout"
            if "attivo.example" in url:
                return True, 200, url, "<html><title>Attivo Streaming</title><body>Film e serie</body></html>"
            return False, 500, url, "HTTP 500"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_probe), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value=channels):
            res = resolve_live_streaming_search(
                "Roma",
                enabled_domains={"sito_attivo": True, "sito_disattivo": False},
                raiplay_enabled=False,
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source_id"], "sito_attivo")
        self.assertFalse(any("disattivo.example" in u for u in probed_urls))
        self.assertFalse(any("nonspuntato.example" in u for u in probed_urls))
        attempt_ids = [a["source_id"] for a in res["attempts"]]
        self.assertNotIn("sito_disattivo", attempt_ids)
        self.assertNotIn("sito_non_spuntato", attempt_ids)

    def test_exact_user_domain_order_stops_on_first_valid(self) -> None:
        channels = {
            "cineblog001": "https://cb01.example/",
            "altadefinizione01": "https://ad01.example/",
        }
        probed: list[str] = []

        def fake_probe(url: str, timeout: float = 2.5):
            probed.append(url)
            if "streaming-community.meme" in url:
                return False, 0, "", "Timeout"
            return True, 200, url, "<html><title>Streaming Film</title><body>Guarda film</body></html>"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_probe), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value=channels):
            res = resolve_live_streaming_search(
                "Roma",
                domain_order=["altadefinizione01", "cineblog001"],
                enabled_domains={"altadefinizione01": True, "cineblog001": True},
                raiplay_enabled=False,
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source_id"], "altadefinizione01")
        self.assertEqual(res["attempts"][-1]["source_id"], "altadefinizione01")

    def test_check_enabled_services_for_title_returns_only_available(self) -> None:
        from app.streaming import check_enabled_services_for_title

        def fake_rp(url: str, timeout: float = 2.5):
            if url == "https://www.raiplay.it/programmi/elfme":
                return True, 200, url, "<html><title>Elf Me - RaiPlay</title><body>Film streaming</body></html>"
            return False, 404, "", "HTTP 404"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_rp), \
             patch("app.tmdb.find_tmdb_id_for_title", return_value=123), \
             patch("app.tmdb.get_tmdb_watch_providers_it", return_value={"ok": True, "it": {"flatrate": [{"provider_id": 119, "provider_name": "Amazon Prime Video"}]}}):
            res = check_enabled_services_for_title(
                "Elf Me",
                year=2023,
                media_type="movie",
                raiplay_enabled=True,
                paid_subscriptions={"prime_video": True, "netflix": True, "disney_plus": False},
                api_key="fake-key",
            )
        self.assertTrue(res["ok"])
        keys = [b["key"] for b in res["available"]]
        self.assertEqual(keys, ["raiplay", "prime_video"])
        self.assertNotIn("netflix", keys)
        self.assertNotIn("disney_plus", keys)

    def test_paid_service_urls_no_broken_routes(self) -> None:
        from app.streaming import build_paid_service_target

        title = "Gran Torino"
        nf = build_paid_service_target("netflix", title)
        self.assertEqual(nf["url"], "https://www.netflix.com/search?q=Gran%20Torino")
        self.assertTrue(nf["copy_title"])
        self.assertEqual(nf["notice"], "Titolo copiato per Netflix")

        self.assertEqual(
            build_paid_service_target("prime_video", title)["url"],
            "https://www.primevideo.com/search/ref=atv_nb_sr?phrase=Gran%20Torino",
        )
        dp = build_paid_service_target("disney_plus", title)
        self.assertEqual(dp["url"], "https://www.disneyplus.com/it-it/browse/search")
        self.assertNotIn("/search?q=", dp["url"])
        self.assertTrue(dp["copy_title"])
        self.assertEqual(dp["notice"], "Titolo copiato per Disney+")

        now = build_paid_service_target("now_sky", title)
        self.assertEqual(now["url"], "https://www.nowtv.it/")
        self.assertTrue(now["copy_title"])
        self.assertEqual(now["notice"], "Titolo copiato per NOW / Sky")

        self.assertEqual(
            build_paid_service_target("apple_tv_plus", title)["url"],
            "https://tv.apple.com/it/search?term=Gran%20Torino",
        )
        pm = build_paid_service_target("paramount_plus", title)
        self.assertEqual(pm["url"], "https://www.paramountplus.com/it/")
        self.assertTrue(pm["copy_title"])
        self.assertEqual(pm["notice"], "Titolo copiato per Paramount+")

        self.assertEqual(
            build_paid_service_target("mubi", title)["url"],
            "https://mubi.com/it/search?query=Gran%20Torino",
        )
        inf = build_paid_service_target("infinity_plus", title)
        self.assertEqual(inf["url"], "https://mediasetinfinity.mediaset.it/")
        self.assertTrue(inf["copy_title"])
        self.assertEqual(inf["notice"], "Titolo copiato per Infinity+")

    def test_paid_services_ignore_rent_buy_ads_and_free_skips_raiplay(self) -> None:
        from app.streaming import check_enabled_services_for_title, fetch_stream4me_domains_report
        import json

        # 1) Paid services strictly ignore rent, buy, and ads (only flatrate allowed)
        with patch("app.tmdb.find_tmdb_id_for_title", return_value=777), \
             patch("app.tmdb.get_tmdb_watch_providers_it", return_value={
                 "ok": True,
                 "it": {
                     "rent": [{"provider_id": 119, "provider_name": "Amazon Prime Video"}],
                     "buy": [{"provider_id": 8, "provider_name": "Netflix"}],
                     "ads": [{"provider_id": 337, "provider_name": "Disney Plus"}],
                     "flatrate": [],
                 },
             }):
            res = check_enabled_services_for_title(
                "Bentornati al Sud",
                year=2012,
                media_type="movie",
                raiplay_enabled=False,
                paid_subscriptions={"prime_video": True, "netflix": True, "disney_plus": True},
                api_key="fake-key",
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["available"], [])

        # 2) Free JSON loader skips both streamingcommunity and any raiplay key
        payload = {
            "direct": {
                "streamingcommunity": "https://sc.example/",
                "raiplay": "https://raiplay.it/",
                "raiplay_live": "https://raiplay.it/live",
                "altadefinizione01": "https://ad01.example/",
            }
        }

        class FakeResp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, n=-1): return json.dumps(payload).encode("utf-8")

        with patch("urllib.request.urlopen", return_value=FakeResp()):
            report = fetch_stream4me_domains_report("https://raw.example/channels.json")
        self.assertTrue(report["ok"])
        self.assertEqual(list(report["domains"].keys()), ["altadefinizione01"])

    def test_free_json_excludes_official_platforms_and_foreign_fallback(self) -> None:
        from app.streaming import check_enabled_services_for_title, fetch_stream4me_domains_report
        import json

        payload = {
            "direct": {
                "streamingcommunity": "https://sc.example/",
                "raiplay": "https://raiplay.it/",
                "youtube": "https://youtube.com/",
                "arte_tv": "https://arte.tv/",
                "netflix": "https://netflix.com/",
                "cineblog001": "https://cb01.example/",
            }
        }

        class FakeResp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, n=-1): return json.dumps(payload).encode("utf-8")

        with patch("urllib.request.urlopen", return_value=FakeResp()):
            report = fetch_stream4me_domains_report("https://raw.example/channels.json")
        self.assertEqual(list(report["domains"].keys()), ["cineblog001"])

        # Foreign fallback + official free (free/ads) + Crunchyroll (flatrate)
        mock_prov = {
            "ok": True,
            "it": {
                "free": [{"provider_id": 300, "provider_name": "Pluto TV"}],
                "flatrate": [{"provider_id": 283, "provider_name": "Crunchyroll"}],
            },
            "results": {
                "IT": {
                    "free": [{"provider_id": 300, "provider_name": "Pluto TV"}],
                    "flatrate": [{"provider_id": 283, "provider_name": "Crunchyroll"}],
                },
                "US": {
                    "flatrate": [{"provider_id": 8, "provider_name": "Netflix"}],
                },
                "FR": {
                    "free": [{"provider_id": 999, "provider_name": "France TV"}],
                },
            },
        }
        with patch("app.streaming._http_get_html_probe", return_value=(False, 404, "", "HTTP 404")), \
             patch("app.tmdb.find_tmdb_id_for_title", return_value=555), \
             patch("app.tmdb.get_tmdb_watch_providers_it", return_value=mock_prov):
            res = check_enabled_services_for_title(
                "Akira",
                year=1988,
                media_type="movie",
                include_all_supported=True,
                archive_enabled=False,
                arte_enabled=False,
                api_key="fake-key",
            )
        self.assertTrue(res["ok"])
        keys = [b["key"] for b in res["available"]]
        self.assertIn("pluto_tv", keys)
        self.assertIn("crunchyroll", keys)
        foreign_codes = [c["country_code"] for c in res["foreign_availability"]]
        self.assertIn("US", foreign_codes)
        self.assertIn("FR", foreign_codes)
        self.assertNotIn("IT", foreign_codes)

    def test_default_active_four_and_custom_order_with_streamingcommunity_meme(self) -> None:
        channels = {
            "cineblog001": "https://cb01.example/",
            "ilgeniodellostreaming_cam": "https://igds.example/",
            "altadefinizione01": "https://ad01.example/",
            "tantifilm": "https://tantifilm.example/",
            "eurostreaming": "https://euro.example/",
        }
        probed: list[str] = []

        # 1) Default: extra JSON sources (tantifilm, eurostreaming) are disabled by default
        with patch("app.streaming._http_get_html_probe", side_effect=lambda u, timeout=2.5: (probed.append(u) or (False, 0, "", "Timeout"))), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value=channels):
            res_def = resolve_live_streaming_search("Roma")
        self.assertFalse(res_def["ok"])
        self.assertEqual(
            [a["source_id"] for a in res_def["attempts"]],
            ["streamingcommunity", "cineblog001", "ilgeniodellostreaming_cam", "altadefinizione01"],
        )
        self.assertFalse(any("tantifilm" in u or "euro.example" in u for u in probed))

        # 2) User moves StreamingCommunity to #2 after Cineblog01 -> Cineblog01 fails, then SC resolves via .meme bridge
        meme_html = '<a href="https://sc-real.example/">StreamingCommunity</a>'
        order_probed: list[str] = []

        def fake_ordered_probe(url: str, timeout: float = 2.5):
            order_probed.append(url)
            if "cb01.example" in url:
                return False, 403, url, "HTTP 403"
            if url == "https://www.streaming-community.meme/":
                return True, 200, url, meme_html
            if url == "https://sc-real.example/it/search?q=Roma":
                return True, 200, url, "<html><title>StreamingCommunity</title><body>Film</body></html>"
            return False, 404, url, "HTTP 404"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_ordered_probe), \
             patch("app.streaming._probe_url_status", return_value=(True, 200, "https://sc-real.example/")), \
             patch("app.streaming._fetch_stream4me_channels_live") as mock_fetch:
            res_ord = resolve_live_streaming_search(
                "Roma",
                fallback_domains={"cineblog001": "https://cb01.example/"},
                domain_order=["cineblog001", "streamingcommunity"],
                enabled_domains={"cineblog001": True, "streamingcommunity": True},
            )
        self.assertTrue(res_ord["ok"])
        self.assertEqual(res_ord["source_id"], "streamingcommunity")
        self.assertNotIn("streaming-community.meme", res_ord["open_url"])
        self.assertEqual(res_ord["open_url"], "https://sc-real.example/it/search?q=Roma")
        self.assertTrue(order_probed[0].startswith("https://cb01.example/"))
        self.assertEqual(order_probed[1], "https://www.streaming-community.meme/")
        mock_fetch.assert_not_called()

    def test_auto_refresh_cooldown_skips_or_retries_on_total_failure(self) -> None:
        from datetime import datetime, timedelta, timezone

        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        stale_iso = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(timespec="seconds")

        # 1) Cooldown NOT expired -> do NOT re-download JSON from GitHub
        with patch("app.streaming._http_get_html_probe", return_value=(False, 0, "", "Timeout")), \
             patch("app.streaming._fetch_stream4me_channels_live") as mock_fetch_cool:
            res_cool = resolve_live_streaming_search(
                "Roma",
                fallback_domains={"cineblog001": "https://old-cb01.example/"},
                domain_order=["streamingcommunity", "cineblog001"],
                enabled_domains={"streamingcommunity": True, "cineblog001": True},
                channels_last_updated=now_iso,
                auto_refresh_cooldown_sec=300.0,
            )
        self.assertFalse(res_cool["ok"])
        self.assertTrue(res_cool["cooldown_active"])
        self.assertFalse(res_cool["channels_refreshed"])
        mock_fetch_cool.assert_not_called()

        # 2) Cooldown EXPIRED -> downloads JSON live, updates domains, retries cascade and succeeds
        def fake_retry_probe(url: str, timeout: float = 2.5):
            if "new-cb01.example" in url:
                return True, 200, url, "<html><title>Cineblog01 Film</title><body>Guarda film</body></html>"
            return False, 0, url, "Timeout"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_retry_probe), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value={"cineblog001": "https://new-cb01.example/"}) as mock_fetch_stale:
            res_stale = resolve_live_streaming_search(
                "Roma",
                fallback_domains={"cineblog001": "https://old-cb01.example/"},
                domain_order=["streamingcommunity", "cineblog001"],
                enabled_domains={"streamingcommunity": True, "cineblog001": True},
                channels_last_updated=stale_iso,
                auto_refresh_cooldown_sec=300.0,
            )
        self.assertTrue(res_stale["ok"])
        self.assertEqual(res_stale["source_id"], "cineblog001")
        self.assertTrue(res_stale["channels_refreshed"])
        self.assertTrue(res_stale["channels_updated_at"])
        self.assertEqual(res_stale["refreshed_domains"]["cineblog001"], "https://new-cb01.example/")
        mock_fetch_stale.assert_called_once()

    def test_fresh_install_defaults_and_dynamic_providers_catalog(self) -> None:
        from app.config import DEFAULT_SETTINGS
        from app.streaming import check_enabled_services_for_title, resolve_provider_home_url
        from app.tmdb import _PROVIDERS_CATALOG_CACHE, get_tmdb_watch_providers_catalog

        # 1) Fresh install defaults
        free_def = DEFAULT_SETTINGS["streaming_free_official"]
        self.assertTrue(free_def["raiplay"])
        self.assertTrue(DEFAULT_SETTINGS["streaming_archive_enabled"])
        self.assertFalse(DEFAULT_SETTINGS["streaming_arte_enabled"])
        self.assertFalse(DEFAULT_SETTINGS["streaming_youtube_enabled"])
        for k in ("mediaset_infinity", "pluto_tv", "rakuten_tv", "chili", "plex"):
            self.assertFalse(free_def[k])

        paid_def = DEFAULT_SETTINGS["streaming_paid_subscriptions"]
        for k in ("netflix", "prime_video", "disney_plus", "now_sky", "apple_tv_plus"):
            self.assertTrue(paid_def[k])
        for k in ("paramount_plus", "crunchyroll", "mubi", "infinity_plus"):
            self.assertFalse(paid_def[k])

        # 2) Home URL resolution (never Google search)
        self.assertEqual(resolve_provider_home_url("Hulu", "https://tmdb.example/hulu"), "https://www.hulu.com/")
        self.assertEqual(
            resolve_provider_home_url("Unknown Regional Service", "https://www.themoviedb.org/movie/1/watch"),
            "https://www.themoviedb.org/movie/1/watch",
        )
        self.assertNotIn("google.", resolve_provider_home_url("Unknown Regional Service", ""))

        # 3) Dynamic IT + foreign providers in check_enabled_services_for_title
        mock_prov = {
            "ok": True,
            "it": {
                "link": "https://www.themoviedb.org/movie/42/watch?locale=IT",
                "flatrate": [{"provider_id": 109, "provider_name": "Timvision"}],
            },
            "results": {
                "IT": {
                    "link": "https://www.themoviedb.org/movie/42/watch?locale=IT",
                    "flatrate": [{"provider_id": 109, "provider_name": "Timvision"}],
                },
                "US": {
                    "link": "https://www.themoviedb.org/movie/42/watch?locale=US",
                    "flatrate": [{"provider_id": 15, "provider_name": "Hulu"}],
                },
            },
        }
        with patch("app.streaming._http_get_html_probe", return_value=(False, 404, "", "HTTP 404")), \
             patch("app.tmdb.find_tmdb_id_for_title", return_value=42), \
             patch("app.tmdb.get_tmdb_watch_providers_it", return_value=mock_prov):
            res = check_enabled_services_for_title(
                "Test Movie",
                year=2024,
                media_type="movie",
                extra_it_providers=[{"provider_id": 109, "provider_name": "Timvision"}],
                foreign_providers=[{"provider_id": 15, "provider_name": "Hulu"}],
                archive_enabled=False,
                arte_enabled=False,
                include_all_supported=True,
                api_key="fake-key",
            )
        by_key = {b["key"]: b for b in res["available"]}
        self.assertIn("tmdb_it_109", by_key)
        self.assertEqual(by_key["tmdb_it_109"]["url"], "https://www.timvision.it/")
        self.assertIn("tmdb_foreign_15", by_key)
        self.assertEqual(by_key["tmdb_foreign_15"]["url"], "https://www.hulu.com/")

        # 4) TMDB watch providers catalog merges movie + tv and separates IT vs foreign
        _PROVIDERS_CATALOG_CACHE.clear()

        def fake_catalog_json(url: str, timeout: float = 8.0):
            if "watch_region=IT" in url and "/movie" in url:
                return {"results": [{"provider_id": 8, "provider_name": "Netflix", "display_priority": 1}]}
            if "watch_region=IT" in url and "/tv" in url:
                return {"results": [{"provider_id": 109, "provider_name": "Timvision", "display_priority": 5}]}
            return {
                "results": [
                    {"provider_id": 8, "provider_name": "Netflix", "display_priority": 1},
                    {"provider_id": 15, "provider_name": "Hulu", "display_priority": 3},
                ]
            }

        with patch("app.tmdb._http_get_json", side_effect=fake_catalog_json):
            cat = get_tmdb_watch_providers_catalog("fake-key", region="IT")
        self.assertTrue(cat["ok"])
        self.assertEqual([p["provider_id"] for p in cat["it_providers"]], [8, 109])
        self.assertEqual([p["provider_id"] for p in cat["foreign_providers"]], [15])

    def test_streaming_preserves_anime_media_type_and_maps_tmdb_to_tv(self) -> None:
        from app.streaming import check_enabled_services_for_title

        seen_tmdb_urls: list[str] = []

        def fake_http_json(url: str, timeout: float = 6.0):
            seen_tmdb_urls.append(url)
            if "/tv/456/watch/providers" in url:
                return {"results": {"IT": {"flatrate": [{"provider_id": 283, "provider_name": "Crunchyroll"}]}}}
            return {"results": []}

        with patch("app.tmdb._http_get_json", side_effect=fake_http_json):
            res = check_enabled_services_for_title(
                "I Simpson",
                media_type="anime",
                tmdb_id=456,
                raiplay_enabled=False,
                paid_subscriptions={"crunchyroll": True},
                archive_enabled=False,
                arte_enabled=False,
                api_key="fake-key",
            )
        self.assertTrue(res["ok"])
        self.assertTrue(any("/tv/456/watch/providers" in u for u in seen_tmdb_urls))
        self.assertEqual([b["key"] for b in res["available"]], ["crunchyroll"])

        # resolve_live_streaming_search with media_type='anime' routes to dedicated anime list (not movie/tv list)
        aw_html = (
            '<html><body>'
            '<a class="name" href="/play/naruto.abc12" data-jtitle="Naruto">Naruto</a>'
            '</body></html>'
        )
        with patch("app.streaming._http_get_html_probe", return_value=(True, 200, "https://aw.example/search?keyword=Naruto", aw_html)), \
             patch("app.streaming._fetch_stream4me_channels_live") as mock_fetch_anime:
            free_res = resolve_live_streaming_search(
                "Naruto",
                media_type="anime",
                fallback_domains={"animeworld": "https://aw.example/", "altadefinizione01": "https://ad01.example/"},
                domain_order=["altadefinizione01"],
                enabled_domains={"altadefinizione01": True},
                anime_domain_order=["animeworld"],
                anime_enabled_domains={"animeworld": True},
                raiplay_enabled=False,
            )
        self.assertTrue(free_res["ok"])
        self.assertEqual(free_res["media_type"], "anime")
        self.assertEqual(free_res["source_id"], "animeworld")
        self.assertEqual(free_res["outcome"], "exact_match")
        self.assertEqual(free_res["open_url"], "https://aw.example/play/naruto.abc12")
        mock_fetch_anime.assert_not_called()

    def test_anime_routing_vs_movie_tv_and_meme_non_regression(self) -> None:
        import html as html_lib
        import json

        # 1) Movie/TV routing keeps movie/tv list untouched
        with patch("app.streaming._http_get_html_probe", return_value=(True, 200, "https://ad01.example/?s=Matrix", "<html><title>Altadefinizione</title><body>Film</body></html>")):
            movie_res = resolve_live_streaming_search(
                "Matrix",
                media_type="movie",
                fallback_domains={"altadefinizione01": "https://ad01.example/", "animeworld": "https://aw.example/"},
                domain_order=["altadefinizione01"],
                enabled_domains={"altadefinizione01": True},
                anime_domain_order=["animeworld"],
                anime_enabled_domains={"animeworld": True},
            )
        self.assertTrue(movie_res["ok"])
        self.assertEqual(movie_res["source_id"], "altadefinizione01")

        # 2) Anime mode: StreamingCommunity moved to #2 via .meme bridge, never appends /it/search?q= to .meme
        meme_html = '<a href="https://sc-anime.example/">StreamingCommunity</a>'
        sc_payload = {
            "props": {
                "locale": "it",
                "titles": [{"id": 77, "slug": "cowboy-bebop", "name": "Cowboy Bebop", "release_date": "1998-04-03"}],
            }
        }
        sc_inertia = f'<div id="app" data-page="{html_lib.escape(json.dumps(sc_payload), quote=True)}"></div>'
        probed_urls: list[str] = []

        def fake_meme_anime(url: str, timeout: float = 2.5):
            probed_urls.append(url)
            self.assertNotIn("streaming-community.meme/it/search", url)
            if "aw.example" in url:
                return True, 200, url, "<html><body>Nessun risultato anime</body></html>"
            if url == "https://www.streaming-community.meme/":
                return True, 200, url, meme_html
            if url == "https://sc-anime.example/it/search?q=Cowboy%20Bebop":
                return True, 200, url, sc_inertia
            return False, 404, url, "HTTP 404"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_meme_anime), \
             patch("app.streaming._probe_url_status", return_value=(True, 200, "https://sc-anime.example/")):
            res_sc = resolve_live_streaming_search(
                "Cowboy Bebop",
                year=1998,
                media_type="anime",
                fallback_domains={"animeworld": "https://aw.example/"},
                anime_domain_order=["animeworld", "streamingcommunity"],
                anime_enabled_domains={"animeworld": True, "streamingcommunity": True},
            )
        self.assertTrue(res_sc["ok"])
        self.assertEqual(res_sc["source_id"], "streamingcommunity")
        self.assertEqual(res_sc["outcome"], "exact_match")
        self.assertEqual(res_sc["open_url"], "https://sc-anime.example/it/titles/77-cowboy-bebop")
        self.assertNotIn("streaming-community.meme", res_sc["open_url"])

        # 3) StreamingCommunity disabled -> .meme is never queried
        probed_disabled: list[str] = []

        def fake_sc_disabled(url: str, timeout: float = 2.5):
            probed_disabled.append(url)
            return True, 200, url, '<html><body><a class="name" href="/play/cowboy-bebop.x1">Cowboy Bebop</a></body></html>'

        with patch("app.streaming._http_get_html_probe", side_effect=fake_sc_disabled):
            res_no_sc = resolve_live_streaming_search(
                "Cowboy Bebop",
                media_type="anime",
                fallback_domains={"animeworld": "https://aw.example/"},
                anime_domain_order=["animeworld"],
                anime_enabled_domains={"streamingcommunity": False, "animeworld": True},
            )
        self.assertTrue(res_no_sc["ok"])
        self.assertEqual(res_no_sc["source_id"], "animeworld")
        self.assertFalse(any("streaming-community.meme" in u for u in probed_disabled))

        # 4) StreamingCommunity in anime mode without Inertia SSR data-page -> unverifiable (NEVER blind search!)
        def fake_sc_no_inertia(url: str, timeout: float = 2.5):
            if url == "https://www.streaming-community.meme/":
                return True, 200, url, meme_html
            return True, 200, url, '<html><body><div id="app"></div><script type="module" src="/app.js"></script></body></html>'

        with patch("app.streaming._http_get_html_probe", side_effect=fake_sc_no_inertia), \
             patch("app.streaming._probe_url_status", return_value=(True, 200, "https://sc-anime.example/")):
            res_sc_js = resolve_live_streaming_search(
                "Cowboy Bebop",
                media_type="anime",
                anime_domain_order=["streamingcommunity"],
                anime_enabled_domains={"streamingcommunity": True},
            )
        self.assertFalse(res_sc_js["ok"])
        self.assertEqual(res_sc_js["open_url"], "")
        self.assertEqual(res_sc_js["attempts"][0]["outcome"], "unverifiable")

    def test_anime_custom_order_parallel_winner_and_custom_sources(self) -> None:
        import html as html_lib
        import json
        import time as time_mod
        from app.streaming import normalize_anime_custom_sources

        # Custom source normalization: rejects non-http(s), avoids built-in ID collisions
        norm_c = normalize_anime_custom_sources([
            {"id": "animeunity", "name": "Collision", "url": "https://my-anime.example/", "search_path": "search?q={q}"},
            {"id": "bad_scheme", "name": "FTP", "url": "ftp://bad.example/"},
            {"id": "custom_no_tpl", "name": "NoTemplate", "url": "https://notpl.example/"},
        ])
        self.assertEqual(len(norm_c), 2)
        self.assertNotEqual(norm_c[0]["id"], "animeunity")
        self.assertTrue(norm_c[0]["id"].startswith("custom_anime_"))
        self.assertEqual(norm_c[0]["search_path"], "search?q={q}")
        self.assertEqual(norm_c[1]["search_path"], "")

        # AnimeWorld at #1 is slower than StreamingCommunity at #3, yet AnimeWorld MUST win strictly by order
        meme_html = '<a href="https://sc.example/">StreamingCommunity</a>'
        sc_payload = {"props": {"locale": "it", "titles": [{"id": 9, "slug": "akira", "name": "Akira", "release_date": "1988-07-16"}]}}
        sc_inertia = f'<div id="app" data-page="{html_lib.escape(json.dumps(sc_payload), quote=True)}"></div>'
        aw_html = '<html><body><a class="name" href="/play/akira.z9" data-jtitle="Akira">Akira</a></body></html>'
        events: list[dict] = []

        def fake_parallel(url: str, timeout: float = 2.5):
            if "aw.example" in url:
                time_mod.sleep(0.06)
                return True, 200, url, aw_html
            if "toon.example" in url:
                return True, 200, url, "<html><body>Anime catalogo</body></html>"
            if url == "https://www.streaming-community.meme/":
                return True, 200, url, meme_html
            if "sc.example" in url:
                return True, 200, url, sc_inertia
            return False, 404, url, "HTTP 404"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_parallel), \
             patch("app.streaming._probe_url_status", return_value=(True, 200, "https://sc.example/")):
            res = resolve_live_streaming_search(
                "Akira",
                year=1988,
                media_type="anime",
                fallback_domains={"animeworld": "https://aw.example/", "toonitalia": "https://toon.example/"},
                anime_domain_order=["animeworld", "toonitalia", "streamingcommunity"],
                anime_enabled_domains={"animeworld": True, "toonitalia": True, "streamingcommunity": True},
                progress_cb=events.append,
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source_id"], "animeworld")
        self.assertEqual(res["open_url"], "https://aw.example/play/akira.z9")
        checked_ev = [e for e in events if e.get("event") == "checked"]
        self.assertEqual(checked_ev[0]["index"], 0)
        self.assertEqual(checked_ev[0]["source_id"], "animeworld")
        self.assertTrue(checked_ev[0]["ok"])

    def test_anime_exact_vs_ambiguous_vs_partial_and_romaji_fallback(self) -> None:
        # 1) Partial match rejected ("Amici" must NOT match "Bigfoot e i suoi amici")
        partial_html = '<html><body><a class="name" href="/play/bigfoot-e-i-suoi-amici.1">Bigfoot e i suoi amici</a></body></html>'
        with patch("app.streaming._http_get_html_probe", return_value=(True, 200, "https://aw.example/search?keyword=Amici", partial_html)):
            res_part = resolve_live_streaming_search(
                "Amici",
                year=1985,
                media_type="anime",
                fallback_domains={"animeworld": "https://aw.example/"},
                anime_domain_order=["animeworld"],
                anime_enabled_domains={"animeworld": True},
            )
        self.assertFalse(res_part["ok"])
        self.assertEqual(res_part["status"], "not_found")
        self.assertEqual(res_part["open_url"], "")
        self.assertEqual(res_part["attempts"][0]["outcome"], "not_found")

        # 2) SUB + (ITA) on AnimeWorld -> ambiguous_match (opens search results page, not a single version)
        amb_html = (
            '<html><body>'
            '<a class="name" href="/play/naruto.sub1" data-jtitle="Naruto">Naruto</a>'
            '<a class="name" href="/play/naruto-ita.dub2" data-jtitle="Naruto (ITA)">Naruto (ITA)</a>'
            '</body></html>'
        )
        with patch("app.streaming._http_get_html_probe", return_value=(True, 200, "https://aw.example/search?keyword=Naruto", amb_html)):
            res_amb = resolve_live_streaming_search(
                "Naruto",
                year=2002,
                media_type="anime",
                fallback_domains={"animeworld": "https://aw.example/"},
                anime_domain_order=["animeworld"],
                anime_enabled_domains={"animeworld": True},
            )
        self.assertTrue(res_amb["ok"])
        self.assertEqual(res_amb["outcome"], "ambiguous_match")
        self.assertEqual(res_amb["match_mode"], "search")
        self.assertEqual(res_amb["open_url"], "https://aw.example/search?keyword=Naruto")

        # 3) AnimeSaturn filter?key={q} + Romaji fallback (skips Kanji-only title_orig; retries Latin Romaji)
        as_queries: list[str] = []

        def fake_as(url: str, timeout: float = 2.5):
            as_queries.append(url)
            if "Shingeki%20no%20Kyojin" in url:
                return (
                    True,
                    200,
                    url,
                    '<html><body><a href="/anime/shingeki-no-kyojin-abc12">TV 8.90 Shingeki no Kyojin 07 Aprile 2013 · 25 ep</a></body></html>',
                )
            return True, 200, url, "<html><body>AnimeSaturn ricerca: nessun risultato</body></html>"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_as):
            res_romaji = resolve_live_streaming_search(
                "L'attacco dei giganti",
                title_orig="Shingeki no Kyojin",
                year=2013,
                media_type="anime",
                fallback_domains={"animesaturn": "https://as.example/"},
                anime_domain_order=["animesaturn"],
                anime_enabled_domains={"animesaturn": True},
            )
        self.assertTrue(res_romaji["ok"])
        self.assertEqual(res_romaji["outcome"], "exact_match")
        self.assertEqual(res_romaji["open_url"], "https://as.example/anime/shingeki-no-kyojin-abc12")
        self.assertEqual(len(as_queries), 2)
        self.assertTrue(as_queries[0].startswith("https://as.example/filter?key="))

        # 4) Kanji-only title_orig is skipped (only 1 query sent), and missing year on card does NOT discard exact match
        kanji_queries: list[str] = []
        with patch(
            "app.streaming._http_get_html_probe",
            side_effect=lambda u, timeout=2.5: (kanji_queries.append(u) or (True, 200, u, "<html><body>Anime</body></html>")),
        ):
            resolve_live_streaming_search(
                "Frieren",
                title_orig="葬送のフリーレン",
                year=2023,
                media_type="anime",
                fallback_domains={"animeworld": "https://aw.example/"},
                anime_domain_order=["animeworld"],
                anime_enabled_domains={"animeworld": True},
            )
        self.assertEqual(len(kanji_queries), 1)

    def test_anime_all_not_found_never_falls_back_to_animeunity_and_distinguishes_outcomes(self) -> None:
        # 1) All sites return 0 hits or SPA/410/parked -> NO site opened, NO AnimeUnity fallback, NO DNS hint!
        def fake_mixed(url: str, timeout: float = 2.5):
            if "au.example" in url:
                return True, 200, url, "<html><title>AnimeUnity</title><body>Anime streaming</body></html>"
            if "as.example" in url:
                return True, 200, url, "<html><title>AnimeSaturn</title><body>Anime ricerca 0 risultati</body></html>"
            if "af.example" in url:
                return False, 410, url, "HTTP 410"
            if "aw.example" in url:
                return False, 403, url, "HTTP 403 Cloudflare"
            if "parked.example" in url:
                return True, 200, "https://domainname.de/sale", "<html><title>Domain for sale</title><body>Buy domains</body></html>"
            return False, 404, url, "HTTP 404"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_mixed), \
             patch("app.streaming._fetch_stream4me_channels_live") as mock_fetch_no_trigger:
            res = resolve_live_streaming_search(
                "Anime Inesistente XYZ",
                media_type="anime",
                fallback_domains={
                    "animeunity": "https://au.example/",
                    "animesaturn": "https://as.example/",
                    "animeforce": "https://af.example/",
                    "animeworld": "https://aw.example/",
                    "animealtadefinizione": "https://parked.example/",
                },
                anime_domain_order=["animeunity", "animesaturn", "animeforce", "animeworld", "animealtadefinizione"],
                anime_enabled_domains={
                    "streamingcommunity": False,
                    "animeunity": True,
                    "animesaturn": True,
                    "animeforce": True,
                    "animeworld": True,
                    "animealtadefinizione": True,
                },
            )
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "not_found")
        self.assertEqual(res["open_url"], "")
        self.assertEqual(res["search_url"], "")
        self.assertEqual(res["source_id"], "")
        self.assertFalse(res["dns_hint"])
        self.assertNotIn("1.1.1.1", res["message"])
        self.assertNotIn("8.8.8.8", res["message"])
        # Cooldown auto-refresh MUST NOT fire because AnimeSaturn was online with 0 riscontri
        mock_fetch_no_trigger.assert_not_called()

        by_id = {a["source_id"]: a for a in res["attempts"]}
        self.assertEqual([a["source_id"] for a in res["attempts"]], ["animeunity", "animesaturn", "animeforce", "animeworld", "animealtadefinizione"])
        self.assertEqual(by_id["animeunity"]["outcome"], "unverifiable")
        self.assertIn("SPA", by_id["animeunity"]["reason"])
        self.assertEqual(by_id["animesaturn"]["outcome"], "not_found")
        self.assertEqual(by_id["animeforce"]["outcome"], "offline")
        self.assertIn("410", by_id["animeforce"]["reason"])
        self.assertEqual(by_id["animeworld"]["outcome"], "unverifiable")
        self.assertIn("Cloudflare 403", by_id["animeworld"]["reason"])
        self.assertEqual(by_id["animealtadefinizione"]["outcome"], "offline")
        self.assertIn("parcheggiato", by_id["animealtadefinizione"]["reason"])

        # 2) Real network/DNS/TCP reset error -> DNS hint IS shown
        with patch("app.streaming._http_get_html_probe", return_value=(False, 0, "", "Reset connessione TCP / possibile blocco DNS")), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value={}):
            res_dns = resolve_live_streaming_search(
                "Naruto",
                media_type="anime",
                fallback_domains={"animeworld": "https://aw.example/"},
                anime_domain_order=["animeworld"],
                anime_enabled_domains={"streamingcommunity": False, "animeworld": True},
            )
        self.assertFalse(res_dns["ok"])
        self.assertTrue(res_dns["dns_hint"])
        self.assertIn("1.1.1.1", res_dns["message"])
        self.assertIn("8.8.8.8", res_dns["message"])

    def test_anime_shared_cooldown_refresh_and_gzip_and_settings_preservation(self) -> None:
        import gzip
        import json
        import tempfile
        from datetime import datetime, timedelta, timezone
        from pathlib import Path
        from app.config import load_settings
        from app.streaming import _decode_http_body_bytes, fetch_stream4me_domains_report

        # 1) Gzip decoding within 1 MB cap
        sample_html = "<html><body>AnimeSaturn Gzip OK</body></html>"
        gz_bytes = gzip.compress(sample_html.encode("utf-8"))
        self.assertEqual(_decode_http_body_bytes(gz_bytes, content_encoding="gzip"), sample_html)

        # 2) Shared cooldown: triggers on offline failure when expired, preserves manual anime overrides
        stale_iso = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(timespec="seconds")

        def fake_retry(url: str, timeout: float = 2.5):
            if "new-aw.example" in url:
                return True, 200, url, '<html><body><a class="name" href="/play/bleach.b1">Bleach</a></body></html>'
            return False, 0, "", "Timeout"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_retry), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value={"animeworld": "https://new-aw.example/"}) as mock_fetch:
            res_ref = resolve_live_streaming_search(
                "Bleach",
                media_type="anime",
                fallback_domains={"animeworld": "https://old-aw.example/"},
                anime_fallback_domains={"animesaturn": "https://manual-as.example/"},
                anime_domain_order=["animeworld"],
                anime_enabled_domains={"streamingcommunity": False, "animeworld": True},
                channels_last_updated=stale_iso,
                auto_refresh_cooldown_sec=300.0,
            )
        self.assertTrue(res_ref["ok"])
        self.assertTrue(res_ref["channels_refreshed"])
        self.assertEqual(res_ref["refreshed_domains"]["animeworld"], "https://new-aw.example/")
        self.assertNotIn("animesaturn", res_ref["refreshed_domains"])
        mock_fetch.assert_called_once()

        # 3) discoveryplus and justwatch excluded from channels.json report
        payload = {"direct": {"discoveryplus": "https://d.example/", "justwatch": "https://j.example/", "animeworld": "https://aw.example/"}}

        class FakeResp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, n=-1): return json.dumps(payload).encode("utf-8")

        with patch("urllib.request.urlopen", return_value=FakeResp()):
            rep = fetch_stream4me_domains_report("https://raw.example/channels.json")
        self.assertEqual(list(rep["domains"].keys()), ["animeworld"])

        # 4) Existing settings.json preserves Movie/TV preferences while adding anime defaults cleanly
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "settings.json"
            existing = {
                "streaming_domain_order": ["altadefinizione01", "streamingcommunity"],
                "streaming_enabled_domains": {"altadefinizione01": True, "streamingcommunity": False},
                "streaming_fallback_domains": {"altadefinizione01": "https://custom-ad01.example/"},
            }
            sp.write_text(json.dumps(existing), encoding="utf-8")
            loaded = load_settings(sp)
        self.assertEqual(loaded["streaming_domain_order"], ["altadefinizione01", "streamingcommunity"])
        self.assertFalse(loaded["streaming_enabled_domains"]["streamingcommunity"])
        self.assertEqual(loaded["streaming_fallback_domains"]["altadefinizione01"], "https://custom-ad01.example/")
        self.assertEqual(
            loaded["streaming_anime_domain_order"],
            ["streamingcommunity", "animeunity", "animesaturn", "animeforce", "animeworld"],
        )
        self.assertTrue(loaded["streaming_anime_enabled_domains"]["animeworld"])
        self.assertEqual(loaded["streaming_anime_custom_sources"], [])

    def test_animeunity_json_resolver_exact_ambiguous_not_found_and_degradation(self) -> None:
        import json

        # 1) Exact match via /api/search?q=... -> direct /anime/<id>-<slug> URL
        au_exact_json = json.dumps({
            "data": [
                {"id": 4934, "slug": "the-apothecary-diaries", "title": "The Apothecary Diaries", "title_it": "Il monologo della speziale", "year": 2023, "type": "tv"},
                {"id": 5802, "slug": "the-apothecary-diaries-2", "title": "The Apothecary Diaries 2", "title_it": "Il monologo della speziale 2", "year": 2025, "type": "tv"},
            ],
            "count": 2,
            "hasMore": False,
        })
        seen_urls: list[str] = []

        def fake_au_exact(url: str, timeout: float = 2.5):
            seen_urls.append(url)
            return True, 200, url, au_exact_json

        with patch("app.streaming._http_get_html_probe", side_effect=fake_au_exact):
            res = resolve_live_streaming_search(
                "Il monologo della Speziale",
                title_orig="薬屋のひとりごと",
                year=2023,
                media_type="anime",
                fallback_domains={"animeunity": "https://au.example/"},
                anime_domain_order=["animeunity"],
                anime_enabled_domains={"streamingcommunity": False, "animeunity": True},
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["source_id"], "animeunity")
        self.assertEqual(res["outcome"], "exact_match")
        self.assertEqual(res["match_mode"], "direct")
        self.assertEqual(res["open_url"], "https://au.example/anime/4934-the-apothecary-diaries")
        self.assertTrue(seen_urls[0].startswith("https://au.example/api/search?q="))

        # 2) Ambiguous match (2 exact titles same year) -> opens /archive?query=...
        au_amb_json = json.dumps({
            "data": [
                {"id": 100, "slug": "frieren", "title": "Frieren", "title_it": "Frieren", "year": 2023},
                {"id": 101, "slug": "frieren-ita", "title": "Frieren (ITA)", "title_it": "Frieren (ITA)", "year": 2023},
            ],
            "count": 2,
            "hasMore": False,
        })
        with patch("app.streaming._http_get_html_probe", return_value=(True, 200, "https://au.example/api/search?q=Frieren", au_amb_json)):
            res_amb = resolve_live_streaming_search(
                "Frieren",
                year=2023,
                media_type="anime",
                fallback_domains={"animeunity": "https://au.example/"},
                anime_domain_order=["animeunity"],
                anime_enabled_domains={"streamingcommunity": False, "animeunity": True},
            )
        self.assertTrue(res_amb["ok"])
        self.assertEqual(res_amb["outcome"], "ambiguous_match")
        self.assertEqual(res_amb["match_mode"], "search")
        self.assertEqual(res_amb["open_url"], "https://au.example/archive?query=Frieren")

        # 3) Fuzzy unrelated results from /api/search -> rejected as not_found
        au_fuzzy_json = json.dumps({
            "data": [
                {"id": 2740, "slug": "anime-gataris", "title": "Anime-Gataris", "title_it": None, "year": 2017},
            ],
            "count": 1,
            "hasMore": False,
        })
        with patch("app.streaming._http_get_html_probe", return_value=(True, 200, "https://au.example/api/search?q=Inesistente", au_fuzzy_json)):
            res_nf = resolve_live_streaming_search(
                "Anime Inesistente XYZ",
                media_type="anime",
                fallback_domains={"animeunity": "https://au.example/"},
                anime_domain_order=["animeunity"],
                anime_enabled_domains={"streamingcommunity": False, "animeunity": True},
            )
        self.assertFalse(res_nf["ok"])
        self.assertEqual(res_nf["attempts"][0]["outcome"], "not_found")

        # 4) Cloudflare 403 or HTML SPA response -> degrades cleanly to unverifiable and continues to AnimeSaturn
        as_hit = '<html><body><a href="/anime/akira-xyz12">TV 8.50 Akira 1988</a></body></html>'

        def fake_au_cf_then_as(url: str, timeout: float = 2.5):
            if "au.example" in url:
                return False, 403, url, "HTTP 403 Cloudflare"
            if "as.example" in url:
                return True, 200, url, as_hit
            return False, 404, url, "HTTP 404"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_au_cf_then_as):
            res_deg = resolve_live_streaming_search(
                "Akira",
                year=1988,
                media_type="anime",
                fallback_domains={"animeunity": "https://au.example/", "animesaturn": "https://as.example/"},
                anime_domain_order=["animeunity", "animesaturn"],
                anime_enabled_domains={"streamingcommunity": False, "animeunity": True, "animesaturn": True},
            )
        self.assertTrue(res_deg["ok"])
        self.assertEqual(res_deg["source_id"], "animesaturn")
        self.assertEqual(res_deg["skipped"][0]["source_id"], "animeunity")
        self.assertEqual(res_deg["skipped"][0]["outcome"], "unverifiable")

    def test_tmdb_anime_latin_titles_fallback_cap_dedup_and_saturn_world_match(self) -> None:
        from app.streaming import _build_anime_search_queries
        from app.tmdb import _ANIME_LATIN_TITLES_CACHE, get_tmdb_anime_latin_titles

        _ANIME_LATIN_TITLES_CACHE.clear()
        tmdb_payload = {
            "id": 220542,
            "name": "The Apothecary Diaries",
            "original_name": "薬屋のひとりごと",
            "alternative_titles": {
                "results": [
                    {"iso_3166_1": "CN", "title": "药屋少女的呢喃", "type": ""},
                    {"iso_3166_1": "JP", "title": "Kusuriya no Hitorigoto", "type": "Romaji"},
                    {"iso_3166_1": "JP", "title": "Kusuriya no Hitorigoto 2nd Season", "type": ""},
                    {"iso_3166_1": "US", "title": "The Apothecary Diaries", "type": ""},
                    {"iso_3166_1": "US", "title": "AD", "type": "acronym"},
                    {"iso_3166_1": "US", "title": "Apothecary's Soliloquy", "type": "literal translation"},
                    {"iso_3166_1": "FR", "title": "Les Carnets de l'apothicaire", "type": ""},
                ]
            },
        }
        with patch("app.tmdb._http_get_json", return_value=tmdb_payload) as mock_tmdb:
            latin_titles = get_tmdb_anime_latin_titles("Il monologo della Speziale", year=2023, tmdb_id=220542, api_key="fake-key")
            # Second call hits 12h TTL cache
            latin_cached = get_tmdb_anime_latin_titles("Il monologo della Speziale", year=2023, tmdb_id=220542, api_key="fake-key")
        self.assertEqual(mock_tmdb.call_count, 1)
        self.assertEqual(latin_titles, latin_cached)
        self.assertEqual(latin_titles[:3], ["The Apothecary Diaries", "Kusuriya no Hitorigoto", "Apothecary's Soliloquy"])
        self.assertNotIn("AD", latin_titles)
        self.assertNotIn("Kusuriya no Hitorigoto 2nd Season", latin_titles)

        # Query builder caps at 4 distinct queries and deduplicates normalized titles
        queries, targets = _build_anime_search_queries(
            "Il monologo della Speziale",
            "薬屋のひとりごと",
            extra_latin_titles=latin_titles,
            max_queries=4,
        )
        self.assertEqual(len(queries), 4)
        self.assertEqual(queries[:3], ["Il monologo della Speziale", "The Apothecary Diaries", "Kusuriya no Hitorigoto"])
        self.assertGreaterEqual(len(targets), 4)

        # Live-like AnimeSaturn fallback: title_it -> 0 hits, en-US -> SUB + ITA 2023 -> ambiguous_match
        as_queries: list[str] = []

        def fake_saturn(url: str, timeout: float = 2.5):
            as_queries.append(url)
            if "The%20Apothecary%20Diaries" in url:
                return (
                    True,
                    200,
                    url,
                    (
                        '<html><body>'
                        '<a href="/anime/the-apothecary-diaries-UybcL">TV The Apothecary Diaries 22 Ottobre 2023 · 24 ep</a>'
                        '<a href="/anime/the-apothecary-diaries-ita-GQEVt">TV The Apothecary Diaries (ITA) 22 Ottobre 2023 · 24 ep</a>'
                        '<a href="/anime/the-apothecary-diaries-2-MuLL4">TV The Apothecary Diaries 2 10 Gennaio 2025 · 24 ep</a>'
                        '</body></html>'
                    ),
                )
            return True, 200, url, "<html><body>Nessun risultato</body></html>"

        with patch("app.tmdb._http_get_json", return_value=tmdb_payload), \
             patch("app.streaming._http_get_html_probe", side_effect=fake_saturn):
            res_as = resolve_live_streaming_search(
                "Il monologo della Speziale",
                title_orig="薬屋のひとりごと",
                year=2023,
                media_type="anime",
                tmdb_api_key="fake-key",
                tmdb_id=220542,
                fallback_domains={"animesaturn": "https://as.example/"},
                anime_domain_order=["animesaturn"],
                anime_enabled_domains={"streamingcommunity": False, "animesaturn": True},
            )
        self.assertTrue(res_as["ok"])
        self.assertEqual(res_as["outcome"], "ambiguous_match")
        self.assertEqual(res_as["match_mode"], "search")
        self.assertEqual(res_as["open_url"], "https://as.example/filter?key=The%20Apothecary%20Diaries")
        self.assertEqual(len(as_queries), 2)

        # AnimeWorld fallback: title_it -> unrelated sidebar, en-US -> exact single match via data-jtitle
        def fake_world(url: str, timeout: float = 2.5):
            if "The%20Apothecary%20Diaries" in url:
                return (
                    True,
                    200,
                    url,
                    '<html><body><a class="name" href="/play/the-apothecary-diaries.3KzbH" data-jtitle="Kusuriya no Hitorigoto">The Apothecary Diaries</a></body></html>',
                )
            return True, 200, url, '<html><body><a class="name" href="/play/one-piece.1">One Piece</a></body></html>'

        with patch("app.tmdb._http_get_json", return_value=tmdb_payload), \
             patch("app.streaming._http_get_html_probe", side_effect=fake_world):
            res_aw = resolve_live_streaming_search(
                "Il monologo della Speziale",
                title_orig="薬屋のひとりごと",
                year=2023,
                media_type="anime",
                tmdb_api_key="fake-key",
                tmdb_id=220542,
                fallback_domains={"animeworld": "https://aw.example/"},
                anime_domain_order=["animeworld"],
                anime_enabled_domains={"streamingcommunity": False, "animeworld": True},
            )
        self.assertTrue(res_aw["ok"])
        self.assertEqual(res_aw["outcome"], "exact_match")
        self.assertEqual(res_aw["open_url"], "https://aw.example/play/the-apothecary-diaries.3KzbH")

    def test_http_410_404_5xx_parked_labels_and_dns_hint_isolation(self) -> None:
        from app.config import DEFAULT_SETTINGS

        # Confirm StreamingCommunity remains #1 default across Film/TV AND Anime
        self.assertEqual(DEFAULT_SETTINGS["streaming_domain_order"][0], "streamingcommunity")
        self.assertEqual(DEFAULT_SETTINGS["streaming_anime_domain_order"][0], "streamingcommunity")
        self.assertEqual(
            DEFAULT_SETTINGS["streaming_anime_domain_order"],
            ["streamingcommunity", "animeunity", "animesaturn", "animeforce", "animeworld"],
        )

        # HTTP 410, 404, 502, parked -> specific Italian labels and dns_hint=False
        def fake_http_errors(url: str, timeout: float = 2.5):
            if "af.example" in url:
                return False, 410, url, "HTTP 410"
            if "as.example" in url:
                return False, 404, url, "HTTP 404"
            if "aw.example" in url:
                return False, 502, url, "HTTP 502"
            if "park.example" in url:
                return True, 200, "https://sedo.com/park", "<html><title>Buy this domain - Sedo</title><body>Domain for sale</body></html>"
            return False, 404, url, "HTTP 404"

        with patch("app.streaming._http_get_html_probe", side_effect=fake_http_errors), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value={}):
            res = resolve_live_streaming_search(
                "Akira",
                media_type="anime",
                fallback_domains={
                    "animeforce": "https://af.example/",
                    "animesaturn": "https://as.example/",
                    "animeworld": "https://aw.example/",
                    "animealtadefinizione": "https://park.example/",
                },
                anime_domain_order=["animeforce", "animesaturn", "animeworld", "animealtadefinizione"],
                anime_enabled_domains={
                    "streamingcommunity": False,
                    "animeforce": True,
                    "animesaturn": True,
                    "animeworld": True,
                    "animealtadefinizione": True,
                },
            )
        self.assertFalse(res["ok"])
        self.assertFalse(res["dns_hint"])
        self.assertNotIn("1.1.1.1", res["message"])
        by_id = {a["source_id"]: a for a in res["attempts"]}
        self.assertEqual(by_id["animeforce"]["reason"], "sito dismesso (HTTP 410)")
        self.assertFalse(by_id["animeforce"]["is_network_error"])
        self.assertEqual(by_id["animesaturn"]["reason"], "non raggiungibile (HTTP 404)")
        self.assertFalse(by_id["animesaturn"]["is_network_error"])
        self.assertEqual(by_id["animeworld"]["reason"], "errore server (HTTP 502)")
        self.assertFalse(by_id["animeworld"]["is_network_error"])
        self.assertEqual(by_id["animealtadefinizione"]["reason"], "dominio scaduto o parcheggiato")
        self.assertFalse(by_id["animealtadefinizione"]["is_network_error"])

        # Timeout error -> dns_hint=True
        with patch("app.streaming._http_get_html_probe", return_value=(False, 0, "", "Timeout")), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value={}):
            res_to = resolve_live_streaming_search(
                "Akira",
                media_type="anime",
                fallback_domains={"animeforce": "https://af.example/"},
                anime_domain_order=["animeforce"],
                anime_enabled_domains={"streamingcommunity": False, "animeforce": True},
            )
        self.assertFalse(res_to["ok"])
        self.assertTrue(res_to["dns_hint"])
        self.assertTrue(res_to["attempts"][0]["is_network_error"])
        self.assertIn("1.1.1.1", res_to["message"])

    def test_anime_winner_returns_immediately_without_waiting_slow_worker(self) -> None:
        import time as _time

        def fake_probe(url: str, timeout: float = 2.5):
            if "as.example" in url:
                html_as = '<a href="/anime/cowboy-bebop-abc12" title="Cowboy Bebop">Cowboy Bebop (1998)</a>'
                return True, 200, url, html_as
            if "aw.example" in url:
                _time.sleep(1.5)
                return False, 0, "", "Timeout"
            return False, 404, url, "HTTP 404"

        t0 = _time.monotonic()
        with patch("app.streaming._http_get_html_probe", side_effect=fake_probe):
            res = resolve_live_streaming_search(
                "Cowboy Bebop",
                year=1998,
                media_type="anime",
                fallback_domains={"animesaturn": "https://as.example/", "animeworld": "https://aw.example/"},
                anime_domain_order=["animesaturn", "animeworld"],
                anime_enabled_domains={"streamingcommunity": False, "animesaturn": True, "animeworld": True},
            )
        elapsed = _time.monotonic() - t0
        self.assertTrue(res["ok"])
        self.assertEqual(res["source_id"], "animesaturn")
        self.assertLess(elapsed, 0.7, f"Winner #1 blocked waiting slow worker #2 ({elapsed:.2f}s)")

    def test_movie_parallel_strict_priority_order_and_fast_return(self) -> None:
        import time as _time

        def fake_probe(url: str, timeout: float = 2.5):
            if "cb01.example" in url:
                _time.sleep(0.12)
                return True, 200, url, "<html><title>Cineblog01 Film</title><body>Guarda film</body></html>"
            if "ad01.example" in url:
                # Faster than #1, must NEVER overtake #1
                return True, 200, url, "<html><title>Altadefinizione Film</title><body>Guarda film</body></html>"
            if "igds.example" in url:
                # Very slow #3, must NOT block return once #1 wins
                _time.sleep(1.5)
                return False, 0, "", "Timeout"
            return False, 404, url, "HTTP 404"

        t0 = _time.monotonic()
        with patch("app.streaming._http_get_html_probe", side_effect=fake_probe):
            res = resolve_live_streaming_search(
                "Il Padrino",
                media_type="movie",
                fallback_domains={
                    "cineblog001": "https://cb01.example/",
                    "altadefinizione01": "https://ad01.example/",
                    "ilgeniodellostreaming_cam": "https://igds.example/",
                },
                domain_order=["cineblog001", "altadefinizione01", "ilgeniodellostreaming_cam"],
                enabled_domains={
                    "streamingcommunity": False,
                    "cineblog001": True,
                    "altadefinizione01": True,
                    "ilgeniodellostreaming_cam": True,
                },
            )
        elapsed = _time.monotonic() - t0
        self.assertTrue(res["ok"])
        self.assertEqual(res["source_id"], "cineblog001")
        self.assertLess(elapsed, 0.7, f"Movie #1 winner blocked waiting slow #3 ({elapsed:.2f}s)")

    def test_meme_domain_cache_hit_and_auto_healing_on_stale_domain(self) -> None:
        meme_hits: list[str] = []
        current_target = {"url": "https://sc-v1.example/"}
        v1_broken = {"flag": False}

        def fake_probe(url: str, timeout: float = 3.0):
            if "streaming-community.meme" in url:
                meme_hits.append(url)
                return True, 200, url, f'<a href="{current_target["url"]}">StreamingCommunity</a>'
            if "sc-v1.example" in url:
                if v1_broken["flag"]:
                    return False, 410, url, "HTTP 410"
                return True, 200, url, "<html><title>StreamingCommunity</title><body>Film streaming</body></html>"
            if "sc-v2.example" in url:
                return True, 200, url, "<html><title>StreamingCommunity</title><body>Film streaming</body></html>"
            return False, 404, url, "HTTP 404"

        def fake_status(url: str, timeout: float = 2.5):
            return True, 200, url

        with patch("app.streaming._http_get_html_probe", side_effect=fake_probe), \
             patch("app.streaming._probe_url_status", side_effect=fake_status):
            # 1) Cold cache -> resolves via .meme and caches sc-v1
            r1 = resolve_live_streaming_search(
                "Roma",
                domain_order=["streamingcommunity"],
                enabled_domains={"streamingcommunity": True},
            )
            self.assertTrue(r1["ok"])
            self.assertEqual(len(meme_hits), 1)
            self.assertIn("sc-v1.example", r1["search_url"])

            # 2) Warm cache -> reuses sc-v1 with 0 .meme calls
            r2 = resolve_live_streaming_search(
                "Amarcord",
                domain_order=["streamingcommunity"],
                enabled_domains={"streamingcommunity": True},
            )
            self.assertTrue(r2["ok"])
            self.assertEqual(len(meme_hits), 1)
            self.assertIn("sc-v1.example", r2["search_url"])

            # 3) sc-v1 rotates (HTTP 410) -> auto-heals by invalidating cache and re-resolving .meme -> sc-v2
            v1_broken["flag"] = True
            current_target["url"] = "https://sc-v2.example/"
            r3 = resolve_live_streaming_search(
                "La Dolce Vita",
                domain_order=["streamingcommunity"],
                enabled_domains={"streamingcommunity": True},
            )
            self.assertTrue(r3["ok"])
            self.assertEqual(len(meme_hits), 2)
            self.assertIn("sc-v2.example", r3["search_url"])
            self.assertNotIn("streaming-community.meme/it/search", r3["search_url"])

    def test_disabled_external_probes_and_youtube_never_called_with_tmdb_opt_out(self) -> None:
        from app.streaming import check_enabled_services_for_title

        mock_prov = {
            "ok": True,
            "it": {
                "flatrate": [{"provider_id": 8, "provider_name": "Netflix"}],
                "free": [{"provider_id": 300, "provider_name": "Pluto TV"}],
            },
            "results": {
                "IT": {
                    "flatrate": [{"provider_id": 8, "provider_name": "Netflix"}],
                    "free": [{"provider_id": 300, "provider_name": "Pluto TV"}],
                },
            },
        }
        with patch("app.tmdb.get_tmdb_watch_providers_it", return_value=mock_prov), \
             patch("app.streaming._http_get_html_probe") as mock_rp, \
             patch("app.streaming.search_internet_archive") as mock_ar, \
             patch("app.streaming.search_arte_tv") as mock_at, \
             patch("app.streaming.search_youtube_free_video") as mock_yt:
            res = check_enabled_services_for_title(
                "Matrix",
                year=1999,
                media_type="movie",
                tmdb_id=603,
                raiplay_enabled=False,
                free_official_enabled={"raiplay": False},
                archive_enabled=False,
                arte_enabled=False,
                youtube_api_key="yt-key-present-but-disabled",
                youtube_enabled=False,
                include_all_supported=False,
                include_all_tmdb_providers=True,
                api_key="fake-tmdb-key",
            )
        self.assertTrue(res["ok"])
        keys = [b["key"] for b in res["available"]]
        # All TMDB providers from the single response are still returned for frontend opt-out
        self.assertIn("netflix", keys)
        self.assertIn("pluto_tv", keys)
        # Zero external probe calls when disabled
        mock_rp.assert_not_called()
        mock_ar.assert_not_called()
        mock_at.assert_not_called()
        mock_yt.assert_not_called()

    def test_check_enabled_services_foreign_only_preserved_with_ram_cache(self) -> None:
        from app.streaming import check_enabled_services_for_title

        fake_tmdb_payload = {
            "id": 99901,
            "results": {
                "US": {
                    "link": "https://www.themoviedb.org/movie/99901/watch?locale=US",
                    "flatrate": [{"provider_id": 8, "provider_name": "Netflix"}],
                },
                "FR": {
                    "link": "https://www.themoviedb.org/movie/99901/watch?locale=FR",
                    "free": [{"provider_id": 234, "provider_name": "Arte"}],
                },
            },
        }
        with patch("app.tmdb._http_get_json", return_value=fake_tmdb_payload) as mock_tmdb_http, \
             patch("app.streaming._http_get_html_probe") as mock_rp, \
             patch("app.streaming.search_internet_archive") as mock_ar, \
             patch("app.streaming.search_arte_tv") as mock_at, \
             patch("app.streaming.search_youtube_free_video") as mock_yt:
            r1 = check_enabled_services_for_title(
                "Foreign Only Film",
                year=2024,
                media_type="movie",
                tmdb_id=99901,
                raiplay_enabled=False,
                free_official_enabled={"raiplay": False},
                archive_enabled=False,
                arte_enabled=False,
                youtube_enabled=False,
                include_all_supported=False,
                include_all_tmdb_providers=True,
                api_key="fake-tmdb-key",
            )
            r2 = check_enabled_services_for_title(
                "Foreign Only Film",
                year=2024,
                media_type="movie",
                tmdb_id=99901,
                raiplay_enabled=False,
                free_official_enabled={"raiplay": False},
                archive_enabled=False,
                arte_enabled=False,
                youtube_enabled=False,
                include_all_supported=False,
                include_all_tmdb_providers=True,
                api_key="fake-tmdb-key",
            )
        # TMDB HTTP called only once (second call served from RAM cache)
        mock_tmdb_http.assert_called_once()
        mock_rp.assert_not_called()
        mock_ar.assert_not_called()
        mock_at.assert_not_called()
        mock_yt.assert_not_called()
        for res in (r1, r2):
            self.assertTrue(res["ok"])
            self.assertEqual(res["available"], [])
            codes = [c["country_code"] for c in res["foreign_availability"]]
            self.assertEqual(codes, ["US", "FR"])
            self.assertIn("Netflix", res["foreign_availability"][0]["providers"])

    def test_check_enabled_services_foreign_availability_when_all_it_disabled(self) -> None:
        from app.streaming import check_enabled_services_for_title

        fake_tmdb_payload = {
            "id": 99902,
            "results": {
                "GB": {
                    "link": "https://www.themoviedb.org/movie/99902/watch?locale=GB",
                    "flatrate": [{"provider_id": 337, "provider_name": "Disney Plus"}],
                },
            },
        }
        with patch("app.tmdb._http_get_json", return_value=fake_tmdb_payload):
            res = check_enabled_services_for_title(
                "UK Only Title",
                year=2025,
                media_type="movie",
                tmdb_id=99902,
                raiplay_enabled=False,
                paid_subscriptions={},
                free_official_enabled={"raiplay": False},
                archive_enabled=False,
                arte_enabled=False,
                youtube_enabled=False,
                include_all_supported=False,
                include_all_tmdb_providers=False,
                api_key="fake-tmdb-key",
            )
        self.assertTrue(res["ok"])
        self.assertEqual(res["available"], [])
        self.assertEqual([c["country_code"] for c in res["foreign_availability"]], ["GB"])

    def test_search_internet_archive_rejects_partial_title_false_positive(self) -> None:
        import io
        import json as _json
        from app.streaming import search_internet_archive

        class _FakeResp:
            status = 200

            def __init__(self, payload: dict) -> None:
                self._buf = io.BytesIO(_json.dumps(payload).encode("utf-8"))

            def read(self, n: int = -1) -> bytes:
                return self._buf.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        # 1) Partial/unrelated upload containing "Stick" must be rejected
        false_pos_payload = {
            "response": {
                "docs": [
                    {"identifier": "stick-fig-2025", "title": "Stick Figure Animation 2025", "year": "2025"},
                    {"identifier": "hockey-stick", "title": "Hockey Stick Tutorial (2025)", "year": "2025"},
                ]
            }
        }
        with patch("urllib.request.urlopen", return_value=_FakeResp(false_pos_payload)):
            self.assertIsNone(search_internet_archive("Stick", year=2025, media_type="movie"))

        # 2) Public-domain movie with trailing '(YYYY)' suffix matches cleanly
        classic_payload = {
            "response": {
                "docs": [
                    {"identifier": "nosferatu-trailer", "title": "Nosferatu Trailer", "year": "1922"},
                    {"identifier": "nosferatu_1922_full", "title": "Nosferatu (1922)", "year": "1922"},
                ]
            }
        }
        with patch("urllib.request.urlopen", return_value=_FakeResp(classic_payload)):
            hit = search_internet_archive("Nosferatu", year=1922, media_type="movie")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["key"], "internet_archive")
        self.assertEqual(hit["url"], "https://archive.org/details/nosferatu_1922_full")

        # 3) Year mismatch outside +/- 1 is rejected
        wrong_year_payload = {
            "response": {
                "docs": [
                    {"identifier": "nosferatu_remake", "title": "Nosferatu", "year": "2024"},
                ]
            }
        }
        with patch("urllib.request.urlopen", return_value=_FakeResp(wrong_year_payload)):
            self.assertIsNone(search_internet_archive("Nosferatu", year=1922, media_type="movie"))

        # 4) TV and Anime skip Internet Archive without making HTTP requests
        with patch("urllib.request.urlopen") as mock_open:
            self.assertIsNone(search_internet_archive("Stick", year=2025, media_type="tv"))
            self.assertIsNone(search_internet_archive("Frieren", year=2023, media_type="anime"))
            mock_open.assert_not_called()

    def test_check_enabled_services_skips_archive_for_tv_and_preserves_foreign_only(self) -> None:
        from app.streaming import check_enabled_services_for_title

        fake_tmdb_payload = {
            "id": 99903,
            "results": {
                "DE": {
                    "link": "https://www.themoviedb.org/tv/99903/watch?locale=DE",
                    "flatrate": [{"provider_id": 537, "provider_name": "ZDF"}],
                },
            },
        }
        with patch("app.tmdb._http_get_json", return_value=fake_tmdb_payload), \
             patch("app.streaming.search_internet_archive") as mock_ar:
            res = check_enabled_services_for_title(
                "Die Rosenheim-Cops",
                title_orig="Die Rosenheim-Cops",
                year=2002,
                media_type="tv",
                tmdb_id=99903,
                raiplay_enabled=False,
                paid_subscriptions={"netflix": True},
                free_official_enabled={"raiplay": False},
                archive_enabled=True,
                arte_enabled=False,
                youtube_enabled=False,
                include_all_supported=False,
                include_all_tmdb_providers=True,
                api_key="fake-tmdb-key",
            )
        mock_ar.assert_not_called()
        self.assertTrue(res["ok"])
        self.assertEqual(res["available"], [])
        self.assertEqual([c["country_code"] for c in res["foreign_availability"]], ["DE"])

    def test_ui_clean_loading_centered_settings_and_badge_observer_regressions(self) -> None:
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        app_js = (root / "app" / "ui" / "app.js").read_text(encoding="utf-8")
        styles_css = (root / "app" / "ui" / "styles.css").read_text(encoding="utf-8")

        # 1) Clean single-bottle loading: no inline header mini-bottles, no loading header rows
        self.assertNotIn("novitaDistHeaderLoader", app_js)
        self.assertNotIn("searchAvailCheckingNote", app_js)
        self.assertNotIn("renderNovitaViewHeaderHtml({ loading: true })", app_js)
        self.assertIn("if (novitaDistribution !== 'both' && novitaDistChecking && !novitaDistAppendMode)", app_js)

        # 2) Centered Settings loaders (updates, cancel, check, IMDb sync)
        self.assertIn(".settings-loader-status {", styles_css)
        self.assertIn("align-items: center;", styles_css)
        self.assertIn("justify-content: center;", styles_css)
        self.assertIn("id=\"updateCheckLoader\" class=\"settings-loader-status\"", app_js)
        self.assertIn("createMilkLoader(st, { size: 'md', label: 'Annullamento aggiornamento', percent: null })", app_js)
        self.assertIn("stEl.classList.add('settings-loader-status')", app_js)

        # 3) Reliable badge observation across reorder / background pagination / pane switches
        reorder_start = app_js.index("function reorderNovitaGridNodes()")
        reorder_end = app_js.index("function renderNovitaView(", reorder_start)
        self.assertIn("observePendingStreamingBadges(resultsEl)", app_js[reorder_start:reorder_end])
        self.assertIn("observePendingStreamingBadges(targetPaneEl)", app_js)
        self.assertIn("observePendingStreamingBadges(activeEl)", app_js)
        self.assertIn("const explicitType = resolveItemMediaType(f, itemKey);", app_js)

        # 4) Consistent tmdb_foreign_ exclusion & auto-pagination up to 3 pages for Fuori Italia / In Italia
        self.assertGreaterEqual(app_js.count("!String(b.key || '').startsWith('tmdb_foreign_')"), 2)
        self.assertIn("const MAX_DIST_AUTO_PAGES = 3;", app_js)
        self.assertIn("Verifica piattaforme (pag. ${nextPage}/${totalScanPages})", app_js)


if __name__ == "__main__":
    unittest.main()

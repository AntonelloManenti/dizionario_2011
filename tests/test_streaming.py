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
        self.assertEqual([e["source_name"] for e in fb_events], ["StreamingCommunity", "Stream4Me JSON", "Cineblog01"])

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
        self.assertFalse(any("cb01.example" in u for u in probed))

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

        # resolve_live_streaming_search accepts media_type='anime' and uses default free list as provisional fallback
        channels = {"altadefinizione01": "https://ad01.example/"}
        with patch("app.streaming._http_get_html_probe", return_value=(True, 200, "https://ad01.example/", "<html><title>Altadefinizione</title><body>Film e serie</body></html>")), \
             patch("app.streaming._fetch_stream4me_channels_live", return_value=channels):
            free_res = resolve_live_streaming_search(
                "Naruto",
                media_type="anime",
                domain_order=["altadefinizione01"],
                enabled_domains={"altadefinizione01": True},
                raiplay_enabled=False,
            )
        self.assertTrue(free_res["ok"])
        self.assertEqual(free_res["source_id"], "altadefinizione01")


if __name__ == "__main__":
    unittest.main()

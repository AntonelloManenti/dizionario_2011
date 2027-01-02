"""Unit tests for Wikipedia/Wikidata metadata diffing, User-Agent, and error handling."""

import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from app.wiki import (
    USER_AGENT,
    WikiHttpError,
    _fetch_wikidata,
    _http_get_json,
    _parse_film_infobox,
    build_metadata_comparison,
    build_metadata_diffs,
    fetch_wikipedia_criticism,
    reset_criticism_cache_for_tests,
    verify_film_wikipedia,
)


class TestWiki(unittest.TestCase):
    def test_parse_film_infobox(self) -> None:
        wikitext = """
        {{Film
        |titoloitaliano = [[8½]]
        |titolooriginale = 8½
        |anno = [[1963]]
        |durata = 138 min
        |tipocolore = B/N
        |paese = [[Italia]]
        |regista = [[Federico Fellini]]
        |attori = [[Marcello Mastroianni]], [[Claudia Cardinale]]
        }}
        """
        meta = _parse_film_infobox(wikitext)
        self.assertEqual(meta["anno"], 1963)
        self.assertEqual(meta["durata_min"], 138)
        self.assertEqual(meta["colore"], "b/n")
        self.assertEqual(meta["regista"], "Federico Fellini")

    def test_build_metadata_diffs_excludes_stelle_and_recensione(self) -> None:
        film = {
            "titolo_it": "8½",
            "stelle": 4.0,
            "anno": 1962,
            "recensione": "Testo originale Mereghetti.",
        }
        online = {
            "titolo_it": "8½",
            "stelle": 1.0,  # Must NEVER appear in diffs
            "anno": 1963,
            "recensione": "Altro testo.",  # Must NEVER appear in diffs
        }
        diffs = build_metadata_diffs(film, online)
        fields = [d["field"] for d in diffs]
        self.assertEqual(fields, ["anno"])

    def test_user_agent_header_and_timeout(self) -> None:
        captured = {}

        class _Resp:
            def read(self):
                return json.dumps({"ok": True}).encode("utf-8")
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=None, context=None):
            captured["ua"] = req.get_header("User-agent")
            captured["timeout"] = timeout
            captured["context"] = context
            return _Resp()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            _http_get_json("https://it.wikipedia.org/w/api.php")

        self.assertEqual(captured["ua"], "Mestolo2011/0.1 (https://github.com/AntonelloManenti/Mestolo-2011)")
        self.assertEqual(USER_AGENT, captured["ua"])
        self.assertEqual(captured["timeout"], 9.0)
        self.assertIsNotNone(captured["context"])

    def test_handles_429_and_403_cleanly(self) -> None:
        for code in (429, 403):
            err = urllib.error.HTTPError("https://it.wikipedia.org/w/api.php", code, "Err", {}, io.BytesIO(b""))
            with patch("urllib.request.urlopen", side_effect=err):
                res = verify_film_wikipedia({"titolo_it": "La dolce vita", "anno": 1960})
            self.assertFalse(res["ok"])
            self.assertFalse(res["offline"])
            self.assertEqual(res["status_code"], code)
            self.assertIn(str(code), res["message"])

    def test_multiline_infobox_and_full_comparison(self) -> None:
        wikitext = """
        {{Film
        |titoloitaliano = La dolce vita
        |attori =
        * [[Marcello Mastroianni]]
        * [[Anita Ekberg]]
        |paese = [[Italia]], [[Francia]]
        }}
        """
        meta = _parse_film_infobox(wikitext)
        self.assertEqual(meta["cast"], "Marcello Mastroianni, Anita Ekberg")
        self.assertEqual(meta["paese"], "Italia, Francia")

        comp = build_metadata_comparison({"titolo_it": "La dolce vita", "anno": 1960, "stelle": 4.0}, meta)
        self.assertEqual(len(comp), 8)
        by_field = {c["field"]: c for c in comp}
        self.assertEqual(by_field["titolo_it"]["status"], "match")
        self.assertEqual(by_field["anno"]["status"], "missing")
        self.assertEqual(by_field["paese"]["status"], "diff")
        self.assertNotIn("stelle", by_field)
        self.assertNotIn("recensione", by_field)

    def test_fetch_wikidata_resolves_labels(self) -> None:
        entity_payload = {
            "entities": {
                "Q18407": {
                    "labels": {"it": {"value": "La dolce vita"}},
                    "claims": {
                        "P1476": [{"mainsnak": {"datavalue": {"value": {"text": "La dolce vita"}}}}],
                        "P577": [{"mainsnak": {"datavalue": {"value": {"time": "+1960-02-05T00:00:00Z"}}}}],
                        "P2047": [{"mainsnak": {"datavalue": {"value": {"amount": "+174"}}}}],
                        "P495": [{"mainsnak": {"datavalue": {"value": {"id": "Q38"}}}}],
                        "P57": [{"mainsnak": {"datavalue": {"value": {"id": "Q7371"}}}}],
                        "P161": [{"mainsnak": {"datavalue": {"value": {"id": "Q106905"}}}}],
                        "P462": [{"mainsnak": {"datavalue": {"value": {"id": "Q838368"}}}}],
                    },
                }
            }
        }
        labels_payload = {
            "entities": {
                "Q38": {"labels": {"it": {"value": "Italia"}}},
                "Q7371": {"labels": {"it": {"value": "Federico Fellini"}}},
                "Q106905": {"labels": {"it": {"value": "Marcello Mastroianni"}}},
                "Q838368": {"labels": {"it": {"value": "bianco e nero"}}},
            }
        }
        with patch("app.wiki._http_get_json", side_effect=[entity_payload, labels_payload]):
            wd = _fetch_wikidata("La dolce vita", qid="Q18407")

        self.assertTrue(wd["found"])
        self.assertEqual(wd["metadata"]["anno"], 1960)
        self.assertEqual(wd["metadata"]["durata_min"], 174)
        self.assertEqual(wd["metadata"]["paese"], "Italia")
        self.assertEqual(wd["metadata"]["regista"], "Federico Fellini")
        self.assertEqual(wd["metadata"]["cast"], "Marcello Mastroianni")
        self.assertEqual(wd["metadata"]["colore"], "b/n")


class TestWikiCriticism(unittest.TestCase):
    def setUp(self) -> None:
        reset_criticism_cache_for_tests()

    def tearDown(self) -> None:
        reset_criticism_cache_for_tests()

    def test_extracts_critica_section_excluding_noise_tables_and_refs(self) -> None:
        sections_payload = {
            "parse": {
                "title": "La dolce vita",
                "sections": [
                    {"index": "1", "line": "Trama", "level": "2", "anchor": "Trama"},
                    {"index": "2", "line": "Accoglienza", "level": "2", "anchor": "Accoglienza"},
                    {"index": "3", "line": "Incassi", "level": "3", "anchor": "Incassi"},
                    {"index": "4", "line": "Critica", "level": "3", "anchor": "Critica"},
                    {"index": "5", "line": "Riconoscimenti", "level": "3", "anchor": "Riconoscimenti"},
                    {"index": "6", "line": "Note", "level": "2", "anchor": "Note"},
                ],
            }
        }
        critica_html = {
            "parse": {
                "title": "La dolce vita",
                "text": (
                    '<h3><span class="mw-headline">Critica</span>'
                    '<span class="mw-editsection">[modifica | modifica wikitesto]</span></h3>'
                    '<div class="thumb tright"><img src="img.jpg" alt="x"><div class="thumbcaption">Didascalia immagine</div></div>'
                    '<table class="wikitable"><tr><td>Tabella voti da scartare</td></tr></table>'
                    '<p>All\'uscita nelle sale il film suscitò un acceso dibattito culturale e morale'
                    '<sup class="reference">[1]</sup>, venendo presto riconosciuto come un capolavoro del cinema moderno [senza fonte].</p>'
                    '<p>La critica internazionale ne elogiò la regia visionaria e la struttura episodica innovativa<sup class="reference">[2]</sup>.</p>'
                    '<h4>Premi</h4><p>Palma d\'oro a Cannes 1960.</p>'
                ),
            }
        }

        calls: list[str] = []

        def fake_get(url: str, timeout: float = 9.0, headers=None):
            calls.append(url)
            if "prop=sections" in url:
                return sections_payload
            if "section=4" in url:
                return critica_html
            raise AssertionError(f"Unexpected URL: {url}")

        with patch("app.wiki._http_get_json", side_effect=fake_get):
            res = fetch_wikipedia_criticism(
                "La dolce vita",
                year=1960,
                media_type="movie",
                wiki_url="https://it.wikipedia.org/wiki/La_dolce_vita",
            )

        self.assertTrue(res["ok"])
        self.assertTrue(res["found"])
        self.assertEqual(res["page_title"], "La dolce vita")
        self.assertEqual(res["section_title"], "Critica")
        self.assertEqual(res["section_url"], "https://it.wikipedia.org/wiki/La_dolce_vita#Critica")
        self.assertIn("capolavoro del cinema moderno", res["text"])
        self.assertIn("regia visionaria", res["text"])
        self.assertNotIn("Didascalia immagine", res["text"])
        self.assertNotIn("Tabella voti", res["text"])
        self.assertNotIn("[1]", res["text"])
        self.assertNotIn("[2]", res["text"])
        self.assertNotIn("senza fonte", res["text"].lower())
        self.assertNotIn("modifica wikitesto", res["text"].lower())
        self.assertNotIn("Palma d'oro", res["text"])
        self.assertEqual(len(calls), 2)

    def test_no_fallback_to_lead_when_criticism_section_missing(self) -> None:
        sections_payload = {
            "parse": {
                "title": "Film senza critica",
                "sections": [
                    {"index": "1", "line": "Trama", "level": "2", "anchor": "Trama"},
                    {"index": "2", "line": "Distribuzione", "level": "2", "anchor": "Distribuzione"},
                    {"index": "3", "line": "Incassi", "level": "2", "anchor": "Incassi"},
                    {"index": "4", "line": "Riconoscimenti", "level": "2", "anchor": "Riconoscimenti"},
                ],
            }
        }
        calls: list[str] = []

        def fake_get(url: str, timeout: float = 9.0, headers=None):
            calls.append(url)
            return sections_payload

        with patch("app.wiki._http_get_json", side_effect=fake_get):
            res = fetch_wikipedia_criticism(
                "Film senza critica",
                media_type="movie",
                wiki_url="https://it.wikipedia.org/wiki/Film_senza_critica",
            )

        self.assertTrue(res["ok"])
        self.assertFalse(res["found"])
        self.assertEqual(res["text"], "")
        self.assertEqual(res["section_url"], "")
        self.assertEqual(len(calls), 1)

    def test_priority_1_resolves_via_tmdb_external_ids_and_wikidata_itwiki(self) -> None:
        wd_sitelink = {
            "entities": {
                "Q18407": {
                    "sitelinks": {"itwiki": {"title": "La dolce vita"}}
                }
            }
        }
        sections_payload = {
            "parse": {
                "title": "La dolce vita",
                "sections": [
                    {"index": "2", "line": "Accoglienza", "level": "2", "anchor": "Accoglienza"},
                ],
            }
        }
        acc_html = {
            "parse": {
                "title": "La dolce vita",
                "text": (
                    "<p>Il film ottenne un consenso straordinario dalla critica europea e americana, "
                    "diventando un punto di riferimento nella storia del cinema del Novecento.</p>"
                ),
            }
        }

        def fake_get(url: str, timeout: float = 9.0, headers=None):
            if "wikidata.org" in url and "sitelinks" in url:
                return wd_sitelink
            if "prop=sections" in url:
                return sections_payload
            if "section=2" in url:
                return acc_html
            raise AssertionError(f"Unexpected URL: {url}")

        with patch("app.wiki._http_get_json", side_effect=fake_get):
            res = fetch_wikipedia_criticism(
                "La dolce vita",
                year=1960,
                media_type="movie",
                tmdb_id=439,
                tmdb_api_key="dummy_key",
                resolve_tmdb_wikidata_fn=lambda tid, mt, key: "Q18407",
            )

        self.assertTrue(res["ok"])
        self.assertTrue(res["found"])
        self.assertEqual(res["section_url"], "https://it.wikipedia.org/wiki/La_dolce_vita#Accoglienza")
        self.assertIn("consenso straordinario", res["text"])

    def test_strict_search_fallback_rejects_human_and_wrong_media_and_supports_tv_anime(self) -> None:
        # 1) Movie query encountering a human biography (Q5) and a TV series (Q5398426): both rejected
        bad_search = {
            "query": {
                "pages": [
                    {
                        "index": 1,
                        "title": "Federico Fellini",
                        "extract": "Federico Fellini è stato un regista italiano.",
                        "pageprops": {"wikibase_item": "Q7371"},
                        "categories": [],
                        "templates": [],
                    },
                    {
                        "index": 2,
                        "title": "Fargo (serie televisiva)",
                        "extract": "Fargo è una serie televisiva statunitense del 2014.",
                        "pageprops": {"wikibase_item": "Q15709878"},
                        "categories": [],
                        "templates": [{"title": "Template:FictionTV"}],
                    },
                ]
            }
        }
        bad_wd = {
            "entities": {
                "Q7371": {"claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5"}}}}]}},
                "Q15709878": {
                    "claims": {
                        "P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5398426"}}}}],
                        "P580": [{"mainsnak": {"datavalue": {"value": {"time": "+2014-04-15T00:00:00Z"}}}}],
                    }
                },
            }
        }

        def fake_bad_get(url: str, timeout: float = 9.0, headers=None):
            if "wikidata.org" in url:
                return bad_wd
            return bad_search

        with patch("app.wiki._http_get_json", side_effect=fake_bad_get):
            res_movie = fetch_wikipedia_criticism("Fargo", year=1996, media_type="movie")
        self.assertTrue(res_movie["ok"])
        self.assertFalse(res_movie["found"])

        # 2) TV query accepts TV series (Q5398426) with matching year
        tv_sections = {
            "parse": {
                "title": "Fargo (serie televisiva)",
                "sections": [{"index": "3", "line": "Accoglienza critica", "level": "2", "anchor": "Accoglienza_critica"}],
            }
        }
        tv_html = {
            "parse": {
                "title": "Fargo (serie televisiva)",
                "text": "<p>La serie televisiva è stata accolta con grande entusiasmo dalla critica americana, lodata per scrittura e interpretazioni.</p>",
            }
        }

        def fake_tv_get(url: str, timeout: float = 9.0, headers=None):
            if "wikidata.org" in url:
                return bad_wd
            if "prop=sections" in url:
                return tv_sections
            if "section=3" in url:
                return tv_html
            return bad_search

        with patch("app.wiki._http_get_json", side_effect=fake_tv_get):
            res_tv = fetch_wikipedia_criticism("Fargo", year=2014, media_type="tv")
        self.assertTrue(res_tv["found"])
        self.assertIn("entusiasmo dalla critica", res_tv["text"])

        # 3) Anime query accepts unified manga+anime page (Q21198342 + anime signal)
        anime_search = {
            "query": {
                "pages": [
                    {
                        "index": 1,
                        "title": "Cowboy Bebop",
                        "extract": "Cowboy Bebop è una serie televisiva anime giapponese del 1998 prodotta da Sunrise.",
                        "pageprops": {"wikibase_item": "Q211983"},
                        "categories": [],
                        "templates": [{"title": "Template:Fumetto e animazione"}],
                    }
                ]
            }
        }
        anime_wd = {
            "entities": {
                "Q211983": {
                    "claims": {
                        "P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q63952888"}}}}],
                        "P580": [{"mainsnak": {"datavalue": {"value": {"time": "+1998-04-03T00:00:00Z"}}}}],
                    }
                }
            }
        }
        anime_sections = {
            "parse": {
                "title": "Cowboy Bebop",
                "sections": [{"index": "4", "line": "Accoglienza", "level": "2", "anchor": "Accoglienza"}],
            }
        }
        anime_html = {
            "parse": {
                "title": "Cowboy Bebop",
                "text": "<p>Cowboy Bebop è universalmente considerato uno dei migliori anime di sempre, celebrato dalla critica per colonna sonora e regia.</p>",
            }
        }

        def fake_anime_get(url: str, timeout: float = 9.0, headers=None):
            if "wikidata.org" in url:
                return anime_wd
            if "prop=sections" in url:
                return anime_sections
            if "section=4" in url:
                return anime_html
            return anime_search

        with patch("app.wiki._http_get_json", side_effect=fake_anime_get):
            res_anime = fetch_wikipedia_criticism("Cowboy Bebop", year=1998, media_type="anime")
        self.assertTrue(res_anime["found"])
        self.assertIn("migliori anime di sempre", res_anime["text"])

    def test_criticism_cache_hits_and_does_not_cache_errors(self) -> None:
        sections_payload = {
            "parse": {
                "title": "8½",
                "sections": [{"index": "2", "line": "Critica", "level": "2", "anchor": "Critica"}],
            }
        }
        crit_html = {
            "parse": {
                "title": "8½",
                "text": "<p>Opera seminale acclamata dalla critica mondiale per la straordinaria libertà narrativa e la riflessione metacinematografica.</p>",
            }
        }

        # 1) HTTP 429 must NOT be cached
        with patch("app.wiki._http_get_json", side_effect=WikiHttpError(429, "Too many requests")):
            err_res = fetch_wikipedia_criticism("8½", media_type="movie", wiki_url="https://it.wikipedia.org/wiki/8%C2%BD")
        self.assertFalse(err_res["ok"])
        self.assertFalse(err_res["found"])

        # 2) Subsequent valid call succeeds and populates cache
        call_count = 0

        def fake_ok(url: str, timeout: float = 9.0, headers=None):
            nonlocal call_count
            call_count += 1
            return sections_payload if "prop=sections" in url else crit_html

        with patch("app.wiki._http_get_json", side_effect=fake_ok):
            res1 = fetch_wikipedia_criticism("8½", media_type="movie", wiki_url="https://it.wikipedia.org/wiki/8%C2%BD")
            res2 = fetch_wikipedia_criticism("8½", media_type="movie", wiki_url="https://it.wikipedia.org/wiki/8%C2%BD")

        self.assertTrue(res1["found"])
        self.assertFalse(res1["cached"])
        self.assertTrue(res2["found"])
        self.assertTrue(res2["cached"])
        self.assertEqual(call_count, 2)


if __name__ == "__main__":
    unittest.main()

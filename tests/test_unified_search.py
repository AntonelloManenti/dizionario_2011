"""Unit tests for unified multi-source search, matching, and discrepancies."""

from __future__ import annotations

import unittest

from app.omdb import _normalize_omdb_movie
from app.tmdb import _normalize_tmdb_movie
from app.unified_search import (
    DUBIOUS_ALERT_MESSAGE,
    build_discrepancies,
    classify_match,
    levenshtein_distance,
    normalize_title,
    title_similarity,
    unify_results,
)


class TestUnifiedSearchMatching(unittest.TestCase):
    def test_normalize_title_and_levenshtein(self) -> None:
        self.assertEqual(normalize_title("Il Padrino"), "padrino")
        self.assertEqual(normalize_title("L'Avventura (film 1960)"), "avventura")
        self.assertEqual(normalize_title("Amélie"), "amelie")
        self.assertEqual(levenshtein_distance("padrino", "padrino"), 0)
        self.assertEqual(levenshtein_distance("padrino", "padroni"), 2)
        self.assertGreater(title_similarity("Il Padrino", "Padrino"), 0.99)

    def test_exact_match_and_discrepancies(self) -> None:
        local = {
            "id": 1,
            "source": "local",
            "titolo_it": "Il padrino",
            "titolo_orig": "The Godfather",
            "anno": 1973,
            "durata_min": 175,
            "regista": "Francis Ford Coppola",
            "stelle": 4.0,
            "recensione": "Capolavoro assoluto.",
        }
        tmdb = _normalize_tmdb_movie({
            "id": 238,
            "title": "Il padrino",
            "original_title": "The Godfather",
            "release_date": "1972-03-14",
            "runtime": 175,
            "vote_average": 8.7,
            "vote_count": 19000,
            "poster_path": "/abc.jpg",
            "overview": "La saga della famiglia Corleone.",
            "credits": {"crew": [{"job": "Director", "name": "Francis Ford Coppola"}], "cast": []},
        })
        st, _ = classify_match(local, tmdb)
        self.assertEqual(st, "exact")

        disc = build_discrepancies({"local": local, "tmdb": tmdb})
        self.assertIn("anno", disc)
        self.assertEqual([e["label"] for e in disc["anno"]], ["TMDB", "Mereghetti"])
        self.assertEqual([e["value"] for e in disc["anno"]], ["1972", "1973"])

    def test_dubious_match_keeps_local_review_with_alert(self) -> None:
        local = {
            "id": 10,
            "source": "local",
            "titolo_it": "Solaris",
            "anno": 1972,
            "regista": "Andrej Tarkovskij",
            "stelle": 3.5,
            "recensione": "Riflessione metafisica.",
        }
        tmdb = {
            "id": 593,
            "source": "tmdb",
            "titolo_it": "Solaris",
            "anno": 2002,
            "regista": "Steven Soderbergh",
            "tmdb_vote": 6.2,
            "tmdb_vote_count": 1200,
            "recensione": "Remake americano.",
        }
        unified = unify_results("Solaris", [local], [tmdb], [], [])
        self.assertEqual(len(unified), 1)
        card = unified[0]
        self.assertEqual(card["local_match_status"], "dubious")
        self.assertEqual(card["dubious_alert"], DUBIOUS_ALERT_MESSAGE)
        self.assertEqual(card["stelle"], 3.5)
        self.assertIn("anno", card["discrepancies"])
        self.assertIn("regista", card["discrepancies"])
        self.assertTrue(any(r["source"] == "local" and r["dubious"] for r in card["reviews"]))

    def test_omdb_ratings_and_unmatched_fallbacks(self) -> None:
        omdb = _normalize_omdb_movie({
            "imdbID": "tt1375666",
            "Title": "Inception",
            "Year": "2010",
            "Runtime": "148 min",
            "Director": "Christopher Nolan",
            "imdbRating": "8.8",
            "Ratings": [
                {"Source": "Internet Movie Database", "Value": "8.8/10"},
                {"Source": "Rotten Tomatoes", "Value": "87%"},
                {"Source": "Metacritic", "Value": "74/100"},
            ],
            "Plot": "A thief who steals corporate secrets.",
            "Poster": "https://example.com/inception.jpg",
        })
        self.assertEqual(omdb["rotten_tomatoes"], "87%")
        self.assertEqual(omdb["metacritic"], "74/100")
        self.assertEqual(omdb["poster_url"], "https://example.com/inception.jpg")

        only_local = {
            "id": 99,
            "source": "local",
            "titolo_it": "Film dimenticato",
            "anno": 1955,
            "stelle": 2.0,
            "recensione": "Raro.",
        }
        only_tmdb = {
            "id": 999999,
            "source": "tmdb",
            "titolo_it": "Oppenheimer",
            "anno": 2023,
            "tmdb_vote": 8.1,
            "tmdb_vote_count": 8000,
            "recensione": "Biopic 2023.",
        }
        unified = unify_results("film", [only_local], [only_tmdb], [omdb], [])
        self.assertEqual(len(unified), 3)
        sources_sets = [set(c["sources"]) for c in unified]
        self.assertIn({"local"}, sources_sets)
        self.assertIn({"tmdb"}, sources_sets)
        self.assertIn({"omdb"}, sources_sets)

    def test_wikipedia_and_web_cinema_filters(self) -> None:
        from unittest.mock import patch
        from app.unified_search import _is_cinema_wiki_page, search_wikipedia_entries
        from app.wiki import enrich_cinema_web_query

        self.assertTrue(_is_cinema_wiki_page("Il padrino (film)", "", []))
        self.assertFalse(_is_cinema_wiki_page("Brandon Lee", "È stato un attore statunitense.", []))
        self.assertTrue(
            _is_cinema_wiki_page(
                "Solaris",
                "Solaris è un film del 1972 diretto da Andrej Tarkovskij.",
                [],
                templates=[{"title": "Template:Film"}],
            )
        )
        self.assertFalse(_is_cinema_wiki_page("Solaris", "Opera celebre.", [{"title": "Categoria:Film del 1972"}]))
        self.assertFalse(_is_cinema_wiki_page("Il padrino (romanzo)", "Romanzo di Mario Puzo.", []))
        self.assertFalse(_is_cinema_wiki_page("Brandon (disambigua)", "Può riferirsi a:", []))
        self.assertFalse(_is_cinema_wiki_page("Brandon (album)", "Album musicale.", []))

        fake_payload = {
            "query": {
                "pages": [
                    {"index": 1, "pageid": 1, "title": "Il padrino (romanzo)", "extract": "Romanzo di Mario Puzo.", "categories": []},
                    {"index": 2, "pageid": 2, "title": "Il padrino (disambigua)", "extract": "Il padrino può riferirsi a:", "pageprops": {"disambiguation": ""}},
                    {"index": 3, "pageid": 3, "title": "Mario Puzo", "extract": "Scrittore e sceneggiatore statunitense (1920-1999).", "pageprops": {"wikibase_item": "Q182870"}},
                    {"index": 4, "pageid": 4, "title": "Il padrino (film)", "extract": "Il padrino è un film del 1972 diretto da Francis Ford Coppola.", "pageprops": {"wikibase_item": "Q47703"}, "templates": [{"title": "Template:Film"}]},
                ]
            }
        }
        fake_wd = {
            "entities": {
                "Q182870": {"claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5"}}}}]}},
                "Q47703": {
                    "claims": {
                        "P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q11424"}}}}],
                        "P577": [{"mainsnak": {"datavalue": {"value": {"time": "+1972-03-14T00:00:00Z"}}}}],
                    }
                },
            }
        }
        with patch("app.unified_search._http_get_json", side_effect=[fake_payload, fake_wd]):
            res = search_wikipedia_entries("il padrino", limit=10)
        titles = [it["wiki_title"] for it in res["items"]]
        self.assertEqual(titles, ["Il padrino (film)"])
        self.assertEqual(res["items"][0]["anno"], 1972)

        self.assertEqual(enrich_cinema_web_query("brandon"), "brandon film")
        self.assertEqual(enrich_cinema_web_query("il padrino"), "il padrino film")
        self.assertEqual(enrich_cinema_web_query("il padrino film"), "il padrino film")
        self.assertEqual(enrich_cinema_web_query("miglior regista anni 70"), "miglior regista anni 70")
        self.assertEqual(enrich_cinema_web_query("cinema italiano"), "cinema italiano")

    def test_wikipedia_rejects_biographies_and_extracts_strict_year(self) -> None:
        from unittest.mock import patch
        from app.unified_search import search_wikipedia_entries, unify_results

        wiki_payload = {
            "query": {
                "pages": [
                    {
                        "index": 1,
                        "pageid": 101,
                        "title": "Jack Black",
                        "extract": "Thomas Jacob Black, noto come Jack Black (Santa Monica, 28 agosto 1969), è un attore, comico e musicista statunitense.",
                        "thumbnail": {"source": "https://upload.wikimedia.org/jack_black.jpg"},
                        "pageprops": {"wikibase_item": "Q189012"},
                    },
                    {
                        "index": 2,
                        "pageid": 102,
                        "title": "Jack White",
                        "extract": "Jack White, nato John Anthony Gillis (Detroit, 9 luglio 1975), è un musicista e attore statunitense, inserito nella classifica del 2010.",
                        "thumbnail": {"source": "https://upload.wikimedia.org/jack_white.jpg"},
                        "pageprops": {"wikibase_item": "Q272039"},
                    },
                    {
                        "index": 3,
                        "pageid": 103,
                        "title": "Jack Lowden",
                        "extract": "Jack Andrew Lowden (Chelmsford, 2 giugno 1990) è un attore scozzese.",
                        "thumbnail": {"source": "https://upload.wikimedia.org/jack_lowden.jpg"},
                        "pageprops": {"wikibase_item": "Q16731643"},
                    },
                    {
                        "index": 4,
                        "pageid": 104,
                        "title": "Jack (film 1996)",
                        "extract": "Jack è un film del 1996 diretto da Francis Ford Coppola, ispirato a una storia nata nel 1955.",
                        "pageprops": {"wikibase_item": "Q1334789"},
                        "templates": [{"title": "Template:Film"}],
                    },
                    {
                        "index": 5,
                        "pageid": 105,
                        "title": "Jack il solitario",
                        "extract": "Jack il solitario è un film documentario dedicato allo scrittore nato nel 1920.",
                        "pageprops": {"wikibase_item": "Q9999991"},
                        "templates": [{"title": "Template:Film"}],
                    },
                ]
            }
        }
        wd_payload = {
            "entities": {
                "Q189012": {"claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5"}}}}]}},
                "Q272039": {"claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5"}}}}]}},
                "Q16731643": {"claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5"}}}}]}},
                "Q1334789": {
                    "claims": {
                        "P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q11424"}}}}],
                        "P577": [{"mainsnak": {"datavalue": {"value": {"time": "+1996-08-09T00:00:00Z"}}}}],
                    }
                },
                "Q9999991": {
                    "claims": {
                        "P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q93204"}}}}],
                    }
                },
            }
        }

        # 1) With Wikidata batch verification: only real films survive; year never comes from birth years
        with patch("app.unified_search._http_get_json", side_effect=[wiki_payload, wd_payload]):
            res = search_wikipedia_entries("jack", limit=10)
        by_title = {it["titolo_it"]: it for it in res["items"]}
        self.assertEqual(set(by_title.keys()), {"Jack", "Jack il solitario"})
        self.assertEqual(by_title["Jack"]["anno"], 1996)
        # No P577 and no "del YYYY" after "è un film": must stay None (never 1920 birth year)
        self.assertIsNone(by_title["Jack il solitario"]["anno"])

        # 2) Fail-closed fallback when Wikidata times out: biographies still rejected
        with patch("app.unified_search._http_get_json", side_effect=[wiki_payload, TimeoutError("wd timeout")]):
            res_fb = search_wikipedia_entries("jack", limit=10)
        fb_titles = {it["titolo_it"] for it in res_fb["items"]}
        self.assertEqual(fb_titles, {"Jack", "Jack il solitario"})

        # 3) Real films from Mereghetti / TMDB (e.g. Saint Jack) remain intact alongside filtered Wikipedia
        local_saint_jack = {
            "id": 42,
            "source": "local",
            "titolo_it": "Saint Jack",
            "titolo_orig": "Saint Jack",
            "anno": 1979,
            "regista": "Peter Bogdanovich",
            "stelle": 3.0,
            "recensione": "Jack Flowers vive a Singapore.",
        }
        tmdb_saint_jack = {
            "id": 25150,
            "source": "tmdb",
            "titolo_it": "Saint Jack",
            "titolo_orig": "Saint Jack",
            "anno": 1979,
            "regista": "Peter Bogdanovich",
            "tmdb_vote": 6.9,
            "tmdb_vote_count": 120,
            "recensione": "Un americano a Singapore.",
        }
        unified = unify_results("jack", [local_saint_jack], [tmdb_saint_jack], [], res["items"])
        titles = [c["titolo_it"] for c in unified]
        self.assertIn("Saint Jack", titles)
        self.assertIn("Jack", titles)
        self.assertNotIn("Jack Black", titles)
        self.assertNotIn("Jack White", titles)
        self.assertNotIn("Jack Lowden", titles)
        saint_card = next(c for c in unified if c["titolo_it"] == "Saint Jack")
        self.assertEqual(saint_card["anno"], 1979)
        self.assertEqual(saint_card["stelle"], 3.0)
        self.assertEqual(set(saint_card["sources"]), {"tmdb", "local"})

    def test_wikipedia_tv_mode_rejects_movies_and_people(self) -> None:
        from unittest.mock import patch
        from app.unified_search import search_wikipedia_entries

        wiki_payload = {
            "query": {
                "pages": [
                    {"index": 1, "pageid": 201, "title": "Jack Ryan (serie televisiva)", "extract": "Jack Ryan è una serie televisiva statunitense dal 2018.", "pageprops": {"wikibase_item": "Q28860116"}, "templates": [{"title": "Template:FictionTV"}]},
                    {"index": 2, "pageid": 202, "title": "Jack (film 1996)", "extract": "Jack è un film del 1996.", "pageprops": {"wikibase_item": "Q1334789"}, "templates": [{"title": "Template:Film"}]},
                    {"index": 3, "pageid": 203, "title": "Jack Black", "extract": "Attore statunitense (1969).", "pageprops": {"wikibase_item": "Q189012"}},
                ]
            }
        }
        wd_payload = {
            "entities": {
                "Q28860116": {
                    "claims": {
                        "P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5398426"}}}}],
                        "P580": [{"mainsnak": {"datavalue": {"value": {"time": "+2018-08-31T00:00:00Z"}}}}],
                    }
                },
                "Q1334789": {"claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q11424"}}}}]}},
                "Q189012": {"claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5"}}}}]}},
            }
        }
        with patch("app.unified_search._http_get_json", side_effect=[wiki_payload, wd_payload]):
            res = search_wikipedia_entries("jack", limit=10, media_type="tv")
        self.assertEqual([it["titolo_it"] for it in res["items"]], ["Jack Ryan"])
        self.assertEqual(res["items"][0]["anno"], 2018)

    def test_match_categories_for_local_and_external(self) -> None:
        from app.unified_search import unify_results

        local = {
            "id": 1,
            "source": "local",
            "titolo_it": "Gli spietati",
            "anno": 1992,
            "regista": "Clint Eastwood",
            "cast": "Clint Eastwood, Gene Hackman",
            "stelle": 4.0,
            "recensione": "Western crepuscolare di Eastwood.",
            "_matched_group_fields": {"regista", "cast"},
        }
        tmdb = {
            "id": 2,
            "source": "tmdb",
            "titolo_it": "Gran Torino",
            "anno": 2008,
            "regista": "Clint Eastwood",
            "cast": "Clint Eastwood",
            "recensione": "Dramma diretto da Eastwood.",
        }
        unified = unify_results("eastwood", [local], [tmdb], [], [])
        by_title = {c["titolo_it"]: c["match_categories"] for c in unified}
        self.assertIn("regista", by_title["Gli spietati"])
        self.assertIn("cast", by_title["Gli spietati"])
        self.assertIn("recensione", by_title["Gli spietati"])
        self.assertIn("regista", by_title["Gran Torino"])
        self.assertIn("trama", by_title["Gran Torino"])
        # Ensure output is strictly JSON-serializable (no stray Python sets)
        import json
        json.dumps(unified, ensure_ascii=False)

    def test_match_categories_strict_director_no_group_inheritance(self) -> None:
        from unittest.mock import patch
        import urllib.error
        from app.unified_search import (
            compute_match_categories,
            search_wikipedia_entries,
            unify_results,
        )

        # 'clint': TMDB person group sets _matched_group_fields={"regista"} even for cast matches
        tmdb_clint = [
            {
                "id": 101,
                "source": "tmdb",
                "titolo_it": "Il Grinch",
                "regista": "Ron Howard",
                "cast": "Jim Carrey, Clint Howard",
                "recensione": "",
                "_matched_group_fields": {"regista"},
            },
            {
                "id": 102,
                "source": "tmdb",
                "titolo_it": "Il buono, il brutto, il cattivo",
                "regista": "Sergio Leone",
                "cast": "Clint Eastwood, Eli Wallach",
                "recensione": "",
                "_matched_group_fields": {"regista"},
            },
            {
                "id": 103,
                "source": "tmdb",
                "titolo_it": "Gli spietati",
                "regista": "Clint Eastwood",
                "cast": "Clint Eastwood, Gene Hackman",
                "recensione": "",
                "_matched_group_fields": {"regista"},
            },
        ]
        unified_clint = unify_results("clint", [], tmdb_clint, [], [])
        by_title_clint = {c["titolo_it"]: c["match_categories"] for c in unified_clint}
        self.assertNotIn("regista", by_title_clint["Il Grinch"])
        self.assertIn("cast", by_title_clint["Il Grinch"])
        self.assertNotIn("regista", by_title_clint["Il buono, il brutto, il cattivo"])
        self.assertIn("cast", by_title_clint["Il buono, il brutto, il cattivo"])
        self.assertIn("regista", by_title_clint["Gli spietati"])

        # 'cuore': none of the TMDB cards have 'cuore' in regista -> zero 'regista' matches
        tmdb_cuore = [
            {"id": 201, "source": "tmdb", "titolo_it": "Il Kapitano", "regista": "Damiano Zaccaria", "_matched_group_fields": {"regista"}},
            {"id": 202, "source": "tmdb", "titolo_it": "Sanremo 2023", "regista": "Leonardo Lo Frano", "_matched_group_fields": {"regista"}},
            {"id": 203, "source": "tmdb", "titolo_it": "Per sempre il caro Jack", "regista": "Gaetano Morbioli", "_matched_group_fields": {"regista"}},
            {"id": 204, "source": "tmdb", "titolo_it": "Viva I Romantici", "regista": "Gaetano Morbioli", "_matched_group_fields": {"regista"}},
            {"id": 205, "source": "tmdb", "titolo_it": "Modà - La notte dei romantici", "regista": "", "_matched_group_fields": {"regista"}},
        ]
        unified_cuore = unify_results("cuore", [], tmdb_cuore, [], [])
        for card in unified_cuore:
            self.assertNotIn("regista", card["match_categories"], card["titolo_it"])
            self.assertEqual(card["match_categories"], ["altro"], card["titolo_it"])

        # Accent-insensitive matching
        cats_accent = compute_match_categories({"titolo_it": "Test", "regista": "José Luis"}, "jose")
        self.assertEqual(cats_accent, ["regista"])

        # Wikipedia timeout must NOT mark the whole network as offline
        with patch("app.unified_search._http_get_json", side_effect=urllib.error.URLError(TimeoutError("timed out"))), \
             patch("app.unified_search.mark_network_offline") as mock_offline:
            res = search_wikipedia_entries("clint", limit=8)
        mock_offline.assert_not_called()
        self.assertFalse(res.get("offline"))
        self.assertIn("Errore Wikipedia", res.get("error", ""))

    def test_omdb_rate_limit_circuit_breaker(self) -> None:
        from pathlib import Path
        from unittest.mock import patch
        from app.omdb import get_omdb_quota_status, reset_omdb_quota_state_for_tests, search_omdb
        from app.unified_search import search_all_sources

        reset_omdb_quota_state_for_tests(persist=False)
        calls = 0

        def fake_http(url: str, timeout: float = 4.0):
            nonlocal calls
            calls += 1
            return {"Response": "False", "Error": "Request limit reached!"}

        with patch("app.omdb._http_get_json", side_effect=fake_http), \
             patch("app.omdb._save_omdb_state_locked"):
            r1 = search_omdb("matrix", "fake_key")
            self.assertTrue(r1.get("rate_limited"))
            self.assertEqual(calls, 1)
            st = get_omdb_quota_status()
            self.assertTrue(st["rate_limited"])
            self.assertTrue(st["rate_limited_until"].endswith("T00:00:00Z"))

            # Subsequent call must NOT hit HTTP
            r2 = search_omdb("inception", "fake_key")
            self.assertTrue(r2.get("rate_limited"))
            self.assertEqual(calls, 1)

            # Tutte le fonti must still return local DB results cleanly with no error
            db = Path("data/db/mereghetti_full.db")
            if db.is_file():
                u = search_all_sources(db, "eastwood", {}, {"omdb_api_key": "fake_key", "tmdb_api_key": ""})
                self.assertGreater(len(u["items"]), 0)
                self.assertEqual(u["sources_status"]["omdb"]["reason"], "rate_limited")
                self.assertNotIn("error", u["sources_status"]["omdb"])
                self.assertEqual(calls, 1)

        reset_omdb_quota_state_for_tests(persist=False)

    def test_offline_mode_skips_external_sources(self) -> None:
        from pathlib import Path
        from unittest.mock import patch
        from app.unified_search import reset_network_cache_for_tests, search_all_sources

        reset_network_cache_for_tests(online=False)
        try:
            db = Path("data/db/mereghetti_full.db")
            if db.is_file():
                with patch("app.unified_search.search_tmdb", side_effect=AssertionError("Must not call TMDB offline")), \
                     patch("app.unified_search.search_omdb", side_effect=AssertionError("Must not call OMDb offline")), \
                     patch("app.unified_search.search_wikipedia_entries", side_effect=AssertionError("Must not call Wiki offline")), \
                     patch("app.unified_search.search_web_for_ai", side_effect=AssertionError("Must not call Web offline")):
                    res = search_all_sources(
                        db,
                        "eastwood",
                        {},
                        {"tmdb_api_key": "k1", "omdb_api_key": "k2", "allow_ai_web_search": True},
                    )
                self.assertTrue(res["offline"])
                self.assertGreater(len(res["items"]), 0)
                for src in ("tmdb", "omdb", "wikipedia", "web"):
                    self.assertEqual(res["sources_status"][src]["reason"], "offline")
        finally:
            reset_network_cache_for_tests(online=None)

    def test_ranking_prioritizes_director_over_review_mention_and_exclusive_filters(self) -> None:
        from pathlib import Path
        from unittest.mock import patch
        from app.unified_search import reset_network_cache_for_tests, search_all_sources, unify_results

        # 1) Director match must rank ahead of review-only mention even when both are local
        directed = {
            "id": 1,
            "source": "local",
            "titolo_it": "Taxi Driver",
            "anno": 1976,
            "regista": "Martin Scorsese",
            "stelle": 4.0,
            "recensione": "Capolavoro urbano.",
        }
        review_mention = {
            "id": 2,
            "source": "local",
            "titolo_it": "Altro film",
            "anno": 1977,
            "regista": "Altro Regista",
            "stelle": 2.5,
            "recensione": "Un noir che ricorda lo stile di Scorsese.",
        }
        unified = unify_results("scorsese", [review_mention, directed], [], [], [])
        self.assertEqual([c["titolo_it"] for c in unified], ["Taxi Driver", "Altro film"])

        # 2) Source-exclusive filters on 'all' must skip incompatible sources & imdb_min works without query
        reset_network_cache_for_tests(online=True)
        try:
            db = Path("data/db/mereghetti_full.db")
            if db.is_file():
                with patch("app.unified_search.search_tmdb", side_effect=AssertionError("Must not call TMDB on local-only stars_min")), \
                     patch("app.unified_search.search_omdb", side_effect=AssertionError("Must not call OMDb on local-only stars_min")):
                    res_stars = search_all_sources(
                        db,
                        "eastwood",
                        {"stars_min": "3"},
                        {"tmdb_api_key": "k1", "omdb_api_key": "k2"},
                    )
                self.assertEqual(res_stars["sources_status"]["tmdb"]["reason"], "filter_incompatible")
                self.assertEqual(res_stars["sources_status"]["omdb"]["reason"], "filter_incompatible")
                self.assertGreater(len(res_stars["items"]), 0)

                # imdb_min alone (empty query) should still query local DB instead of returning empty early
                res_imdb = search_all_sources(
                    db,
                    "",
                    {"imdb_min": "7.5"},
                    {"tmdb_api_key": "", "omdb_api_key": ""},
                )
                self.assertGreater(len(res_imdb["items"]), 0)
        finally:
            reset_network_cache_for_tests(online=None)

    def test_search_all_sources_with_tecnica_filters_local_only_items(self) -> None:
        from pathlib import Path
        from unittest.mock import patch
        from app.unified_search import reset_network_cache_for_tests, search_all_sources

        reset_network_cache_for_tests(online=True)
        try:
            local_groups = [
                {
                    "field": "titolo_it",
                    "items": [
                        {"id": 1, "titolo_it": "La città incantata", "titolo_orig": "Sen to Chihiro", "anno": 2001, "regista": "Hayao Miyazaki", "stelle": 4.0},
                        {"id": 2, "titolo_it": "Solo Mereghetti Live", "titolo_orig": "Solo Mereghetti Live", "anno": 1970, "regista": "Regista X", "stelle": 3.0},
                    ],
                }
            ]
            tmdb_res = {
                "groups": [
                    {
                        "field": "titolo_it",
                        "items": [
                            {"id": 129, "source": "tmdb", "titolo_it": "La città incantata", "titolo_orig": "Sen to Chihiro", "anno": 2001, "regista": "Hayao Miyazaki", "genre_ids": [16, 14]},
                        ],
                    }
                ]
            }
            seen_tmdb_filters: list[dict] = []

            def fake_tmdb(q: str, key: str, filters: dict | None = None):
                seen_tmdb_filters.append(dict(filters or {}))
                return tmdb_res

            with patch("app.unified_search.search_films", return_value=local_groups), \
                 patch("app.unified_search.search_tmdb", side_effect=fake_tmdb), \
                 patch("app.unified_search.search_wikipedia_entries", return_value={"items": []}):
                res = search_all_sources(
                    Path("dummy.db"),
                    "città",
                    {"tecnica": "animation"},
                    {"tmdb_api_key": "k1", "omdb_api_key": ""},
                )
            self.assertEqual(seen_tmdb_filters[-1].get("tecnica"), "animation")
            self.assertEqual([it["titolo_it"] for it in res["items"]], ["La città incantata"])
            self.assertIn("local", res["items"][0]["sources"])
            self.assertIn("note", res["sources_status"]["local"])
        finally:
            reset_network_cache_for_tests(online=None)

    def test_search_all_sources_empty_query_skips_omdb_and_wikipedia(self) -> None:
        from pathlib import Path
        from unittest.mock import patch
        from app.unified_search import reset_network_cache_for_tests, search_all_sources

        reset_network_cache_for_tests(online=True)
        try:
            with patch("app.unified_search.search_films", return_value=[]), \
                 patch("app.unified_search.search_tmdb", return_value={"groups": []}), \
                 patch("app.unified_search.search_omdb") as mock_omdb, \
                 patch("app.unified_search.search_wikipedia_entries") as mock_wiki:
                res = search_all_sources(
                    Path("dummy.db"),
                    "",
                    {"year_min": "2020"},
                    {"tmdb_api_key": "tk", "omdb_api_key": "ok"},
                )
            mock_omdb.assert_not_called()
            mock_wiki.assert_not_called()
            self.assertFalse(res["sources_status"]["omdb"]["active"])
            self.assertEqual(res["sources_status"]["omdb"]["reason"], "requires_query")
            self.assertEqual(res["sources_status"]["omdb"]["count"], 0)
        finally:
            reset_network_cache_for_tests(online=None)


if __name__ == "__main__":
    unittest.main()

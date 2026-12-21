"""Unit tests for TMDB live search and detail normalization."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from app.tmdb import get_tmdb_movie_detail, search_tmdb


class TestTmdbSearch(unittest.TestCase):
    def test_missing_api_key_returns_clear_error(self) -> None:
        res = search_tmdb("Taxi Driver", "")
        self.assertTrue(res.get("missing_key"))
        self.assertEqual(res.get("groups"), [])
        self.assertIn("API Key TMDB", res.get("error", ""))

    def test_search_movie_and_person_groups(self) -> None:
        def fake_tmdb_get(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/search/movie":
                return {"results": [{"id": 103, "title": "Taxi Driver", "original_title": "Taxi Driver", "release_date": "1976-02-08"}]}
            if path == "/search/person":
                return {"results": [{"id": 1032, "name": "Martin Scorsese"}]}
            if path == "/person/1032/movie_credits":
                return {
                    "crew": [{"id": 769, "job": "Director", "title": "Quei bravi ragazzi", "popularity": 50.0, "vote_count": 1000}],
                    "cast": [],
                }
            if path == "/movie/103":
                return {
                    "id": 103,
                    "title": "Taxi Driver",
                    "original_title": "Taxi Driver",
                    "release_date": "1976-02-08",
                    "runtime": 114,
                    "vote_average": 8.15,
                    "vote_count": 11000,
                    "overview": "Un reduce del Vietnam lavora come tassista a New York.",
                    "production_countries": [{"name": "United States of America"}],
                    "credits": {
                        "crew": [{"job": "Director", "name": "Martin Scorsese"}],
                        "cast": [{"name": "Robert De Niro"}, {"name": "Jodie Foster"}],
                    },
                }
            if path == "/movie/769":
                return {
                    "id": 769,
                    "title": "Quei bravi ragazzi",
                    "original_title": "GoodFellas",
                    "release_date": "1990-09-12",
                    "runtime": 145,
                    "vote_average": 8.46,
                    "vote_count": 12000,
                    "overview": "La storia di Henry Hill.",
                    "production_countries": [{"name": "United States of America"}],
                    "credits": {
                        "crew": [{"job": "Director", "name": "Martin Scorsese"}],
                        "cast": [{"name": "Ray Liotta"}],
                    },
                }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            res = search_tmdb("Scorsese", "fake-key")

        self.assertEqual(len(res["groups"]), 2)
        self.assertEqual(res["groups"][0]["label"], "Trovato nel titolo (TMDB)")
        self.assertEqual(res["groups"][1]["label"], "Trovato nel regista / cast (TMDB)")

        movie_item = res["groups"][0]["items"][0]
        self.assertEqual(movie_item["source"], "tmdb")
        self.assertEqual(movie_item["regista"], "Martin Scorsese")
        self.assertEqual(movie_item["tmdb_vote"], 8.2)
        self.assertEqual(movie_item["durata_min"], 114)

    def test_get_tmdb_movie_detail(self) -> None:
        sample = {
            "id": 103,
            "title": "Taxi Driver",
            "original_title": "Taxi Driver",
            "release_date": "1976-02-08",
            "runtime": 114,
            "vote_average": 8.2,
            "vote_count": 100,
            "overview": "Sinossi di test.",
            "production_countries": [{"name": "USA"}],
            "credits": {"crew": [{"job": "Director", "name": "Martin Scorsese"}], "cast": [{"name": "Robert De Niro"}]},
        }
        with patch("app.tmdb._tmdb_get", return_value=sample):
            detail = get_tmdb_movie_detail(103, "fake-key")
        self.assertEqual(detail["recensione"], "Sinossi di test.")
        self.assertEqual(detail["cast"], "Robert De Niro")

    def test_discover_tmdb_with_filters(self) -> None:
        calls: list[tuple[str, dict | None]] = []

        def fake_tmdb_get(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            calls.append((path, extra_params))
            if path == "/search/person":
                return {"results": [{"id": 1032, "name": "Martin Scorsese"}]}
            if path == "/discover/movie":
                return {"results": [{"id": 103}]}
            if path == "/movie/103":
                return {
                    "id": 103,
                    "title": "Taxi Driver",
                    "original_title": "Taxi Driver",
                    "release_date": "1976-02-08",
                    "runtime": 114,
                    "vote_average": 8.2,
                    "vote_count": 1000,
                    "overview": "New York.",
                    "production_countries": [{"name": "United States of America"}],
                    "credits": {"crew": [{"job": "Director", "name": "Martin Scorsese"}], "cast": []},
                }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            res = search_tmdb(
                "",
                "fake-key",
                filters={"year_min": "1976", "year_max": "1976", "genre": "18", "country": "Italia", "vote_min": "7", "person": "Scorsese", "dur_min": "90"},
            )

        self.assertEqual(len(res["groups"]), 1)
        disc_call = next(p for path, p in calls if path == "/discover/movie")
        self.assertEqual(disc_call["primary_release_year"], "1976")
        self.assertEqual(disc_call["with_genres"], "18")
        self.assertEqual(disc_call["with_origin_country"], "IT")
        self.assertEqual(disc_call["vote_average.gte"], "7")
        self.assertEqual(disc_call["with_people"], "1032")
        self.assertEqual(disc_call["with_runtime.gte"], "90")

    def test_query_plus_filters_uses_search_and_filters_in_app(self) -> None:
        def fake_tmdb_get(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/search/movie":
                return {"results": [{"id": 1}, {"id": 2}]}
            if path == "/search/person":
                return {"results": []}
            if path == "/movie/1":
                return {"id": 1, "title": "Woody Allen: A Documentary", "vote_average": 7.4, "vote_count": 100, "release_date": "2011-01-01", "credits": {"crew": [], "cast": []}}
            if path == "/movie/2":
                return {"id": 2, "title": "Woody Low Vote", "vote_average": 3.5, "vote_count": 10, "release_date": "2015-01-01", "credits": {"crew": [], "cast": []}}
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            res = search_tmdb("Woody", "fake-key", filters={"vote_min": "5"})

        self.assertEqual(len(res["groups"]), 1)
        items = res["groups"][0]["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["titolo_it"], "Woody Allen: A Documentary")

    def test_search_tmdb_respects_fields_filter(self) -> None:
        def fake_tmdb_get(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/search/movie":
                return {"results": [{"id": 103}, {"id": 999}]}
            if path == "/search/person":
                return {"results": [{"id": 1032, "name": "Martin Scorsese"}]}
            if path == "/person/1032/movie_credits":
                return {
                    "crew": [{"id": 769, "job": "Director", "popularity": 50.0, "vote_count": 1000}],
                    "cast": [{"id": 888, "popularity": 10.0, "vote_count": 100}],
                }
            if path == "/movie/103":
                return {
                    "id": 103,
                    "title": "Taxi Driver",
                    "original_title": "Taxi Driver",
                    "release_date": "1976-02-08",
                    "overview": "Un film di New York.",
                    "credits": {"crew": [{"job": "Director", "name": "Martin Scorsese"}], "cast": [{"name": "Robert De Niro"}]},
                }
            if path == "/movie/999":
                return {
                    "id": 999,
                    "title": "Scorsese on Scorsese",
                    "original_title": "Scorsese on Scorsese",
                    "release_date": "2000-01-01",
                    "overview": "Documentario su Scorsese.",
                    "credits": {"crew": [{"job": "Director", "name": "Another Director"}], "cast": []},
                }
            if path == "/movie/769":
                return {
                    "id": 769,
                    "title": "Quei bravi ragazzi",
                    "original_title": "GoodFellas",
                    "release_date": "1990-09-12",
                    "overview": "Storia di gangster.",
                    "credits": {"crew": [{"job": "Director", "name": "Martin Scorsese"}], "cast": [{"name": "Ray Liotta"}]},
                }
            if path == "/movie/888":
                return {
                    "id": 888,
                    "title": "Shark Tale",
                    "original_title": "Shark Tale",
                    "release_date": "2004-10-01",
                    "overview": "Animazione.",
                    "credits": {"crew": [{"job": "Director", "name": "Vicky Jenson"}], "cast": [{"name": "Martin Scorsese"}]},
                }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            res_regista = search_tmdb("Scorsese", "fake-key", filters={"fields": "regista"})
            regista_ids = [it["id"] for g in res_regista["groups"] for it in g["items"]]
            self.assertIn(103, regista_ids)
            self.assertIn(769, regista_ids)
            self.assertNotIn(999, regista_ids)
            self.assertNotIn(888, regista_ids)

            res_cast = search_tmdb("Scorsese", "fake-key", filters={"fields": "cast"})
            cast_ids = [it["id"] for g in res_cast["groups"] for it in g["items"]]
            self.assertEqual(cast_ids, [888])

            res_title = search_tmdb("Scorsese", "fake-key", filters={"fields": "titolo_it"})
            title_ids = [it["id"] for g in res_title["groups"] for it in g["items"]]
            self.assertEqual(title_ids, [999])


if __name__ == "__main__":
    unittest.main()

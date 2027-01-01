"""Unit tests for same-director (Film) and same-creator (Serie TV) filmographies."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import tmdb as tmdb_mod
from app import unified_search as us_mod


def _make_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.execute(
        """
        CREATE TABLE films (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titolo_it TEXT,
            stelle REAL,
            titolo_orig TEXT,
            paese TEXT,
            anno INTEGER,
            colore TEXT,
            durata_min INTEGER,
            regista TEXT,
            cast TEXT,
            recensione TEXT,
            editato INTEGER DEFAULT 0,
            verificato INTEGER DEFAULT 0,
            verificato_fonte TEXT
        )
        """
    )
    conn.executemany(
        "INSERT INTO films (titolo_it, stelle, titolo_orig, anno, regista) VALUES (?, ?, ?, ?, ?)",
        [
            ("La dolce vita", 4.0, "La dolce vita", 1960, "Federico Fellini"),
            ("8½", 4.0, "8½", 1963, "Federico Fellini"),
            ("I vitelloni", 3.5, "I vitelloni", 1953, "Federico Fellini"),
        ],
    )
    conn.commit()
    conn.close()


class TestSameCreatorWorks(unittest.TestCase):
    def setUp(self) -> None:
        with tmdb_mod._CREATOR_WORKS_CACHE_LOCK:
            tmdb_mod._CREATOR_WORKS_CACHE.clear()
        us_mod.reset_network_cache_for_tests(True)

    def tearDown(self) -> None:
        us_mod.reset_network_cache_for_tests(None)

    def test_movie_merges_local_and_tmdb_excludes_current_and_sorts_year_desc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "m.db"
            _make_db(db)

            def fake_tmdb_get(path: str, api_key: str, extra_params=None):
                if path == "/person/4415/movie_credits":
                    return {
                        "crew": [
                            {"id": 100, "job": "Director", "title": "La dolce vita", "original_title": "La dolce vita", "release_date": "1960-02-05", "vote_average": 8.0, "vote_count": 2000, "poster_path": "/dv.jpg"},
                            {"id": 101, "job": "Director", "title": "8½", "original_title": "8½", "release_date": "1963-02-14", "vote_average": 8.2, "vote_count": 2500, "poster_path": "/85.jpg"},
                            {"id": 102, "job": "Director", "title": "Amarcord", "original_title": "Amarcord", "release_date": "1973-12-18", "vote_average": 7.9, "vote_count": 1100, "poster_path": "/am.jpg"},
                            {"id": 103, "job": "Writer", "title": "Roma città aperta", "original_title": "Roma città aperta", "release_date": "1945-09-24", "vote_average": 8.1, "vote_count": 900, "poster_path": "/rca.jpg"},
                        ],
                        "cast": [
                            {"id": 104, "title": "L'amore", "release_date": "1948-01-01"},
                        ],
                    }
                return {}

            with patch.object(tmdb_mod, "_tmdb_get", side_effect=fake_tmdb_get):
                res = us_mod.get_same_creator_works(
                    db,
                    "movie",
                    "test-key",
                    names=["Federico Fellini"],
                    person_ids=[4415],
                    exclude_tmdb_id=100,
                    exclude_local_id=1,
                    exclude_title="La dolce vita",
                    exclude_year=1960,
                )

            self.assertTrue(res["ok"])
            titles = [it["titolo_it"] for it in res["items"]]
            # Current film excluded; Writer/Actor credits excluded; sorted year desc (1973, 1963, 1953)
            self.assertEqual(titles, ["Amarcord", "8½", "I vitelloni"])
            # 8½ is merged (both local + tmdb, enriched with TMDB poster)
            eight_half = res["items"][1]
            self.assertEqual(eight_half["tmdb_id"], 101)
            self.assertEqual(eight_half["local_id"], 2)
            self.assertIn("local", eight_half["sources"])
            self.assertIn("tmdb", eight_half["sources"])
            self.assertIn("/85.jpg", eight_half["poster_url"])
            # I vitelloni is local-only
            vitelloni = res["items"][2]
            self.assertEqual(vitelloni["sources"], ["local"])
            self.assertIsNone(vitelloni["tmdb_id"])

    def test_tv_creator_two_step_verification_excludes_non_created_ep_shows(self) -> None:
        def fake_tmdb_get(path: str, api_key: str, extra_params=None):
            if path == "/person/66633/tv_credits":
                return {
                    "crew": [
                        {"id": 1396, "job": "Creator", "department": "Creator", "name": "Breaking Bad", "first_air_date": "2008-01-20", "vote_average": 8.9, "vote_count": 14000, "poster_path": "/bb.jpg"},
                        {"id": 60059, "job": "Executive Producer", "department": "Production", "name": "Better Call Saul", "first_air_date": "2015-02-08", "vote_average": 8.7, "vote_count": 5000, "poster_path": "/bcs.jpg"},
                        {"id": 99999, "job": "Executive Producer", "department": "Production", "name": "Not Created Show", "first_air_date": "2020-01-01", "vote_average": 7.0, "vote_count": 3000, "poster_path": "/ncs.jpg"},
                        {"id": 88888, "job": "Director", "department": "Directing", "name": "Guest Directed Show", "first_air_date": "2019-01-01", "vote_average": 7.5, "vote_count": 2000},
                    ],
                    "cast": [],
                }
            return {}

        def fake_tv_detail(sid: int, api_key: str):
            if sid == 60059:
                return {"id": 60059, "creator_ids": [{"id": 66633, "name": "Vince Gilligan"}]}
            if sid == 99999:
                return {"id": 99999, "creator_ids": [{"id": 12345, "name": "Someone Else"}]}
            return {"id": sid, "creator_ids": []}

        with patch.object(tmdb_mod, "_tmdb_get", side_effect=fake_tmdb_get), \
             patch.object(tmdb_mod, "get_tmdb_tv_detail", side_effect=fake_tv_detail):
            items = tmdb_mod.get_tmdb_creator_tv_shows([66633], "test-key", exclude_tv_id=1396)

        self.assertEqual([it["titolo_it"] for it in items], ["Better Call Saul"])
        self.assertEqual(items[0]["tmdb_id"], 60059)

    def test_same_creator_anime_uses_tv_branch_and_filters_genre_16(self) -> None:
        from app.unified_search import get_same_creator_works

        with tmdb_mod._CREATOR_WORKS_CACHE_LOCK:
            tmdb_mod._CREATOR_WORKS_CACHE.clear()

        def fake_tmdb_get(path: str, api_key: str, extra_params=None):
            if path == "/person/50/tv_credits":
                return {
                    "crew": [
                        {"id": 456, "job": "Creator", "department": "Creator", "name": "I Simpson", "first_air_date": "1989-12-17", "vote_average": 8.0, "vote_count": 5000, "genre_ids": [16, 35]},
                        {"id": 615, "job": "Creator", "department": "Creator", "name": "Futurama", "first_air_date": "1999-03-28", "vote_average": 8.4, "vote_count": 3000, "genre_ids": [16, 35]},
                        {"id": 900, "job": "Creator", "department": "Creator", "name": "Live Action Show", "first_air_date": "2018-01-01", "vote_average": 7.5, "vote_count": 800, "genre_ids": [35]},
                    ],
                    "cast": [],
                }
            return {}

        with patch.object(tmdb_mod, "_tmdb_get", side_effect=fake_tmdb_get), \
             patch("app.unified_search.is_network_online", return_value=True), \
             patch("app.unified_search.find_films_by_directors", side_effect=AssertionError("Must not query Mereghetti DB for anime")):
            res_an = get_same_creator_works(
                Path("unused.db"),
                "anime",
                "test-key",
                names=["Matt Groening"],
                person_ids=[50],
                exclude_tmdb_id=456,
            )
            res_tv = get_same_creator_works(
                Path("unused.db"),
                "tv",
                "test-key",
                names=["Matt Groening"],
                person_ids=[50],
                exclude_tmdb_id=456,
            )

        self.assertEqual(res_an["media_type"], "anime")
        self.assertEqual([it["tmdb_id"] for it in res_an["items"]], [615])
        self.assertEqual(res_an["items"][0]["media_type"], "anime")
        self.assertEqual(res_tv["media_type"], "tv")
        self.assertEqual([it["tmdb_id"] for it in res_tv["items"]], [900])


if __name__ == "__main__":
    unittest.main()

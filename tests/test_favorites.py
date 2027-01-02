"""Unit tests for persistent SFOGLIA E VEDI favorites (movie, tv, anime)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import time
import unittest

from app.favorites import (
    get_favorites_counts,
    load_favorites,
    normalize_favorite_item,
    save_favorites,
    toggle_favorite,
)

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "db" / "mereghetti_full.db"


class TestFavoritesStorage(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.fav_path = self.tmp_dir / "favorites.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_missing_file_returns_empty_independent_buckets(self) -> None:
        favs = load_favorites(self.fav_path)
        self.assertEqual(favs, {"movie": [], "tv": [], "anime": []})
        self.assertEqual(get_favorites_counts(favs), {"movie": 0, "tv": 0, "anime": 0})

    def test_corrupted_or_partial_json_handled_safely(self) -> None:
        self.fav_path.write_text("{not-valid-json", encoding="utf-8")
        self.assertEqual(load_favorites(self.fav_path), {"movie": [], "tv": [], "anime": []})

        self.fav_path.write_text(json.dumps(["unexpected-list"]), encoding="utf-8")
        self.assertEqual(load_favorites(self.fav_path), {"movie": [], "tv": [], "anime": []})

        # Partial structure with extra keys and invalid entries
        partial = {
            "movie": [
                {"id": 550, "title": "Fight Club", "extra_field": "ignored"},
                {"id": "bad", "title": "Invalid"},
            ],
            "unknown_bucket": [{"id": 1}],
        }
        self.fav_path.write_text(json.dumps(partial), encoding="utf-8")
        loaded = load_favorites(self.fav_path)
        self.assertEqual(len(loaded["movie"]), 1)
        self.assertEqual(loaded["movie"][0]["tmdb_id"], 550)
        self.assertEqual(loaded["movie"][0]["titolo_it"], "Fight Club")
        self.assertEqual(loaded["tv"], [])
        self.assertEqual(loaded["anime"], [])

    def test_independent_movie_tv_anime_buckets_and_no_anime_to_tv_mapping(self) -> None:
        # Same TMDB ID can exist independently in movie, tv, and anime
        res_movie = toggle_favorite(
            "movie",
            100,
            {"id": 100, "titolo_it": "Film 100", "anno": 2020, "durata_min": 110},
            favorites_path=self.fav_path,
        )
        res_tv = toggle_favorite(
            "tv",
            100,
            {"id": 100, "titolo_it": "Serie 100", "stagioni": 2, "episodi": 16},
            favorites_path=self.fav_path,
        )
        res_anime = toggle_favorite(
            "anime",
            100,
            {"id": 100, "titolo_it": "Anime 100", "stagioni": 1, "episodi": 24},
            favorites_path=self.fav_path,
        )
        self.assertTrue(res_movie["is_favorite"])
        self.assertTrue(res_tv["is_favorite"])
        self.assertTrue(res_anime["is_favorite"])
        self.assertEqual(res_anime["counts"], {"movie": 1, "tv": 1, "anime": 1})

        # Verify persisted media_type is strictly preserved
        reloaded = load_favorites(self.fav_path)
        self.assertEqual(reloaded["movie"][0]["media_type"], "movie")
        self.assertEqual(reloaded["tv"][0]["media_type"], "tv")
        self.assertEqual(reloaded["anime"][0]["media_type"], "anime")

        # Removing anime must NOT affect tv or movie
        rem_anime = toggle_favorite("anime", 100, None, favorites_path=self.fav_path)
        self.assertFalse(rem_anime["is_favorite"])
        self.assertEqual(rem_anime["counts"], {"movie": 1, "tv": 1, "anime": 0})

    def test_toggle_remove_accepts_only_media_type_and_tmdb_id(self) -> None:
        toggle_favorite(
            "tv",
            1396,
            {"id": 1396, "titolo_it": "Breaking Bad", "stagioni": 5},
            favorites_path=self.fav_path,
        )
        rem = toggle_favorite("tv", 1396, favorites_path=self.fav_path)
        self.assertFalse(rem["is_favorite"])
        self.assertEqual(rem["counts"]["tv"], 0)

    def test_strict_validation_rejects_invalid_media_type_and_ids(self) -> None:
        with self.assertRaises(ValueError):
            toggle_favorite("invalid", 10, {}, favorites_path=self.fav_path)
        with self.assertRaises(ValueError):
            toggle_favorite("movie", 0, {}, favorites_path=self.fav_path)
        with self.assertRaises(ValueError):
            toggle_favorite("movie", -5, {}, favorites_path=self.fav_path)
        with self.assertRaises(ValueError):
            toggle_favorite("movie", True, {}, favorites_path=self.fav_path)
        with self.assertRaises(ValueError):
            toggle_favorite("movie", "abc", {}, favorites_path=self.fav_path)

    def test_ordering_by_added_at_descending(self) -> None:
        toggle_favorite(
            "movie",
            1,
            {"id": 1, "titolo_it": "Primo"},
            favorites_path=self.fav_path,
        )
        time.sleep(0.01)
        toggle_favorite(
            "movie",
            2,
            {"id": 2, "titolo_it": "Secondo"},
            favorites_path=self.fav_path,
        )
        time.sleep(0.01)
        toggle_favorite(
            "movie",
            3,
            {"id": 3, "titolo_it": "Terzo"},
            favorites_path=self.fav_path,
        )
        loaded = load_favorites(self.fav_path)
        self.assertEqual([x["tmdb_id"] for x in loaded["movie"]], [3, 2, 1])

    def test_atomic_write_leaves_no_tmp_files_and_preserves_utf8(self) -> None:
        toggle_favorite(
            "anime",
            37854,
            {
                "id": 37854,
                "titolo_it": "L'attacco dei giganti — 進撃の巨人",
                "titolo_orig": "進撃の巨人",
                "seasons": [{"season_number": 1, "name": "Stagione 1", "episode_count": 25, "air_date": "2013-04-07"}],
            },
            favorites_path=self.fav_path,
        )
        tmp_files = list(self.tmp_dir.glob("*.tmp"))
        self.assertEqual(tmp_files, [])
        loaded = load_favorites(self.fav_path)
        self.assertEqual(loaded["anime"][0]["titolo_it"], "L'attacco dei giganti — 進撃の巨人")
        self.assertEqual(len(loaded["anime"][0]["seasons"]), 1)

    def test_snapshot_normalization_supports_tmdb_raw_aliases(self) -> None:
        snap = normalize_favorite_item(
            {
                "id": 94605,
                "name": "Arcane",
                "original_name": "Arcane",
                "poster_path": "/abc.jpg",
                "first_air_date": "2021-11-06",
                "last_episode_to_air": {"air_date": "2024-11-23"},
                "number_of_seasons": 2,
                "genres": [{"id": 16, "name": "Animazione"}, {"id": 18, "name": "Dramma"}],
                "origin_country": ["US"],
                "episode_run_time": [41],
                "created_by": [{"name": "Christian Linke"}],
                "overview": "Sinossi di prova",
                "vote_average": 8.75,
                "vote_count": 4200,
            },
            "anime",
        )
        assert snap is not None
        self.assertEqual(snap["tmdb_id"], 94605)
        self.assertEqual(snap["media_type"], "anime")
        self.assertEqual(snap["titolo_it"], "Arcane")
        self.assertEqual(snap["anno"], 2021)
        self.assertEqual(snap["last_episode_air_date"], "2024-11-23")
        self.assertEqual(snap["stagioni"], 2)
        self.assertEqual(snap["generi"], "Animazione, Dramma")
        self.assertEqual(snap["genre_ids"], [16, 18])
        self.assertEqual(snap["paese"], "US")
        self.assertEqual(snap["durata_min"], 41)
        self.assertEqual(snap["regista"], "Christian Linke")
        self.assertEqual(snap["recensione"], "Sinossi di prova")
        self.assertEqual(snap["tmdb_vote"], 8.75)
        self.assertEqual(snap["tmdb_votes"], 4200)
        self.assertTrue(snap["poster_url"].endswith("/abc.jpg"))

    def test_favorites_operations_never_touch_mereghetti_db(self) -> None:
        if not DB_PATH.is_file():
            self.skipTest("mereghetti_full.db not present")
        before_hash = hashlib.sha256(DB_PATH.read_bytes()).hexdigest()
        toggle_favorite(
            "movie",
            603,
            {"id": 603, "titolo_it": "Matrix", "anno": 1999},
            favorites_path=self.fav_path,
        )
        save_favorites(load_favorites(self.fav_path), self.fav_path)
        after_hash = hashlib.sha256(DB_PATH.read_bytes()).hexdigest()
        self.assertEqual(before_hash, after_hash)


if __name__ == "__main__":
    unittest.main()

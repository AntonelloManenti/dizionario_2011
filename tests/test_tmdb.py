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

        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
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

        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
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

        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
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

        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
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

    def test_discover_latest_tmdb_movies_fetches_60_and_filters(self) -> None:
        from app.tmdb import discover_latest_tmdb_movies

        seen_pages: list[int] = []
        seen_params: list[dict] = []
        seen_paths: list[str] = []

        def fake_tmdb_get(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            seen_paths.append(path)
            if path in ("/genre/movie/list", "/genre/tv/list"):
                return {"genres": [{"id": 18, "name": "Dramma"}, {"id": 28, "name": "Azione"}]}
            if path in ("/discover/movie", "/discover/tv"):
                p = int((extra_params or {}).get("page") or 1)
                seen_pages.append(p)
                seen_params.append(dict(extra_params or {}))
                base = (p - 1) * 20
                return {
                    "total_results": 438,
                    "total_pages": 22,
                    "results": [
                        {
                            "id": base + i + 1,
                            "title": f"Film {base + i + 1}",
                            "name": f"Serie {base + i + 1}",
                            "original_title": f"Movie {base + i + 1}",
                            "original_name": f"Show {base + i + 1}",
                            "release_date": "2024-05-01" if (extra_params or {}).get("primary_release_year") == 2024 else "2026-05-01",
                            "first_air_date": "2024-05-01",
                            "vote_average": 7.5,
                            "vote_count": 50,
                            "genre_ids": [18],
                            "origin_country": ["IT"],
                            "overview": "Sinossi.",
                        }
                        for i in range(20)
                    ],
                }
            return {}

        # 1) Initial unfiltered view -> pages 1,2,3 -> exactly 60 titles
        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            res_init = discover_latest_tmdb_movies("fake-key", filters={})
        self.assertTrue(res_init["ok"])
        self.assertEqual(res_init["mode"], "latest60")
        self.assertEqual(sorted(seen_pages), [1, 2, 3])
        self.assertEqual(len(res_init["items"]), 60)
        self.assertFalse(res_init["has_more"])
        self.assertEqual(seen_params[0]["sort_by"], "primary_release_date.desc")

        # 2) Filtered view with past year -> popularity.desc, pagination, total_results
        seen_pages.clear()
        seen_params.clear()
        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            res_flt = discover_latest_tmdb_movies(
                "fake-key",
                filters={"media_type": "movie", "genres": "18,28", "years": "2024", "vote_min": "6.0", "vote_max": "9.0", "countries": "IT,US", "page": "2"},
            )
        self.assertTrue(res_flt["ok"])
        self.assertEqual(res_flt["mode"], "filtered")
        self.assertEqual(seen_pages, [2])
        self.assertEqual(res_flt["total_results"], 438)
        self.assertEqual(res_flt["total_pages"], 22)
        self.assertTrue(res_flt["has_more"])
        p0 = seen_params[0]
        self.assertEqual(p0["sort_by"], "primary_release_date.desc")
        self.assertEqual(p0["primary_release_year"], 2024)
        self.assertEqual(p0["with_genres"], "18|28")
        self.assertEqual(p0["vote_average.gte"], 6.0)
        self.assertEqual(p0["vote_average.lte"], 9.0)
        self.assertEqual(p0["with_origin_country"], "IT|US")

        # 3) TV filtered view uses /discover/tv and first_air_date_year
        seen_paths.clear()
        seen_params.clear()
        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            res_tv = discover_latest_tmdb_movies("fake-key", filters={"media_type": "tv", "years": "2024", "page": "1", "fast": "1"})
        self.assertTrue(res_tv["ok"])
        self.assertIn("/discover/tv", seen_paths)
        self.assertEqual(seen_params[0]["first_air_date_year"], 2024)
        self.assertIn("air_date.gte", seen_params[0])
        self.assertIn("air_date.lte", seen_params[0])
        self.assertEqual(seen_params[0]["sort_by"], "popularity.desc")
        self.assertEqual(res_tv["items"][0]["media_type"], "tv")

        # 4) Decade pill: 1990s (movie) & pre-1970 (tv)
        seen_params.clear()
        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            discover_latest_tmdb_movies("fake-key", filters={"media_type": "movie", "decade": "1990s"})
        self.assertEqual(seen_params[0]["primary_release_date.gte"], "1990-01-01")
        self.assertEqual(seen_params[0]["primary_release_date.lte"], "1999-12-31")
        self.assertEqual(seen_params[0]["sort_by"], "primary_release_date.desc")

        seen_params.clear()
        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            discover_latest_tmdb_movies("fake-key", filters={"media_type": "tv", "decade": "pre-1970", "fast": "1"})
        self.assertNotIn("first_air_date.gte", seen_params[0])
        self.assertEqual(seen_params[0]["first_air_date.lte"], "1969-12-31")
        self.assertIn("air_date.gte", seen_params[0])
        self.assertEqual(seen_params[0]["sort_by"], "popularity.desc")

        # 5) Free range Da/A: only Da, exact same year, and range on TV
        seen_params.clear()
        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            discover_latest_tmdb_movies("fake-key", filters={"media_type": "movie", "year_from": "1954"})
        self.assertEqual(seen_params[0]["primary_release_date.gte"], "1954-01-01")
        self.assertEqual(seen_params[0]["sort_by"], "primary_release_date.desc")

        seen_params.clear()
        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            discover_latest_tmdb_movies("fake-key", filters={"media_type": "movie", "year_from": "1976", "year_to": "1976"})
        self.assertEqual(seen_params[0]["primary_release_year"], 1976)
        self.assertEqual(seen_params[0]["sort_by"], "primary_release_date.desc")

        seen_params.clear()
        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            discover_latest_tmdb_movies("fake-key", filters={"media_type": "tv", "year_from": "1985", "year_to": "1980", "fast": "1"})
        self.assertEqual(seen_params[0]["first_air_date.gte"], "1980-01-01")
        self.assertEqual(seen_params[0]["first_air_date.lte"], "1985-12-31")
        self.assertIn("air_date.gte", seen_params[0])
        self.assertEqual(seen_params[0]["sort_by"], "popularity.desc")

    def test_pick_best_trailer_priority_and_hd_poster(self) -> None:
        from app.tmdb import _pick_best_trailer, get_tmdb_movie_detail, get_tmdb_tv_detail

        # 1) Italian official trailer wins over EN / orig / teaser / non-YouTube
        v1 = {
            "results": [
                {"site": "Vimeo", "type": "Trailer", "iso_639_1": "it", "official": True, "key": "vimeo1"},
                {"site": "YouTube", "type": "Teaser", "iso_639_1": "it", "official": True, "key": "teaser_it"},
                {"site": "YouTube", "type": "Trailer", "iso_639_1": "en", "official": True, "key": "tr_en"},
                {"site": "YouTube", "type": "Trailer", "iso_639_1": "it", "official": False, "key": "tr_it_unoff"},
                {"site": "YouTube", "type": "Trailer", "iso_639_1": "it", "official": True, "key": "tr_it_off"},
            ]
        }
        best1 = _pick_best_trailer(v1, original_language="en")
        self.assertIsNotNone(best1)
        self.assertEqual(best1["key"], "tr_it_off")
        self.assertEqual(best1["lang"], "it")

        # 2) No IT trailer -> original language trailer wins over EN
        v2 = {
            "results": [
                {"site": "YouTube", "type": "Trailer", "iso_639_1": "en", "official": True, "key": "tr_en"},
                {"site": "YouTube", "type": "Trailer", "iso_639_1": "ja", "official": False, "key": "tr_ja"},
            ]
        }
        best2 = _pick_best_trailer(v2, original_language="ja")
        self.assertIsNotNone(best2)
        self.assertEqual(best2["key"], "tr_ja")
        self.assertEqual(best2["lang"], "ja")

        # 3) No trailers -> falls back to Teaser (IT first)
        v3 = {
            "results": [
                {"site": "YouTube", "type": "Teaser", "iso_639_1": "en", "official": True, "key": "ts_en"},
                {"site": "YouTube", "type": "Teaser", "iso_639_1": "it", "official": False, "key": "ts_it"},
            ]
        }
        best3 = _pick_best_trailer(v3, original_language="en")
        self.assertIsNotNone(best3)
        self.assertEqual(best3["key"], "ts_it")

        # 4) Movie detail includes videos append, fallback /videos call when missing IT, and poster_hd_url
        def fake_movie(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/movie/550":
                self.assertIn("videos", (extra_params or {}).get("append_to_response", ""))
                return {
                    "id": 550,
                    "title": "Fight Club",
                    "original_title": "Fight Club",
                    "original_language": "en",
                    "poster_path": "/fc.jpg",
                    "videos": {"results": []},
                }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_movie), \
             patch("app.tmdb._tmdb_get_all_videos", return_value={"results": [{"site": "YouTube", "type": "Trailer", "iso_639_1": "fr", "key": "fr123"}]}):
            detail = get_tmdb_movie_detail(550, "fake-key")
        self.assertEqual(detail["poster_path"], "/fc.jpg")
        self.assertEqual(detail["poster_hd_url"], "https://image.tmdb.org/t/p/original/fc.jpg")
        self.assertEqual(detail["trailer"]["key"], "fr123")
        self.assertEqual(detail["trailer"]["lang"], "fr")

        # 5) TV detail returns IT trailer directly without needing fallback
        def fake_tv(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/tv/1396":
                self.assertIn("videos", (extra_params or {}).get("append_to_response", ""))
                return {
                    "id": 1396,
                    "name": "Breaking Bad",
                    "original_name": "Breaking Bad",
                    "original_language": "en",
                    "poster_path": "/bb.jpg",
                    "videos": {"results": [{"site": "YouTube", "type": "Trailer", "iso_639_1": "it", "official": True, "key": "bb_it"}]},
                }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tv), \
             patch("app.tmdb._tmdb_get_all_videos") as mock_all_v:
            tv_det = get_tmdb_tv_detail(1396, "fake-key")
        mock_all_v.assert_not_called()
        self.assertEqual(tv_det["trailer"]["key"], "bb_it")
        self.assertEqual(tv_det["poster_hd_url"], "https://image.tmdb.org/t/p/original/bb.jpg")

    def test_get_tmdb_recommendations_with_similar_fallback(self) -> None:
        from app.tmdb import get_tmdb_recommendations

        def fake_rec(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/movie/550/recommendations":
                return {
                    "results": [
                        {"id": 550, "title": "Fight Club", "release_date": "1999-10-15", "vote_average": 8.4, "vote_count": 1000, "poster_path": "/fc.jpg"},
                        {"id": 807, "title": "Seven", "release_date": "1995-09-22", "vote_average": 8.3, "vote_count": 2000, "poster_path": "/seven.jpg"},
                    ]
                }
            if path == "/movie/550/similar":
                return {
                    "results": [
                        {"id": 807, "title": "Seven", "release_date": "1995-09-22", "vote_average": 8.3, "vote_count": 2000, "poster_path": "/seven.jpg"},
                        {"id": 680, "title": "Pulp Fiction", "release_date": "1994-10-14", "vote_average": 8.5, "vote_count": 3000, "poster_path": "/pf.jpg"},
                        {"id": 155, "title": "Il cavaliere oscuro", "release_date": "2008-07-18", "vote_average": 8.5, "vote_count": 4000, "poster_path": "/dk.jpg"},
                    ]
                }
            if path == "/tv/1396/recommendations":
                return {
                    "results": [
                        {"id": 60059, "name": "Better Call Saul", "first_air_date": "2015-02-08", "vote_average": 8.7, "vote_count": 5000, "poster_path": "/bcs.jpg"},
                        {"id": 1399, "name": "Il Trono di Spade", "first_air_date": "2011-04-17", "vote_average": 8.4, "vote_count": 9000, "poster_path": "/got.jpg"},
                        {"id": 1402, "name": "The Walking Dead", "first_air_date": "2010-10-31", "vote_average": 8.1, "vote_count": 8000, "poster_path": "/twd.jpg"},
                        {"id": 66732, "name": "Stranger Things", "first_air_date": "2016-07-15", "vote_average": 8.6, "vote_count": 9500, "poster_path": "/st.jpg"},
                    ]
                }
            return {"results": []}

        with patch("app.tmdb._tmdb_get", side_effect=fake_rec):
            m_recs = get_tmdb_recommendations(550, "fake-key", media_type="movie", limit=6)
            tv_recs = get_tmdb_recommendations(1396, "fake-key", media_type="tv", limit=6)

        self.assertEqual([r["id"] for r in m_recs], [807, 680, 155])
        self.assertEqual(m_recs[0]["titolo_it"], "Seven")
        self.assertEqual(m_recs[0]["anno"], 1995)
        self.assertEqual([r["id"] for r in tv_recs], [60059, 1399, 1402, 66732])
        self.assertEqual(tv_recs[0]["titolo_it"], "Better Call Saul")
        self.assertEqual(tv_recs[0]["media_type"], "tv")

    def test_search_tmdb_tv_and_detail(self) -> None:
        from app.tmdb import get_tmdb_tv_detail, search_tmdb_tv

        def fake_tmdb_get(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/search/tv":
                return {"results": [{"id": 1396, "name": "Breaking Bad", "first_air_date": "2008-01-20"}]}
            if path == "/search/person":
                return {"results": []}
            if path == "/tv/1396":
                return {
                    "id": 1396,
                    "name": "Breaking Bad",
                    "original_name": "Breaking Bad",
                    "first_air_date": "2008-01-20",
                    "number_of_seasons": 5,
                    "number_of_episodes": 62,
                    "origin_country": ["US"],
                    "genres": [{"id": 18, "name": "Dramma"}],
                    "created_by": [{"name": "Vince Gilligan"}],
                    "credits": {"cast": [{"name": "Bryan Cranston"}]},
                    "overview": "Un professore di chimica...",
                    "vote_average": 8.9,
                    "vote_count": 14000,
                }
            return {}

        from app.tmdb import _TV_DETAIL_CACHE, get_tmdb_tv_detail
        _TV_DETAIL_CACHE.clear()
        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb_get):
            detail = get_tmdb_tv_detail(1396, "fake-key")
            self.assertEqual(detail["media_type"], "tv")
            self.assertEqual(detail["titolo_it"], "Breaking Bad")
            self.assertEqual(detail["stagioni"], 5)
            self.assertEqual(detail["episodi"], 62)
            self.assertEqual(detail["regista"], "Vince Gilligan")
            self.assertEqual(detail["tmdb_url"], "https://www.themoviedb.org/tv/1396")

            res = search_tmdb_tv("Breaking", "fake-key", filters={"year_min": "2005", "country": "US"})
            self.assertEqual(res["media_type"], "tv")
            self.assertEqual(len(res["groups"]), 1)
            self.assertEqual(res["groups"][0]["items"][0]["id"], 1396)

    def test_tv_seasons_extraction_and_unfiltered_last_episode_sort(self) -> None:
        from datetime import datetime, timedelta
        from app.tmdb import _TV_DETAIL_CACHE, _extract_released_seasons, discover_latest_tmdb_movies

        _TV_DETAIL_CACHE.clear()
        today = datetime.now()
        today_str = today.strftime("%Y-%m-%d")
        yesterday_str = (today - timedelta(days=1)).strftime("%Y-%m-%d")
        five_days_ago_str = (today - timedelta(days=5)).strftime("%Y-%m-%d")
        tomorrow_str = (today + timedelta(days=1)).strftime("%Y-%m-%d")

        # 1) _extract_released_seasons filters Specials, 0 episodes, future air_date, and sorts asc
        seasons = _extract_released_seasons(
            [
                {"season_number": 0, "episode_count": 5, "air_date": "2012-01-01", "name": "Speciali"},
                {"season_number": 3, "episode_count": 0, "air_date": "2025-01-01", "name": "Annunciata"},
                {"season_number": 4, "episode_count": 10, "air_date": tomorrow_str, "name": "Futura"},
                {"season_number": 2, "episode_count": 12, "air_date": "2014-05-01", "name": "Stagione 2"},
                {"season_number": 1, "episode_count": 10, "air_date": "", "name": "Stagione 1"},
            ],
            today_str=today_str,
        )
        self.assertEqual([s["season_number"] for s in seasons], [1, 2])
        self.assertIsNone(seasons[0]["year"])
        self.assertEqual(seasons[1]["year"], 2014)

        # 2) Unfiltered TV discover uses air_date window + without_genres + last_episode_to_air desc sort
        captured_discover_params: list[dict] = []

        def fake_tv_discover(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/genre/tv/list":
                return {"genres": [{"id": 18, "name": "Dramma"}]}
            if path == "/discover/tv":
                p = dict(extra_params or {})
                captured_discover_params.append(p)
                if p.get("page") == 1:
                    return {
                        "results": [
                            {"id": 1, "name": "Vecchia Alta Pop", "first_air_date": "2021-01-01", "popularity": 90.0, "vote_count": 50, "genre_ids": [18]},
                            {"id": 2, "name": "Nuova Bassa Pop", "first_air_date": "2022-01-01", "popularity": 20.0, "vote_count": 50, "genre_ids": [18]},
                            {"id": 3, "name": "Nuova Alta Pop", "first_air_date": "2020-01-01", "popularity": 80.0, "vote_count": 50, "genre_ids": [18]},
                            {"id": 4, "name": "Futura Esclusa", "first_air_date": "2024-01-01", "popularity": 99.0, "vote_count": 50, "genre_ids": [18]},
                        ]
                    }
                return {"results": []}
            if path == "/tv/1":
                return {"id": 1, "name": "Vecchia Alta Pop", "popularity": 90.0, "number_of_seasons": 4, "last_episode_to_air": {"air_date": five_days_ago_str}, "seasons": [{"season_number": 1, "episode_count": 8, "air_date": "2021-01-01"}]}
            if path == "/tv/2":
                return {"id": 2, "name": "Nuova Bassa Pop", "popularity": 20.0, "number_of_seasons": 2, "last_episode_to_air": {"air_date": yesterday_str}, "seasons": []}
            if path == "/tv/3":
                return {"id": 3, "name": "Nuova Alta Pop", "popularity": 80.0, "number_of_seasons": 3, "last_episode_to_air": {"air_date": yesterday_str}, "seasons": []}
            if path == "/tv/4":
                return {"id": 4, "name": "Futura Esclusa", "popularity": 99.0, "number_of_seasons": 1, "last_episode_to_air": {"air_date": tomorrow_str}, "seasons": []}
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tv_discover):
            res = discover_latest_tmdb_movies("fake-tv-key", filters={"media_type": "tv"})

        self.assertTrue(res["ok"])
        self.assertEqual(res["sort_by"], "last_episode_air_date.desc")
        self.assertEqual([it["id"] for it in res["items"]], [3, 2, 1])
        self.assertEqual(res["items"][0]["stagioni"], 3)
        self.assertEqual(res["items"][2]["seasons"][0]["episode_count"], 8)
        p0 = captured_discover_params[0]
        self.assertIn("air_date.gte", p0)
        self.assertEqual(p0["air_date.lte"], today_str)
        self.assertEqual(p0["vote_count.gte"], 5)
        self.assertEqual(p0["without_genres"], "16,10763,10764,10766,10767")

    def test_tv_summary_disk_cache_fast_mode_and_detail_isolation(self) -> None:
        from datetime import datetime, timedelta
        import json
        import tempfile
        from pathlib import Path
        import app.tmdb as tmdb_mod

        today = datetime.now()
        yesterday_str = (today - timedelta(days=1)).strftime("%Y-%m-%d")
        three_days_ago_str = (today - timedelta(days=3)).strftime("%Y-%m-%d")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            cache_file = tmp_path / "cache" / "tv_summary.json"
            with patch.object(tmdb_mod, "_get_tv_summary_cache_path", return_value=cache_file):
                # Reset module caches
                tmdb_mod._TV_DETAIL_CACHE.clear()
                tmdb_mod._TV_SUMMARY_CACHE.clear()
                tmdb_mod._TV_SUMMARY_CACHE_LOADED = False

                api_calls: list[tuple[str, dict | None]] = []

                def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
                    api_calls.append((path, dict(extra_params or {})))
                    if path == "/genre/tv/list":
                        return {"genres": [{"id": 18, "name": "Dramma"}]}
                    if path == "/discover/tv":
                        return {
                            "total_pages": 3,
                            "results": [
                                {"id": 101, "name": "Show A", "first_air_date": "2020-01-01", "popularity": 90.0, "vote_count": 10, "genre_ids": [18]},
                                {"id": 102, "name": "Show B", "first_air_date": "2021-01-01", "popularity": 50.0, "vote_count": 10, "genre_ids": [18]},
                            ],
                        }
                    if path == "/tv/101":
                        if "credits" in (extra_params or {}).get("append_to_response", ""):
                            return {
                                "id": 101,
                                "name": "Show A",
                                "number_of_seasons": 4,
                                "credits": {"cast": [{"name": "Attore Completo"}]},
                                "videos": {"results": [{"site": "YouTube", "type": "Trailer", "iso_639_1": "it", "official": True, "key": "tr_101"}]},
                            }
                        return {
                            "id": 101,
                            "name": "Show A",
                            "popularity": 90.0,
                            "number_of_seasons": 4,
                            "number_of_episodes": 40,
                            "last_episode_to_air": {"air_date": three_days_ago_str},
                            "seasons": [{"season_number": 1, "episode_count": 10, "air_date": "2020-01-01"}],
                        }
                    if path == "/tv/102":
                        return {
                            "id": 102,
                            "name": "Show B",
                            "popularity": 50.0,
                            "number_of_seasons": 2,
                            "number_of_episodes": 16,
                            "last_episode_to_air": {"air_date": yesterday_str},
                            "seasons": [{"season_number": 1, "episode_count": 8, "air_date": "2021-01-01"}],
                        }
                    return {}

                with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
                    # 1) Fast mode cold cache -> returns immediately with only /discover/tv page 1
                    res_fast = tmdb_mod.discover_latest_tmdb_movies("secret-api-key", filters={"media_type": "tv", "fast": "1", "page": "1"})
                    self.assertTrue(res_fast["ok"])
                    self.assertEqual(res_fast["mode"], "latest60_fast")
                    self.assertTrue(res_fast["has_more"])
                    self.assertEqual(res_fast["total_pages"], 3)
                    self.assertEqual(res_fast["missing_summary_ids"], [101, 102])
                    self.assertFalse(any(p.startswith("/tv/") for p, _ in api_calls))

                    # 2) Batch summary fetch populates disk JSON without storing api_key
                    batch_res = tmdb_mod.fetch_tmdb_tv_summaries_batch([101, 102], "secret-api-key")
                    self.assertTrue(batch_res["ok"])
                    self.assertEqual(batch_res["fetched"], 2)
                    self.assertEqual(batch_res["cached"], 0)
                    self.assertTrue(cache_file.is_file())
                    raw_text = cache_file.read_text(encoding="utf-8")
                    self.assertNotIn("secret-api-key", raw_text)
                    parsed = json.loads(raw_text)
                    self.assertEqual(set(parsed.keys()), {"101", "102"})
                    self.assertEqual(
                        set(parsed["101"].keys()),
                        {"stagioni", "episodi", "seasons", "last_episode_air_date", "durata_min", "popularity", "updated_at"},
                    )

                    # 3) Simulate restart: clear in-memory summary cache and reload from disk
                    tmdb_mod._TV_SUMMARY_CACHE.clear()
                    tmdb_mod._TV_SUMMARY_CACHE_LOADED = False
                    api_calls.clear()
                    res_warm = tmdb_mod.discover_latest_tmdb_movies("secret-api-key", filters={"media_type": "tv", "fast": "1", "page": "1"})
                    self.assertTrue(res_warm["ok"])
                    self.assertEqual(res_warm["missing_summary_ids"], [])
                    self.assertEqual(res_warm["sort_by"], "last_episode_air_date.desc")
                    self.assertEqual([it["id"] for it in res_warm["items"]], [102, 101])
                    self.assertEqual(res_warm["items"][0]["stagioni"], 2)
                    self.assertFalse(any(p.startswith("/tv/") for p, _ in api_calls))

                    # 4) Detail fetch is NOT poisoned by summary cache -> still fetches credits + videos
                    det = tmdb_mod.get_tmdb_tv_detail(101, "secret-api-key")
                    self.assertEqual(det["cast"], "Attore Completo")
                    self.assertEqual(det["trailer"]["key"], "tr_101")

    def test_discover_presets_and_tv_genre_localization(self) -> None:
        import app.tmdb as tmdb_mod

        tmdb_mod._GENRES_CACHE.clear()
        seen_params: list[dict] = []

        def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/genre/tv/list":
                return {
                    "genres": [
                        {"id": 10759, "name": "Action & Adventure"},
                        {"id": 10762, "name": "Kids"},
                        {"id": 10765, "name": "Sci-Fi & Fantasy"},
                        {"id": 10768, "name": "War & Politics"},
                        {"id": 10763, "name": "News"},
                        {"id": 10764, "name": "Reality"},
                        {"id": 10766, "name": "Soap"},
                        {"id": 10767, "name": "Talk"},
                        {"id": 18, "name": "Dramma"},
                    ]
                }
            if path == "/genre/movie/list":
                return {
                    "genres": [
                        {"id": 18, "name": "dramma"},
                        {"id": 10770, "name": "televisione film"},
                    ]
                }
            if path in ("/discover/movie", "/discover/tv"):
                seen_params.append(dict(extra_params or {}))
                return {
                    "total_results": 100,
                    "total_pages": 5,
                    "results": [
                        {
                            "id": 42,
                            "title": "Titolo Test",
                            "name": "Serie Test",
                            "release_date": "1985-04-01",
                            "first_air_date": "1995-04-01",
                            "vote_average": 8.1,
                            "vote_count": 300,
                            "genre_ids": [10759, 18],
                            "origin_country": ["US"],
                            "overview": "Trama.",
                        }
                    ],
                }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
            # Movie presets + genre normalization
            r_top = tmdb_mod.discover_latest_tmdb_movies("k", filters={"media_type": "movie", "preset": "top_rated"})
            self.assertEqual(r_top["mode"], "preset")
            self.assertEqual(seen_params[-1]["sort_by"], "vote_average.desc")
            self.assertEqual(seen_params[-1]["vote_count.gte"], 400)
            movie_genre_names = {g["id"]: g["name"] for g in r_top["genres"]}
            self.assertEqual(movie_genre_names[18], "Dramma")
            self.assertEqual(movie_genre_names[10770], "Film per la TV")

            r_gems = tmdb_mod.discover_latest_tmdb_movies("k", filters={"media_type": "movie", "preset": "hidden_gems"})
            self.assertEqual(r_gems["mode"], "preset")
            self.assertEqual(seen_params[-1]["vote_average.gte"], 7.3)
            self.assertEqual(seen_params[-1]["vote_count.gte"], 80)
            self.assertEqual(seen_params[-1]["vote_count.lte"], 600)

            r_short = tmdb_mod.discover_latest_tmdb_movies("k", filters={"media_type": "movie", "preset": "short"})
            self.assertEqual(r_short["mode"], "preset")
            self.assertEqual(seen_params[-1]["with_runtime.gte"], 60)
            self.assertEqual(seen_params[-1]["with_runtime.lte"], 95)
            self.assertEqual(seen_params[-1]["vote_count.gte"], 150)

            r_classics = tmdb_mod.discover_latest_tmdb_movies("k", filters={"media_type": "movie", "preset": "classics"})
            self.assertEqual(r_classics["mode"], "preset")
            self.assertEqual(seen_params[-1]["primary_release_date.lte"], "1989-12-31")
            self.assertEqual(seen_params[-1]["vote_count.gte"], 250)

            # TV presets + genre localization + all non-16 TV genres exposed (without_genres always includes 16)
            r_mini = tmdb_mod.discover_latest_tmdb_movies("k", filters={"media_type": "tv", "preset": "miniseries"})
            self.assertEqual(r_mini["mode"], "preset")
            self.assertEqual(seen_params[-1]["with_type"], 2)
            self.assertEqual(seen_params[-1]["vote_count.gte"], 50)
            self.assertEqual(seen_params[-1]["without_genres"], "16,10763,10764,10766,10767")
            genre_names = {g["id"]: g["name"] for g in r_mini["genres"]}
            self.assertEqual(genre_names[10759], "Azione e Avventura")
            self.assertEqual(genre_names[10762], "Bambini e Ragazzi")
            self.assertEqual(genre_names[10765], "Fantascienza e Fantasy")
            self.assertEqual(genre_names[10768], "Guerra e Politica")
            for tv_fmt in (10763, 10764, 10766, 10767):
                self.assertIn(tv_fmt, genre_names)
            self.assertIn("Azione e Avventura", r_mini["items"][0]["generi"])

            # Selecting all 4 TV format genres removes format IDs but ALWAYS keeps 16 in without_genres for TV
            r_all_fmt = tmdb_mod.discover_latest_tmdb_movies(
                "k",
                filters={"media_type": "tv", "preset": "latest", "genres": "10763,10764,10766,10767"},
            )
            self.assertTrue(r_all_fmt["ok"])
            self.assertEqual(seen_params[-1]["with_genres"], "10763|10764|10766|10767")
            self.assertEqual(seen_params[-1]["without_genres"], "16")

            r_tv_classics = tmdb_mod.discover_latest_tmdb_movies("k", filters={"media_type": "tv", "preset": "classics"})
            self.assertEqual(r_tv_classics["mode"], "preset")
            self.assertEqual(seen_params[-1]["first_air_date.lte"], "1999-12-31")
            self.assertEqual(seen_params[-1]["vote_count.gte"], 80)

    def test_suggest_tmdb_titles_and_discover_recommendations(self) -> None:
        import app.tmdb as tmdb_mod

        tmdb_mod._GENRES_CACHE.clear()

        def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/search/movie":
                return {
                    "results": [
                        {"id": 550, "title": "Fight Club", "original_title": "Fight Club", "release_date": "1999-10-15", "poster_path": "/fc.jpg"},
                        {"id": 550, "title": "Fight Club", "original_title": "Fight Club", "release_date": "1999-10-15", "poster_path": "/fc.jpg"},
                    ]
                }
            if path == "/genre/movie/list":
                return {
                    "genres": [
                        {"id": 18, "name": "dramma"},
                        {"id": 10770, "name": "televisione film"},
                    ]
                }
            if path == "/movie/550/recommendations":
                return {
                    "results": [
                        {"id": 807, "title": "Seven", "original_title": "Se7en", "release_date": "1995-09-22", "vote_average": 8.3, "vote_count": 2000, "genre_ids": [18], "overview": "Thriller."},
                    ]
                }
            if path == "/movie/550/similar":
                return {
                    "results": [
                        {"id": 807, "title": "Seven", "original_title": "Se7en", "release_date": "1995-09-22", "vote_average": 8.3, "vote_count": 2000, "genre_ids": [18], "overview": "Thriller."},
                        {"id": 680, "title": "Pulp Fiction", "original_title": "Pulp Fiction", "release_date": "1994-10-14", "vote_average": 8.5, "vote_count": 3000, "genre_ids": [18], "overview": "Cult."},
                    ]
                }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
            s_short = tmdb_mod.suggest_tmdb_titles("a", "k", media_type="movie")
            self.assertTrue(s_short["ok"])
            self.assertEqual(s_short["items"], [])

            s_res = tmdb_mod.suggest_tmdb_titles("Fight", "k", media_type="movie")
            self.assertTrue(s_res["ok"])
            self.assertEqual(len(s_res["items"]), 1)
            self.assertEqual(s_res["items"][0]["id"], 550)
            self.assertEqual(s_res["items"][0]["anno"], 1999)

            d_rec = tmdb_mod.get_tmdb_recommendations_for_discover(550, "k", media_type="movie", limit=20)
            self.assertTrue(d_rec["ok"])
            self.assertEqual([it["id"] for it in d_rec["items"]], [807, 680])
            self.assertEqual(d_rec["items"][0]["generi"], "Dramma")
            self.assertEqual(d_rec["items"][0]["recensione"], "Thriller.")

    def test_discover_catalog_preset_and_and_composition_with_filters(self) -> None:
        import app.tmdb as tmdb_mod

        tmdb_mod._GENRES_CACHE.clear()
        seen_params: list[dict] = []

        def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/genre/movie/list":
                return {"genres": [{"id": 18, "name": "Dramma"}, {"id": 35, "name": "Commedia"}]}
            if path == "/genre/tv/list":
                return {
                    "genres": [
                        {"id": 18, "name": "Dramma"},
                        {"id": 10764, "name": "Reality"},
                    ]
                }
            if path in ("/discover/movie", "/discover/tv"):
                seen_params.append(dict(extra_params or {}))
                return {
                    "total_results": 42,
                    "total_pages": 3,
                    "results": [
                        {
                            "id": 99,
                            "title": "Film Test",
                            "name": "Serie Test",
                            "release_date": "1982-05-01",
                            "first_air_date": "1992-05-01",
                            "vote_average": 8.0,
                            "vote_count": 300,
                            "genre_ids": [18],
                            "origin_country": ["IT"],
                            "overview": "Trama.",
                        }
                    ],
                }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
            # 1) Intero catalogo (movie): popularity.desc, no editorial date/vote_count limits
            r_cat_m = tmdb_mod.discover_latest_tmdb_movies("k", filters={"media_type": "movie", "preset": "catalog"})
            self.assertTrue(r_cat_m["ok"])
            self.assertEqual(r_cat_m["mode"], "preset")
            self.assertEqual(r_cat_m["preset"], "catalog")
            self.assertEqual(seen_params[-1]["sort_by"], "popularity.desc")
            self.assertNotIn("vote_count.gte", seen_params[-1])
            self.assertNotIn("primary_release_date.lte", seen_params[-1])

            # 2) Intero catalogo (tv): keeps without_genres (including 16) unless format explicitly requested
            r_cat_tv = tmdb_mod.discover_latest_tmdb_movies("k", filters={"media_type": "tv", "preset": "catalog"})
            self.assertTrue(r_cat_tv["ok"])
            self.assertEqual(seen_params[-1]["sort_by"], "popularity.desc")
            self.assertEqual(seen_params[-1]["without_genres"], "16,10763,10764,10766,10767")

            r_cat_tv_req = tmdb_mod.discover_latest_tmdb_movies(
                "k", filters={"media_type": "tv", "preset": "catalog", "genres": "10764"}
            )
            self.assertTrue(r_cat_tv_req["ok"])
            self.assertEqual(seen_params[-1]["with_genres"], "10764")
            self.assertEqual(seen_params[-1]["without_genres"], "16,10763,10766,10767")

            # 3) AND composition: classics + genre + country keeps preset constraints & default sort
            r_cls_flt = tmdb_mod.discover_latest_tmdb_movies(
                "k",
                filters={"media_type": "movie", "preset": "classics", "genres": "18", "countries": "IT"},
            )
            self.assertTrue(r_cls_flt["ok"])
            self.assertEqual(r_cls_flt["mode"], "filtered")
            self.assertEqual(r_cls_flt["preset"], "classics")
            self.assertEqual(seen_params[-1]["primary_release_date.lte"], "1989-12-31")
            self.assertEqual(seen_params[-1]["vote_count.gte"], 250)
            self.assertEqual(seen_params[-1]["with_genres"], "18")
            self.assertEqual(seen_params[-1]["with_origin_country"], "IT")
            self.assertEqual(seen_params[-1]["sort_by"], "vote_average.desc")

            # 4) AND composition: classics + out-of-range year short-circuits to 0 results without calling TMDB
            calls_before = len(seen_params)
            r_cls_empty = tmdb_mod.discover_latest_tmdb_movies(
                "k",
                filters={"media_type": "movie", "preset": "classics", "year_from": "2010"},
            )
            self.assertTrue(r_cls_empty["ok"])
            self.assertEqual(r_cls_empty["items"], [])
            self.assertEqual(r_cls_empty["total_results"], 0)
            self.assertEqual(len(seen_params), calls_before)

            # 5) AND composition: hidden_gems + vote_min uses max(7.3, user_min); vote_max < 7.3 short-circuits
            r_gems_v = tmdb_mod.discover_latest_tmdb_movies(
                "k",
                filters={"media_type": "movie", "preset": "hidden_gems", "vote_min": "6.5", "genres": "18"},
            )
            self.assertTrue(r_gems_v["ok"])
            self.assertEqual(seen_params[-1]["vote_average.gte"], 7.3)
            self.assertEqual(seen_params[-1]["vote_count.gte"], 80)
            self.assertEqual(seen_params[-1]["vote_count.lte"], 600)

            calls_before = len(seen_params)
            r_gems_empty = tmdb_mod.discover_latest_tmdb_movies(
                "k",
                filters={"media_type": "movie", "preset": "hidden_gems", "vote_max": "6.0"},
            )
            self.assertTrue(r_gems_empty["ok"])
            self.assertEqual(r_gems_empty["items"], [])
            self.assertEqual(len(seen_params), calls_before)

            # 6) Explicit sort_by overrides preset default sort
            r_sort_override = tmdb_mod.discover_latest_tmdb_movies(
                "k",
                filters={"media_type": "movie", "preset": "classics", "sort_by": "latest"},
            )
            self.assertTrue(r_sort_override["ok"])
            self.assertEqual(seen_params[-1]["sort_by"], "primary_release_date.desc")
            self.assertEqual(seen_params[-1]["primary_release_date.lte"], "1989-12-31")

    def test_discover_search_and_suggest_with_people(self) -> None:
        import app.tmdb as tmdb_mod

        def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/genre/movie/list":
                return {"genres": [{"id": 18, "name": "Dramma"}, {"id": 878, "name": "Fantascienza"}]}
            if path == "/genre/tv/list":
                return {"genres": [{"id": 18, "name": "Dramma"}]}
            if path == "/search/movie":
                return {
                    "results": [
                        {"id": 10, "title": "Nolan Documentary", "original_title": "Nolan Documentary", "release_date": "2020-01-01", "popularity": 10.0, "vote_count": 20, "genre_ids": [18]},
                        {"id": 27205, "title": "Inception", "original_title": "Inception", "release_date": "2010-07-16", "popularity": 95.0, "vote_count": 35000, "genre_ids": [878]},
                    ]
                }
            if path == "/search/tv":
                return {
                    "results": [
                        {"id": 1396, "name": "Breaking Bad", "original_name": "Breaking Bad", "first_air_date": "2008-01-20", "popularity": 120.0, "vote_count": 14000, "genre_ids": [18]},
                    ]
                }
            if path == "/search/person":
                return {
                    "results": [
                        {
                            "id": 525,
                            "name": "Christopher Nolan",
                            "known_for_department": "Directing",
                            "gender": 2,
                            "profile_path": "/nolan.jpg",
                            "known_for": [{"media_type": "movie", "title": "Inception"}, {"media_type": "movie", "title": "Interstellar"}],
                        },
                        {
                            "id": 999,
                            "name": "Sound Guy",
                            "known_for_department": "Sound",
                            "gender": 2,
                            "known_for": [],
                        },
                    ]
                }
            if path == "/person/525/movie_credits":
                return {
                    "crew": [
                        {"id": 27205, "title": "Inception", "original_title": "Inception", "release_date": "2010-07-16", "popularity": 95.0, "vote_count": 35000, "job": "Director", "genre_ids": [878]},
                        {"id": 157336, "title": "Interstellar", "original_title": "Interstellar", "release_date": "2014-11-05", "popularity": 140.0, "vote_count": 34000, "job": "Director", "genre_ids": [878]},
                        {"id": 888, "title": "Produced Only", "original_title": "Produced Only", "release_date": "2013-06-14", "popularity": 50.0, "vote_count": 5000, "job": "Producer", "genre_ids": [18]},
                    ],
                    "cast": [],
                }
            if path == "/person/525/tv_credits":
                return {
                    "crew": [
                        {"id": 1396, "name": "Breaking Bad", "original_name": "Breaking Bad", "first_air_date": "2008-01-20", "popularity": 120.0, "vote_count": 14000, "job": "Creator", "genre_ids": [18]},
                        {"id": 777, "name": "Edited Show", "original_name": "Edited Show", "first_air_date": "2015-01-01", "popularity": 80.0, "vote_count": 500, "job": "Editor", "genre_ids": [18]},
                    ],
                    "cast": [
                        {"id": 60059, "name": "Better Call Saul", "original_name": "Better Call Saul", "first_air_date": "2015-02-08", "popularity": 90.0, "vote_count": 4800, "genre_ids": [18]},
                    ],
                }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
            # 1) Suggest with include_people filters out irrelevant departments (Sound)
            s_res = tmdb_mod.suggest_tmdb_titles("Nolan", "k", media_type="movie", limit=5, include_people=True)
            self.assertTrue(s_res["ok"])
            self.assertEqual(len(s_res["items"]), 2)
            self.assertEqual(len(s_res["people"]), 1)
            self.assertEqual(s_res["people"][0]["name"], "Christopher Nolan")
            self.assertEqual(s_res["people"][0]["role"], "Regista")
            self.assertIn("Inception", s_res["people"][0]["known_for"])

            # 2) Free movie search deduplicates Inception (title + director), excludes Producer-only
            m_res = tmdb_mod.search_tmdb_for_discover("Nolan", "k", media_type="movie", limit=20)
            self.assertTrue(m_res["ok"])
            ids = [it["id"] for it in m_res["items"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertIn(157336, ids)
            self.assertIn(27205, ids)
            self.assertNotIn(888, ids)

            # 3) Person-scoped TV search keeps Creator + cast and excludes Editor
            tv_res = tmdb_mod.search_tmdb_for_discover("", "k", media_type="tv", person_id=525, limit=20)
            self.assertTrue(tv_res["ok"])
            tv_ids = [it["id"] for it in tv_res["items"]]
            self.assertEqual(tv_ids, [1396, 60059])
            self.assertNotIn(777, tv_ids)

    def test_tv_latest_filtered_keeps_30_day_window_and_last_episode_sort(self) -> None:
        from datetime import datetime, timedelta
        import app.tmdb as tmdb_mod

        today = datetime.now()
        today_str = today.strftime("%Y-%m-%d")
        yesterday_str = (today - timedelta(days=1)).strftime("%Y-%m-%d")
        three_days_ago_str = (today - timedelta(days=3)).strftime("%Y-%m-%d")
        ten_days_ago_str = (today - timedelta(days=10)).strftime("%Y-%m-%d")
        tomorrow_str = (today + timedelta(days=1)).strftime("%Y-%m-%d")

        captured_params: list[dict] = []

        def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/genre/tv/list":
                return {"genres": [{"id": 35, "name": "Commedia"}, {"id": 10767, "name": "Talk"}]}
            if path == "/discover/tv":
                p = dict(extra_params or {})
                captured_params.append(p)
                if p.get("page") == 1:
                    return {
                        "total_pages": 5,
                        "total_results": 94,
                        "results": [
                            {"id": 107113, "name": "Only Murders in the Building", "first_air_date": "2021-08-31", "popularity": 120.0, "vote_count": 2000, "genre_ids": [35]},
                            {"id": 200, "name": "Commedia Vecchia Episodio", "first_air_date": "2025-11-01", "popularity": 200.0, "vote_count": 100, "genre_ids": [35]},
                            {"id": 201, "name": "Commedia Futura", "first_air_date": "2026-01-01", "popularity": 300.0, "vote_count": 50, "genre_ids": [35]},
                        ],
                    }
                if p.get("page") == 2:
                    return {
                        "total_pages": 5,
                        "total_results": 94,
                        "results": [
                            {"id": 202, "name": "Commedia Pagina 2 Recente", "first_air_date": "2023-04-10", "popularity": 60.0, "vote_count": 80, "genre_ids": [35]},
                        ],
                    }
                return {"total_pages": 5, "total_results": 94, "results": []}
            if path == "/tv/107113":
                return {"id": 107113, "name": "Only Murders in the Building", "popularity": 120.0, "number_of_seasons": 5, "last_episode_to_air": {"air_date": three_days_ago_str}, "seasons": []}
            if path == "/tv/200":
                return {"id": 200, "name": "Commedia Vecchia Episodio", "popularity": 200.0, "number_of_seasons": 1, "last_episode_to_air": {"air_date": ten_days_ago_str}, "seasons": []}
            if path == "/tv/201":
                return {"id": 201, "name": "Commedia Futura", "popularity": 300.0, "number_of_seasons": 1, "last_episode_to_air": {"air_date": tomorrow_str}, "seasons": []}
            if path == "/tv/202":
                return {"id": 202, "name": "Commedia Pagina 2 Recente", "popularity": 60.0, "number_of_seasons": 2, "last_episode_to_air": {"air_date": yesterday_str}, "seasons": []}
            return {}

        tmdb_mod._TV_SUMMARY_CACHE.clear()
        tmdb_mod._TV_SUMMARY_CACHE_LOADED = True
        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb), patch("app.tmdb._save_tv_summary_cache_locked"):
            # 1) Ultime uscite (TV) + Commedia keeps 30-day window, sorts by last_episode desc across pages, and reports cap
            res = tmdb_mod.discover_latest_tmdb_movies(
                "k",
                filters={"media_type": "tv", "preset": "latest", "genres": "35"},
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["sort_by"], "last_episode_air_date.desc")
            self.assertEqual(res["mode"], "latest60")
            self.assertTrue(res["capped"])
            self.assertEqual(res["tmdb_total_results"], 94)
            # Page 2 show (yesterday) MUST come before Only Murders (3 days ago) and 10 days ago; future show excluded
            self.assertEqual([it["id"] for it in res["items"]], [202, 107113, 200])
            p0 = captured_params[0]
            self.assertIn("air_date.gte", p0)
            self.assertEqual(p0["air_date.lte"], today_str)
            self.assertEqual(p0["vote_count.gte"], 5)
            self.assertEqual(p0["with_genres"], "35")
            self.assertEqual(p0["without_genres"], "16,10763,10764,10766,10767")
            self.assertEqual(p0["sort_by"], "popularity.desc")

            # 2) Ultime uscite (TV) + explicit TV format (Talk=10767) + past first_air_date year (2021)
            captured_params.clear()
            res_talk = tmdb_mod.discover_latest_tmdb_movies(
                "k",
                filters={"media_type": "tv", "preset": "latest", "genres": "10767", "years": "2021", "fast": "1"},
            )
            self.assertTrue(res_talk["ok"])
            p_talk = captured_params[0]
            self.assertIn("air_date.gte", p_talk)
            self.assertEqual(p_talk["air_date.lte"], today_str)
            self.assertEqual(p_talk["first_air_date_year"], 2021)
            self.assertEqual(p_talk["with_genres"], "10767")
            self.assertEqual(p_talk["without_genres"], "16,10763,10764,10766")
            self.assertTrue(res_talk["capped"])
            self.assertEqual(res_talk["tmdb_total_results"], 94)

    def test_search_tmdb_director_with_year_range_prefilters_before_slicing(self) -> None:
        import app.tmdb as tmdb_mod

        # Director has 20 super-popular movies in 2000-2024 and 2 classic movies in 1973-1976
        # Plus 1 high-popularity cameo in 1975 (cast only)
        modern_crew = [
            {
                "id": 1000 + i,
                "title": f"Modern Film {i}",
                "original_title": f"Modern Film {i}",
                "release_date": f"{2000 + i}-05-01",
                "popularity": 200.0 - i,
                "vote_count": 5000,
                "vote_average": 8.0,
                "genre_ids": [18],
                "job": "Director",
            }
            for i in range(20)
        ]
        classic_crew = [
            {
                "id": 701,
                "title": "Mean Streets",
                "original_title": "Mean Streets",
                "release_date": "1973-10-02",
                "popularity": 25.0,
                "vote_count": 1500,
                "vote_average": 7.3,
                "genre_ids": [80, 18],
                "job": "Director",
            },
            {
                "id": 702,
                "title": "Taxi Driver",
                "original_title": "Taxi Driver",
                "release_date": "1976-02-09",
                "popularity": 45.0,
                "vote_count": 12000,
                "vote_average": 8.2,
                "genre_ids": [80, 18],
                "job": "Director",
            },
        ]
        cameo_cast = [
            {
                "id": 703,
                "title": "Cameo Doc 1975",
                "original_title": "Cameo Doc 1975",
                "release_date": "1975-03-01",
                "popularity": 90.0,
                "vote_count": 100,
                "vote_average": 6.5,
                "genre_ids": [99],
            }
        ]

        def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/search/movie":
                return {"total_pages": 1, "total_results": 0, "results": []}
            if path == "/search/person":
                return {"results": [{"id": 1032, "name": "Martin Scorsese"}]}
            if path == "/person/1032/movie_credits":
                return {"crew": modern_crew + classic_crew, "cast": cameo_cast}
            if path.startswith("/movie/"):
                mid = int(path.split("/")[-1])
                for stub in classic_crew + cameo_cast + modern_crew:
                    if stub["id"] == mid:
                        return {
                            **stub,
                            "runtime": 114,
                            "production_countries": [{"iso_3166_1": "US", "name": "United States"}],
                            "credits": {
                                "crew": [{"job": "Director", "name": "Martin Scorsese"}] if mid in (701, 702) else [{"job": "Director", "name": "Other Director"}],
                                "cast": [{"name": "Martin Scorsese"}] if mid == 703 else [{"name": "Robert De Niro"}],
                            },
                        }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
            res = tmdb_mod.search_tmdb("Scorsese", "k", filters={"year_min": "1970", "year_max": "1980"})
        groups = res.get("groups") or []
        self.assertEqual(len(groups), 1)
        ids = [it["id"] for it in groups[0]["items"]]
        # Both 1970s directed films MUST be found (not truncated out by 20 modern films)
        # AND directed films (702, 701) MUST rank ahead of the higher-popularity cast cameo (703)
        self.assertEqual(ids, [702, 701, 703])

    def test_discover_advanced_standalone_preset(self) -> None:
        import app.tmdb as tmdb_mod

        seen_params: list[dict] = []

        def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/genre/movie/list":
                return {"genres": [{"id": 35, "name": "Commedia"}, {"id": 18, "name": "Dramma"}]}
            if path == "/genre/tv/list":
                return {"genres": [{"id": 18, "name": "Dramma"}, {"id": 10764, "name": "Reality"}, {"id": 10763, "name": "News"}]}
            if path in ("/discover/movie", "/discover/tv"):
                seen_params.append(dict(extra_params or {}))
                return {"results": [], "total_results": 0, "total_pages": 1}
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
            # 1) 0 params on movie -> full catalog, lte=today, primary_release_date.desc, no vote_count min
            r0 = tmdb_mod.discover_latest_tmdb_movies("k", filters={"media_type": "movie", "preset": "advanced"})
            self.assertTrue(r0["ok"])
            self.assertEqual(r0["preset"], "advanced")
            self.assertEqual(seen_params[-1]["sort_by"], "primary_release_date.desc")
            self.assertIn("primary_release_date.lte", seen_params[-1])
            self.assertNotIn("vote_count.gte", seen_params[-1])

            # 2) oldest sort on movie -> primary_release_date.asc with gte=1890-01-01
            r_old = tmdb_mod.discover_latest_tmdb_movies(
                "k", filters={"media_type": "movie", "preset": "advanced", "sort_by": "oldest"}
            )
            self.assertTrue(r_old["ok"])
            self.assertEqual(seen_params[-1]["sort_by"], "primary_release_date.asc")
            self.assertEqual(seen_params[-1]["primary_release_date.gte"], "1890-01-01")

            # 3) rating sort -> vote_average.desc with vote_count.gte=10
            r_rate = tmdb_mod.discover_latest_tmdb_movies(
                "k", filters={"media_type": "movie", "preset": "advanced", "sort_by": "rating"}
            )
            self.assertTrue(r_rate["ok"])
            self.assertEqual(seen_params[-1]["sort_by"], "vote_average.desc")
            self.assertEqual(seen_params[-1]["vote_count.gte"], 10)

            # 4) TV advanced with 0 params -> no 30-day air_date window, keeps without_genres including 16
            r_tv0 = tmdb_mod.discover_latest_tmdb_movies(
                "k", filters={"media_type": "tv", "preset": "advanced"}
            )
            self.assertTrue(r_tv0["ok"])
            self.assertEqual(seen_params[-1]["sort_by"], "first_air_date.desc")
            self.assertNotIn("air_date.gte", seen_params[-1])
            self.assertEqual(seen_params[-1]["without_genres"], "16,10763,10764,10766,10767")

            # 5) TV advanced with explicit Reality (10764) -> removed from without_genres, 16 stays excluded
            r_tv_fmt = tmdb_mod.discover_latest_tmdb_movies(
                "k", filters={"media_type": "tv", "preset": "advanced", "genres": "10764"}
            )
            self.assertTrue(r_tv_fmt["ok"])
            self.assertEqual(seen_params[-1]["with_genres"], "10764")
            self.assertEqual(seen_params[-1]["without_genres"], "16,10763,10766,10767")

    def test_media_type_helpers_and_genres_exclude_animation_16(self) -> None:
        import app.tmdb as tmdb_mod

        self.assertEqual(tmdb_mod.normalize_media_type("movie"), "movie")
        self.assertEqual(tmdb_mod.normalize_media_type("tv"), "tv")
        self.assertEqual(tmdb_mod.normalize_media_type("anime"), "anime")
        self.assertEqual(tmdb_mod.normalize_media_type("unknown"), "movie")
        self.assertFalse(tmdb_mod.is_tv_like("movie"))
        self.assertTrue(tmdb_mod.is_tv_like("tv"))
        self.assertTrue(tmdb_mod.is_tv_like("anime"))
        self.assertEqual(tmdb_mod.to_tmdb_media_type("movie"), "movie")
        self.assertEqual(tmdb_mod.to_tmdb_media_type("tv"), "tv")
        self.assertEqual(tmdb_mod.to_tmdb_media_type("anime"), "tv")

        tmdb_mod._GENRES_CACHE.clear()
        calls: list[str] = []

        def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            calls.append(path)
            if path == "/genre/movie/list":
                return {"genres": [{"id": 16, "name": "Animazione"}, {"id": 18, "name": "Dramma"}]}
            if path == "/genre/tv/list":
                return {"genres": [{"id": 16, "name": "Animazione"}, {"id": 35, "name": "Commedia"}, {"id": 10767, "name": "Talk"}]}
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
            g_m = tmdb_mod.get_tmdb_genres("k", media_type="movie")
            g_tv = tmdb_mod.get_tmdb_genres("k", media_type="tv")
            g_an = tmdb_mod.get_tmdb_genres("k", media_type="anime")

        self.assertEqual([g["id"] for g in g_m], [18])
        self.assertEqual([g["id"] for g in g_tv], [35, 10767])
        self.assertEqual([g["id"] for g in g_an], [35, 10767])
        # tv and anime share the exact same /genre/tv/list cache entry
        self.assertEqual(calls.count("/genre/tv/list"), 1)

    def test_discover_anime_boolean_or_and_tv_always_excludes_16(self) -> None:
        import app.tmdb as tmdb_mod

        tmdb_mod._GENRES_CACHE.clear()
        seen_calls: list[tuple[str, dict]] = []

        def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/genre/tv/list":
                return {"genres": [{"id": 16, "name": "Animazione"}, {"id": 18, "name": "Dramma"}, {"id": 35, "name": "Commedia"}, {"id": 10767, "name": "Talk"}]}
            if path == "/discover/tv":
                p = dict(extra_params or {})
                seen_calls.append((path, p))
                wg = str(p.get("with_genres") or "")
                if wg == "16,35":
                    return {
                        "total_results": 2,
                        "total_pages": 1,
                        "results": [
                            {"id": 1, "name": "I Simpson", "first_air_date": "1989-12-17", "vote_average": 8.0, "vote_count": 5000, "popularity": 90.0, "genre_ids": [16, 35]},
                            {"id": 2, "name": "Gintama", "first_air_date": "2006-04-04", "vote_average": 8.6, "vote_count": 1000, "popularity": 60.0, "genre_ids": [16, 35, 18]},
                        ],
                    }
                if wg == "16,18":
                    return {
                        "total_results": 2,
                        "total_pages": 1,
                        "results": [
                            {"id": 2, "name": "Gintama", "first_air_date": "2006-04-04", "vote_average": 8.6, "vote_count": 1000, "popularity": 60.0, "genre_ids": [16, 35, 18]},
                            {"id": 3, "name": "Monster", "first_air_date": "2004-04-07", "vote_average": 8.5, "vote_count": 1200, "popularity": 55.0, "genre_ids": [16, 18]},
                        ],
                    }
                return {
                    "total_results": 1,
                    "total_pages": 1,
                    "results": [
                        {"id": 10, "name": "Cyberpunk: Edgerunners", "first_air_date": "2022-09-13", "vote_average": 8.5, "vote_count": 1500, "popularity": 80.0, "genre_ids": [16, 18]},
                    ],
                }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
            # 1) Anime with 2 narrative genres in OR: NEVER sends broken "16,35|18"
            r_or = tmdb_mod.discover_latest_tmdb_movies(
                "k",
                filters={"media_type": "anime", "preset": "top_rated", "genres": "35,18"},
            )
            self.assertTrue(r_or["ok"])
            self.assertEqual(r_or["media_type"], "anime")
            self.assertEqual([it["id"] for it in r_or["items"]], [2, 3, 1])
            self.assertTrue(all(it["media_type"] == "anime" for it in r_or["items"]))
            or_wgs = [p.get("with_genres") for _, p in seen_calls[-2:]]
            self.assertCountEqual(or_wgs, ["16,35", "16,18"])
            self.assertTrue(all("|" not in str(wg) for wg in or_wgs))

            # 2) Anime miniseries uses lowered vote_count.gte=20 and excludes TV formats
            r_mini = tmdb_mod.discover_latest_tmdb_movies(
                "k",
                filters={"media_type": "anime", "preset": "miniseries"},
            )
            self.assertTrue(r_mini["ok"])
            self.assertEqual(seen_calls[-1][1]["with_genres"], "16")
            self.assertEqual(seen_calls[-1][1]["with_type"], 2)
            self.assertEqual(seen_calls[-1][1]["vote_count.gte"], 20)
            self.assertEqual(seen_calls[-1][1]["without_genres"], "10763,10764,10766,10767")

            # 3) Serie TV selecting Talk (10767) still keeps 16 in without_genres
            r_tv_talk = tmdb_mod.discover_latest_tmdb_movies(
                "k",
                filters={"media_type": "tv", "preset": "catalog", "genres": "10767"},
            )
            self.assertTrue(r_tv_talk["ok"])
            self.assertEqual(seen_calls[-1][1]["with_genres"], "10767")
            self.assertEqual(seen_calls[-1][1]["without_genres"], "16,10763,10764,10766")

    def test_discover_and_search_movie_tecnica_filter(self) -> None:
        import app.tmdb as tmdb_mod

        tmdb_mod._GENRES_CACHE.clear()
        seen_params: list[dict] = []

        def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            if path == "/genre/movie/list":
                return {"genres": [{"id": 16, "name": "Animazione"}, {"id": 18, "name": "Dramma"}, {"id": 35, "name": "Commedia"}]}
            if path == "/discover/movie":
                p = dict(extra_params or {})
                seen_params.append(p)
                return {
                    "total_results": 1,
                    "total_pages": 1,
                    "results": [
                        {"id": 129, "title": "La città incantata", "release_date": "2001-07-20", "vote_average": 8.5, "vote_count": 15000, "genre_ids": [16, 18]},
                    ],
                }
            if path == "/search/movie":
                return {
                    "total_results": 2,
                    "total_pages": 1,
                    "results": [
                        {"id": 129, "title": "Spirited Away", "release_date": "2001-07-20", "vote_average": 8.5, "vote_count": 15000, "genre_ids": [16, 14]},
                        {"id": 550, "title": "Fight Club", "release_date": "1999-10-15", "vote_average": 8.4, "vote_count": 20000, "genre_ids": [18]},
                    ],
                }
            if path == "/search/person":
                return {"results": []}
            if path == "/movie/129":
                return {"id": 129, "title": "La città incantata", "original_title": "Sen to Chihiro", "release_date": "2001-07-20", "genres": [{"id": 16, "name": "Animazione"}], "credits": {"cast": [], "crew": []}}
            if path == "/movie/550":
                return {"id": 550, "title": "Fight Club", "original_title": "Fight Club", "release_date": "1999-10-15", "genres": [{"id": 18, "name": "Dramma"}], "credits": {"cast": [], "crew": []}}
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
            # Discover movie tecnica='live' -> without_genres=16
            r_live = tmdb_mod.discover_latest_tmdb_movies("k", filters={"media_type": "movie", "preset": "advanced", "tecnica": "live"})
            self.assertTrue(r_live["ok"])
            self.assertEqual(seen_params[-1]["without_genres"], "16")

            # Discover movie tecnica='animation' + 2 genres -> parallel 16,18 and 16,35
            r_anim = tmdb_mod.discover_latest_tmdb_movies("k", filters={"media_type": "movie", "preset": "advanced", "tecnica": "animation", "genres": "18,35"})
            self.assertTrue(r_anim["ok"])
            self.assertCountEqual([p.get("with_genres") for p in seen_params[-2:]], ["16,18", "16,35"])

            # search_tmdb with tecnica='animation' vs 'live'
            s_anim = tmdb_mod.search_tmdb("test", "k", filters={"tecnica": "animation"})
            self.assertEqual([it["id"] for it in s_anim["groups"][0]["items"]], [129])
            s_live = tmdb_mod.search_tmdb("test", "k", filters={"tecnica": "live"})
            self.assertEqual([it["id"] for it in s_live["groups"][0]["items"]], [550])

    def test_post_fetch_genre_16_filtering_and_compensatory_pagination(self) -> None:
        import app.tmdb as tmdb_mod

        tmdb_mod._GENRES_CACHE.clear()
        search_pages_called: list[int] = []
        paths_called: list[str] = []

        def fake_tmdb(path: str, api_key: str, extra_params: dict | None = None) -> dict:
            paths_called.append(path)
            pg = int((extra_params or {}).get("page") or 1)
            if path == "/genre/tv/list":
                return {"genres": [{"id": 16, "name": "Animazione"}, {"id": 35, "name": "Commedia"}, {"id": 18, "name": "Dramma"}]}
            if path == "/search/tv":
                search_pages_called.append(pg)
                if pg == 1:
                    return {
                        "total_pages": 2,
                        "results": [
                            {"id": 456, "name": "I Simpson", "original_name": "The Simpsons", "first_air_date": "1989-12-17", "genre_ids": [16, 35], "popularity": 95.0},
                            {"id": 901, "name": "No Genre Show", "original_name": "No Genre Show", "first_air_date": "2010-01-01", "popularity": 10.0},
                        ],
                    }
                return {
                    "total_pages": 2,
                    "results": [
                        {"id": 777, "name": "Simpson Live Documentary", "original_name": "Simpson Live", "first_air_date": "2016-06-11", "genre_ids": [99], "popularity": 40.0},
                    ],
                }
            if path == "/search/person":
                return {"results": [{"id": 50, "name": "Matt Groening", "known_for_department": "Creator", "known_for": [{"media_type": "tv", "name": "The Simpsons"}]}]}
            if path == "/person/50/tv_credits":
                return {
                    "crew": [
                        {"id": 456, "job": "Creator", "name": "I Simpson", "first_air_date": "1989-12-17", "genre_ids": [16, 35], "popularity": 95.0},
                        {"id": 888, "job": "Creator", "name": "Live Action Sitcom", "first_air_date": "2020-01-01", "genre_ids": [35], "popularity": 50.0},
                    ],
                    "cast": [],
                }
            if path == "/tv/456/recommendations":
                return {
                    "total_pages": 1,
                    "results": [
                        {"id": 615, "name": "Futurama", "first_air_date": "1999-03-28", "genre_ids": [16, 35], "vote_average": 8.4, "vote_count": 3000},
                        {"id": 1396, "name": "Breaking Bad", "first_air_date": "2008-01-20", "genre_ids": [18], "vote_average": 8.9, "vote_count": 10000},
                        {"id": 999, "name": "Missing Genres Show", "first_air_date": "2015-01-01", "vote_average": 7.0, "vote_count": 50},
                    ],
                }
            if path == "/tv/456/similar":
                return {"total_pages": 1, "results": []}
            if path == "/tv/456":
                return {"id": 456, "name": "I Simpson", "original_name": "The Simpsons", "first_air_date": "1989-12-17", "genres": [{"id": 16, "name": "Animazione"}], "credits": {"cast": [], "crew": []}, "created_by": []}
            if path == "/tv/777":
                return {"id": 777, "name": "Simpson Live Documentary", "original_name": "Simpson Live", "first_air_date": "2016-06-11", "genres": [{"id": 99, "name": "Documentario"}], "credits": {"cast": [], "crew": []}, "created_by": []}
            if path == "/tv/888":
                return {"id": 888, "name": "Live Action Sitcom", "original_name": "Live Action Sitcom", "first_air_date": "2020-01-01", "genres": [{"id": 35, "name": "Commedia"}], "credits": {"cast": [], "crew": []}, "created_by": []}
            if path == "/tv/901":
                return {"id": 901, "name": "No Genre Show", "original_name": "No Genre Show", "first_air_date": "2010-01-01", "genres": [], "credits": {"cast": [], "crew": []}, "created_by": []}
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
            # 1) Suggest 'Simpson' in Anime vs Serie TV (with compensatory page 2)
            sug_an = tmdb_mod.suggest_tmdb_titles("Simpson", "k", media_type="anime", limit=5)
            self.assertEqual([it["id"] for it in sug_an["items"]], [456])
            self.assertEqual(sug_an["items"][0]["media_type"], "anime")
            self.assertIn(2, search_pages_called)  # compensatory pagination triggered

            sug_tv = tmdb_mod.suggest_tmdb_titles("Simpson", "k", media_type="tv", limit=5)
            self.assertNotIn(456, [it["id"] for it in sug_tv["items"]])
            self.assertIn(777, [it["id"] for it in sug_tv["items"]])

            # 2) Discover search filters both /search/tv and /person/{id}/tv_credits
            ds_an = tmdb_mod.search_tmdb_for_discover("Simpson", "k", media_type="anime")
            self.assertEqual([it["id"] for it in ds_an["items"]], [456])
            self.assertEqual(ds_an["items"][0]["media_type"], "anime")

            ds_tv = tmdb_mod.search_tmdb_for_discover("Simpson", "k", media_type="tv")
            ds_tv_ids = [it["id"] for it in ds_tv["items"]]
            self.assertNotIn(456, ds_tv_ids)
            self.assertIn(888, ds_tv_ids)

            # 3) Recommendations filter genre 16 & handle missing genre_ids (fail-closed anime, fail-open tv)
            rec_an = tmdb_mod.get_tmdb_recommendations(456, "k", media_type="anime", limit=6)
            self.assertEqual([it["id"] for it in rec_an], [615])
            self.assertEqual(rec_an[0]["media_type"], "anime")

            rec_tv = tmdb_mod.get_tmdb_recommendations_for_discover(456, "k", media_type="tv", limit=20)
            self.assertEqual([it["id"] for it in rec_tv["items"]], [1396, 999])

            # 4) search_tmdb_tv with media_type='anime' returns label 'Anime' and only genre 16
            stv_an = tmdb_mod.search_tmdb_tv("Simpson", "k", filters={"media_type": "anime"})
            self.assertEqual(stv_an["media_type"], "anime")
            self.assertEqual(stv_an["groups"][0]["label"], "Anime")
            self.assertEqual([it["id"] for it in stv_an["groups"][0]["items"]], [456])

            # 5) find_tmdb_id_for_title maps 'anime' -> '/search/tv'
            found_id = tmdb_mod.find_tmdb_id_for_title("I Simpson", year=1989, media_type="anime", api_key="k")
            self.assertEqual(found_id, 456)

        # 6) get_tmdb_watch_providers_it maps 'anime' -> '/tv/{id}/watch/providers'
        tmdb_mod.clear_tmdb_watch_providers_cache()
        wp_urls: list[str] = []

        def fake_wp_http(url: str, timeout: float = 6.0) -> dict:
            wp_urls.append(url)
            return {"results": {"IT": {"flatrate": [{"provider_id": 8, "provider_name": "Netflix"}]}}}

        with patch("app.tmdb._http_get_json", side_effect=fake_wp_http):
            wp = tmdb_mod.get_tmdb_watch_providers_it(456, media_type="anime", api_key="k")
        self.assertTrue(wp["ok"])
        self.assertEqual(wp["media_type"], "anime")
        self.assertTrue(any("/tv/456/watch/providers" in u for u in wp_urls))

    def test_search_tmdb_tv_filter_only_discover_and_person_fields(self) -> None:
        from app import tmdb as tmdb_mod

        calls: list[tuple[str, dict]] = []

        def fake_tmdb(path: str, api_key: str, extra: dict | None = None) -> dict:
            params = dict(extra or {})
            calls.append((path, params))
            if path == "/discover/tv":
                if "16" in str(params.get("with_genres") or ""):
                    return {
                        "total_results": 1,
                        "results": [{"id": 501, "name": "Cowboy Bebop", "genre_ids": [16, 10759], "first_air_date": "1998-04-03"}],
                    }
                return {
                    "total_results": 1,
                    "results": [{"id": 601, "name": "Breaking Bad", "genre_ids": [18, 80], "first_air_date": "2008-01-20"}],
                }
            if path == "/search/person":
                return {"results": [{"id": 77, "name": "Shinichiro Watanabe"}]}
            if path == "/person/77/tv_credits":
                return {
                    "crew": [{"id": 501, "name": "Cowboy Bebop", "genre_ids": [16, 10759], "first_air_date": "1998-04-03"}],
                    "cast": [{"id": 502, "name": "Voice Only Anime", "genre_ids": [16], "first_air_date": "2001-01-01"}],
                }
            if path == "/search/tv":
                return {
                    "total_pages": 1,
                    "results": [
                        {"id": 601, "name": "Breaking Bad", "genre_ids": [18, 80], "first_air_date": "2008-01-20"},
                    ],
                }
            if path == "/tv/501":
                return {
                    "id": 501, "name": "Cowboy Bebop", "original_name": "Cowboy Bebop",
                    "first_air_date": "1998-04-03", "origin_country": ["JP"], "vote_average": 8.5, "vote_count": 1000,
                    "genres": [{"id": 16, "name": "Animazione"}, {"id": 10759, "name": "Action & Adventure"}],
                    "created_by": [{"name": "Shinichiro Watanabe"}], "credits": {"cast": [{"name": "Koichi Yamadera"}], "crew": []},
                }
            if path == "/tv/601":
                return {
                    "id": 601, "name": "Breaking Bad", "original_name": "Breaking Bad",
                    "first_air_date": "2008-01-20", "origin_country": ["US"], "vote_average": 8.9, "vote_count": 5000,
                    "genres": [{"id": 18, "name": "Dramma"}, {"id": 80, "name": "Crime"}],
                    "created_by": [{"name": "Vince Gilligan"}], "credits": {"cast": [{"name": "Bryan Cranston"}], "crew": []},
                }
            return {}

        with patch("app.tmdb._tmdb_get", side_effect=fake_tmdb):
            # 1) Filter-only TV uses /discover/tv with without_genres=16
            res_tv = tmdb_mod.search_tmdb_tv("", "k", filters={"media_type": "tv", "year_min": "2008", "genre": "18"})
            self.assertEqual([it["id"] for it in res_tv["groups"][0]["items"]], [601])
            disc_tv_calls = [p for path, p in calls if path == "/discover/tv" and p.get("without_genres") == "16"]
            self.assertTrue(disc_tv_calls)

            # 2) Filter-only Anime uses /discover/tv with with_genres=16,10759
            res_an = tmdb_mod.search_tmdb_tv("", "k", filters={"media_type": "anime", "genre": "10759"})
            self.assertEqual([it["id"] for it in res_an["groups"][0]["items"]], [501])
            disc_an_calls = [p for path, p in calls if path == "/discover/tv" and p.get("with_genres") == "16,10759"]
            self.assertTrue(disc_an_calls)

            # 3) Filter-only Anime with person resolves crew only (excludes cast-only credit 502)
            res_an_p = tmdb_mod.search_tmdb_tv("", "k", filters={"media_type": "anime", "person": "Watanabe"})
            self.assertEqual([it["id"] for it in res_an_p["groups"][0]["items"]], [501])

            # 4) Text + filters uses /search/tv (never /discover/tv) and enforces fields restriction
            calls.clear()
            res_txt = tmdb_mod.search_tmdb_tv("Breaking", "k", filters={"media_type": "tv", "person": "Cranston", "fields": "titolo_it"})
            self.assertFalse(any(path == "/discover/tv" for path, _ in calls))
            self.assertEqual([it["id"] for it in res_txt["groups"][0]["items"]], [601])

            res_txt_miss = tmdb_mod.search_tmdb_tv("Breaking", "k", filters={"media_type": "tv", "fields": "regista"})
            self.assertEqual(res_txt_miss["groups"], [])

    def test_watch_providers_ram_cache_hits_and_never_caches_errors(self) -> None:
        from app import tmdb as tmdb_mod
        from app.wiki import WikiHttpError

        tmdb_mod.clear_tmdb_watch_providers_cache()
        calls = {"n": 0}

        def fake_ok(url: str, timeout: float = 6.0):
            calls["n"] += 1
            return {"results": {"IT": {"flatrate": [{"provider_id": 8, "provider_name": "Netflix"}]}}}

        with patch("app.tmdb._http_get_json", side_effect=fake_ok):
            r1 = tmdb_mod.get_tmdb_watch_providers_it(238, media_type="movie", api_key="secret-key-1")
            r2 = tmdb_mod.get_tmdb_watch_providers_it(238, media_type="movie", api_key="secret-key-2")
        self.assertTrue(r1["ok"])
        self.assertTrue(r2["ok"])
        self.assertEqual(calls["n"], 1)
        # Cache key must never contain api_key
        for k in tmdb_mod._WATCH_PROVIDERS_CACHE.keys():
            self.assertNotIn("secret-key", str(k))

        # HTTP 429 must never be cached
        tmdb_mod.clear_tmdb_watch_providers_cache()
        err_calls = {"n": 0}

        def fake_429(url: str, timeout: float = 6.0):
            err_calls["n"] += 1
            raise WikiHttpError(429, "Too Many Requests")

        with patch("app.tmdb._http_get_json", side_effect=fake_429):
            e1 = tmdb_mod.get_tmdb_watch_providers_it(999, media_type="movie", api_key="k")
            e2 = tmdb_mod.get_tmdb_watch_providers_it(999, media_type="movie", api_key="k")
        self.assertFalse(e1["ok"])
        self.assertFalse(e2["ok"])
        self.assertEqual(err_calls["n"], 2)


if __name__ == "__main__":
    unittest.main()

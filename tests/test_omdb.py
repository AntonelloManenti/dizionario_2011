"""Unit tests for OMDb live search and normalization."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from app.omdb import search_omdb


class TestOmdbSearch(unittest.TestCase):
    def test_missing_api_key_returns_clear_error(self) -> None:
        res = search_omdb("Taxi Driver", "")
        self.assertTrue(res.get("missing_key"))
        self.assertEqual(res.get("groups"), [])
        self.assertIn("API Key OMDb", res.get("error", ""))

    def test_search_omdb_normalizes_and_filters_fields(self) -> None:
        def fake_omdb_get(params: dict, api_key: str) -> dict:
            if "s" in params:
                return {
                    "Response": "True",
                    "totalResults": "1",
                    "Search": [{"imdbID": "tt0075314", "Title": "Taxi Driver", "Year": "1976"}],
                }
            if params.get("i") == "tt0075314":
                return {
                    "Response": "True",
                    "imdbID": "tt0075314",
                    "Title": "Taxi Driver",
                    "Year": "1976",
                    "Runtime": "114 min",
                    "Country": "United States",
                    "Director": "Martin Scorsese",
                    "Actors": "Robert De Niro, Jodie Foster",
                    "Plot": "A mentally unstable veteran works as a nighttime taxi driver.",
                    "imdbRating": "8.2",
                }
            return {"Response": "False"}

        with patch("app.omdb._omdb_get", side_effect=fake_omdb_get):
            res = search_omdb("Taxi Driver", "fake-key")
            self.assertEqual(len(res["groups"]), 1)
            item = res["groups"][0]["items"][0]
            self.assertEqual(item["source"], "omdb")
            self.assertEqual(item["regista"], "Martin Scorsese")
            self.assertEqual(item["durata_min"], 114)
            self.assertEqual(item["tmdb_vote"], 8.2)

            res_filtered = search_omdb("Taxi Driver", "fake-key", filters={"fields": "regista"})
            self.assertEqual(res_filtered["groups"], [])

    def test_search_omdb_filters_year_range(self) -> None:
        def fake_omdb_get(params: dict, api_key: str) -> dict:
            if "s" in params:
                return {
                    "Response": "True",
                    "totalResults": "2",
                    "Search": [
                        {"imdbID": "tt1", "Title": "Old Film", "Year": "1976"},
                        {"imdbID": "tt2", "Title": "New Film", "Year": "2018"},
                    ],
                }
            if params.get("i") == "tt1":
                return {"Response": "True", "imdbID": "tt1", "Title": "Old Film", "Year": "1976"}
            if params.get("i") == "tt2":
                return {"Response": "True", "imdbID": "tt2", "Title": "New Film", "Year": "2018"}
            return {"Response": "False"}

        with patch("app.omdb._omdb_get", side_effect=fake_omdb_get):
            res = search_omdb("Film", "fake-key", filters={"year_min": "2000", "year_max": "2020"})
            self.assertEqual(len(res["groups"]), 1)
            titles = [it["titolo_it"] for it in res["groups"][0]["items"]]
            self.assertEqual(titles, ["New Film"])


if __name__ == "__main__":
    unittest.main()

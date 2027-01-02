"""Unit tests for modular TV source registry, normalization, and merge hook."""

import unittest
from unittest.mock import patch

from app.tv_sources import (
    list_tv_sources,
    match_and_merge_tv_records,
    normalize_tv_record,
    search_tv_sources,
)


class TestTvSources(unittest.TestCase):
    def test_registry_exposes_tmdb_active(self) -> None:
        sources = list_tv_sources()
        self.assertTrue(len(sources) >= 1)
        self.assertEqual(sources[0]["id"], "tmdb")
        self.assertTrue(sources[0]["enabled"])

    def test_normalize_tv_record_shared_schema(self) -> None:
        raw = {
            "id": 1396,
            "name": "Breaking Bad",
            "original_name": "Breaking Bad",
            "anno": 2008,
            "paese": "US",
            "generi": "Dramma",
            "regista": "Vince Gilligan",
            "cast": "Bryan Cranston",
            "stagioni": 5,
            "episodi": 62,
            "tmdb_vote": 8.9,
            "tmdb_vote_count": 14000,
            "recensione": "Un professore di chimica...",
            "tmdb_url": "https://www.themoviedb.org/tv/1396",
        }
        norm = normalize_tv_record(raw, source="tmdb")
        for key in (
            "titolo_it", "titolo_orig", "anno", "paese", "generi",
            "creatori_regia", "cast", "stagioni", "episodi", "voto",
            "trama", "recensione", "fonte", "id_esterno",
        ):
            self.assertIn(key, norm)
        self.assertEqual(norm["fonte"], "tmdb")
        self.assertEqual(norm["id_esterno"], 1396)
        self.assertEqual(norm["source"], "unified")
        self.assertEqual(norm["sources"], ["tmdb"])
        self.assertEqual(norm["local_match_status"], "none")

    def test_match_and_merge_exact_and_dubious(self) -> None:
        primary = [
            {"id": 1, "titolo_it": "Breaking Bad", "titolo_orig": "Breaking Bad", "anno": 2008, "tmdb_vote": 8.9, "recensione": "Trama TMDB."},
            {"id": 2, "titolo_it": "Twin Peaks", "titolo_orig": "Twin Peaks", "anno": 1990, "tmdb_vote": 8.4, "recensione": "Trama TP."},
        ]
        local = [
            {"id": "loc-1", "fonte": "dizionario_tv", "titolo_it": "Breaking Bad!", "anno": 2008, "voto": 4.0, "editorial_review": "Capolavoro assoluto."},
            {"id": "loc-2", "fonte": "dizionario_tv", "titolo_it": "Twin Peaks", "anno": 2017, "voto": 3.5, "editorial_review": "Revival."},
        ]
        merged = match_and_merge_tv_records(primary, local)
        self.assertEqual(len(merged), 2)

        bb = merged[0]
        self.assertEqual(bb["local_match_status"], "exact")
        self.assertIn("dizionario_tv", bb["sources"])
        self.assertFalse(bb["dubious_alert"])
        self.assertTrue(any(r.get("source") == "dizionario_tv" for r in bb["ratings"]))
        self.assertTrue(any("Capolavoro assoluto." in (r.get("text") or "") for r in bb["reviews"]))

        tp = merged[1]
        self.assertEqual(tp["local_match_status"], "dubious")
        self.assertTrue(tp["dubious_alert"])
        self.assertTrue(any(r.get("dubious") for r in tp["reviews"]))

    def test_search_tv_sources_uses_unified_model(self) -> None:
        fake_res = {
            "groups": [{"field": "titolo_it", "label": "Serie TV", "color": "#1d4ed8", "items": [{"id": 1396, "titolo_it": "Breaking Bad", "anno": 2008, "tmdb_vote": 8.9}]}],
            "media_type": "tv",
        }
        with patch("app.tv_sources.search_tmdb_tv", return_value=fake_res):
            out = search_tv_sources("Breaking", "fake-key")
        self.assertEqual(out["media_type"], "tv")
        self.assertTrue(out["sources_status"]["tmdb"]["active"])
        item = out["groups"][0]["items"][0]
        self.assertEqual(item["source"], "unified")
        self.assertEqual(item["fonte"], "tmdb")

    def test_anime_media_type_preserved_in_tv_sources(self) -> None:
        fake_res = {
            "groups": [{"field": "titolo_it", "label": "Anime", "color": "#1d4ed8", "items": [{"id": 31910, "media_type": "anime", "titolo_it": "Naruto Shippuden", "anno": 2007, "tmdb_vote": 8.5, "genre_ids": [16, 10759]}]}],
            "media_type": "anime",
        }
        with patch("app.tv_sources.search_tmdb_tv", return_value=fake_res):
            out = search_tv_sources("Naruto", "fake-key", filters={"media_type": "anime"})
        self.assertEqual(out["media_type"], "anime")
        item = out["groups"][0]["items"][0]
        self.assertEqual(item["media_type"], "anime")
        self.assertEqual(item["source"], "unified")


if __name__ == "__main__":
    unittest.main()

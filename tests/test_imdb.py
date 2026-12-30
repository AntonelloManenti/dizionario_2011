"""Unit tests for IMDb Non-Commercial Datasets local import, lookup, and filtering."""

import gzip
import tempfile
import unittest
from pathlib import Path

from app.imdb_datasets import (
    IMDB_ATTRIBUTION,
    enrich_films_with_imdb,
    filter_and_sort_by_imdb,
    format_imdb_votes,
    get_imdb_status,
    import_imdb_tsv_gz,
    search_imdb_titles,
)


def _write_gz(path: Path, text: str) -> None:
    with gzip.open(path, "wt", encoding="utf-8", newline="") as fh:
        fh.write(text)


class TestImdbDatasets(unittest.TestCase):
    def test_import_lookup_filter_and_sort(self) -> None:
        basics_tsv = (
            "tconst\ttitleType\tprimaryTitle\toriginalTitle\tisAdult\tstartYear\tendYear\truntimeMinutes\tgenres\n"
            "tt0075314\tmovie\tTaxi Driver\tTaxi Driver\t0\t1976\t\\N\t114\tCrime,Drama\n"
            "tt0068646\tmovie\tThe Godfather\tThe Godfather\t0\t1972\t\\N\t175\tCrime,Drama\n"
            "tt0111161\ttvMovie\tTest TV Film\tTest TV Film\t0\t1994\t\\N\t90\tDrama\n"
            "tt9999999\ttvSeries\tIgnored Series\tIgnored Series\t0\t2020\t\\N\t45\tDrama\n"
        )
        ratings_tsv = (
            "tconst\taverageRating\tnumVotes\n"
            "tt0075314\t8.2\t950000\n"
            "tt0068646\t9.2\t2100000\n"
            "tt0111161\t6.4\t12000\n"
            "tt9999999\t9.9\t5000\n"
        )

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            basics_gz = root / "title.basics.tsv.gz"
            ratings_gz = root / "title.ratings.tsv.gz"
            db_path = root / "imdb_titles.db"
            _write_gz(basics_gz, basics_tsv)
            _write_gz(ratings_gz, ratings_tsv)

            res = import_imdb_tsv_gz(basics_gz, ratings_gz, db_path=db_path)
            self.assertTrue(res["ok"])
            self.assertEqual(res["count"], 3)  # tvSeries excluded

            st = get_imdb_status(db_path=db_path, cache_dir=root)
            self.assertTrue(st["available"])
            self.assertEqual(st["count"], 3)
            self.assertEqual(st["attribution"], IMDB_ATTRIBUTION)

            films = [
                {"id": 1, "titolo_it": "Taxi Driver", "titolo_orig": "Taxi Driver", "anno": 1976},
                {"id": 2, "titolo_it": "Il padrino", "titolo_orig": "The Godfather", "anno": 1972},
                {"id": 3, "titolo_it": "Test TV Film", "anno": 1995},  # ±1 year tolerance
                {"id": 4, "titolo_it": "Film Con OMDb", "anno": 2000, "imdb_id": "tt0075314", "imdb_rating": 7.1, "imdb_votes": 500},
            ]
            enriched = enrich_films_with_imdb(films, db_path=db_path)

            self.assertEqual(enriched[0]["imdb_id"], "tt0075314")
            self.assertEqual(enriched[0]["imdb_rating"], 8.2)
            self.assertEqual(enriched[0]["imdb_votes"], 950000)
            self.assertEqual(enriched[1]["imdb_id"], "tt0068646")
            self.assertEqual(enriched[1]["imdb_rating"], 9.2)
            self.assertEqual(enriched[2]["imdb_id"], "tt0111161")
            # Existing OMDb values must be preserved (fallback only fills missing)
            self.assertEqual(enriched[3]["imdb_rating"], 7.1)
            self.assertEqual(enriched[3]["imdb_votes"], 500)

            filtered = filter_and_sort_by_imdb(enriched, imdb_min=8.0, sort_by="imdb_rating_desc")
            self.assertEqual([f["id"] for f in filtered], [2, 1])

            by_votes = filter_and_sort_by_imdb(enriched, sort_by="imdb_votes_desc")
            self.assertEqual([f["id"] for f in by_votes], [2, 1, 3, 4])

            s_res = search_imdb_titles("godfather", filters={"imdb_min": "8.0", "imdb_sort": "imdb_rating_desc"}, db_path=db_path)
            self.assertEqual(len(s_res["items"]), 1)
            self.assertEqual(s_res["items"][0]["imdb_id"], "tt0068646")
            self.assertEqual(s_res["groups"][0]["field"], "imdb")

    def test_format_imdb_votes(self) -> None:
        self.assertEqual(format_imdb_votes(850), "850")
        self.assertEqual(format_imdb_votes(120000), "120k")
        self.assertEqual(format_imdb_votes(1250000), "1.2M")
        self.assertEqual(format_imdb_votes(None), "")

    def test_imdb_30_day_stale_check(self) -> None:
        import json
        from datetime import datetime, timedelta, timezone

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            db_path = root / "imdb_titles.db"
            # 1) Not downloaded
            st_missing = get_imdb_status(db_path=db_path, cache_dir=root)
            self.assertFalse(st_missing["available"])
            self.assertFalse(st_missing["stale"])

            # Create minimal valid DB
            basics_gz = root / "b.tsv.gz"
            ratings_gz = root / "r.tsv.gz"
            _write_gz(basics_gz, "tconst\ttitleType\tprimaryTitle\toriginalTitle\tisAdult\tstartYear\tendYear\truntimeMinutes\tgenres\ntt1\tmovie\tA\tA\t0\t2000\t\\N\t90\tDrama\n")
            _write_gz(ratings_gz, "tconst\taverageRating\tnumVotes\ntt1\t7.0\t100\n")
            import_imdb_tsv_gz(basics_gz, ratings_gz, db_path=db_path)

            # 2) Recent (5 days ago)
            recent_iso = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat(timespec="seconds")
            (root / "meta.json").write_text(json.dumps({"last_updated": recent_iso, "count": 1}), encoding="utf-8")
            st_recent = get_imdb_status(db_path=db_path, cache_dir=root, stale_days=30)
            self.assertTrue(st_recent["available"])
            self.assertFalse(st_recent["stale"])
            self.assertEqual(st_recent["age_days"], 5)

            # 3) Expired (40 days ago)
            old_iso = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat(timespec="seconds")
            (root / "meta.json").write_text(json.dumps({"last_updated": old_iso, "count": 1}), encoding="utf-8")
            st_old = get_imdb_status(db_path=db_path, cache_dir=root, stale_days=30)
            self.assertTrue(st_old["available"])
            self.assertTrue(st_old["stale"])
            self.assertEqual(st_old["age_days"], 40)

    def test_incremental_diff_insert_update_skip(self) -> None:
        basics_v1 = (
            "tconst\ttitleType\tprimaryTitle\toriginalTitle\tisAdult\tstartYear\tendYear\truntimeMinutes\tgenres\n"
            "tt0000001\tmovie\tAlpha\tAlpha\t0\t1990\t\\N\t100\tDrama\n"
            "tt0000002\tmovie\tBeta\tBeta\t0\t1995\t\\N\t110\tComedy\n"
        )
        ratings_v1 = (
            "tconst\taverageRating\tnumVotes\n"
            "tt0000001\t7.0\t1000\n"
            "tt0000002\t6.5\t500\n"
        )
        basics_v2 = (
            "tconst\ttitleType\tprimaryTitle\toriginalTitle\tisAdult\tstartYear\tendYear\truntimeMinutes\tgenres\n"
            "tt0000001\tmovie\tAlpha\tAlpha\t0\t1990\t\\N\t100\tDrama\n"
            "tt0000002\tmovie\tBeta\tBeta\t0\t1995\t\\N\t110\tComedy\n"
            "tt0000003\tmovie\tGamma\tGamma\t0\t2024\t\\N\t95\tSci-Fi\n"
        )
        ratings_v2 = (
            "tconst\taverageRating\tnumVotes\n"
            "tt0000001\t7.0\t1000\n"   # identical -> skipped
            "tt0000002\t6.8\t650\n"    # changed -> updated
            "tt0000003\t8.1\t2000\n"   # new -> inserted
        )
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            b_gz = root / "basics.tsv.gz"
            r_gz = root / "ratings.tsv.gz"
            db_path = root / "imdb_titles.db"
            _write_gz(b_gz, basics_v1)
            _write_gz(r_gz, ratings_v1)
            res1 = import_imdb_tsv_gz(b_gz, r_gz, db_path=db_path)
            self.assertEqual(res1["inserted"], 2)
            self.assertEqual(res1["updated"], 0)
            self.assertEqual(res1["unchanged"], 0)

            _write_gz(b_gz, basics_v2)
            _write_gz(r_gz, ratings_v2)
            res2 = import_imdb_tsv_gz(b_gz, r_gz, db_path=db_path)
            self.assertEqual(res2["count"], 3)
            self.assertEqual(res2["inserted"], 1)
            self.assertEqual(res2["updated"], 1)
            self.assertEqual(res2["unchanged"], 1)

            s_res = search_imdb_titles("Beta", db_path=db_path)
            self.assertEqual(s_res["items"][0]["imdb_rating"], 6.8)
            self.assertEqual(s_res["items"][0]["imdb_votes"], 650)

    def test_sync_head_check_skips_download_when_unchanged(self) -> None:
        import json
        from unittest.mock import patch
        from app.imdb_datasets import sync_imdb_datasets

        headers = {"etag": '"abc123"', "last_modified": "Mon, 29 Dec 2026 00:00:00 GMT", "content_length": "12345"}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            db_path = root / "imdb_titles.db"
            b_gz = root / "b.tsv.gz"
            r_gz = root / "r.tsv.gz"
            _write_gz(b_gz, "tconst\ttitleType\tprimaryTitle\toriginalTitle\tisAdult\tstartYear\tendYear\truntimeMinutes\tgenres\ntt1\tmovie\tA\tA\t0\t2000\t\\N\t90\tDrama\n")
            _write_gz(r_gz, "tconst\taverageRating\tnumVotes\ntt1\t7.0\t100\n")
            import_imdb_tsv_gz(b_gz, r_gz, db_path=db_path)
            (root / "meta.json").write_text(
                json.dumps({
                    "last_updated": "2026-12-29T10:00:00+00:00",
                    "count": 1,
                    "remote_headers": {"ratings": headers, "basics": headers},
                }),
                encoding="utf-8",
            )
            with patch("app.imdb_datasets._fetch_remote_headers", return_value=headers), \
                 patch("app.imdb_datasets._download_file") as mock_dl:
                res = sync_imdb_datasets(db_path=db_path, cache_dir=root)
            self.assertTrue(res["ok"])
            self.assertTrue(res["up_to_date"])
            self.assertEqual(res["message"], "Database IMDb già aggiornato alla versione più recente")
            mock_dl.assert_not_called()


if __name__ == "__main__":
    unittest.main()

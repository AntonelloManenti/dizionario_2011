"""Unit tests for database copy-once protection, FTS5 search, and Edit flags."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import (
    ensure_local_db,
    execute_readonly_sql,
    get_film_by_id,
    get_schema_for_text_to_sql,
    mark_film_verified,
    retrieve_ai_rag_context,
    search_films,
    search_for_ai_context,
    update_film,
    validate_readonly_sql,
)


def _create_sample_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    cur = conn.cursor()
    cur.execute(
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
    cur.execute(
        """
        CREATE VIRTUAL TABLE films_fts USING fts5(
            titolo_it, titolo_orig, regista, "cast", recensione, paese, anno,
            content='films', content_rowid='id'
        )
        """
    )
    cur.execute(
        """
        INSERT INTO films (titolo_it, stelle, titolo_orig, paese, anno, colore, durata_min, regista, cast, recensione)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "La dolce vita",
            4.0,
            "La dolce vita",
            "Italia",
            1960,
            "b/n",
            174,
            "Federico Fellini",
            "Marcello Mastroianni, Anita Ekberg",
            "Capolavoro assoluto sul vuoto morale della Roma mondana.",
        ),
    )
    cur.execute("INSERT INTO films_fts(films_fts) VALUES('rebuild')")
    conn.commit()
    conn.close()


class TestDatabase(unittest.TestCase):
    def test_ensure_local_db_never_overwrites_existing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bundled = tmp_path / "bundled.db"
            user_db = tmp_path / "user.db"
            _create_sample_db(bundled)

            # First launch copies bundled -> user_db
            out = ensure_local_db(user_db_path=user_db, bundled_db_path=bundled)
            self.assertEqual(out, user_db)
            self.assertTrue(user_db.is_file())

            # Simulate user edit on local DB
            update_film(user_db, {"id": 1, "titolo_it": "La dolce vita (Modificato)"}, mark_edited=True)

            # Second launch MUST NOT overwrite user_db
            ensure_local_db(user_db_path=user_db, bundled_db_path=bundled)
            film = get_film_by_id(user_db, 1)
            self.assertEqual(film["titolo_it"], "La dolce vita (Modificato)")
            self.assertEqual(film["editato"], 1)

    def test_search_fts_and_empty_query_filters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "test.db"
            _create_sample_db(db)

            groups = search_films(db, {"q": "Fellini"})
            self.assertTrue(any(g["field"] == "regista" and len(g["items"]) == 1 for g in groups))

            # Empty query with advanced filters
            adv = search_films(db, {"q": "", "stars_min": "3.5", "colore": "b/n"})
            self.assertEqual(len(adv), 1)
            self.assertEqual(adv[0]["items"][0]["titolo_it"], "La dolce vita")

    def test_mark_verified_preserves_stelle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "test.db"
            _create_sample_db(db)
            updated = mark_film_verified(db, 1, "Wikipedia IT")
            self.assertEqual(updated["verificato"], 1)
            self.assertEqual(updated["verificato_fonte"], "Wikipedia IT")
            self.assertEqual(updated["stelle"], 4.0)

    def test_search_for_ai_context_rag_queries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "rag.db"
            _create_sample_db(db)
            conn = sqlite3.connect(str(db))
            conn.executemany(
                """
                INSERT INTO films (titolo_it, stelle, titolo_orig, paese, anno, colore, durata_min, regista, cast, recensione)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    ("Io e Annie", 4.0, "Annie Hall", "Usa", 1977, "col", 93, "Woody Allen", "Woody Allen, Diane Keaton", "Capolavoro irresistibile e folgorante sulla nevrosi amorosa."),
                    ("Manhattan", 3.5, "Manhattan", "Usa", 1979, "b/n", 96, "Woody Allen", "Woody Allen, Diane Keaton", "Straordinario omaggio in bianco e nero a New York."),
                    ("Hollywood Ending", 2.0, "Hollywood Ending", "Usa", 2002, "col", 112, "Woody Allen", "Woody Allen", "Commedia minore e diseguale."),
                ],
            )
            conn.execute("INSERT INTO films_fts(films_fts) VALUES('rebuild')")
            conn.commit()
            conn.close()

            # 1. Best Woody Allen review -> Io e Annie (4.0) first
            res1 = search_for_ai_context(db, "Qual è la recensione migliore ai film di Woody Allen?", limit=10)
            self.assertEqual(res1[0]["titolo_it"], "Io e Annie")
            self.assertEqual(res1[0]["stelle"], 4.0)

            # 2. Enthusiastic tone query -> high-rated films with praise words
            res2 = search_for_ai_context(db, "Quali recensioni hanno toni più entusiastici?", limit=10)
            self.assertTrue(len(res2) >= 2)
            self.assertTrue(all(r["stelle"] >= 3.5 for r in res2))

            # 3. Decade filter ('70)
            res3 = search_for_ai_context(db, "Confronta i film di Woody Allen degli anni '70", limit=10)
            self.assertTrue(all(1970 <= r["anno"] <= 1979 for r in res3))

    def test_retrieve_ai_rag_context_comparison_splits_entities_and_stats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "cmp.db"
            _create_sample_db(db)
            conn = sqlite3.connect(str(db))
            for i in range(6):
                conn.execute(
                    "INSERT INTO films (titolo_it, stelle, anno, regista, recensione) VALUES (?, ?, ?, ?, ?)",
                    (f"Film Scorsese {i}", 3.5 if i < 2 else 3.0, 1976 + i, "Martin Scorsese", "Ottimo."),
                )
                conn.execute(
                    "INSERT INTO films (titolo_it, stelle, anno, regista, recensione) VALUES (?, ?, ?, ?, ?)",
                    (f"Film Allen {i}", 4.0 if i < 1 else 2.5, 1977 + i, "Woody Allen", "Brillante."),
                )
            conn.execute("INSERT INTO films_fts(films_fts) VALUES('rebuild')")
            conn.commit()
            conn.close()

            rag = retrieve_ai_rag_context(db, "confronta Scorsese con Woody Allen", limit=10)
            self.assertEqual(len(rag["entities"]), 2)
            self.assertEqual(rag["entities"][0]["stats"]["total"], 6)
            self.assertEqual(len(rag["entities"][0]["cards"]), 5)
            self.assertEqual(rag["entities"][1]["stats"]["total"], 6)
            self.assertEqual(len(rag["entities"][1]["cards"]), 5)
            self.assertEqual(rag["total_cards"], 10)
            self.assertIn("tot. 6 film, 5 schede", rag["summary"])

    def test_retrieve_ai_rag_context_chronological_list_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "list.db"
            _create_sample_db(db)
            conn = sqlite3.connect(str(db))
            for i in range(15):
                conn.execute(
                    "INSERT INTO films (titolo_it, stelle, anno, regista, recensione) VALUES (?, ?, ?, ?, ?)",
                    (f"Scorsese {1970 + i}", 3.5, 1970 + i, "Martin Scorsese", "Lunga recensione " * 20),
                )
            conn.commit()
            conn.close()

            rag = retrieve_ai_rag_context(db, "film di Scorsese in ordine cronologico", limit=10)
            self.assertEqual(rag["mode"], "list")
            self.assertEqual(len(rag["compact_list"]), 15)
            self.assertEqual(rag["cards"], [])
            years = [r["anno"] for r in rag["compact_list"]]
            self.assertEqual(years, sorted(years))
            self.assertIn("Modalità elenco: 15 film", rag["summary"])

            rag_mixed = retrieve_ai_rag_context(
                db, "elenco dei film di Scorsese in ordine cronologico con la recensione migliore", limit=10
            )
            self.assertEqual(rag_mixed["mode"], "mixed_list")
            self.assertEqual(len(rag_mixed["compact_list"]), 15)
            self.assertEqual(len(rag_mixed["cards"]), 4)

    def test_text_to_sql_validation_and_readonly_execution(self) -> None:
        # Reject forbidden write/admin statements and multi-statements
        for bad in (
            "DELETE FROM films",
            "UPDATE films SET stelle = 4",
            "INSERT INTO films (titolo_it) VALUES ('x')",
            "DROP TABLE films",
            "ALTER TABLE films ADD COLUMN x TEXT",
            "ATTACH DATABASE 'x.db' AS x",
            "PRAGMA table_info(films)",
            "VACUUM",
            "SELECT * FROM films; DROP TABLE films",
        ):
            with self.assertRaises(ValueError):
                validate_readonly_sql(bad)

        # Normalize fenced SQL and append LIMIT 100
        safe = validate_readonly_sql("```sql\nSELECT anno, titolo_it FROM films ORDER BY anno ASC;\n```")
        self.assertEqual(safe, "SELECT anno, titolo_it FROM films ORDER BY anno ASC LIMIT 100")

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "ro.db"
            _create_sample_db(db)
            schema = get_schema_for_text_to_sql(db)
            self.assertIn("CREATE TABLE films", schema)
            res = execute_readonly_sql(db, "SELECT anno, titolo_it, stelle FROM films WHERE regista LIKE '%Fellini%'")
            self.assertEqual(res["row_count"], 1)
            self.assertEqual(res["rows"][0]["titolo_it"], "La dolce vita")

    def test_direct_id_lookup_returns_full_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "id.db"
            _create_sample_db(db)
            long_rev = "Recensione molto lunga " * 40
            conn = sqlite3.connect(str(db))
            conn.execute("UPDATE films SET recensione = ? WHERE id = 1", (long_rev,))
            conn.commit()
            conn.close()

            for q in ("riassumi id1", "id 1", "#1", "scheda 1"):
                rag = retrieve_ai_rag_context(db, q, limit=10, review_chars=100)
                self.assertEqual(rag["mode"], "id_lookup")
                self.assertEqual(len(rag["cards"]), 1)
                self.assertEqual(rag["cards"][0]["recensione"], long_rev)

    def test_review_length_query_uses_length_and_preserves_full_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "len.db"
            _create_sample_db(db)
            longest = "Testo lunghissimo " * 50
            conn = sqlite3.connect(str(db))
            conn.execute(
                "INSERT INTO films (titolo_it, stelle, anno, regista, recensione) VALUES (?, ?, ?, ?, ?)",
                ("Film Lungo", 4.0, 1980, "Regista X", longest),
            )
            conn.commit()
            conn.close()

            rag = retrieve_ai_rag_context(db, "trovami la recensione più lunga", limit=10, review_chars=100)
            self.assertEqual(rag["mode"], "review_length")
            self.assertEqual(len(rag["cards"]), 1)
            self.assertEqual(rag["cards"][0]["titolo_it"], "Film Lungo")
            self.assertEqual(rag["cards"][0]["lunghezza_caratteri"], len(longest))
            self.assertEqual(rag["cards"][0]["recensione"], longest)


if __name__ == "__main__":
    unittest.main()

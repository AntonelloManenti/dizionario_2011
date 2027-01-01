"""Unit tests for database copy-once protection, FTS5 search, and Edit flags."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import (
    ensure_local_db,
    find_films_by_directors,
    get_film_by_id,
    mark_film_verified,
    parse_director_names,
    search_films,
    update_film,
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

    def test_parse_director_names_and_find_by_directors(self) -> None:
        self.assertEqual(parse_director_names("Paolo e Vittorio Taviani"), ["Paolo Taviani", "Vittorio Taviani"])
        self.assertEqual(parse_director_names("Joel Coen [ed Ethan Coen]"), ["Joel Coen", "Ethan Coen"])
        ocr_bled = (
            "Roberto Rossellini. Film in due episodi, Il miracolo (con Anna Magnani, Federico Fellini). "
            "Due diversi tipi d'amore."
        )
        self.assertEqual(parse_director_names(ocr_bled), ["Roberto Rossellini"])

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "test.db"
            _create_sample_db(db)
            conn = sqlite3.connect(str(db))
            conn.executemany(
                "INSERT INTO films (titolo_it, anno, regista) VALUES (?, ?, ?)",
                [
                    ("Amarcord", 1973, "Federico Fellini"),
                    ("L'amore", 1948, ocr_bled),
                    ("Good Morning Babilonia", 1987, "Paolo e Vittorio Taviani"),
                    ("Masoch", 1980, "Franco Brogi Taviani"),
                ],
            )
            conn.commit()
            conn.close()

            fellini = find_films_by_directors(db, ["Federico Fellini"], readonly=True)
            self.assertEqual({f["titolo_it"] for f in fellini}, {"La dolce vita", "Amarcord"})

            taviani = find_films_by_directors(db, ["Paolo Taviani"], readonly=True)
            self.assertEqual([f["titolo_it"] for f in taviani], ["Good Morning Babilonia"])


if __name__ == "__main__":
    unittest.main()

"""Unit tests for Wikipedia/Wikidata metadata diffing and protection of stelle/recensione."""

import unittest

from app.wiki import _parse_film_infobox, build_metadata_diffs


class TestWiki(unittest.TestCase):
    def test_parse_film_infobox(self) -> None:
        wikitext = """
        {{Film
        |titoloitaliano = [[8½]]
        |titolooriginale = 8½
        |anno = [[1963]]
        |durata = 138 min
        |tipocolore = B/N
        |paese = [[Italia]]
        |regista = [[Federico Fellini]]
        |attori = [[Marcello Mastroianni]], [[Claudia Cardinale]]
        }}
        """
        meta = _parse_film_infobox(wikitext)
        self.assertEqual(meta["anno"], 1963)
        self.assertEqual(meta["durata_min"], 138)
        self.assertEqual(meta["colore"], "b/n")
        self.assertEqual(meta["regista"], "Federico Fellini")

    def test_build_metadata_diffs_excludes_stelle_and_recensione(self) -> None:
        film = {
            "titolo_it": "8½",
            "stelle": 4.0,
            "anno": 1962,
            "recensione": "Testo originale Mereghetti.",
        }
        online = {
            "titolo_it": "8½",
            "stelle": 1.0,  # Must NEVER appear in diffs
            "anno": 1963,
            "recensione": "Altro testo.",  # Must NEVER appear in diffs
        }
        diffs = build_metadata_diffs(film, online)
        fields = [d["field"] for d in diffs]
        self.assertEqual(fields, ["anno"])


if __name__ == "__main__":
    unittest.main()

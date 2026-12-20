"""Unit tests for Wikipedia/Wikidata metadata diffing, User-Agent, and error handling."""

import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from app.wiki import (
    USER_AGENT,
    _fetch_wikidata,
    _http_get_json,
    _parse_film_infobox,
    build_metadata_comparison,
    build_metadata_diffs,
    verify_film_wikipedia,
)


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

    def test_user_agent_header_and_timeout(self) -> None:
        captured = {}

        class _Resp:
            def read(self):
                return json.dumps({"ok": True}).encode("utf-8")
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=None, context=None):
            captured["ua"] = req.get_header("User-agent")
            captured["timeout"] = timeout
            captured["context"] = context
            return _Resp()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            _http_get_json("https://it.wikipedia.org/w/api.php")

        self.assertEqual(captured["ua"], "Mereghetti2011/0.1 (https://github.com/AntonelloManenti/dizionario_2011)")
        self.assertEqual(USER_AGENT, captured["ua"])
        self.assertEqual(captured["timeout"], 9.0)
        self.assertIsNotNone(captured["context"])

    def test_handles_429_and_403_cleanly(self) -> None:
        for code in (429, 403):
            err = urllib.error.HTTPError("https://it.wikipedia.org/w/api.php", code, "Err", {}, io.BytesIO(b""))
            with patch("urllib.request.urlopen", side_effect=err):
                res = verify_film_wikipedia({"titolo_it": "La dolce vita", "anno": 1960})
            self.assertFalse(res["ok"])
            self.assertFalse(res["offline"])
            self.assertEqual(res["status_code"], code)
            self.assertIn(str(code), res["message"])

    def test_multiline_infobox_and_full_comparison(self) -> None:
        wikitext = """
        {{Film
        |titoloitaliano = La dolce vita
        |attori =
        * [[Marcello Mastroianni]]
        * [[Anita Ekberg]]
        |paese = [[Italia]], [[Francia]]
        }}
        """
        meta = _parse_film_infobox(wikitext)
        self.assertEqual(meta["cast"], "Marcello Mastroianni, Anita Ekberg")
        self.assertEqual(meta["paese"], "Italia, Francia")

        comp = build_metadata_comparison({"titolo_it": "La dolce vita", "anno": 1960, "stelle": 4.0}, meta)
        self.assertEqual(len(comp), 8)
        by_field = {c["field"]: c for c in comp}
        self.assertEqual(by_field["titolo_it"]["status"], "match")
        self.assertEqual(by_field["anno"]["status"], "missing")
        self.assertEqual(by_field["paese"]["status"], "diff")
        self.assertNotIn("stelle", by_field)
        self.assertNotIn("recensione", by_field)

    def test_fetch_wikidata_resolves_labels(self) -> None:
        entity_payload = {
            "entities": {
                "Q18407": {
                    "labels": {"it": {"value": "La dolce vita"}},
                    "claims": {
                        "P1476": [{"mainsnak": {"datavalue": {"value": {"text": "La dolce vita"}}}}],
                        "P577": [{"mainsnak": {"datavalue": {"value": {"time": "+1960-02-05T00:00:00Z"}}}}],
                        "P2047": [{"mainsnak": {"datavalue": {"value": {"amount": "+174"}}}}],
                        "P495": [{"mainsnak": {"datavalue": {"value": {"id": "Q38"}}}}],
                        "P57": [{"mainsnak": {"datavalue": {"value": {"id": "Q7371"}}}}],
                        "P161": [{"mainsnak": {"datavalue": {"value": {"id": "Q106905"}}}}],
                        "P462": [{"mainsnak": {"datavalue": {"value": {"id": "Q838368"}}}}],
                    },
                }
            }
        }
        labels_payload = {
            "entities": {
                "Q38": {"labels": {"it": {"value": "Italia"}}},
                "Q7371": {"labels": {"it": {"value": "Federico Fellini"}}},
                "Q106905": {"labels": {"it": {"value": "Marcello Mastroianni"}}},
                "Q838368": {"labels": {"it": {"value": "bianco e nero"}}},
            }
        }
        with patch("app.wiki._http_get_json", side_effect=[entity_payload, labels_payload]):
            wd = _fetch_wikidata("La dolce vita", qid="Q18407")

        self.assertTrue(wd["found"])
        self.assertEqual(wd["metadata"]["anno"], 1960)
        self.assertEqual(wd["metadata"]["durata_min"], 174)
        self.assertEqual(wd["metadata"]["paese"], "Italia")
        self.assertEqual(wd["metadata"]["regista"], "Federico Fellini")
        self.assertEqual(wd["metadata"]["cast"], "Marcello Mastroianni")
        self.assertEqual(wd["metadata"]["colore"], "b/n")


if __name__ == "__main__":
    unittest.main()

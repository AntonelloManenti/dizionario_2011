"""Unit tests for Excel (.xlsx), PDF (.pdf), and Word (.docx) exporters."""

from __future__ import annotations

import io
import unittest

from openpyxl import load_workbook
from docx import Document

from app.exporter import generate_export_bytes


SAMPLE_FILM = {
    "id": 1,
    "source": "local",
    "titolo_it": "La dolce vita",
    "titolo_orig": "La dolce vita",
    "anno": 1960,
    "paese": "Italia",
    "durata_min": 174,
    "colore": "b/n",
    "regista": "Federico Fellini",
    "stelle": 4.0,
    "cast": "Marcello Mastroianni, Anita Ekberg",
    "recensione": "Capolavoro assoluto — sul vuoto morale della Roma mondana… ★",
}


class TestExporter(unittest.TestCase):
    def test_export_list_all_formats(self) -> None:
        groups = [{"label": "Trovato nel titolo", "total_count": 1, "items": [SAMPLE_FILM]}]

        xlsx_bytes, xlsx_mime, xlsx_name = generate_export_bytes("xlsx", "list", query="dolce", groups=groups)
        self.assertTrue(xlsx_name.endswith(".xlsx"))
        self.assertIn("spreadsheetml", xlsx_mime)
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        ws = wb.active
        self.assertIn('Stai cercando: "dolce"', str(ws.cell(row=1, column=1).value))
        self.assertEqual(ws.cell(row=3, column=1).value, "Categoria")
        self.assertEqual(ws.cell(row=4, column=1).value, "Titolo")
        self.assertEqual(ws.cell(row=4, column=2).value, "La dolce vita")
        self.assertEqual(ws.freeze_panes, "A4")
        self.assertTrue(ws.auto_filter.ref)

        pdf_bytes, pdf_mime, pdf_name = generate_export_bytes("pdf", "list", query="dolce", groups=groups)
        self.assertEqual(pdf_mime, "application/pdf")
        self.assertTrue(pdf_name.endswith(".pdf"))
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

        docx_bytes, docx_mime, docx_name = generate_export_bytes("docx", "list", query="dolce", groups=groups)
        self.assertTrue(docx_name.endswith(".docx"))
        self.assertIn("wordprocessingml", docx_mime)
        doc = Document(io.BytesIO(docx_bytes))
        table_text = "\n".join(
            cell.text for tbl in doc.tables for row in tbl.rows for cell in row.cells
        )
        full_text = "\n".join(p.text for p in doc.paragraphs) + "\n" + table_text
        self.assertIn("MESTOLO 2011", full_text)
        self.assertIn("Trovato nel titolo (1)", full_text)
        self.assertIn("Federico Fellini", full_text)
        footer_xml = doc.sections[0].footer._element.xml
        self.assertIn("behindDoc=\"1\"", footer_xml)
        self.assertIn("<wp:align>center</wp:align>", footer_xml)
        self.assertIn("<wp:align>bottom</wp:align>", footer_xml)

    def test_export_single_film_all_formats(self) -> None:
        for fmt, magic in (("xlsx", b"PK"), ("pdf", b"%PDF"), ("docx", b"PK")):
            raw, _, fname = generate_export_bytes(fmt, "single", film=SAMPLE_FILM)
            self.assertTrue(fname.endswith(f".{fmt}"))
            self.assertTrue(raw.startswith(magic))

    def test_export_anime_list_and_single_preserves_tmdb_rating(self) -> None:
        from app.exporter import _extract_film_record

        anime_card = {
            "id": 31910,
            "media_type": "anime",
            "source": "unified",
            "sources": ["tmdb"],
            "source_labels": ["TMDB"],
            "titolo_it": "Cowboy Bebop",
            "titolo_orig": "カウボーイビバップ",
            "anno": 1998,
            "paese": "JP",
            "regista": "Shinichiro Watanabe",
            "cast": "Koichi Yamadera",
            "recensione": "Cacciatori di taglie nello spazio.",
            "ratings": [{"source": "tmdb", "label": "TMDB", "value": "8.6/10", "votes": 2000}],
            "reviews": [{"source": "tmdb", "label": "Sinossi TMDB", "text": "Cacciatori di taglie nello spazio."}],
        }
        rec = _extract_film_record(anime_card, categoria="Anime")
        self.assertIn("8.6/10", rec["voto"])
        for fmt, magic in (("xlsx", b"PK"), ("pdf", b"%PDF"), ("docx", b"PK")):
            raw_s, _, _ = generate_export_bytes(fmt, "single", film=anime_card)
            self.assertTrue(raw_s.startswith(magic))
            raw_l, _, _ = generate_export_bytes(
                fmt,
                "list",
                query="Cowboy",
                groups=[{"label": "Anime", "color": "#1d4ed8", "total_count": 1, "items": [anime_card]}],
                source="tmdb",
            )
            self.assertTrue(raw_l.startswith(magic))


if __name__ == "__main__":
    unittest.main()

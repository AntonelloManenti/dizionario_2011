"""Shared Excel (.xlsx), PDF (.pdf), and Word (.docx) exporters for film lists and single cards."""

from __future__ import annotations

import io
from pathlib import Path
import re
from typing import Any

# Site visual identity ("Mestolo 2011" risograph palette)
BRAND_NAME = "MESTOLO 2011"
BRAND_SUBTITLE = "Dizionario dei film"
HEX_PRIMARY = "C82348"     # rosso mattone (--accent-primary)
HEX_TEAL = "115E63"        # teal (--ink-teal)
HEX_TEXT = "0E4D52"        # dark teal ink (--text)
HEX_MUTED = "3B6F73"       # muted teal (--muted)
HEX_BG_PAPER = "F7EDD4"    # page background (--bg-paper)
HEX_PAPER = "FDF8EB"       # card paper (--card)
HEX_SOFT = "F9F1DC"        # soft surface (--surface-soft)
HEX_BORDER = "DFD3B5"      # light border (--border-light)

_WATERMARK_PNG_CACHE: bytes | None = None
_WATERMARK_ASPECT: float = 408.0 / 456.0  # height / width fallback


def _get_ui_asset(filename: str) -> Path | None:
    local = Path(__file__).resolve().parent / "ui" / filename
    if local.is_file():
        return local
    try:
        from app.config import get_resource_root

        bundled = get_resource_root() / "app" / "ui" / filename
        if bundled.is_file():
            return bundled
    except Exception:
        pass
    return None


def _get_watermark_png_bytes(opacity: float = 0.22) -> tuple[bytes | None, float]:
    """Return (png_bytes, aspect_h_over_w) for the isolated characters watermark."""
    global _WATERMARK_PNG_CACHE, _WATERMARK_ASPECT
    if _WATERMARK_PNG_CACHE is not None:
        return _WATERMARK_PNG_CACHE, _WATERMARK_ASPECT
    wm_path = _get_ui_asset("export-watermark.png")
    if wm_path is None:
        return None, _WATERMARK_ASPECT
    try:
        from PIL import Image

        img = Image.open(wm_path).convert("RGBA")
        w, h = img.size
        if w > 0:
            _WATERMARK_ASPECT = h / w
        # Scale alpha channel for delicate watermark appearance
        r, g, b, a = img.split()
        alpha_factor = max(0.05, min(1.0, float(opacity)))
        a = a.point(lambda px: int(px * alpha_factor))
        wm = Image.merge("RGBA", (r, g, b, a))

        out_buf = io.BytesIO()
        wm.save(out_buf, format="PNG", optimize=True)
        _WATERMARK_PNG_CACHE = out_buf.getvalue()
        return _WATERMARK_PNG_CACHE, _WATERMARK_ASPECT
    except Exception:
        return None, _WATERMARK_ASPECT

EXPORT_COLUMNS: list[tuple[str, str]] = [
    ("titolo", "Titolo"),
    ("titolo_orig", "Titolo originale"),
    ("anno", "Anno"),
    ("paese", "Paese"),
    ("durata", "Durata (min)"),
    ("colore", "Colore"),
    ("voto", "Voto / Stelle"),
    ("regia", "Regia"),
    ("cast", "Cast"),
    ("recensione", "Recensione / Trama"),
    ("sorgente", "Sorgente"),
]

XLSX_COLUMNS: list[tuple[str, str]] = [("categoria", "Categoria"), *EXPORT_COLUMNS]


def _hex_to_rgb(hex_color: str, fallback: tuple[int, int, int] = (17, 94, 99)) -> tuple[int, int, int]:
    cleaned = str(hex_color or "").strip().lstrip("#")
    if len(cleaned) == 6:
        try:
            return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
        except ValueError:
            pass
    return fallback


def _short_category_label(group: dict[str, Any]) -> str:
    raw = str(group.get("label") or "").strip()
    # Strip trailing source tag like "(TMDB)" or "(OMDb)"
    clean = re.sub(r"\s*\((?:TMDB|OMDb)\)\s*$", "", raw, flags=re.IGNORECASE).strip()
    prefixes = (
        ("Trovato nel titolo originale", "Titolo originale"),
        ("Trovato nel titolo", "Titolo"),
        ("Trovato nel regista / cast", "Regista / Cast"),
        ("Trovato nel regista", "Regista"),
        ("Trovato nel cast", "Cast"),
        ("Trovato nella recensione", "Recensione"),
        ("Trovato nel paese", "Paese"),
        ("Trovato nell'anno", "Anno"),
    )
    low = clean.lower()
    for pfx, short in prefixes:
        if low.startswith(pfx.lower()):
            return short
    return clean or "Risultati"


def _source_label_for_payload(source: str, groups: list[dict[str, Any]], film: dict[str, Any] | None) -> str:
    src = str(source or "").strip().lower()
    if not src and film is not None:
        src = str(film.get("source") or "local").lower()
    if not src:
        for g in groups:
            for it in (g.get("items") or []):
                src = str(it.get("source") or "local").lower()
                break
            if src:
                break
    if src == "tmdb":
        return "TMDB"
    if src == "omdb":
        return "OMDb"
    return "Mereghetti 2011"


def _format_rating_text(film: dict[str, Any]) -> str:
    src = str(film.get("source") or "local").lower()
    if src in ("tmdb", "omdb"):
        vote = film.get("tmdb_vote")
        if vote is None or vote == "":
            return ""
        cnt = film.get("tmdb_vote_count")
        base = f"{float(vote):.1f}/10"
        if src == "tmdb" and cnt:
            return f"{base} ({cnt} voti TMDB)"
        return f"{base} ({'OMDb/IMDb' if src == 'omdb' else 'TMDB'})"
    stelle = film.get("stelle")
    if stelle is None or stelle == "":
        return ""
    try:
        val = float(stelle)
        return f"{val:g} stelle"
    except (TypeError, ValueError):
        return str(stelle)


def _extract_film_record(film: dict[str, Any], categoria: str = "") -> dict[str, str]:
    src = str(film.get("source") or "local").lower()
    source_label = "TMDB" if src == "tmdb" else ("OMDb" if src == "omdb" else "Mereghetti 2011")
    dur = film.get("durata_min")
    voto_text = _format_rating_text(film)
    if film.get("source") == "unified" and isinstance(film.get("ratings"), list) and film["ratings"]:
        r_parts = []
        for r in film["ratings"]:
            lbl = str(r.get("label") or r.get("source") or "").strip()
            disp = str(r.get("display") or r.get("value") or "").strip()
            if disp:
                r_parts.append(f"[{lbl}] {disp}" if lbl else disp)
        if r_parts:
            voto_text = " | ".join(r_parts)

    rec_text = str(film.get("recensione") or "").strip()
    if film.get("source") == "unified":
        sections: list[str] = []
        if film.get("dubious_alert"):
            sections.append(f"AVVISO: {film['dubious_alert']}")
        disc = film.get("discrepancies")
        if isinstance(disc, dict) and disc:
            d_labels = {"anno": "Anno", "durata_min": "Durata", "regista": "Regia", "titolo_orig": "Titolo orig."}
            d_lines = []
            for k, entries in disc.items():
                vals = " / ".join(f"{e.get('value', '')} [{e.get('label', e.get('source', ''))}]" for e in (entries or []))
                if vals:
                    d_lines.append(f"{d_labels.get(k, k)}: {vals}")
            if d_lines:
                sections.append("Discrepanze: " + " ; ".join(d_lines))
        for rev in (film.get("reviews") or []):
            r_lbl = str(rev.get("badge") or rev.get("label") or rev.get("source") or "").strip()
            r_txt = str(rev.get("text") or "").strip()
            if r_txt:
                sections.append(f"[{r_lbl}] {r_txt}" if r_lbl else r_txt)
        web_items = film.get("web_results") or []
        if web_items:
            w_lines = [f"- {w.get('title') or w.get('url')}: {w.get('snippet') or ''}".strip(": ") for w in web_items]
            sections.append("[Web]\n" + "\n".join(w_lines))
        if sections:
            rec_text = "\n\n".join(sections)
    elif film.get("source") == "wikipedia" and not rec_text:
        rec_text = str(film.get("extract") or "").strip()

    if film.get("source") == "unified" and isinstance(film.get("source_labels"), list) and film["source_labels"]:
        source_label = " · ".join(str(x) for x in film["source_labels"] if x)

    raw_wiki_crit = film.get("wiki_criticism")
    if isinstance(raw_wiki_crit, dict):
        wiki_crit_text = str(raw_wiki_crit.get("text") or "").strip()
    else:
        wiki_crit_text = str(raw_wiki_crit or "").strip()

    return {
        "categoria": categoria,
        "titolo": str(film.get("titolo_it") or "(Senza titolo)").strip(),
        "titolo_orig": str(film.get("titolo_orig") or "").strip(),
        "anno": str(film.get("anno") or "").strip(),
        "paese": str(film.get("paese") or "").strip(),
        "durata": str(dur).strip() if dur else "",
        "colore": str(film.get("colore") or "").strip(),
        "regia": str(film.get("regista") or "").strip(),
        "voto": voto_text,
        "cast": str(film.get("cast") or "").strip(),
        "recensione": rec_text,
        "critica_wikipedia": wiki_crit_text,
        "sorgente": source_label,
    }


def _normalize_export_payload(
    mode: str,
    query: str = "",
    groups: list[dict[str, Any]] | None = None,
    film: dict[str, Any] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    if mode == "single" and film is not None:
        title = str(film.get("titolo_it") or "Scheda film").strip()
        return title, [{"label": "Scheda film", "color": f"#{HEX_PRIMARY}", "total_count": 1, "items": [film]}]
    q = (query or "").strip()
    heading = f'Stai cercando: "{q}"' if q else "Risultati ricerca"
    return heading, list(groups or [])


def _build_categories_summary(norm_groups: list[dict[str, Any]]) -> str:
    parts = []
    for g in norm_groups:
        items = g.get("items") or []
        label = str(g.get("label") or "Risultati").strip()
        parts.append(f"{label} ({len(items)})")
    return " · ".join(parts)


def _sanitize_filename(name: str, fallback: str = "esportazione") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (name or "").strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._")
    return (cleaned[:48] or fallback)


def _pdf_safe_text(text: str) -> str:
    replacements = {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2026": "...",
        "\u2605": "*",
        "\u2606": "*",
        "\u00b7": "-",
    }
    out = text or ""
    for src_ch, dst_ch in replacements.items():
        out = out.replace(src_ch, dst_ch)
    return out.encode("latin-1", errors="replace").decode("latin-1")


def _find_unicode_ttf() -> Path | None:
    candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        Path("/Library/Fonts/Arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for p in candidates:
        if p.is_file():
            return p
    return None


def export_to_xlsx(
    mode: str,
    query: str = "",
    groups: list[dict[str, Any]] | None = None,
    film: dict[str, Any] | None = None,
    *,
    source: str = "",
    api_limit_note: str = "",
) -> bytes:
    """Generate a clean, flat, filterable Excel (.xlsx) workbook."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    heading, norm_groups = _normalize_export_payload(mode, query, groups, film)
    source_label = _source_label_for_payload(source, norm_groups, film)
    wb = Workbook()
    ws = wb.active
    ws.title = "Scheda film" if mode == "single" else "Risultati"

    title_font = Font(name="Calibri", size=13, bold=True, color=HEX_TEXT)
    meta_font = Font(name="Calibri", size=10, italic=True, color=HEX_MUTED)
    hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    hdr_fill = PatternFill(start_color=HEX_TEAL, end_color=HEX_TEAL, fill_type="solid")
    body_font = Font(name="Calibri", size=10, color="0F172A")
    zebra_fill = PatternFill(start_color=HEX_SOFT, end_color=HEX_SOFT, fill_type="solid")
    thin_side = Side(border_style="thin", color=HEX_BORDER)
    cell_border = Border(bottom=thin_side, right=thin_side)
    wrap_top = Alignment(vertical="top", wrap_text=True)

    ws.cell(row=1, column=1, value=heading).font = title_font

    if mode == "single" and norm_groups and norm_groups[0].get("items"):
        rec = _extract_film_record(norm_groups[0]["items"][0], "Scheda film")
        ws.cell(row=2, column=1, value=f"Sorgente: {source_label}").font = meta_font
        ws.cell(row=3, column=1, value="Campo").font = hdr_font
        ws.cell(row=3, column=1).fill = hdr_fill
        ws.cell(row=3, column=2, value="Valore").font = hdr_font
        ws.cell(row=3, column=2).fill = hdr_fill
        row_idx = 4
        single_columns = [
            *EXPORT_COLUMNS[:-1],
            ("critica_wikipedia", "Critica Wikipedia"),
            EXPORT_COLUMNS[-1],
        ]
        for key, label in single_columns:
            val = rec.get(key, "")
            if not val:
                continue
            c1 = ws.cell(row=row_idx, column=1, value=label)
            c2 = ws.cell(row=row_idx, column=2, value=val)
            c1.font = Font(name="Calibri", size=10, bold=True, color=HEX_TEXT)
            c2.font = body_font
            c1.alignment = wrap_top
            c2.alignment = wrap_top
            c1.border = cell_border
            c2.border = cell_border
            row_idx += 1
        ws.column_dimensions["A"].width = 24
        ws.column_dimensions["B"].width = 88
        ws.freeze_panes = "A4"
    else:
        total_rows = sum(len(g.get("items") or []) for g in norm_groups)
        meta_text = f"Sorgente: {source_label} | Totale risultati esportati: {total_rows}"
        if api_limit_note:
            meta_text += f" | {api_limit_note}"
        ws.cell(row=2, column=1, value=meta_text).font = meta_font

        col_widths = [18, 28, 24, 9, 18, 12, 9, 16, 24, 34, 56, 16]
        for c_idx, w in enumerate(col_widths, start=1):
            ws.column_dimensions[get_column_letter(c_idx)].width = w

        # Header row (row 3)
        for c_idx, (_, col_label) in enumerate(XLSX_COLUMNS, start=1):
            cell = ws.cell(row=3, column=c_idx, value=col_label)
            cell.font = hdr_font
            cell.fill = hdr_fill
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.row_dimensions[3].height = 22

        row_idx = 4
        for g in norm_groups:
            cat_name = _short_category_label(g)
            for item in (g.get("items") or []):
                rec = _extract_film_record(item, categoria=cat_name)
                use_zebra = (row_idx % 2 == 1)
                for c_idx, (key, _) in enumerate(XLSX_COLUMNS, start=1):
                    raw_val = rec.get(key, "")
                    val: Any = raw_val
                    if key in ("anno", "durata") and raw_val.isdigit():
                        val = int(raw_val)
                    cell = ws.cell(row=row_idx, column=c_idx, value=val)
                    cell.font = body_font
                    cell.alignment = wrap_top
                    cell.border = cell_border
                    if use_zebra:
                        cell.fill = zebra_fill
                row_idx += 1

        last_col_letter = get_column_letter(len(XLSX_COLUMNS))
        last_data_row = max(3, row_idx - 1)
        ws.freeze_panes = "A4"
        ws.auto_filter.ref = f"A3:{last_col_letter}{last_data_row}"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_to_pdf(
    mode: str,
    query: str = "",
    groups: list[dict[str, Any]] | None = None,
    film: dict[str, Any] | None = None,
    *,
    source: str = "",
    api_limit_note: str = "",
) -> bytes:
    """Generate a site-styled PDF (.pdf) matching Il mestolo 2011 visual identity."""
    from fpdf import FPDF

    heading, norm_groups = _normalize_export_payload(mode, query, groups, film)
    source_label = _source_label_for_payload(source, norm_groups, film)
    categories_summary = _build_categories_summary(norm_groups) if mode != "single" else ""

    rgb_primary = _hex_to_rgb(HEX_PRIMARY)
    rgb_teal = _hex_to_rgb(HEX_TEAL)
    rgb_text = _hex_to_rgb(HEX_TEXT)
    rgb_muted = _hex_to_rgb(HEX_MUTED)
    rgb_paper = _hex_to_rgb(HEX_PAPER)
    rgb_border = _hex_to_rgb(HEX_BORDER)

    wm_bytes, wm_aspect = _get_watermark_png_bytes(opacity=0.22)

    class _StyledPDF(FPDF):
        def header(self) -> None:
            self.set_fill_color(*_hex_to_rgb(HEX_BG_PAPER))
            self.rect(0, 0, self.w, self.h, style="F")
            if wm_bytes:
                wm_w = 105.0
                wm_h = wm_w * wm_aspect
                wm_x = (self.w - wm_w) / 2.0
                wm_y = self.h - wm_h - 4.0
                self.image(io.BytesIO(wm_bytes), x=wm_x, y=wm_y, w=wm_w, h=wm_h)

    pdf = _StyledPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=14)

    ttf_path = _find_unicode_ttf()
    use_unicode = False
    if ttf_path is not None:
        try:
            pdf.add_font("AppFont", "", str(ttf_path))
            pdf.add_font("AppFont", "B", str(ttf_path))
            use_unicode = True
        except Exception:
            use_unicode = False

    font_family = "AppFont" if use_unicode else "Helvetica"

    brand_ttf = _get_ui_asset("AmaticSC-Bold.ttf")
    brand_font = font_family
    if brand_ttf is not None:
        try:
            pdf.add_font("AmaticSC", "B", str(brand_ttf))
            brand_font = "AmaticSC"
        except Exception:
            brand_font = font_family

    pdf.add_page()

    def _txt(s: str) -> str:
        return s if use_unicode else _pdf_safe_text(s)

    # Brand header matching the app (Amatic SC Bold, rosso mattone + subtle teal shadow)
    top_y = pdf.get_y()
    pdf.set_font(brand_font, "B", 29 if brand_font == "AmaticSC" else 20)
    pdf.set_xy(pdf.l_margin + 0.45, top_y + 0.45)
    pdf.set_text_color(170, 185, 178)
    pdf.cell(pdf.epw, 10, _txt(BRAND_NAME), align="C")
    pdf.set_xy(pdf.l_margin, top_y)
    pdf.set_text_color(*rgb_primary)
    pdf.cell(pdf.epw, 10, _txt(BRAND_NAME), align="C", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font(brand_font, "B", 14 if brand_font == "AmaticSC" else 11)
    pdf.set_text_color(*rgb_teal)
    pdf.cell(pdf.epw, 6, _txt(BRAND_SUBTITLE), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3.5)

    # Search summary / title block
    summary_lines = [heading]
    if mode != "single":
        summary_lines.append(f"Sorgente: {source_label}")
        if categories_summary:
            summary_lines.append(f"Categorie: {categories_summary}")
        if api_limit_note:
            summary_lines.append(api_limit_note)
    else:
        summary_lines.append(f"Sorgente: {source_label}")

    pdf.set_fill_color(*rgb_paper)
    pdf.set_draw_color(*rgb_border)
    y_sum = pdf.get_y()
    sum_text_w = pdf.epw - 8
    pdf.set_xy(pdf.l_margin + 4, y_sum + 2.5)
    pdf.set_text_color(*rgb_text)
    pdf.set_font(font_family, "B", 12)
    pdf.multi_cell(sum_text_w, 6, _txt(summary_lines[0]))
    pdf.set_text_color(*rgb_muted)
    pdf.set_font(font_family, "", 8.5)
    for line in summary_lines[1:]:
        pdf.set_x(pdf.l_margin + 4)
        pdf.multi_cell(sum_text_w, 4.4, _txt(line))
    y_sum_end = pdf.get_y() + 2.5
    pdf.set_draw_color(*rgb_border)
    pdf.rect(pdf.l_margin, y_sum, pdf.epw, y_sum_end - y_sum, style="D")
    # Left accent stripe on summary box
    pdf.set_fill_color(*rgb_teal)
    pdf.rect(pdf.l_margin, y_sum, 1.8, y_sum_end - y_sum, style="F")
    pdf.set_y(y_sum_end + 4)

    for g in norm_groups:
        items = g.get("items") or []
        cat_rgb = _hex_to_rgb(str(g.get("color") or ""), fallback=rgb_teal)
        if mode != "single":
            if pdf.get_y() > pdf.h - 32:
                pdf.add_page()
            cy = pdf.get_y()
            pdf.set_fill_color(*cat_rgb)
            pdf.rect(pdf.l_margin, cy, pdf.epw, 7.5, style="F")
            pdf.set_text_color(255, 255, 255)
            pdf.set_xy(pdf.l_margin + 3.5, cy + 1.1)
            pdf.set_font(font_family, "B", 10.5)
            cat_title = f"{g.get('label', 'Risultati')} ({len(items)})"
            pdf.cell(pdf.epw - 7, 5.2, _txt(cat_title), new_x="LMARGIN", new_y="NEXT")
            pdf.set_y(cy + 10)

        for item in items:
            rec = _extract_film_record(item)
            if pdf.get_y() > pdf.h - 30:
                pdf.add_page()

            card_x = pdf.l_margin
            card_y = pdf.get_y()
            inner_x = card_x + 4
            inner_w = pdf.epw - 7

            # Estimate line count by rendering text onto warm paper fill with border after
            pdf.set_xy(inner_x, card_y + 2.5)
            pdf.set_text_color(*rgb_text)
            pdf.set_font(font_family, "B", 10.5)
            pdf.multi_cell(inner_w, 5.2, _txt(rec["titolo"]))

            if rec["voto"]:
                pdf.set_x(inner_x)
                pdf.set_text_color(*rgb_primary)
                pdf.set_font(font_family, "B", 9)
                pdf.multi_cell(inner_w, 4.4, _txt(rec["voto"]))

            dur_txt = f"{rec['durata']}'" if rec["durata"] else ""
            meta_parts = [p for p in (rec["titolo_orig"], rec["anno"], rec["paese"], rec["colore"], dur_txt) if p]
            if meta_parts:
                pdf.set_x(inner_x)
                pdf.set_text_color(*rgb_muted)
                pdf.set_font(font_family, "", 8.6)
                pdf.multi_cell(inner_w, 4.4, _txt(" · ".join(meta_parts)))

            pdf_fields: list[tuple[str, str]] = [
                ("regia", "Regia"),
                ("cast", "Cast"),
                ("recensione", "Recensione / Trama"),
            ]
            if mode == "single":
                pdf_fields.append(("critica_wikipedia", "Critica Wikipedia"))
            for key, label in pdf_fields:
                val = rec.get(key, "")
                if val:
                    pdf.set_x(inner_x)
                    pdf.set_text_color(30, 41, 59)
                    pdf.set_font(font_family, "", 8.8)
                    pdf.multi_cell(inner_w, 4.5, _txt(f"{label}: {val}"))

            card_bottom = pdf.get_y() + 2.5
            # Draw subtle border and left accent stripe only when card stayed on same page
            if card_bottom > card_y:
                pdf.set_draw_color(*rgb_border)
                pdf.rect(card_x, card_y, pdf.epw, card_bottom - card_y, style="D")
                pdf.set_fill_color(*cat_rgb)
                pdf.rect(card_x, card_y, 1.8, card_bottom - card_y, style="F")
            pdf.set_y(card_bottom + 2.6)

    out = pdf.output()
    return bytes(out) if isinstance(out, (bytes, bytearray)) else str(out).encode("latin-1")


def _docx_set_cell_shading(cell: Any, hex_fill: str) -> None:
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_fill}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _docx_set_cell_borders(cell: Any, left_hex: str, border_hex: str = HEX_BORDER, left_sz: str = "24") -> None:
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    tc_borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{border_hex}"/>'
        f'<w:left w:val="single" w:sz="{left_sz}" w:space="0" w:color="{left_hex}"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="0" w:color="{border_hex}"/>'
        f'<w:right w:val="single" w:sz="4" w:space="0" w:color="{border_hex}"/>'
        f"</w:tcBorders>"
    )
    cell._tc.get_or_add_tcPr().append(tc_borders)


def _docx_set_cell_margins(cell: Any, top: int = 90, bottom: int = 90, left: int = 140, right: int = 130) -> None:
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    tc_mar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f"</w:tcMar>"
    )
    cell._tc.get_or_add_tcPr().append(tc_mar)


def _docx_add_bottom_center_watermark(section: Any, wm_bytes: bytes, wm_aspect: float, width_inches: float = 3.8) -> None:
    """Attach a bottom-centered behind-text watermark image to a Word section footer."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    from docx.shared import Inches

    footer = section.footer
    footer.is_linked_to_previous = False
    p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    p.paragraph_format.space_before = 0
    p.paragraph_format.space_after = 0

    run = p.add_run()
    width_emu = int(Inches(width_inches))
    height_emu = int(width_emu * wm_aspect)
    shape = run.add_picture(io.BytesIO(wm_bytes), width=Inches(width_inches))
    inline = shape._inline
    graphic_xml = inline.find("{http://schemas.openxmlformats.org/drawingml/2006/main}graphic")
    doc_pr = inline.find("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}docPr")
    doc_pr_id = doc_pr.get("id", "1") if doc_pr is not None else "1"
    doc_pr_name = doc_pr.get("name", "Watermark") if doc_pr is not None else "Watermark"
    if graphic_xml is None:
        return

    anchor_xml = (
        f'<wp:anchor {nsdecls("wp", "a", "pic", "r")} '
        'distT="0" distB="0" distL="0" distR="0" simplePos="0" '
        'relativeHeight="251658240" behindDoc="1" locked="0" layoutInCell="1" allowOverlap="1">'
        '<wp:simplePos x="0" y="0"/>'
        '<wp:positionH relativeFrom="page"><wp:align>center</wp:align></wp:positionH>'
        '<wp:positionV relativeFrom="page"><wp:align>bottom</wp:align></wp:positionV>'
        f'<wp:extent cx="{width_emu}" cy="{height_emu}"/>'
        '<wp:effectExtent l="0" t="0" r="0" b="0"/>'
        '<wp:wrapNone/>'
        f'<wp:docPr id="{doc_pr_id}" name="{doc_pr_name}"/>'
        '<wp:cNvGraphicFramePr/>'
        "</wp:anchor>"
    )
    anchor = parse_xml(anchor_xml)
    anchor.append(graphic_xml)
    inline.getparent().replace(inline, anchor)


def export_to_docx(
    mode: str,
    query: str = "",
    groups: list[dict[str, Any]] | None = None,
    film: dict[str, Any] | None = None,
    *,
    source: str = "",
    api_limit_note: str = "",
) -> bytes:
    """Generate a site-styled Word (.docx) document matching Il mestolo 2011 visual identity."""
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    heading, norm_groups = _normalize_export_payload(mode, query, groups, film)
    source_label = _source_label_for_payload(source, norm_groups, film)
    categories_summary = _build_categories_summary(norm_groups) if mode != "single" else ""

    rgb_primary = RGBColor(*_hex_to_rgb(HEX_PRIMARY))
    rgb_text = RGBColor(*_hex_to_rgb(HEX_TEXT))
    rgb_muted = RGBColor(*_hex_to_rgb(HEX_MUTED))

    wm_bytes, wm_aspect = _get_watermark_png_bytes(opacity=0.22)

    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.55)
        section.bottom_margin = Inches(0.55)
        section.left_margin = Inches(0.6)
        section.right_margin = Inches(0.6)
        if wm_bytes:
            _docx_add_bottom_center_watermark(section, wm_bytes, wm_aspect)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10)
    normal_style.font.color.rgb = rgb_text

    # Brand header matching the app (Amatic SC Bold, rosso mattone title + teal subtitle, no dark banner)
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    bp = doc.add_paragraph()
    bp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    bp.paragraph_format.space_before = Pt(2)
    bp.paragraph_format.space_after = Pt(0)
    r_brand = bp.add_run(BRAND_NAME)
    r_brand.bold = True
    r_brand.font.name = "Amatic SC"
    r_brand.font.size = Pt(28)
    r_brand.font.color.rgb = rgb_primary

    bp_sub = doc.add_paragraph()
    bp_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    bp_sub.paragraph_format.space_before = Pt(0)
    bp_sub.paragraph_format.space_after = Pt(6)
    r_sub = bp_sub.add_run(BRAND_SUBTITLE)
    r_sub.bold = True
    r_sub.font.name = "Amatic SC"
    r_sub.font.size = Pt(14)
    r_sub.font.color.rgb = RGBColor(*_hex_to_rgb(HEX_TEAL))

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(4)

    # Search summary box
    sum_tbl = doc.add_table(rows=1, cols=1)
    sum_tbl.autofit = True
    sc = sum_tbl.cell(0, 0)
    _docx_set_cell_shading(sc, HEX_PAPER)
    _docx_set_cell_borders(sc, HEX_TEAL, HEX_BORDER, left_sz="24")
    _docx_set_cell_margins(sc, top=90, bottom=90, left=150, right=150)
    sp = sc.paragraphs[0]
    sp.paragraph_format.space_after = Pt(2)
    r_q = sp.add_run(heading)
    r_q.bold = True
    r_q.font.size = Pt(12.5)
    r_q.font.color.rgb = rgb_text

    sp_meta = sc.add_paragraph()
    sp_meta.paragraph_format.space_after = Pt(0)
    r_src = sp_meta.add_run(f"Sorgente: {source_label}")
    r_src.font.size = Pt(9)
    r_src.font.color.rgb = rgb_muted
    if mode != "single" and categories_summary:
        sp_cat = sc.add_paragraph()
        sp_cat.paragraph_format.space_after = Pt(0)
        r_cs = sp_cat.add_run(f"Categorie: {categories_summary}")
        r_cs.font.size = Pt(9)
        r_cs.font.color.rgb = rgb_muted
    if api_limit_note:
        sp_note = sc.add_paragraph()
        sp_note.paragraph_format.space_after = Pt(0)
        r_note = sp_note.add_run(api_limit_note)
        r_note.italic = True
        r_note.font.size = Pt(8.5)
        r_note.font.color.rgb = rgb_primary

    gap = doc.add_paragraph()
    gap.paragraph_format.space_after = Pt(4)

    for g in norm_groups:
        items = g.get("items") or []
        cat_hex = str(g.get("color") or "").strip().lstrip("#").upper()
        if len(cat_hex) != 6:
            cat_hex = HEX_TEAL

        if mode != "single":
            cat_tbl = doc.add_table(rows=1, cols=1)
            cat_tbl.autofit = True
            cc = cat_tbl.cell(0, 0)
            _docx_set_cell_shading(cc, cat_hex)
            _docx_set_cell_borders(cc, cat_hex, cat_hex, left_sz="6")
            _docx_set_cell_margins(cc, top=65, bottom=65, left=140, right=140)
            cp = cc.paragraphs[0]
            cp.paragraph_format.space_after = Pt(0)
            rc = cp.add_run(f"{g.get('label', 'Risultati')} ({len(items)})")
            rc.bold = True
            rc.font.size = Pt(11)
            rc.font.color.rgb = RGBColor(255, 255, 255)
            cg = doc.add_paragraph()
            cg.paragraph_format.space_after = Pt(2)

        for item in items:
            rec = _extract_film_record(item)
            card_tbl = doc.add_table(rows=1, cols=1)
            card_tbl.autofit = True
            fc = card_tbl.cell(0, 0)
            _docx_set_cell_shading(fc, HEX_PAPER)
            _docx_set_cell_borders(fc, cat_hex, HEX_BORDER, left_sz="24")
            _docx_set_cell_margins(fc, top=80, bottom=80, left=150, right=140)

            tp = fc.paragraphs[0]
            tp.paragraph_format.space_after = Pt(2)
            rt = tp.add_run(rec["titolo"])
            rt.bold = True
            rt.font.size = Pt(11)
            rt.font.color.rgb = rgb_text
            if rec["voto"]:
                r_sep = tp.add_run("   ")
                r_sep.font.size = Pt(9)
                r_v = tp.add_run(rec["voto"])
                r_v.bold = True
                r_v.font.size = Pt(9.5)
                r_v.font.color.rgb = rgb_primary

            dur_txt = f"{rec['durata']}'" if rec["durata"] else ""
            meta_parts = [p for p in (rec["titolo_orig"], rec["anno"], rec["paese"], rec["colore"], dur_txt) if p]
            if meta_parts:
                mp = fc.add_paragraph()
                mp.paragraph_format.space_after = Pt(2)
                rm = mp.add_run(" · ".join(meta_parts))
                rm.font.size = Pt(9)
                rm.font.color.rgb = rgb_muted

            docx_fields: list[tuple[str, str]] = [
                ("regia", "Regia"),
                ("cast", "Cast"),
                ("recensione", "Recensione / Trama"),
            ]
            if mode == "single":
                docx_fields.append(("critica_wikipedia", "Critica Wikipedia"))
            for key, label in docx_fields:
                val = rec.get(key, "")
                if not val:
                    continue
                if key == "critica_wikipedia":
                    paras = [p.strip() for p in re.split(r"\n{2,}", val) if p.strip()]
                    for p_idx, para_txt in enumerate(paras):
                        fp = fc.add_paragraph()
                        fp.paragraph_format.space_after = Pt(2)
                        if p_idx == 0:
                            rl = fp.add_run(f"{label}: ")
                            rl.bold = True
                            rl.font.size = Pt(9.5)
                            rl.font.color.rgb = rgb_text
                        rv = fp.add_run(para_txt)
                        rv.font.size = Pt(9.5)
                        rv.font.color.rgb = RGBColor(30, 41, 59)
                    continue
                fp = fc.add_paragraph()
                fp.paragraph_format.space_after = Pt(2)
                rl = fp.add_run(f"{label}: ")
                rl.bold = True
                rl.font.size = Pt(9.5)
                rl.font.color.rgb = rgb_text
                rv = fp.add_run(val)
                rv.font.size = Pt(9.5)
                rv.font.color.rgb = RGBColor(30, 41, 59)

            sp_after = doc.add_paragraph()
            sp_after.paragraph_format.space_after = Pt(3)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def generate_export_bytes(
    fmt: str,
    mode: str,
    query: str = "",
    groups: list[dict[str, Any]] | None = None,
    film: dict[str, Any] | None = None,
    *,
    source: str = "",
    api_limit_note: str = "",
) -> tuple[bytes, str, str]:
    """Dispatch export generation by format ('xlsx', 'pdf', 'docx') and return (bytes, mime, filename)."""
    norm_fmt = (fmt or "").strip().lower()
    base = (
        _sanitize_filename(str((film or {}).get("titolo_it") or "scheda_film"), "scheda_film")
        if mode == "single"
        else _sanitize_filename(f"risultati_{query}" if query else "risultati_film", "risultati_film")
    )
    if norm_fmt == "xlsx":
        return (
            export_to_xlsx(mode, query=query, groups=groups, film=film, source=source, api_limit_note=api_limit_note),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            f"{base}.xlsx",
        )
    if norm_fmt == "pdf":
        return (
            export_to_pdf(mode, query=query, groups=groups, film=film, source=source, api_limit_note=api_limit_note),
            "application/pdf",
            f"{base}.pdf",
        )
    if norm_fmt == "docx":
        return (
            export_to_docx(mode, query=query, groups=groups, film=film, source=source, api_limit_note=api_limit_note),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            f"{base}.docx",
        )
    raise ValueError(f"Formato di esportazione non supportato: {fmt}")

"""Shared Excel (.xlsx), PDF (.pdf), and Word (.docx) exporters for film lists and single cards."""

from __future__ import annotations

import io
from pathlib import Path
import re
from typing import Any

EXPORT_COLUMNS: list[tuple[str, str]] = [
    ("titolo", "Titolo"),
    ("titolo_orig", "Titolo originale"),
    ("anno", "Anno"),
    ("paese", "Paese"),
    ("durata", "Durata"),
    ("colore", "Colore"),
    ("regia", "Regia"),
    ("voto", "Stelle / Voto"),
    ("cast", "Cast"),
    ("recensione", "Recensione / Trama"),
    ("sorgente", "Sorgente"),
]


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


def _extract_film_record(film: dict[str, Any]) -> dict[str, str]:
    src = str(film.get("source") or "local").lower()
    source_label = "TMDB" if src == "tmdb" else ("OMDb" if src == "omdb" else "Mereghetti 2011")
    dur = film.get("durata_min")
    return {
        "titolo": str(film.get("titolo_it") or "(Senza titolo)").strip(),
        "titolo_orig": str(film.get("titolo_orig") or "").strip(),
        "anno": str(film.get("anno") or "").strip(),
        "paese": str(film.get("paese") or "").strip(),
        "durata": f"{dur}'" if dur else "",
        "colore": str(film.get("colore") or "").strip(),
        "regia": str(film.get("regista") or "").strip(),
        "voto": _format_rating_text(film),
        "cast": str(film.get("cast") or "").strip(),
        "recensione": str(film.get("recensione") or "").strip(),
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
        return title, [{"label": "Scheda film", "total_count": 1, "items": [film]}]
    q = (query or "").strip()
    heading = f'Stai cercando: "{q}"' if q else "Risultati ricerca"
    return heading, list(groups or [])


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
) -> bytes:
    """Generate a formatted Excel (.xlsx) workbook for either a result list or a single film."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    heading, norm_groups = _normalize_export_payload(mode, query, groups, film)
    wb = Workbook()
    ws = wb.active
    ws.title = "Scheda film" if mode == "single" else "Risultati"

    title_font = Font(name="Calibri", size=14, bold=True, color="0F172A")
    cat_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    cat_fill = PatternFill(start_color="A13022", end_color="A13022", fill_type="solid")
    hdr_font = Font(name="Calibri", size=10, bold=True, color="0F172A")
    hdr_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    body_font = Font(name="Calibri", size=10, color="0F172A")
    wrap_top = Alignment(vertical="top", wrap_text=True)

    ws.cell(row=1, column=1, value=heading).font = title_font
    row_idx = 3

    if mode == "single" and norm_groups and norm_groups[0].get("items"):
        rec = _extract_film_record(norm_groups[0]["items"][0])
        ws.cell(row=row_idx, column=1, value="Campo").font = hdr_font
        ws.cell(row=row_idx, column=1).fill = hdr_fill
        ws.cell(row=row_idx, column=2, value="Valore").font = hdr_font
        ws.cell(row=row_idx, column=2).fill = hdr_fill
        row_idx += 1
        for key, label in EXPORT_COLUMNS:
            val = rec.get(key, "")
            if not val:
                continue
            c1 = ws.cell(row=row_idx, column=1, value=label)
            c2 = ws.cell(row=row_idx, column=2, value=val)
            c1.font = Font(name="Calibri", size=10, bold=True, color="0F172A")
            c2.font = body_font
            c1.alignment = wrap_top
            c2.alignment = wrap_top
            row_idx += 1
        ws.column_dimensions["A"].width = 24
        ws.column_dimensions["B"].width = 85
    else:
        col_widths = [28, 24, 8, 18, 10, 10, 24, 16, 36, 56, 16]
        for c_idx, w in enumerate(col_widths, start=1):
            col_letter = ws.cell(row=1, column=c_idx).column_letter
            ws.column_dimensions[col_letter].width = w

        for g in norm_groups:
            items = g.get("items") or []
            total = g.get("total_count") or len(items)
            cat_title = f"{g.get('label', 'Risultati')} ({total})"
            c_cat = ws.cell(row=row_idx, column=1, value=cat_title)
            c_cat.font = cat_font
            for c_idx in range(1, len(EXPORT_COLUMNS) + 1):
                ws.cell(row=row_idx, column=c_idx).fill = cat_fill
            row_idx += 1

            for c_idx, (_, col_label) in enumerate(EXPORT_COLUMNS, start=1):
                cell = ws.cell(row=row_idx, column=c_idx, value=col_label)
                cell.font = hdr_font
                cell.fill = hdr_fill
                cell.alignment = wrap_top
            row_idx += 1

            for item in items:
                rec = _extract_film_record(item)
                for c_idx, (key, _) in enumerate(EXPORT_COLUMNS, start=1):
                    cell = ws.cell(row=row_idx, column=c_idx, value=rec.get(key, ""))
                    cell.font = body_font
                    cell.alignment = wrap_top
                row_idx += 1
            row_idx += 1

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_to_pdf(
    mode: str,
    query: str = "",
    groups: list[dict[str, Any]] | None = None,
    film: dict[str, Any] | None = None,
) -> bytes:
    """Generate a clean black-on-white PDF (.pdf) for either a result list or a single film."""
    from fpdf import FPDF

    heading, norm_groups = _normalize_export_payload(mode, query, groups, film)
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()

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

    def _txt(s: str) -> str:
        return s if use_unicode else _pdf_safe_text(s)

    pdf.set_text_color(0, 0, 0)
    pdf.set_x(pdf.l_margin)
    pdf.set_font(font_family, "B", 14)
    pdf.multi_cell(pdf.epw, 7, _txt(heading))
    pdf.ln(3)

    for g in norm_groups:
        items = g.get("items") or []
        total = g.get("total_count") or len(items)
        if mode != "single":
            pdf.set_x(pdf.l_margin)
            pdf.set_font(font_family, "B", 12)
            pdf.multi_cell(pdf.epw, 6, _txt(f"{g.get('label', 'Risultati')} ({total})"))
            pdf.ln(2)

        for item in items:
            rec = _extract_film_record(item)
            pdf.set_x(pdf.l_margin)
            pdf.set_font(font_family, "B", 11)
            pdf.multi_cell(pdf.epw, 6, _txt(rec["titolo"]))

            meta_parts = [
                rec[k] for k in ("titolo_orig", "anno", "paese", "durata", "colore", "voto", "sorgente") if rec[k]
            ]
            if meta_parts:
                pdf.set_x(pdf.l_margin)
                pdf.set_font(font_family, "", 9.5)
                pdf.multi_cell(pdf.epw, 5, _txt(" | ".join(meta_parts)))

            for key, label in (("regia", "Regia"), ("cast", "Cast"), ("recensione", "Recensione / Trama")):
                val = rec.get(key, "")
                if val:
                    pdf.set_x(pdf.l_margin)
                    pdf.set_font(font_family, "", 9.5)
                    pdf.multi_cell(pdf.epw, 5, _txt(f"{label}: {val}"))
            pdf.ln(3)

    out = pdf.output()
    return bytes(out) if isinstance(out, (bytes, bytearray)) else str(out).encode("latin-1")


def export_to_docx(
    mode: str,
    query: str = "",
    groups: list[dict[str, Any]] | None = None,
    film: dict[str, Any] | None = None,
) -> bytes:
    """Generate a clean black-on-white Word (.docx) document for either a result list or a single film."""
    from docx import Document
    from docx.shared import Pt, RGBColor

    heading, norm_groups = _normalize_export_payload(mode, query, groups, film)
    doc = Document()
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10.5)
    normal_style.font.color.rgb = RGBColor(0, 0, 0)

    h = doc.add_heading(heading, level=1)
    for run in h.runs:
        run.font.color.rgb = RGBColor(0, 0, 0)

    for g in norm_groups:
        items = g.get("items") or []
        total = g.get("total_count") or len(items)
        if mode != "single":
            ch = doc.add_heading(f"{g.get('label', 'Risultati')} ({total})", level=2)
            for run in ch.runs:
                run.font.color.rgb = RGBColor(0, 0, 0)

        for item in items:
            rec = _extract_film_record(item)
            if mode != "single":
                fh = doc.add_heading(rec["titolo"], level=3)
                for run in fh.runs:
                    run.font.color.rgb = RGBColor(0, 0, 0)

            for key, label in EXPORT_COLUMNS:
                if mode != "single" and key == "titolo":
                    continue
                val = rec.get(key, "")
                if not val:
                    continue
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(3)
                r_lbl = p.add_run(f"{label}: ")
                r_lbl.bold = True
                r_lbl.font.color.rgb = RGBColor(0, 0, 0)
                r_val = p.add_run(val)
                r_val.font.color.rgb = RGBColor(0, 0, 0)

            if mode != "single":
                doc.add_paragraph("")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def generate_export_bytes(
    fmt: str,
    mode: str,
    query: str = "",
    groups: list[dict[str, Any]] | None = None,
    film: dict[str, Any] | None = None,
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
            export_to_xlsx(mode, query=query, groups=groups, film=film),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            f"{base}.xlsx",
        )
    if norm_fmt == "pdf":
        return (
            export_to_pdf(mode, query=query, groups=groups, film=film),
            "application/pdf",
            f"{base}.pdf",
        )
    if norm_fmt == "docx":
        return (
            export_to_docx(mode, query=query, groups=groups, film=film),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            f"{base}.docx",
        )
    raise ValueError(f"Formato di esportazione non supportato: {fmt}")

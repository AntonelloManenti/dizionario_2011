"""SQLite + FTS5 database layer with strict copy-once protection."""

from __future__ import annotations

import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from app.config import get_bundled_db_path, get_user_db_path

SEARCH_FIELDS = [
    ("titolo_it", "Trovato nel titolo", "#1d4ed8"),
    ("titolo_orig", "Trovato nel titolo originale", "#7c3aed"),
    ("regista", "Trovato nel regista", "#0f766e"),
    ("cast", "Trovato nel cast", "#b45309"),
    ("recensione", "Trovato nella recensione", "#be123c"),
    ("paese", "Trovato nel paese", "#4338ca"),
    ("anno", "Trovato nell'anno", "#0369a1"),
]

VALID_FIELD_NAMES = {f[0] for f in SEARCH_FIELDS}


def ensure_local_db(
    user_db_path: Path | None = None,
    bundled_db_path: Path | None = None,
) -> Path:
    """Copy bundled DB to writable user path ONLY if it does not already exist.

    NEVER overwrites an existing local database so user edits are always preserved.
    """
    target = user_db_path or get_user_db_path()
    if target.exists():
        return target

    source = bundled_db_path or get_bundled_db_path()
    if not source.is_file():
        raise FileNotFoundError(f"Database iniziale non trovato: {source}")

    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return target


def _connect(db_path: Path, *, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
    else:
        conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _build_common_filters(params_dict: dict[str, Any]) -> tuple[list[str], list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []

    def _str(key: str) -> str:
        val = params_dict.get(key)
        return str(val).strip() if val is not None else ""

    s_min = _str("stars_min")
    if s_min:
        clauses.append("f.stelle >= ?")
        params.append(float(s_min))

    s_max = _str("stars_max")
    if s_max:
        clauses.append("f.stelle <= ?")
        params.append(float(s_max))

    y_min = _str("year_min")
    if y_min.isdigit():
        clauses.append("f.anno >= ?")
        params.append(int(y_min))

    y_max = _str("year_max")
    if y_max.isdigit():
        clauses.append("f.anno <= ?")
        params.append(int(y_max))

    d_min = _str("dur_min")
    if d_min.isdigit():
        clauses.append("f.durata_min >= ?")
        params.append(int(d_min))

    d_max = _str("dur_max")
    if d_max.isdigit():
        clauses.append("f.durata_min <= ?")
        params.append(int(d_max))

    colore = _str("colore")
    if colore:
        clauses.append('LOWER(f."colore") LIKE ?')
        params.append(f"{colore.lower()}%")

    paese = _str("paese")
    if paese:
        clauses.append('f."paese" LIKE ?')
        params.append(f"%{paese}%")

    return clauses, params


def _fts_available(cur: sqlite3.Cursor) -> bool:
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='films_fts'")
    return cur.fetchone() is not None


def _build_fts_phrase(col_name: str, q: str) -> str | None:
    tokens = [t.strip() for t in q.split() if t.strip()]
    if not tokens:
        return None
    escaped_tokens = ['"' + t.replace('"', '""') + '"' for t in tokens]
    fts_col = '"cast"' if col_name == "cast" else col_name
    return f"{fts_col}:(" + " ".join(escaped_tokens) + ")"


def search_films(
    db_path: Path,
    query_params: dict[str, Any],
    *,
    readonly: bool = False,
) -> list[dict[str, Any]]:
    """Search films using FTS5 (when applicable) + LIKE fallback, grouped by field."""
    if not db_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {db_path}")

    q = str(query_params.get("q") or "").strip()
    show_all = str(query_params.get("show_all") or "").strip().lower() in ("1", "true", "yes")
    only_field = str(query_params.get("field") or "").strip()
    raw_fields = query_params.get("fields")
    if isinstance(raw_fields, list):
        allowed_fields = {f for f in raw_fields if f in VALID_FIELD_NAMES}
    elif isinstance(raw_fields, str) and raw_fields.strip():
        allowed_fields = {f.strip() for f in raw_fields.split(",") if f.strip() in VALID_FIELD_NAMES}
    else:
        allowed_fields = set(VALID_FIELD_NAMES)

    if not allowed_fields:
        allowed_fields = set(VALID_FIELD_NAMES)

    common_clauses, common_params = _build_common_filters(query_params)
    display_limit = 60
    conn = _connect(db_path, readonly=readonly)
    try:
        cur = conn.cursor()
        groups: list[dict[str, Any]] = []

        if not q:
            where_sql = (" WHERE " + " AND ".join(common_clauses)) if common_clauses else ""
            limit_clause = "" if show_all else f" LIMIT {display_limit + 1}"
            sql = f"SELECT f.* FROM films f{where_sql} ORDER BY f.titolo_it COLLATE NOCASE ASC{limit_clause}"
            cur.execute(sql, common_params)
            rows = [dict(r) for r in cur.fetchall()]
            truncated = (not show_all) and (len(rows) > display_limit)
            if truncated:
                rows = rows[:display_limit]
                cur.execute(f"SELECT COUNT(*) FROM films f{where_sql}", common_params)
                total_count = int(cur.fetchone()[0])
            else:
                total_count = len(rows)
            if rows:
                groups.append({
                    "field": "all",
                    "label": "Risultati",
                    "color": "#2563eb",
                    "items": rows,
                    "limit": display_limit,
                    "total_count": total_count,
                    "truncated": truncated,
                })
            return groups

        has_fts = _fts_available(cur)
        like = f"%{q}%"

        for col_name, label, color in SEARCH_FIELDS:
            if col_name not in allowed_fields:
                continue
            if only_field and col_name != only_field:
                continue

            rows: list[dict[str, Any]] = []
            truncated = False
            total_count = 0
            limit_clause = "" if show_all else f" LIMIT {display_limit + 1}"
            # Use FTS5 for multi-word / word queries when available, with LIKE fallback for substrings
            use_fts = has_fts and col_name != "anno" and len(q) >= 3
            if use_fts:
                fts_expr = _build_fts_phrase(col_name, q)
                if fts_expr:
                    clauses = list(common_clauses)
                    params = [fts_expr] + list(common_params)
                    where_extra = (" AND " + " AND ".join(clauses)) if clauses else ""
                    from_where = (
                        "FROM films f "
                        "JOIN films_fts ON f.id = films_fts.rowid "
                        f"WHERE films_fts MATCH ?{where_extra}"
                    )
                    sql = f"SELECT f.* {from_where} ORDER BY f.titolo_it COLLATE NOCASE ASC{limit_clause}"
                    try:
                        cur.execute(sql, params)
                        rows = [dict(r) for r in cur.fetchall()]
                        if (not show_all) and len(rows) > display_limit:
                            truncated = True
                            rows = rows[:display_limit]
                            cur.execute(f"SELECT COUNT(*) {from_where}", params)
                            total_count = int(cur.fetchone()[0])
                        else:
                            total_count = len(rows)
                    except sqlite3.OperationalError:
                        rows = []

            if not rows:
                clauses = list(common_clauses)
                params = list(common_params)
                if col_name == "anno":
                    clauses.append('CAST(f."anno" AS TEXT) LIKE ?')
                else:
                    clauses.append(f'f."{col_name}" LIKE ?')
                params.append(like)
                from_where = "FROM films f WHERE " + " AND ".join(clauses)
                sql = f"SELECT f.* {from_where} ORDER BY f.titolo_it COLLATE NOCASE ASC{limit_clause}"
                cur.execute(sql, params)
                rows = [dict(r) for r in cur.fetchall()]
                if (not show_all) and len(rows) > display_limit:
                    truncated = True
                    rows = rows[:display_limit]
                    cur.execute(f"SELECT COUNT(*) {from_where}", params)
                    total_count = int(cur.fetchone()[0])
                else:
                    total_count = len(rows)

            if rows:
                groups.append({
                    "field": col_name,
                    "label": label,
                    "color": color,
                    "items": rows,
                    "limit": display_limit,
                    "total_count": total_count,
                    "truncated": truncated,
                })

        return groups
    finally:
        conn.close()


def get_film_by_id(db_path: Path, film_id: int) -> dict[str, Any] | None:
    """Fetch a single film record by primary key."""
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM films WHERE id = ?", (int(film_id),))
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def update_film(
    db_path: Path,
    data: dict[str, Any],
    *,
    mark_edited: bool = True,
    verificato: int | None = None,
    verificato_fonte: str | None = None,
) -> dict[str, Any]:
    """Update a film record, optionally setting editato/verificato flags, and sync FTS5."""
    film_id = data.get("id")
    if not film_id:
        raise ValueError("ID film mancante.")

    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM films WHERE id = ?", (int(film_id),))
        existing = cur.fetchone()
        if not existing:
            raise ValueError(f"Film ID {film_id} non trovato.")

        new_editato = 1 if mark_edited else int(existing["editato"] or 0)
        new_verificato = int(verificato) if verificato is not None else int(existing["verificato"] or 0)
        new_fonte = verificato_fonte if verificato_fonte is not None else existing["verificato_fonte"]

        cur.execute(
            """
            UPDATE films
            SET titolo_it = ?,
                titolo_orig = ?,
                stelle = ?,
                anno = ?,
                durata_min = ?,
                colore = ?,
                paese = ?,
                regista = ?,
                "cast" = ?,
                recensione = ?,
                editato = ?,
                verificato = ?,
                verificato_fonte = ?
            WHERE id = ?
            """,
            (
                data.get("titolo_it", existing["titolo_it"]),
                data.get("titolo_orig", existing["titolo_orig"]),
                data["stelle"] if "stelle" in data else existing["stelle"],
                data["anno"] if "anno" in data else existing["anno"],
                data["durata_min"] if "durata_min" in data else existing["durata_min"],
                data.get("colore", existing["colore"]),
                data.get("paese", existing["paese"]),
                data.get("regista", existing["regista"]),
                data.get("cast", existing["cast"]),
                data.get("recensione", existing["recensione"]),
                new_editato,
                new_verificato,
                new_fonte,
                int(film_id),
            ),
        )

        if _fts_available(cur):
            cur.execute("INSERT INTO films_fts(films_fts) VALUES('rebuild')")

        conn.commit()
        cur.execute("SELECT * FROM films WHERE id = ?", (int(film_id),))
        return dict(cur.fetchone())
    finally:
        conn.close()


def mark_film_verified(db_path: Path, film_id: int, fonte: str) -> dict[str, Any]:
    """Set verificato=1 and verificato_fonte without touching any content or stelle."""
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE films SET verificato = 1, verificato_fonte = ? WHERE id = ?",
            (fonte, int(film_id)),
        )
        conn.commit()
        cur.execute("SELECT * FROM films WHERE id = ?", (int(film_id),))
        row = cur.fetchone()
        if not row:
            raise ValueError(f"Film ID {film_id} non trovato.")
        return dict(row)
    finally:
        conn.close()


_AI_STOPWORDS = {
    "qual", "quale", "quali", "che", "chi", "come", "cosa", "dove", "quando", "perche", "perché",
    "è", "e", "o", "ed", "od", "sono", "ha", "hanno", "sia", "stato", "stata",
    "il", "lo", "la", "i", "gli", "le", "un", "uno", "una",
    "di", "a", "da", "in", "con", "su", "per", "tra", "fra",
    "al", "allo", "alla", "ai", "agli", "alle", "del", "dello", "della", "dei", "degli", "delle",
    "nel", "nello", "nella", "nei", "negli", "nelle", "sul", "sullo", "sulla", "sui", "sugli", "sulle",
    "film", "recensione", "recensioni", "scheda", "schede", "voto", "voti", "stelle", "stella",
    "migliore", "migliori", "peggiore", "peggiori", "bello", "bella", "belli", "belle", "brutto", "brutti",
    "alto", "alta", "alti", "alte", "basso", "bassa", "bassi", "basse", "massimo", "minimo",
    "toni", "tono", "stile", "entusiastici", "entusiastico", "entusiasta", "elogio", "elogi",
    "più", "meno", "molto", "molti", "molte", "poco", "pochi", "tutti", "tutte", "tutto",
    "confronta", "confronto", "tra", "due", "determinato", "periodo", "regista", "registi",
    "attore", "attori", "attrice", "attrici", "titolo", "titoli", "anno", "anni", "decennio",
    "dimmi", "trova", "cerca", "elenca", "mostra", "parlami", "secondo", "mereghetti",
    "ordine", "cronologico", "cronologica", "vecchio", "vecchi", "recente", "recenti",
    "ultimi", "ultimo", "primo", "primi", "filmografia", "elenco", "lista",
    "completa", "completo", "dall", "dal", "fino", "senza", "anche", "solo", "commento",
}

_PRAISE_TERMS = (
    "capolavoro",
    "straordinario",
    "sublime",
    "magistrale",
    "perfetto",
    "indimenticabile",
    "folgorante",
    "irresistibile",
)


def _truncate_clean(text: str | None, max_chars: int) -> str:
    s = (text or "").strip()
    if len(s) <= max_chars:
        return s
    cut = s[:max_chars].rsplit(" ", 1)[0].strip()
    return (cut or s[:max_chars]) + "…"


def _extract_ai_query_plan(question: str) -> dict[str, Any]:
    q_low = (question or "").lower()

    # Sort direction
    sort_dir = "DESC"
    if any(k in q_low for k in ("peggior", "più brutt", "più bass", "stroncatur", "deludent", "mediocr")):
        sort_dir = "ASC"

    # Praise / enthusiastic tone intent
    praise_intent = any(
        k in q_low for k in ("toni", "entusiast", "elog", "lode", "esaltant", "appassionat", "capolavor")
    )

    # List / chronological intent
    list_intent = any(
        k in q_low
        for k in (
            "ordine cronologico",
            "dal più vecchio",
            "dal piu vecchio",
            "dal più recente",
            "dal piu recente",
            "ultimi film",
            "filmografia",
            "elenco",
            "lista",
            "tutti i film",
            "quali film",
        )
    )
    chrono_dir = "DESC" if any(k in q_low for k in ("dal più recente", "dal piu recente", "ultimi film", "più recenti")) else "ASC"
    wants_reviews = any(k in q_low for k in ("recension", "comment", "miglior", "peggior", "analisi", "critica"))

    # Years / decades
    year_min: int | None = None
    year_max: int | None = None
    dec_match = re.search(r"\banni\s*['’]?(\d{2})\b", q_low)
    if dec_match:
        dec = int(dec_match.group(1))
        base = 2000 + dec if dec < 20 else 1900 + dec
        year_min, year_max = base, base + 9
    else:
        years = [int(y) for y in re.findall(r"\b(18\d{2}|19\d{2}|20\d{2})\b", q_low)]
        if len(years) >= 2:
            year_min, year_max = min(years), max(years)
        elif len(years) == 1:
            year_min, year_max = years[0], years[0]

    # Tokenize meaningful keywords (preserving order)
    raw_tokens = re.findall(r"[a-zA-ZÀ-ÿ0-9']+", q_low)
    tokens = [t.strip("'") for t in raw_tokens if len(t.strip("'")) >= 2 and t.strip("'") not in _AI_STOPWORDS and not t.isdigit()]

    return {
        "sort_dir": sort_dir,
        "praise_intent": praise_intent,
        "list_intent": list_intent,
        "chrono_dir": chrono_dir,
        "wants_reviews": wants_reviews,
        "year_min": year_min,
        "year_max": year_max,
        "tokens": tokens,
    }


def _extract_comparison_entities(question: str, tokens: list[str]) -> list[dict[str, Any]]:
    """Extract distinct subjects (directors/actors/titles or decades) from comparison questions."""
    q_low = (question or "").lower()
    entities: list[dict[str, Any]] = []

    # 1. Check for multiple decades (e.g. "anni '70 e anni '80")
    decades = re.findall(r"\banni\s*['’]?(\d{2})\b", q_low)
    if len(decades) >= 2:
        seen_dec: set[int] = set()
        for d in decades:
            dec = int(d)
            base = 2000 + dec if dec < 20 else 1900 + dec
            if base not in seen_dec:
                seen_dec.add(base)
                entities.append({"label": f"anni '{d}", "phrase": "", "year_min": base, "year_max": base + 9})
        if len(entities) >= 2:
            return entities

    # 2. Check explicit comparison patterns: "confronta X con/e Y", "tra X e Y", "X vs Y", "X e Y"
    cleaned = re.sub(
        r"\b(confronta|confronto|differenza|differenze|tra|fra|i|gli|le|il|lo|la|film|voti|recensioni|di|del|della|dei|degli|delle|sul|sui|registi|regista|attori|attore|migliori|migliore|peggiori|peggiore)\b",
        " ",
        q_low,
    )
    parts = [p.strip(" ?.,;:!\"'") for p in re.split(r"\b(?:con|e|vs|versus|contro|o)\b", cleaned) if p.strip(" ?.,;:!\"'")]
    # Keep parts that contain at least one meaningful token
    meaningful_parts = []
    for p in parts:
        p_toks = [t for t in re.findall(r"[a-zA-ZÀ-ÿ0-9']+", p) if len(t) >= 2 and t not in _AI_STOPWORDS and not t.isdigit()]
        if p_toks:
            phrase = " ".join(p_toks)
            if phrase not in [m["phrase"] for m in meaningful_parts]:
                meaningful_parts.append({"label": phrase.title(), "phrase": phrase, "year_min": None, "year_max": None})

    if len(meaningful_parts) >= 2:
        return meaningful_parts[:4]

    return []


def _query_entity_stats_and_cards(
    cur: sqlite3.Cursor,
    *,
    phrase: str,
    year_min: int | None,
    year_max: int | None,
    order_clause: str,
    card_limit: int,
    review_chars: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Compute full SQL aggregate stats and fetch representative cards for a single entity."""
    clauses: list[str] = []
    params: list[Any] = []
    if year_min is not None:
        clauses.append("f.anno >= ?")
        params.append(year_min)
    if year_max is not None:
        clauses.append("f.anno <= ?")
        params.append(year_max)

    if phrase:
        like = f"%{phrase}%"
        clauses.append('(f.regista LIKE ? OR f."cast" LIKE ? OR f.titolo_it LIKE ? OR f.titolo_orig LIKE ?)')
        params.extend([like, like, like, like])

    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    cur.execute(
        f"""
        SELECT
            COUNT(*) AS total,
            ROUND(AVG(f.stelle), 2) AS avg_stars,
            MIN(f.stelle) AS min_stars,
            MAX(f.stelle) AS max_stars,
            SUM(CASE WHEN f.stelle >= 3.5 THEN 1 ELSE 0 END) AS high_rated_count,
            MIN(f.anno) AS year_min,
            MAX(f.anno) AS year_max
        FROM films f{where_sql}
        """,
        params,
    )
    stat_row = dict(cur.fetchone() or {})
    total = int(stat_row.get("total") or 0)

    # Fallback to recensione LIKE if metadata yielded 0 rows for a phrase
    if total == 0 and phrase:
        clauses = []
        params = []
        if year_min is not None:
            clauses.append("f.anno >= ?")
            params.append(year_min)
        if year_max is not None:
            clauses.append("f.anno <= ?")
            params.append(year_max)
        clauses.append("f.recensione LIKE ?")
        params.append(f"%{phrase}%")
        where_sql = " WHERE " + " AND ".join(clauses)
        cur.execute(
            f"""
            SELECT
                COUNT(*) AS total,
                ROUND(AVG(f.stelle), 2) AS avg_stars,
                MIN(f.stelle) AS min_stars,
                MAX(f.stelle) AS max_stars,
                SUM(CASE WHEN f.stelle >= 3.5 THEN 1 ELSE 0 END) AS high_rated_count,
                MIN(f.anno) AS year_min,
                MAX(f.anno) AS year_max
            FROM films f{where_sql}
            """,
            params,
        )
        stat_row = dict(cur.fetchone() or {})
        total = int(stat_row.get("total") or 0)

    stats = {
        "total": total,
        "avg_stars": stat_row.get("avg_stars"),
        "min_stars": stat_row.get("min_stars"),
        "max_stars": stat_row.get("max_stars"),
        "high_rated_count": int(stat_row.get("high_rated_count") or 0),
        "year_min": stat_row.get("year_min"),
        "year_max": stat_row.get("year_max"),
    }

    cards: list[dict[str, Any]] = []
    if total > 0 and card_limit > 0:
        cur.execute(
            f"""
            SELECT f.id, f.titolo_it, f.titolo_orig, f.stelle, f.anno, f.paese, f.colore,
                   f.durata_min, f.regista, f."cast", f.recensione
            FROM films f{where_sql}
            ORDER BY {order_clause}
            LIMIT ?
            """,
            params + [card_limit],
        )
        for r in cur.fetchall():
            d = dict(r)
            d["recensione"] = _truncate_clean(d.get("recensione"), review_chars)
            cards.append(d)

    return stats, cards


def retrieve_ai_rag_context(
    db_path: Path,
    query: str,
    limit: int = 10,
    review_chars: int = 450,
) -> dict[str, Any]:
    """Deterministic SQL/FTS5 RAG retrieval with multi-entity splitting and aggregate stats."""
    q = (query or "").strip()
    if not q or not db_path.is_file():
        return {"entities": [], "cards": [], "summary": "", "total_cards": 0}

    plan = _extract_ai_query_plan(q)
    order_clause = (
        f"CASE WHEN f.stelle IS NULL THEN 1 ELSE 0 END ASC, "
        f"f.stelle {plan['sort_dir']}, f.titolo_it COLLATE NOCASE ASC"
    )
    comp_entities = _extract_comparison_entities(q, plan["tokens"])

    conn = _connect(db_path)
    try:
        cur = conn.cursor()

        # Direct review length lookup (e.g. "recensione più lunga", "recensioni più lunghe", "recensione più corta")
        len_match = re.search(
            r"\brecension[ei]\s+pi[uù]\s+(lung[ah]e?|cort[ah]e?)\b", q, re.IGNORECASE
        )
        if len_match:
            is_short = len_match.group(1).lower().startswith("cort")
            dir_sql = "ASC" if is_short else "DESC"
            num_m = re.search(r"\b(\d{1,2})\b", q)
            if num_m:
                top_n = max(1, min(20, int(num_m.group(1))))
            elif re.search(r"\brecensioni\b", q, re.IGNORECASE):
                top_n = 5
            else:
                top_n = 1
            cur.execute(
                f"""
                SELECT f.id, f.titolo_it, f.titolo_orig, f.stelle, f.anno, f.paese, f.colore,
                       f.durata_min, f.regista, f."cast",
                       LENGTH(f.recensione) AS lunghezza_caratteri, f.recensione
                FROM films f
                WHERE f.recensione IS NOT NULL AND f.recensione != ''
                ORDER BY LENGTH(f.recensione) {dir_sql}
                LIMIT ?
                """,
                (top_n,),
            )
            len_cards = []
            for r in cur.fetchall():
                d = dict(r)
                if top_n > 1:
                    d["recensione"] = _truncate_clean(d.get("recensione"), review_chars)
                len_cards.append(d)
            label_adj = "corta" if is_short else "lunga"
            chars_info = f" ({len_cards[0]['lunghezza_caratteri']} caratteri)" if len_cards else ""
            return {
                "mode": "review_length",
                "entities": [],
                "cards": len_cards,
                "compact_list": [],
                "summary": f"Recensione più {label_adj}{chars_info}",
                "total_cards": len(len_cards),
            }

        # Direct ID lookup mode (e.g. "id8905", "id 8905", "#8905", "scheda 8905") -> full untruncated review
        id_match = re.search(r"(?:\bid\s*|#|scheda\s+)(\d{1,6})\b", q, re.IGNORECASE)
        if id_match:
            target_id = int(id_match.group(1))
            cur.execute(
                """
                SELECT f.id, f.titolo_it, f.titolo_orig, f.stelle, f.anno, f.paese, f.colore,
                       f.durata_min, f.regista, f."cast", f.recensione
                FROM films f
                WHERE f.id = ?
                """,
                (target_id,),
            )
            row = cur.fetchone()
            cards = [dict(row)] if row else []
            summary = f"Scheda ID {target_id}: {cards[0].get('titolo_it') or ''}" if cards else f"Scheda ID {target_id} non trovata"
            return {
                "mode": "id_lookup",
                "entities": [],
                "cards": cards,
                "compact_list": [],
                "summary": summary,
                "total_cards": len(cards),
            }

        # Multi-entity comparison mode: dedicated SQL stats + balanced cards per entity
        if len(comp_entities) >= 2:
            per_entity = max(3, limit // len(comp_entities))
            entities_out: list[dict[str, Any]] = []
            cards_by_id: dict[int, dict[str, Any]] = {}
            summary_parts: list[str] = []

            for ent in comp_entities:
                y_min = ent["year_min"] if ent["year_min"] is not None else plan["year_min"]
                y_max = ent["year_max"] if ent["year_max"] is not None else plan["year_max"]
                stats, ent_cards = _query_entity_stats_and_cards(
                    cur,
                    phrase=ent["phrase"],
                    year_min=y_min,
                    year_max=y_max,
                    order_clause=order_clause,
                    card_limit=per_entity,
                    review_chars=review_chars,
                )
                entities_out.append({"label": ent["label"], "stats": stats, "cards": ent_cards})
                summary_parts.append(f"{ent['label']} (tot. {stats['total']} film, {len(ent_cards)} schede)")
                for c in ent_cards:
                    cards_by_id.setdefault(int(c["id"]), c)

            flat_cards = list(cards_by_id.values())
            return {
                "mode": "comparison",
                "entities": entities_out,
                "cards": flat_cards,
                "compact_list": [],
                "summary": " + ".join(summary_parts),
                "total_cards": len(flat_cards),
            }

        # Lightweight List / Chronological mode (up to 100 rows, no long review text unless mixed)
        if plan["list_intent"] and plan["tokens"]:
            subject_phrase = " ".join(plan["tokens"])
            clauses = []
            params: list[Any] = []
            if plan["year_min"] is not None:
                clauses.append("f.anno >= ?")
                params.append(plan["year_min"])
            if plan["year_max"] is not None:
                clauses.append("f.anno <= ?")
                params.append(plan["year_max"])
            like = f"%{subject_phrase}%"
            clauses.append('(f.regista LIKE ? OR f."cast" LIKE ? OR f.titolo_it LIKE ? OR f.titolo_orig LIKE ?)')
            params.extend([like, like, like, like])
            where_sql = " WHERE " + " AND ".join(clauses)

            chrono_order = (
                f"CASE WHEN f.anno IS NULL THEN 1 ELSE 0 END ASC, "
                f"f.anno {plan['chrono_dir']}, f.titolo_it COLLATE NOCASE ASC"
            )
            cur.execute(
                f"""
                SELECT f.id, f.anno, f.titolo_it, f.titolo_orig, f.stelle, f.durata_min, f.paese, f.regista
                FROM films f{where_sql}
                ORDER BY {chrono_order}
                LIMIT 100
                """,
                params,
            )
            compact_list = [dict(r) for r in cur.fetchall()]

            mixed_cards: list[dict[str, Any]] = []
            if plan["wants_reviews"] and compact_list:
                cur.execute(
                    f"""
                    SELECT f.id, f.titolo_it, f.titolo_orig, f.stelle, f.anno, f.paese, f.colore,
                           f.durata_min, f.regista, f."cast", f.recensione
                    FROM films f{where_sql}
                    ORDER BY {order_clause}
                    LIMIT 4
                    """,
                    params,
                )
                for r in cur.fetchall():
                    d = dict(r)
                    d["recensione"] = _truncate_clean(d.get("recensione"), review_chars)
                    mixed_cards.append(d)

            order_label = "dal più recente" if plan["chrono_dir"] == "DESC" else "in ordine cronologico"
            return {
                "mode": "mixed_list" if mixed_cards else "list",
                "entities": [],
                "cards": mixed_cards,
                "compact_list": compact_list,
                "summary": f"Modalità elenco: {len(compact_list)} film per '{subject_phrase.title()}' {order_label}",
                "total_cards": len(compact_list),
            }

        # Single-subject / general query mode
        has_fts = _fts_available(cur)
        base_filters: list[str] = []
        base_params: list[Any] = []
        if plan["year_min"] is not None:
            base_filters.append("f.anno >= ?")
            base_params.append(plan["year_min"])
        if plan["year_max"] is not None:
            base_filters.append("f.anno <= ?")
            base_params.append(plan["year_max"])

        rows_by_id: dict[int, dict[str, Any]] = {}

        def _collect(rows: list[sqlite3.Row]) -> None:
            for r in rows:
                d = dict(r)
                fid = int(d["id"])
                if fid not in rows_by_id and len(rows_by_id) < limit:
                    d["recensione"] = _truncate_clean(d.get("recensione"), review_chars)
                    rows_by_id[fid] = d

        if plan["praise_intent"] and not plan["tokens"]:
            clauses = list(base_filters) + ["f.stelle >= 3.5"]
            params = list(base_params)
            if has_fts:
                fts_or = " OR ".join(f'recensione:"{w}"' for w in _PRAISE_TERMS)
                sql = (
                    "SELECT f.id, f.titolo_it, f.titolo_orig, f.stelle, f.anno, f.paese, f.colore, f.durata_min, f.regista, f.\"cast\", f.recensione "
                    "FROM films f JOIN films_fts ON f.id = films_fts.rowid "
                    f"WHERE films_fts MATCH ? AND {' AND '.join(clauses)} "
                    f"ORDER BY {order_clause} LIMIT ?"
                )
                cur.execute(sql, [fts_or] + params + [limit])
                _collect(cur.fetchall())
            if len(rows_by_id) < limit:
                like_or = " OR ".join('f.recensione LIKE ?' for _ in _PRAISE_TERMS)
                like_params = [f"%{w}%" for w in _PRAISE_TERMS]
                sql = (
                    "SELECT f.id, f.titolo_it, f.titolo_orig, f.stelle, f.anno, f.paese, f.colore, f.durata_min, f.regista, f.\"cast\", f.recensione "
                    f"FROM films f WHERE ({like_or}) AND {' AND '.join(clauses)} "
                    f"ORDER BY {order_clause} LIMIT ?"
                )
                cur.execute(sql, like_params + params + [limit])
                _collect(cur.fetchall())

        tokens: list[str] = plan["tokens"]
        search_phrases: list[str] = []
        if len(tokens) >= 2:
            search_phrases.append(" ".join(tokens))
            for i in range(len(tokens) - 1):
                p2 = f"{tokens[i]} {tokens[i + 1]}"
                if p2 not in search_phrases:
                    search_phrases.append(p2)
        for t in tokens:
            if t not in search_phrases:
                search_phrases.append(t)

        entities_out = []
        if search_phrases:
            stats, _ = _query_entity_stats_and_cards(
                cur,
                phrase=search_phrases[0],
                year_min=plan["year_min"],
                year_max=plan["year_max"],
                order_clause=order_clause,
                card_limit=0,
                review_chars=review_chars,
            )
            if stats["total"] > 0:
                entities_out.append({"label": search_phrases[0].title(), "stats": stats, "cards": []})

        for phrase in search_phrases:
            if len(rows_by_id) >= limit:
                break
            where_extra = (" AND " + " AND ".join(base_filters)) if base_filters else ""
            if has_fts and len(phrase) >= 3:
                fts_tokens = " ".join('"' + p.replace('"', '""') + '"' for p in phrase.split())
                sql = (
                    "SELECT f.id, f.titolo_it, f.titolo_orig, f.stelle, f.anno, f.paese, f.colore, f.durata_min, f.regista, f.\"cast\", f.recensione "
                    "FROM films f JOIN films_fts ON f.id = films_fts.rowid "
                    f"WHERE films_fts MATCH ?{where_extra} "
                    f"ORDER BY {order_clause} LIMIT ?"
                )
                try:
                    cur.execute(sql, [fts_tokens] + base_params + [limit])
                    _collect(cur.fetchall())
                except sqlite3.OperationalError:
                    pass

            if len(rows_by_id) < limit:
                like = f"%{phrase}%"
                sql = (
                    "SELECT f.id, f.titolo_it, f.titolo_orig, f.stelle, f.anno, f.paese, f.colore, f.durata_min, f.regista, f.\"cast\", f.recensione "
                    "FROM films f "
                    f"WHERE (f.titolo_it LIKE ? OR f.titolo_orig LIKE ? OR f.regista LIKE ? OR f.\"cast\" LIKE ? OR f.recensione LIKE ?){where_extra} "
                    f"ORDER BY {order_clause} LIMIT ?"
                )
                cur.execute(sql, [like, like, like, like, like] + base_params + [limit])
                _collect(cur.fetchall())

        if not rows_by_id and base_filters:
            sql = (
                "SELECT f.id, f.titolo_it, f.titolo_orig, f.stelle, f.anno, f.paese, f.colore, f.durata_min, f.regista, f.\"cast\", f.recensione "
                f"FROM films f WHERE {' AND '.join(base_filters)} "
                f"ORDER BY {order_clause} LIMIT ?"
            )
            cur.execute(sql, base_params + [limit])
            _collect(cur.fetchall())

        flat_cards = list(rows_by_id.values())[:limit]
        summary = (
            f"{entities_out[0]['label']} (tot. {entities_out[0]['stats']['total']} film, {len(flat_cards)} schede)"
            if entities_out
            else ""
        )
        return {
            "mode": "standard",
            "entities": entities_out,
            "cards": flat_cards,
            "compact_list": [],
            "summary": summary,
            "total_cards": len(flat_cards),
        }
    finally:
        conn.close()


def search_for_ai_context(
    db_path: Path,
    query: str,
    limit: int = 10,
    review_chars: int = 450,
) -> list[dict[str, Any]]:
    """Backward-compatible wrapper returning flat list of retrieved film cards."""
    return retrieve_ai_rag_context(db_path, query, limit=limit, review_chars=review_chars)["cards"]


_FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|ATTACH|DETACH|PRAGMA|VACUUM|CREATE|REPLACE|REINDEX|TRIGGER|SAVEPOINT|RELEASE|BEGIN|COMMIT|ROLLBACK)\b",
    re.IGNORECASE,
)


def validate_readonly_sql(raw_sql: str) -> str:
    """Validate and normalize an AI-generated SQLite query for strict read-only execution."""
    cleaned = (raw_sql or "").strip()
    fence = re.search(r"```(?:sql)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()

    # Strip trailing single semicolon
    cleaned = cleaned.rstrip("; \t\r\n")
    if not cleaned:
        raise ValueError("Query SQL vuota.")

    if ";" in cleaned:
        raise ValueError("Query multiple non consentite.")

    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        raise ValueError("Sono consentite solo query di lettura SELECT o WITH.")

    forbidden = _FORBIDDEN_SQL_RE.search(cleaned)
    if forbidden:
        raise ValueError(f"Parola chiave non consentita in sola lettura: {forbidden.group(1).upper()}")

    if not re.search(r"\bLIMIT\s+\d+\b", cleaned, re.IGNORECASE):
        cleaned = f"{cleaned} LIMIT 100"

    return cleaned


def get_schema_for_text_to_sql(db_path: Path, *, compact: bool = False) -> str:
    """Return exact SQLite CREATE TABLE statements (max 2-3 tables) for Text-to-SQL."""
    schema_lines: list[str] = []
    if db_path.is_file():
        conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT name, sql FROM sqlite_master "
                "WHERE type='table' AND name IN ('films', 'films_fts') AND sql IS NOT NULL "
                "ORDER BY CASE name WHEN 'films' THEN 0 ELSE 1 END"
            )
            for row in cur.fetchall():
                schema_lines.append(f"{row['sql'].strip()};")

            if not compact:
                cur.execute(
                    'SELECT id, titolo_it, stelle, titolo_orig, paese, anno, colore, durata_min, regista, "cast", recensione '
                    "FROM films WHERE titolo_it IS NOT NULL AND regista IS NOT NULL LIMIT 2"
                )
                samples = []
                for r in cur.fetchall():
                    d = dict(r)
                    d["recensione"] = _truncate_clean(d.get("recensione"), 120)
                    samples.append(d)
                if samples:
                    import json

                    schema_lines.append("Esempi di righe:\n" + json.dumps(samples, ensure_ascii=False))
        finally:
            conn.close()

    if not schema_lines:
        schema_lines = [
            "CREATE TABLE films (id INTEGER PRIMARY KEY, titolo_it TEXT, stelle REAL, titolo_orig TEXT, "
            'paese TEXT, anno INTEGER, colore TEXT, durata_min INTEGER, regista TEXT, "cast" TEXT, '
            "recensione TEXT, editato INTEGER DEFAULT 0, verificato INTEGER DEFAULT 0, verificato_fonte TEXT);",
            "CREATE VIRTUAL TABLE films_fts USING fts5(titolo_it, titolo_orig, regista, \"cast\", recensione, paese, anno);",
        ]
    return "\n".join(schema_lines)


def execute_readonly_sql(
    db_path: Path,
    raw_sql: str,
    *,
    max_chars: int = 8000,
    review_chars: int = 400,
) -> dict[str, Any]:
    """Execute a validated SELECT/WITH query against SQLite opened strictly in read-only mode."""
    if not db_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {db_path}")

    safe_sql = validate_readonly_sql(raw_sql)
    conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.cursor()
        cur.execute(safe_sql)
        fetched = cur.fetchmany(100)
        columns = [desc[0] for desc in (cur.description or [])]

        is_single_row_lookup = len(fetched) == 1
        effective_rev_chars = max(review_chars, max_chars) if is_single_row_lookup else review_chars

        rows: list[dict[str, Any]] = []
        total_len = 0
        truncated = False
        for r in fetched:
            d = dict(r)
            if "recensione" in d and isinstance(d["recensione"], str):
                d["recensione"] = _truncate_clean(d["recensione"], effective_rev_chars)
            row_len = sum(len(str(v or "")) for v in d.values()) + 20
            if rows and total_len + row_len > max_chars:
                truncated = True
                break
            rows.append(d)
            total_len += row_len

        return {
            "sql": safe_sql,
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "truncated": truncated,
        }
    finally:
        conn.close()

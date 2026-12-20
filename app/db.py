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


def _connect(db_path: Path) -> sqlite3.Connection:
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


def search_films(db_path: Path, query_params: dict[str, Any]) -> list[dict[str, Any]]:
    """Search films using FTS5 (when applicable) + LIKE fallback, grouped by field."""
    if not db_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {db_path}")

    q = str(query_params.get("q") or "").strip()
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
    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        groups: list[dict[str, Any]] = []

        if not q:
            sql = "SELECT f.* FROM films f"
            if common_clauses:
                sql += " WHERE " + " AND ".join(common_clauses)
            sql += " ORDER BY f.titolo_it COLLATE NOCASE ASC LIMIT 500"
            cur.execute(sql, common_params)
            rows = [dict(r) for r in cur.fetchall()]
            if rows:
                groups.append({"field": "all", "label": "Risultati", "color": "#2563eb", "items": rows})
            return groups

        has_fts = _fts_available(cur)
        like = f"%{q}%"

        for col_name, label, color in SEARCH_FIELDS:
            if col_name not in allowed_fields:
                continue

            rows: list[dict[str, Any]] = []
            # Use FTS5 for multi-word / word queries when available, with LIKE fallback for substrings
            use_fts = has_fts and col_name != "anno" and len(q) >= 3
            if use_fts:
                fts_expr = _build_fts_phrase(col_name, q)
                if fts_expr:
                    clauses = list(common_clauses)
                    params = [fts_expr] + list(common_params)
                    where_extra = (" AND " + " AND ".join(clauses)) if clauses else ""
                    sql = (
                        "SELECT f.* FROM films f "
                        "JOIN films_fts ON f.id = films_fts.rowid "
                        f"WHERE films_fts MATCH ?{where_extra} "
                        "ORDER BY f.titolo_it COLLATE NOCASE ASC LIMIT 300"
                    )
                    try:
                        cur.execute(sql, params)
                        rows = [dict(r) for r in cur.fetchall()]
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
                sql = (
                    "SELECT f.* FROM films f "
                    "WHERE " + " AND ".join(clauses) + " "
                    "ORDER BY f.titolo_it COLLATE NOCASE ASC LIMIT 300"
                )
                cur.execute(sql, params)
                rows = [dict(r) for r in cur.fetchall()]

            if rows:
                groups.append({"field": col_name, "label": label, "color": color, "items": rows})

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
        "year_min": year_min,
        "year_max": year_max,
        "tokens": tokens,
    }


def search_for_ai_context(
    db_path: Path,
    query: str,
    limit: int = 10,
    review_chars: int = 450,
) -> list[dict[str, Any]]:
    """Deterministic SQL/FTS5 retrieval for lightweight AI RAG over mereghetti_full.db."""
    q = (query or "").strip()
    if not q or not db_path.is_file():
        return []

    plan = _extract_ai_query_plan(q)
    sort_sql = f"f.stelle {plan['sort_dir']} NULLS LAST, f.titolo_it COLLATE NOCASE ASC"
    # SQLite <3.30 compatibility: use CASE WHEN f.stelle IS NULL THEN 1 ELSE 0 END
    order_clause = f"CASE WHEN f.stelle IS NULL THEN 1 ELSE 0 END ASC, f.stelle {plan['sort_dir']}, f.titolo_it COLLATE NOCASE ASC"

    base_filters: list[str] = []
    base_params: list[Any] = []
    if plan["year_min"] is not None:
        base_filters.append("f.anno >= ?")
        base_params.append(plan["year_min"])
    if plan["year_max"] is not None:
        base_filters.append("f.anno <= ?")
        base_params.append(plan["year_max"])

    conn = _connect(db_path)
    try:
        cur = conn.cursor()
        has_fts = _fts_available(cur)
        rows_by_id: dict[int, dict[str, Any]] = {}

        def _collect(rows: list[sqlite3.Row]) -> None:
            for r in rows:
                d = dict(r)
                fid = int(d["id"])
                if fid not in rows_by_id and len(rows_by_id) < limit:
                    d["recensione"] = _truncate_clean(d.get("recensione"), review_chars)
                    rows_by_id[fid] = d

        # 1. Praise / enthusiastic tone query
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

        # 2. Entity / keyword search (bigrams first for names like "woody allen", then individual tokens)
        tokens: list[str] = plan["tokens"]
        search_phrases: list[str] = []
        if len(tokens) >= 2:
            for i in range(len(tokens) - 1):
                search_phrases.append(f"{tokens[i]} {tokens[i + 1]}")
        for t in tokens:
            if t not in search_phrases:
                search_phrases.append(t)

        # If multiple phrases/entities (e.g. comparing two directors), allocate balanced slices
        per_phrase_limit = limit if len(search_phrases) <= 1 else max(4, limit // min(len(search_phrases), 3))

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
                    cur.execute(sql, [fts_tokens] + base_params + [per_phrase_limit])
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
                cur.execute(sql, [like, like, like, like, like] + base_params + [per_phrase_limit])
                _collect(cur.fetchall())

        # 3. Year/decade-only fallback when no keywords were extracted
        if not rows_by_id and base_filters:
            sql = (
                "SELECT f.id, f.titolo_it, f.titolo_orig, f.stelle, f.anno, f.paese, f.colore, f.durata_min, f.regista, f.\"cast\", f.recensione "
                f"FROM films f WHERE {' AND '.join(base_filters)} "
                f"ORDER BY {order_clause} LIMIT ?"
            )
            cur.execute(sql, base_params + [limit])
            _collect(cur.fetchall())

        return list(rows_by_id.values())[:limit]
    finally:
        conn.close()

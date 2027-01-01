"""SQLite + FTS5 database layer with strict copy-once protection."""

from __future__ import annotations

import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any
import unicodedata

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


def _norm_person_name(raw: str | None) -> str:
    txt = str(raw or "").strip().lower()
    if not txt:
        return ""
    txt = unicodedata.normalize("NFKD", txt)
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    txt = re.sub(r"[^a-z0-9\s]", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def _strip_ocr_prose_from_director(raw: str) -> str:
    """Truncate OCR-bled review prose from a Mereghetti regista field while preserving initials."""
    txt = str(raw or "").strip()
    if not txt:
        return ""
    # Truncate at sentence break ('. ' or ': ') after a full word (>=3 chars) when prose follows
    m = re.search(r"(?<=[A-Za-zÀ-ÿ\]]{3})[.:]\s+(?=[A-ZÀ-Ÿ])", txt)
    if m and (len(txt) - m.start()) > 18:
        txt = txt[: m.start()].strip()
    # Safety cap for severely malformed OCR lines without punctuation
    if len(txt) > 140:
        txt = txt[:140].strip()
    return txt


def parse_director_names(raw: str | None) -> list[str]:
    """Extract clean individual director names from Mereghetti/TMDB strings."""
    cleaned = _strip_ocr_prose_from_director(str(raw or ""))
    if not cleaned:
        return []

    raw_parts: list[str] = []
    # Extract bracketed aliases/co-directors e.g. "Joel Coen [ed Ethan Coen]" or "Steno [Stefano Vanzina]"
    bracket_chunks = re.findall(r"\[([^\]]+)\]", cleaned)
    outside = re.sub(r"\[[^\]]*\]", " ", cleaned)
    raw_parts.append(outside)
    for chunk in bracket_chunks:
        c = re.sub(r"^\s*(?:ed|e)\s+", "", chunk.strip(), flags=re.IGNORECASE)
        if c:
            raw_parts.append(c)

    out: list[str] = []
    seen_norm: set[str] = set()

    def _add(name: str) -> None:
        n = re.sub(r"\s+", " ", name).strip(" ,;:/.-")
        if not n or len(n) < 3:
            return
        norm = _norm_person_name(n)
        if not norm or norm in seen_norm:
            return
        seen_norm.add(norm)
        out.append(n)

    for part in raw_parts:
        for seg in re.split(r"[,;/&]+", part):
            s = seg.strip()
            if not s:
                continue
            # Handle "Paolo e Vittorio Taviani" or "Joel Coen ed Ethan Coen"
            conj = re.split(r"\s+(?:ed|e)\s+", s, maxsplit=1, flags=re.IGNORECASE)
            if len(conj) == 2:
                left = conj[0].strip()
                right = conj[1].strip()
                left_words = left.split()
                right_words = right.split()
                if len(left_words) == 1 and len(right_words) >= 2:
                    shared_surname = " ".join(right_words[1:])
                    _add(f"{left} {shared_surname}")
                    _add(right)
                else:
                    _add(left)
                    _add(right)
            else:
                _add(s)
    return out


def _person_names_match(target_norm: str, cand_norm: str) -> bool:
    if not target_norm or not cand_norm:
        return False
    if target_norm == cand_norm:
        return True
    t_tokens = target_norm.split()
    c_tokens = cand_norm.split()
    if len(t_tokens) >= 2 and len(c_tokens) >= 2 and set(t_tokens) == set(c_tokens):
        return True
    return False


def find_films_by_directors(
    db_path: Path,
    director_names: list[str],
    *,
    readonly: bool = True,
) -> list[dict[str, Any]]:
    """Find local Mereghetti films strictly directed by any of `director_names` (read-only)."""
    if not db_path.is_file():
        return []

    parsed_targets: list[str] = []
    seen_t: set[str] = set()
    for raw in director_names or []:
        for name in parse_director_names(raw):
            norm = _norm_person_name(name)
            if norm and norm not in seen_t:
                seen_t.add(norm)
                parsed_targets.append(norm)
    if not parsed_targets:
        return []

    # Pre-filter SQLite by surname token (last token >= 3 chars) to keep query fast
    surname_clauses: list[str] = []
    surname_params: list[str] = []
    seen_surnames: set[str] = set()
    for norm in parsed_targets:
        toks = [t for t in norm.split() if len(t) >= 3]
        if not toks:
            continue
        surname = toks[-1]
        if surname in seen_surnames:
            continue
        seen_surnames.add(surname)
        surname_clauses.append("LOWER(regista) LIKE ?")
        surname_params.append(f"%{surname}%")

    if not surname_clauses:
        return []

    conn = _connect(db_path, readonly=readonly)
    try:
        cur = conn.cursor()
        sql = (
            "SELECT * FROM films WHERE regista IS NOT NULL AND TRIM(regista) != '' "
            f"AND ({' OR '.join(surname_clauses)})"
        )
        cur.execute(sql, surname_params)
        rows = [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()

    matched: list[dict[str, Any]] = []
    for row in rows:
        row_directors = [_norm_person_name(n) for n in parse_director_names(row.get("regista"))]
        if any(
            _person_names_match(target, cand)
            for target in parsed_targets
            for cand in row_directors
        ):
            matched.append(row)
    return matched

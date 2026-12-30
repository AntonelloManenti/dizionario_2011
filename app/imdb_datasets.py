"""IMDb Non-Commercial Datasets local sync, SQLite indexing, and fast offline lookup."""

from __future__ import annotations

import csv
import gzip
import json
import re
import sqlite3
import threading
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import get_ssl_context, get_user_data_dir

IMDB_BASICS_URL = "https://datasets.imdbws.com/title.basics.tsv.gz"
IMDB_RATINGS_URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"
IMDB_ATTRIBUTION = "Information courtesy of IMDb (https://www.imdb.com). Used with permission."
_ALLOWED_TYPES = ("movie", "tvMovie")


class ImdbSyncCancelledError(Exception):
    """Raised when an IMDb dataset sync is cancelled by the user."""


def get_imdb_cache_dir() -> Path:
    """Return the cross-platform cache directory for downloaded IMDb .tsv.gz files."""
    path = get_user_data_dir() / "cache" / "imdb"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_imdb_db_path() -> Path:
    """Return the separate SQLite database path for IMDb titles (keeps mereghetti_full.db untouched)."""
    return get_user_data_dir() / "imdb_titles.db"


def get_imdb_meta_path(cache_dir: Path | None = None) -> Path:
    """Return the metadata JSON path tracking last IMDb sync timestamp and count."""
    base = cache_dir if cache_dir is not None else get_imdb_cache_dir()
    return base / "meta.json"


def format_imdb_votes(votes: int | float | None) -> str:
    """Format IMDb vote count compactly (e.g. 120000 -> '120k', 1250000 -> '1.3M')."""
    if votes is None or votes == "":
        return ""
    try:
        n = int(votes)
    except (TypeError, ValueError):
        return ""
    if n < 0:
        return ""
    if n >= 1_000_000:
        val = n / 1_000_000
        return f"{val:.1f}M".replace(".0M", "M")
    if n >= 1_000:
        val = n / 1_000
        return f"{val:.0f}k" if val >= 10 else f"{val:.1f}k".replace(".0k", "k")
    return str(n)


def _norm_title(raw: str | None) -> str:
    """Normalize a film title for deterministic local matching."""
    txt = str(raw or "").strip().lower()
    if not txt:
        return ""
    txt = unicodedata.normalize("NFKD", txt)
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    txt = re.sub(r"[^a-z0-9]+", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def _parse_int(val: str | None) -> int | None:
    if not val or val == r"\N":
        return None
    try:
        return int(val)
    except ValueError:
        return None


def _parse_float(val: str | None) -> float | None:
    if not val or val == r"\N":
        return None
    try:
        return float(val)
    except ValueError:
        return None


def _create_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS imdb_titles (
            tconst TEXT PRIMARY KEY,
            title_type TEXT,
            primary_title TEXT,
            original_title TEXT,
            norm_primary TEXT,
            norm_original TEXT,
            start_year INTEGER,
            runtime_min INTEGER,
            genres TEXT,
            average_rating REAL,
            num_votes INTEGER
        )
        """
    )


def _create_indexes(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE INDEX IF NOT EXISTS idx_imdb_norm_primary ON imdb_titles (norm_primary)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_imdb_norm_original ON imdb_titles (norm_original)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_imdb_year ON imdb_titles (start_year)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_imdb_rating ON imdb_titles (average_rating)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_imdb_votes ON imdb_titles (num_votes)")


def _fetch_remote_headers(url: str, timeout: float = 15.0) -> dict[str, str]:
    """Send an HTTP HEAD request to inspect ETag, Last-Modified, and Content-Length."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "dizionario_2011/1.0"},
        method="HEAD",
    )
    with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
        return {
            "etag": str(resp.headers.get("ETag") or "").strip(),
            "last_modified": str(resp.headers.get("Last-Modified") or "").strip(),
            "content_length": str(resp.headers.get("Content-Length") or "").strip(),
        }


def _headers_match(remote: dict[str, str], saved: dict[str, str] | None) -> bool:
    """Return True if remote HTTP HEAD metadata matches the locally saved snapshot."""
    if not isinstance(remote, dict) or not isinstance(saved, dict):
        return False
    r_etag = str(remote.get("etag") or "").strip()
    s_etag = str(saved.get("etag") or "").strip()
    r_lm = str(remote.get("last_modified") or "").strip()
    s_lm = str(saved.get("last_modified") or "").strip()
    r_len = str(remote.get("content_length") or "").strip()
    s_len = str(saved.get("content_length") or "").strip()

    if not any((r_etag, r_lm, r_len)):
        return False
    if r_etag and s_etag:
        if r_etag != s_etag:
            return False
    elif r_etag or s_etag:
        return False
    if r_lm and s_lm:
        if r_lm != s_lm:
            return False
    elif r_lm or s_lm:
        return False
    if r_len and s_len:
        if r_len != s_len:
            return False
    elif r_len or s_len:
        return False
    return True


def get_imdb_status(
    db_path: Path | None = None,
    cache_dir: Path | None = None,
    *,
    stale_days: int = 30,
) -> dict[str, Any]:
    """Return local IMDb dataset availability, title count, last sync timestamp, summary, and staleness."""
    target_db = db_path if db_path is not None else get_imdb_db_path()
    meta_path = get_imdb_meta_path(cache_dir)
    last_updated = ""
    count = 0
    last_summary: dict[str, Any] = {}
    remote_headers: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            last_updated = str(meta.get("last_updated") or "")
            count = int(meta.get("count") or 0)
            if isinstance(meta.get("last_summary"), dict):
                last_summary = dict(meta["last_summary"])
            if isinstance(meta.get("remote_headers"), dict):
                remote_headers = dict(meta["remote_headers"])
        except (OSError, json.JSONDecodeError, ValueError):
            pass

    available = target_db.is_file()
    size_mb = 0.0
    if available:
        try:
            size_mb = round(target_db.stat().st_size / (1024 * 1024), 1)
        except OSError:
            pass
        if count == 0:
            try:
                conn = sqlite3.connect(f"file:{target_db.as_posix()}?mode=ro", uri=True)
                row = conn.execute("SELECT COUNT(*) FROM imdb_titles").fetchone()
                count = int(row[0]) if row else 0
                conn.close()
            except sqlite3.Error:
                available = False
                count = 0

    age_days: int | None = None
    is_stale = False
    if available and last_updated:
        try:
            dt = datetime.fromisoformat(last_updated.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            delta = datetime.now(timezone.utc) - dt
            age_days = max(0, delta.days)
            is_stale = age_days > int(stale_days)
        except ValueError:
            age_days = None
            is_stale = False

    return {
        "available": available,
        "db_path": str(target_db),
        "count": count,
        "last_updated": last_updated,
        "last_summary": last_summary,
        "remote_headers": remote_headers,
        "age_days": age_days,
        "stale": is_stale,
        "stale_threshold_days": int(stale_days),
        "size_mb": size_mb,
        "attribution": IMDB_ATTRIBUTION,
    }


def _download_file(
    url: str,
    dest: Path,
    *,
    label: str,
    progress_cb: Any = None,
    cancel_event: threading.Event | None = None,
    timeout: float = 60.0,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "dizionario_2011/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp, open(tmp, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise ImdbSyncCancelledError("Aggiornamento IMDb interrotto dall'utente.")
                chunk = resp.read(512 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress_cb is not None:
                    pct = int((done / total) * 100) if total > 0 else None
                    mb_done = done / (1024 * 1024)
                    mb_tot = total / (1024 * 1024) if total > 0 else 0.0
                    msg = (
                        f"Download {label}: {pct}% ({mb_done:.1f} / {mb_tot:.1f} MB)"
                        if total > 0
                        else f"Download {label}: {mb_done:.1f} MB"
                    )
                    progress_cb(msg, pct)
        tmp.replace(dest)
        return dest
    except Exception:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def _iter_imdb_basics_rows(
    basics_path: Path,
    ratings_map: dict[str, tuple[float | None, int | None]],
    cancel_event: threading.Event | None = None,
):
    """Yield normalized IMDb movie/tvMovie row tuples from title.basics.tsv.gz."""
    with gzip.open(basics_path, "rt", encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for idx, row in enumerate(reader):
            if cancel_event is not None and (idx & 0x3FFF) == 0 and cancel_event.is_set():
                raise ImdbSyncCancelledError("Importazione IMDb interrotta dall'utente.")
            ttype = (row.get("titleType") or "").strip()
            if ttype not in _ALLOWED_TYPES:
                continue
            tc = (row.get("tconst") or "").strip()
            if not tc:
                continue
            p_title = (row.get("primaryTitle") or "").strip()
            o_title = (row.get("originalTitle") or "").strip()
            if p_title == r"\N":
                p_title = ""
            if o_title == r"\N":
                o_title = ""
            year = _parse_int(row.get("startYear"))
            runtime = _parse_int(row.get("runtimeMinutes"))
            genres = (row.get("genres") or "").strip()
            if genres == r"\N":
                genres = ""
            avg_r, votes = ratings_map.get(tc, (None, None))
            yield (
                tc,
                ttype,
                p_title,
                o_title,
                _norm_title(p_title),
                _norm_title(o_title),
                year,
                runtime,
                genres,
                avg_r,
                votes,
            )


def _flush_incremental_batch(
    conn: sqlite3.Connection,
    batch: list[tuple[Any, ...]],
) -> tuple[int, int, int]:
    """Compare a batch of <=900 rows against existing SQLite rows; insert new, update changed, skip identical."""
    if not batch:
        return 0, 0, 0
    ids = [r[0] for r in batch]
    placeholders = ",".join("?" for _ in ids)
    existing_rows = conn.execute(
        "SELECT tconst, title_type, primary_title, original_title, norm_primary, norm_original, "
        "start_year, runtime_min, genres, average_rating, num_votes "
        f"FROM imdb_titles WHERE tconst IN ({placeholders})",
        ids,
    ).fetchall()
    existing_map: dict[str, tuple[Any, ...]] = {row[0]: tuple(row) for row in existing_rows}

    to_insert: list[tuple[Any, ...]] = []
    to_update: list[tuple[Any, ...]] = []
    unchanged = 0
    for rec in batch:
        tc = rec[0]
        old = existing_map.get(tc)
        if old is None:
            to_insert.append(rec)
        elif old != rec:
            to_update.append((*rec[1:], tc))
        else:
            unchanged += 1

    if to_insert:
        conn.executemany(
            "INSERT INTO imdb_titles "
            "(tconst, title_type, primary_title, original_title, norm_primary, norm_original, "
            "start_year, runtime_min, genres, average_rating, num_votes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            to_insert,
        )
    if to_update:
        conn.executemany(
            "UPDATE imdb_titles SET "
            "title_type = ?, primary_title = ?, original_title = ?, norm_primary = ?, norm_original = ?, "
            "start_year = ?, runtime_min = ?, genres = ?, average_rating = ?, num_votes = ? "
            "WHERE tconst = ?",
            to_update,
        )
    if to_insert or to_update:
        conn.commit()
    return len(to_insert), len(to_update), unchanged


def import_imdb_tsv_gz(
    basics_path: Path,
    ratings_path: Path,
    db_path: Path | None = None,
    *,
    progress_cb: Any = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Import IMDb datasets: initial bulk build if DB is absent, or incremental diff (insert/update/skip) if DB exists."""
    target_db = db_path if db_path is not None else get_imdb_db_path()
    target_db.parent.mkdir(parents=True, exist_ok=True)

    if progress_cb is not None:
        progress_cb("Lettura voti IMDb (title.ratings.tsv.gz)...", 55)

    ratings_map: dict[str, tuple[float | None, int | None]] = {}
    with gzip.open(ratings_path, "rt", encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for idx, row in enumerate(reader):
            if cancel_event is not None and (idx & 0x3FFF) == 0 and cancel_event.is_set():
                raise ImdbSyncCancelledError("Importazione IMDb interrotta dall'utente.")
            tc = (row.get("tconst") or "").strip()
            if not tc:
                continue
            ratings_map[tc] = (_parse_float(row.get("averageRating")), _parse_int(row.get("numVotes")))

    # Incremental diff update when the DB already exists (never wipe/rewrite unchanged rows)
    if target_db.is_file():
        if progress_cb is not None:
            progress_cb("Confronto incrementale con imdb_titles.db...", 65)
        conn = sqlite3.connect(str(target_db))
        inserted = 0
        updated = 0
        unchanged = 0
        processed = 0
        try:
            _create_schema(conn)
            _create_indexes(conn)
            batch: list[tuple[Any, ...]] = []
            for rec in _iter_imdb_basics_rows(basics_path, ratings_map, cancel_event=cancel_event):
                batch.append(rec)
                if len(batch) >= 900:
                    ins, upd, unc = _flush_incremental_batch(conn, batch)
                    inserted += ins
                    updated += upd
                    unchanged += unc
                    processed += len(batch)
                    batch.clear()
                    if progress_cb is not None and (processed % 45000) == 0:
                        msg = (
                            f"Analizzati {processed:,} film IMDb "
                            f"({inserted:,} nuovi, {updated:,} aggiornati, {unchanged:,} invariati)..."
                        ).replace(",", ".")
                        progress_cb(msg, 78)
            if batch:
                ins, upd, unc = _flush_incremental_batch(conn, batch)
                inserted += ins
                updated += upd
                unchanged += unc
                processed += len(batch)
            row = conn.execute("SELECT COUNT(*) FROM imdb_titles").fetchone()
            total_count = int(row[0]) if row else (inserted + unchanged + updated)
        finally:
            conn.close()
        return {
            "ok": True,
            "up_to_date": False,
            "count": total_count,
            "inserted": inserted,
            "updated": updated,
            "unchanged": unchanged,
            "db_path": str(target_db),
        }

    # First-time initial creation into a temp DB then atomic rename
    tmp_db = target_db.with_suffix(".db.tmp")
    if tmp_db.exists():
        try:
            tmp_db.unlink()
        except OSError:
            pass

    if progress_cb is not None:
        progress_cb("Creazione iniziale imdb_titles.db...", 65)

    conn = sqlite3.connect(str(tmp_db))
    inserted = 0
    try:
        conn.execute("PRAGMA journal_mode = OFF")
        conn.execute("PRAGMA synchronous = OFF")
        _create_schema(conn)
        batch_init: list[tuple[Any, ...]] = []
        sql = (
            "INSERT INTO imdb_titles "
            "(tconst, title_type, primary_title, original_title, norm_primary, norm_original, "
            "start_year, runtime_min, genres, average_rating, num_votes) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        )
        for rec in _iter_imdb_basics_rows(basics_path, ratings_map, cancel_event=cancel_event):
            batch_init.append(rec)
            if len(batch_init) >= 5000:
                conn.executemany(sql, batch_init)
                inserted += len(batch_init)
                batch_init.clear()
                if progress_cb is not None and (inserted % 50000) == 0:
                    progress_cb(f"Importati {inserted:,} film IMDb...".replace(",", "."), 75)
        if batch_init:
            conn.executemany(sql, batch_init)
            inserted += len(batch_init)
        conn.commit()
        if progress_cb is not None:
            progress_cb("Creazione indici SQLite IMDb...", 90)
        _create_indexes(conn)
        conn.commit()
    except Exception:
        conn.close()
        if tmp_db.exists():
            try:
                tmp_db.unlink()
            except OSError:
                pass
        raise
    conn.close()
    tmp_db.replace(target_db)
    return {
        "ok": True,
        "up_to_date": False,
        "count": inserted,
        "inserted": inserted,
        "updated": 0,
        "unchanged": 0,
        "db_path": str(target_db),
    }


def sync_imdb_datasets(
    *,
    db_path: Path | None = None,
    cache_dir: Path | None = None,
    progress_cb: Any = None,
    cancel_event: threading.Event | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Check remote IMDb headers via HEAD first; download and apply incremental diff only when updated."""
    target_db = db_path if db_path is not None else get_imdb_db_path()
    c_dir = cache_dir if cache_dir is not None else get_imdb_cache_dir()
    c_dir.mkdir(parents=True, exist_ok=True)
    meta_path = get_imdb_meta_path(c_dir)
    ratings_gz = c_dir / "title.ratings.tsv.gz"
    basics_gz = c_dir / "title.basics.tsv.gz"

    saved_meta: dict[str, Any] = {}
    if meta_path.is_file():
        try:
            loaded = json.loads(meta_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                saved_meta = loaded
        except (OSError, json.JSONDecodeError, ValueError):
            saved_meta = {}

    if progress_cb is not None:
        progress_cb("Controllo versione remota IMDb (HEAD)...", 5)

    remote_headers: dict[str, dict[str, str]] = {}
    try:
        remote_headers["ratings"] = _fetch_remote_headers(IMDB_RATINGS_URL)
        remote_headers["basics"] = _fetch_remote_headers(IMDB_BASICS_URL)
    except Exception:
        remote_headers = {}

    saved_headers = saved_meta.get("remote_headers") if isinstance(saved_meta.get("remote_headers"), dict) else {}
    if (
        not force
        and target_db.is_file()
        and remote_headers
        and _headers_match(remote_headers.get("ratings", {}), saved_headers.get("ratings"))
        and _headers_match(remote_headers.get("basics", {}), saved_headers.get("basics"))
    ):
        existing_count = int(saved_meta.get("count") or 0)
        if existing_count == 0:
            try:
                conn = sqlite3.connect(f"file:{target_db.as_posix()}?mode=ro", uri=True)
                row = conn.execute("SELECT COUNT(*) FROM imdb_titles").fetchone()
                existing_count = int(row[0]) if row else 0
                conn.close()
            except sqlite3.Error:
                existing_count = 0
        msg = "Database IMDb già aggiornato alla versione più recente"
        if progress_cb is not None:
            progress_cb(msg, 100)
        return {
            "ok": True,
            "up_to_date": True,
            "message": msg,
            "count": existing_count,
            "inserted": 0,
            "updated": 0,
            "unchanged": existing_count,
            "db_path": str(target_db),
            "last_updated": str(saved_meta.get("last_updated") or ""),
            "last_summary": saved_meta.get("last_summary") if isinstance(saved_meta.get("last_summary"), dict) else {},
            "attribution": IMDB_ATTRIBUTION,
        }

    _download_file(
        IMDB_RATINGS_URL,
        ratings_gz,
        label="title.ratings.tsv.gz",
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )
    _download_file(
        IMDB_BASICS_URL,
        basics_gz,
        label="title.basics.tsv.gz",
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )
    res = import_imdb_tsv_gz(
        basics_gz,
        ratings_gz,
        db_path=target_db,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    summary = {
        "inserted": int(res.get("inserted") or 0),
        "updated": int(res.get("updated") or 0),
        "unchanged": int(res.get("unchanged") or 0),
        "up_to_date": False,
    }
    meta = {
        "last_updated": now_iso,
        "count": int(res["count"]),
        "last_summary": summary,
        "remote_headers": remote_headers or saved_headers,
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        **res,
        "last_updated": now_iso,
        "last_summary": summary,
        "remote_headers": meta["remote_headers"],
        "attribution": IMDB_ATTRIBUTION,
    }


def _match_single_film(conn: sqlite3.Connection, film: dict[str, Any]) -> dict[str, Any] | None:
    imdb_id = str(film.get("imdb_id") or "").strip()
    if imdb_id.startswith("tt"):
        row = conn.execute(
            "SELECT tconst, average_rating, num_votes FROM imdb_titles WHERE tconst = ? LIMIT 1",
            (imdb_id,),
        ).fetchone()
        if row:
            return {"imdb_id": row[0], "imdb_rating": row[1], "imdb_votes": row[2]}

    titles: list[str] = []
    for key in ("titolo_orig", "titolo_it", "original_title", "title"):
        norm = _norm_title(film.get(key))
        if norm and norm not in titles:
            titles.append(norm)
    if not titles:
        return None

    year = _parse_int(str(film.get("anno") or film.get("year") or ""))
    placeholders = ",".join("?" for _ in titles)
    params: list[Any] = list(titles) + list(titles)
    sql = (
        "SELECT tconst, start_year, average_rating, num_votes FROM imdb_titles "
        f"WHERE (norm_primary IN ({placeholders}) OR norm_original IN ({placeholders}))"
    )
    if year is not None:
        sql += " AND start_year BETWEEN ? AND ?"
        params.extend([year - 1, year + 1])
    sql += " ORDER BY COALESCE(num_votes, 0) DESC LIMIT 10"
    rows = conn.execute(sql, params).fetchall()
    if not rows:
        return None
    if year is not None:
        rows.sort(key=lambda r: (0 if r[1] == year else 1, -(int(r[3] or 0))))
    best = rows[0]
    return {"imdb_id": best[0], "imdb_rating": best[2], "imdb_votes": best[3]}


def enrich_films_with_imdb(
    films: list[dict[str, Any]],
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Attach imdb_id, imdb_rating, and imdb_votes from local imdb_titles.db (zero HTTP calls)."""
    if not films:
        return films
    target_db = db_path if db_path is not None else get_imdb_db_path()
    if not target_db.is_file():
        return films
    try:
        conn = sqlite3.connect(f"file:{target_db.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return films
    try:
        for f in films:
            if not isinstance(f, dict):
                continue
            has_rating = f.get("imdb_rating") not in (None, "")
            has_votes = f.get("imdb_votes") not in (None, "")
            has_id = bool(str(f.get("imdb_id") or "").startswith("tt"))
            if has_rating and has_votes and has_id:
                continue
            hit = _match_single_film(conn, f)
            if not hit:
                continue
            if not has_id and hit.get("imdb_id"):
                f["imdb_id"] = hit["imdb_id"]
            if not has_rating and hit.get("imdb_rating") is not None:
                f["imdb_rating"] = hit["imdb_rating"]
            if not has_votes and hit.get("imdb_votes") is not None:
                f["imdb_votes"] = hit["imdb_votes"]
    except sqlite3.Error:
        return films
    finally:
        conn.close()
    return films


def filter_and_sort_by_imdb(
    items: list[dict[str, Any]],
    *,
    imdb_min: float | None = None,
    sort_by: str = "",
) -> list[dict[str, Any]]:
    """Filter items by minimum IMDb rating and optionally sort by IMDb rating/votes."""
    out = list(items)
    if imdb_min is not None:
        out = [
            f
            for f in out
            if isinstance(f, dict)
            and f.get("imdb_rating") not in (None, "")
            and float(f["imdb_rating"]) >= imdb_min
        ]
    mode = str(sort_by or "").strip().lower()
    if mode == "imdb_rating_desc":
        out.sort(key=lambda f: (0 if f.get("imdb_rating") not in (None, "") else 1, -float(f.get("imdb_rating") or 0.0)))
    elif mode == "imdb_rating_asc":
        out.sort(key=lambda f: (0 if f.get("imdb_rating") not in (None, "") else 1, float(f.get("imdb_rating") or 0.0)))
    elif mode == "imdb_votes_desc":
        out.sort(key=lambda f: (0 if f.get("imdb_votes") not in (None, "") else 1, -int(f.get("imdb_votes") or 0)))
    elif mode == "imdb_votes_asc":
        out.sort(key=lambda f: (0 if f.get("imdb_votes") not in (None, "") else 1, int(f.get("imdb_votes") or 0)))
    return out


def search_imdb_titles(
    query: str,
    filters: dict[str, str] | None = None,
    db_path: Path | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Search the local imdb_titles.db SQLite index with the same response shape as TMDB/OMDb."""
    target_db = db_path if db_path is not None else get_imdb_db_path()
    if not target_db.is_file():
        return {
            "groups": [],
            "items": [],
            "missing_dataset": True,
            "error": "IMDb Datasets non ancora scaricato. Vai in Impostazioni → Database e premi «Aggiorna IMDb Datasets».",
        }

    fl = filters or {}
    q_raw = str(query or "").strip()
    q_norm = _norm_title(q_raw)
    year_min = _parse_int(fl.get("year_min"))
    year_max = _parse_int(fl.get("year_max"))
    dur_min = _parse_int(fl.get("dur_min"))
    dur_max = _parse_int(fl.get("dur_max"))
    imdb_min = _parse_float(fl.get("imdb_min"))
    sort_by = str(fl.get("imdb_sort") or "").strip().lower()
    show_all = fl.get("show_all") == "1"
    eff_limit = 250 if show_all else max(1, min(int(limit), 200))

    clauses: list[str] = []
    params: list[Any] = []
    if q_norm:
        clauses.append("(norm_primary LIKE ? OR norm_original LIKE ?)")
        like = f"%{q_norm}%"
        params.extend([like, like])
    if year_min is not None:
        clauses.append("start_year >= ?")
        params.append(year_min)
    if year_max is not None:
        clauses.append("start_year <= ?")
        params.append(year_max)
    if dur_min is not None:
        clauses.append("runtime_min >= ?")
        params.append(dur_min)
    if dur_max is not None:
        clauses.append("runtime_min <= ?")
        params.append(dur_max)
    if imdb_min is not None:
        clauses.append("average_rating >= ?")
        params.append(imdb_min)

    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    order_map = {
        "imdb_rating_desc": "COALESCE(average_rating, -1) DESC, COALESCE(num_votes, 0) DESC",
        "imdb_rating_asc": "COALESCE(average_rating, 99) ASC, COALESCE(num_votes, 0) DESC",
        "imdb_votes_desc": "COALESCE(num_votes, 0) DESC, COALESCE(average_rating, -1) DESC",
        "imdb_votes_asc": "COALESCE(num_votes, 0) ASC, COALESCE(average_rating, -1) DESC",
    }
    order_sql = order_map.get(sort_by, "COALESCE(num_votes, 0) DESC, COALESCE(average_rating, -1) DESC")

    conn = sqlite3.connect(f"file:{target_db.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT tconst, primary_title, original_title, start_year, runtime_min, genres, average_rating, num_votes "
            f"FROM imdb_titles{where_sql} ORDER BY {order_sql} LIMIT ?",
            params + [eff_limit],
        ).fetchall()
    except sqlite3.Error as exc:
        return {"groups": [], "items": [], "error": f"Errore query IMDb locale: {exc}"}
    finally:
        conn.close()

    items: list[dict[str, Any]] = []
    for r in rows:
        tconst, p_title, o_title, year, runtime, genres, avg_r, votes = r
        items.append(
            {
                "source": "imdb",
                "imdb_id": tconst,
                "titolo_it": p_title or o_title or "(Senza titolo)",
                "titolo_orig": o_title if (o_title and o_title != p_title) else "",
                "anno": year,
                "durata_min": runtime,
                "paese": "",
                "genere": genres or "",
                "imdb_rating": avg_r,
                "imdb_votes": votes,
                "tmdb_vote": avg_r,
                "tmdb_vote_count": votes,
                "recensione": f"Generi: {genres}" if genres else "",
                "url": f"https://www.imdb.com/title/{tconst}/" if tconst else "",
            }
        )

    groups = (
        [
            {
                "field": "imdb",
                "label": "IMDb Datasets",
                "color": "#b45309",
                "items": items,
                "total_count": len(items),
                "truncated": len(items) >= eff_limit,
            }
        ]
        if items
        else []
    )
    return {"groups": groups, "items": items}

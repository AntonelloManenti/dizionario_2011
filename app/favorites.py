"""Persistent favorites storage for SFOGLIA E VEDI (movie, tv, anime)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Any

from app.config import get_user_data_dir

VALID_MEDIA_TYPES: tuple[str, ...] = ("movie", "tv", "anime")
FAVORITES_FILENAME = "favorites.json"
TMDB_IMG_BASE = "https://image.tmdb.org/t/p/w342"

_FAVORITES_LOCK = threading.Lock()


def get_favorites_path() -> Path:
    """Return the writable per-user favorites JSON path."""
    return get_user_data_dir() / FAVORITES_FILENAME


def _empty_favorites() -> dict[str, list[dict[str, Any]]]:
    return {"movie": [], "tv": [], "anime": []}


def normalize_media_type(value: Any) -> str | None:
    """Strictly validate media_type as 'movie', 'tv', or 'anime'."""
    if not isinstance(value, str):
        return None
    norm = value.strip().lower()
    return norm if norm in VALID_MEDIA_TYPES else None


def parse_positive_int(value: Any) -> int | None:
    """Parse a strictly positive integer TMDB ID (rejecting booleans)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit():
            parsed = int(s)
            return parsed if parsed > 0 else None
    return None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _extract_year(date_str: str, fallback: Any = None) -> int | None:
    if isinstance(fallback, int) and not isinstance(fallback, bool) and 1800 <= fallback <= 2100:
        return fallback
    if isinstance(fallback, str) and fallback.strip().isdigit():
        yr = int(fallback.strip())
        if 1800 <= yr <= 2100:
            return yr
    if date_str and len(date_str) >= 4 and date_str[:4].isdigit():
        return int(date_str[:4])
    return None


def _normalize_generi(raw: dict[str, Any]) -> str:
    generi = raw.get("generi")
    if isinstance(generi, str) and generi.strip():
        return generi.strip()
    genres = raw.get("genres")
    if isinstance(genres, list):
        names: list[str] = []
        for g in genres:
            if isinstance(g, dict) and g.get("name"):
                names.append(str(g["name"]).strip())
            elif isinstance(g, str) and g.strip():
                names.append(g.strip())
        if names:
            return ", ".join(names)
    return ""


def _normalize_genre_ids(raw: dict[str, Any]) -> list[int]:
    ids: list[int] = []
    raw_ids = raw.get("genre_ids")
    if isinstance(raw_ids, list):
        for gid in raw_ids:
            val = parse_positive_int(gid)
            if val is not None and val not in ids:
                ids.append(val)
    if not ids and isinstance(raw.get("genres"), list):
        for g in raw["genres"]:
            if isinstance(g, dict):
                val = parse_positive_int(g.get("id"))
                if val is not None and val not in ids:
                    ids.append(val)
    return ids


def _normalize_paese(raw: dict[str, Any]) -> str:
    paese = raw.get("paese")
    if isinstance(paese, str) and paese.strip():
        return paese.strip()
    origin = raw.get("origin_country")
    if isinstance(origin, list):
        vals = [str(c).strip() for c in origin if c]
        if vals:
            return ", ".join(vals)
    elif isinstance(origin, str) and origin.strip():
        return origin.strip()
    return ""


def _normalize_runtime(raw: dict[str, Any]) -> int | None:
    dur = parse_positive_int(raw.get("durata_min"))
    if dur is not None:
        return dur
    rt = parse_positive_int(raw.get("runtime"))
    if rt is not None:
        return rt
    ep_rt = raw.get("episode_run_time")
    if isinstance(ep_rt, list):
        for val in ep_rt:
            parsed = parse_positive_int(val)
            if parsed is not None:
                return parsed
    elif ep_rt is not None:
        parsed = parse_positive_int(ep_rt)
        if parsed is not None:
            return parsed
    return None


def _normalize_regista(raw: dict[str, Any]) -> str:
    for key in ("regista", "director"):
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    created_by = raw.get("created_by")
    if isinstance(created_by, list):
        names = [
            str(c.get("name")).strip()
            for c in created_by
            if isinstance(c, dict) and c.get("name")
        ]
        if names:
            return ", ".join(names)
    elif isinstance(created_by, str) and created_by.strip():
        return created_by.strip()
    return ""


def _normalize_last_episode_air_date(raw: dict[str, Any]) -> str:
    direct = raw.get("last_episode_air_date")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    last_ep = raw.get("last_episode_to_air")
    if isinstance(last_ep, dict):
        ad = last_ep.get("air_date")
        if isinstance(ad, str) and ad.strip():
            return ad.strip()
    elif isinstance(last_ep, str) and last_ep.strip():
        return last_ep.strip()
    return ""


def _normalize_seasons_list(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for s in raw:
        if not isinstance(s, dict):
            continue
        sn = s.get("season_number")
        if isinstance(sn, bool) or not isinstance(sn, int):
            continue
        out.append(
            {
                "season_number": sn,
                "name": str(s.get("name") or "").strip(),
                "episode_count": int(s["episode_count"])
                if isinstance(s.get("episode_count"), int) and not isinstance(s.get("episode_count"), bool)
                else 0,
                "air_date": str(s.get("air_date") or "").strip(),
            }
        )
    return out


def normalize_favorite_item(
    raw: dict[str, Any],
    media_type: str,
    tmdb_id: int | None = None,
    *,
    added_at: str | None = None,
) -> dict[str, Any] | None:
    """Build a normalized, lightweight favorite snapshot compatible with Discover UI."""
    mtype = normalize_media_type(media_type)
    if not mtype or not isinstance(raw, dict):
        return None

    resolved_id = (
        parse_positive_int(tmdb_id)
        or parse_positive_int(raw.get("tmdb_id"))
        or parse_positive_int(raw.get("id"))
    )
    if resolved_id is None:
        return None

    is_tv = mtype in ("tv", "anime")
    title = str(
        raw.get("titolo_it") or raw.get("title") or raw.get("name") or "(Senza titolo)"
    ).strip() or "(Senza titolo)"
    orig_title = str(
        raw.get("titolo_orig") or raw.get("original_title") or raw.get("original_name") or ""
    ).strip()

    poster_path = str(raw.get("poster_path") or "").strip()
    poster_url = str(raw.get("poster_url") or "").strip()
    if not poster_url and poster_path:
        poster_url = f"{TMDB_IMG_BASE}{poster_path}" if poster_path.startswith("/") else poster_path

    release_date = str(raw.get("release_date") or raw.get("first_air_date") or "").strip()
    anno = _extract_year(release_date, raw.get("anno"))

    last_ep_date = _normalize_last_episode_air_date(raw)
    stagioni = parse_positive_int(raw.get("stagioni")) or parse_positive_int(raw.get("number_of_seasons"))
    episodi = parse_positive_int(raw.get("episodi")) or parse_positive_int(raw.get("number_of_episodes"))
    seasons = _normalize_seasons_list(raw.get("seasons"))

    generi = _normalize_generi(raw)
    genre_ids = _normalize_genre_ids(raw)
    paese = _normalize_paese(raw)
    durata_min = _normalize_runtime(raw)
    regista = _normalize_regista(raw)
    recensione = str(raw.get("recensione") or raw.get("overview") or "").strip()

    vote_raw = raw.get("tmdb_vote") if raw.get("tmdb_vote") is not None else raw.get("vote_average")
    tmdb_vote: float | None = None
    if isinstance(vote_raw, (int, float)) and not isinstance(vote_raw, bool):
        tmdb_vote = round(float(vote_raw), 2)

    votes_raw = raw.get("tmdb_votes") if raw.get("tmdb_votes") is not None else raw.get("vote_count")
    tmdb_votes: int | None = None
    if isinstance(votes_raw, int) and not isinstance(votes_raw, bool) and votes_raw >= 0:
        tmdb_votes = votes_raw

    tmdb_url = str(raw.get("tmdb_url") or "").strip()
    if not tmdb_url:
        tmdb_url = f"https://www.themoviedb.org/{'tv' if is_tv else 'movie'}/{resolved_id}"

    ts = str(added_at or raw.get("added_at") or "").strip() or _utc_now_iso()

    snapshot: dict[str, Any] = {
        "id": resolved_id,
        "tmdb_id": resolved_id,
        "media_type": mtype,
        "source": "tmdb",
        "titolo_it": title,
        "titolo_orig": orig_title,
        "poster_path": poster_path,
        "poster_url": poster_url,
        "release_date": release_date,
        "anno": anno,
        "last_episode_air_date": last_ep_date,
        "stagioni": stagioni,
        "episodi": episodi,
        "generi": generi,
        "genre_ids": genre_ids,
        "paese": paese,
        "durata_min": durata_min,
        "regista": regista,
        "recensione": recensione,
        "tmdb_vote": tmdb_vote,
        "tmdb_votes": tmdb_votes,
        "tmdb_url": tmdb_url,
        "added_at": ts,
    }
    if seasons:
        snapshot["seasons"] = seasons
    return snapshot


def _sanitize_favorites_payload(data: Any) -> dict[str, list[dict[str, Any]]]:
    cleaned = _empty_favorites()
    if not isinstance(data, dict):
        return cleaned

    for mtype in VALID_MEDIA_TYPES:
        raw_list = data.get(mtype)
        if not isinstance(raw_list, list):
            continue
        by_id: dict[int, dict[str, Any]] = {}
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            item = normalize_favorite_item(entry, mtype)
            if item is None:
                continue
            tid = int(item["tmdb_id"])
            prev = by_id.get(tid)
            if prev is None or str(item.get("added_at", "")) >= str(prev.get("added_at", "")):
                by_id[tid] = item
        items = list(by_id.values())
        items.sort(key=lambda x: str(x.get("added_at", "")), reverse=True)
        cleaned[mtype] = items
    return cleaned


def get_favorites_counts(favorites: dict[str, list[dict[str, Any]]]) -> dict[str, int]:
    """Return per-bucket counts for movie, tv, and anime."""
    return {mtype: len(favorites.get(mtype, [])) for mtype in VALID_MEDIA_TYPES}


def _load_favorites_unlocked(path: Path) -> dict[str, list[dict[str, Any]]]:
    if not path.is_file():
        return _empty_favorites()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return _empty_favorites()
    return _sanitize_favorites_payload(raw)


def _save_favorites_atomic_unlocked(
    favorites: dict[str, list[dict[str, Any]]],
    path: Path,
) -> dict[str, list[dict[str, Any]]]:
    sanitized = _sanitize_favorites_payload(favorites)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(sanitized, ensure_ascii=False, indent=2)

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(payload)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        # File is strictly closed before os.replace() for Windows safety
        os.replace(str(tmp_path), str(path))
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
    return sanitized


def load_favorites(favorites_path: Path | None = None) -> dict[str, list[dict[str, Any]]]:
    """Load persistent favorites from disk, safely handling missing or malformed files."""
    path = favorites_path or get_favorites_path()
    with _FAVORITES_LOCK:
        return _load_favorites_unlocked(path)


def save_favorites(
    favorites: dict[str, list[dict[str, Any]]],
    favorites_path: Path | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Atomically persist favorites to disk."""
    path = favorites_path or get_favorites_path()
    with _FAVORITES_LOCK:
        return _save_favorites_atomic_unlocked(favorites, path)


def toggle_favorite(
    media_type: Any,
    tmdb_id: Any = None,
    item: dict[str, Any] | None = None,
    *,
    favorites_path: Path | None = None,
) -> dict[str, Any]:
    """Toggle a (media_type, tmdb_id) favorite and persist atomically."""
    mtype = normalize_media_type(media_type)
    if not mtype:
        raise ValueError("media_type non valido: atteso 'movie', 'tv' o 'anime'")

    raw_item = item if isinstance(item, dict) else {}
    resolved_id = (
        parse_positive_int(tmdb_id)
        or parse_positive_int(raw_item.get("tmdb_id"))
        or parse_positive_int(raw_item.get("id"))
    )
    if resolved_id is None:
        raise ValueError("tmdb_id non valido: atteso intero positivo")

    path = favorites_path or get_favorites_path()
    with _FAVORITES_LOCK:
        favorites = _load_favorites_unlocked(path)
        bucket = favorites[mtype]
        existing_idx = next(
            (idx for idx, entry in enumerate(bucket) if int(entry.get("tmdb_id", 0)) == resolved_id),
            None,
        )

        if existing_idx is not None:
            bucket.pop(existing_idx)
            is_favorite = False
        else:
            snapshot = normalize_favorite_item(
                raw_item,
                mtype,
                resolved_id,
                added_at=_utc_now_iso(),
            )
            if snapshot is None:
                raise ValueError("Impossibile normalizzare lo snapshot del preferito")
            bucket.insert(0, snapshot)
            is_favorite = True

        saved = _save_favorites_atomic_unlocked(favorites, path)

    return {
        "ok": True,
        "is_favorite": is_favorite,
        "media_type": mtype,
        "tmdb_id": resolved_id,
        "favorites": saved,
        "counts": get_favorites_counts(saved),
    }

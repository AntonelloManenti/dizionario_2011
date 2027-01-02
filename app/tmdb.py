"""Live search and movie details via The Movie Database (TMDB) v3 API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import os
import re
import threading
import time
from typing import Any
import urllib.error
import urllib.parse

from app.config import get_user_data_dir
from app.wiki import WikiHttpError, _http_get_json

TMDB_API_BASE = "https://api.themoviedb.org/3"
_TV_DETAIL_CACHE_TTL_SEC = 1800.0
_TV_DETAIL_CACHE: dict[tuple[str, int], tuple[float, dict[str, Any]]] = {}
_TV_DETAIL_CACHE_LOCK = threading.Lock()
_TV_SUMMARY_CACHE_TTL_SEC = 12 * 3600.0
_TV_SUMMARY_CACHE: dict[str, dict[str, Any]] = {}
_TV_SUMMARY_CACHE_LOADED = False
_TV_SUMMARY_CACHE_LOCK = threading.Lock()
_MOVIE_SUMMARY_CACHE_TTL_SEC = 12 * 3600.0
_MOVIE_SUMMARY_CACHE: dict[str, dict[str, Any]] = {}
_MOVIE_SUMMARY_CACHE_LOADED = False
_MOVIE_SUMMARY_CACHE_LOCK = threading.Lock()
VALID_TMDB_SEARCH_FIELDS = {
    "titolo_it",
    "titolo_orig",
    "regista",
    "cast",
    "recensione",
    "paese",
    "anno",
}


def _parse_allowed_fields(raw_fields: Any) -> set[str]:
    if isinstance(raw_fields, list):
        parsed = {str(f).strip() for f in raw_fields if str(f).strip() in VALID_TMDB_SEARCH_FIELDS}
    elif isinstance(raw_fields, str) and raw_fields.strip():
        parsed = {f.strip() for f in raw_fields.split(",") if f.strip() in VALID_TMDB_SEARCH_FIELDS}
    else:
        parsed = set(VALID_TMDB_SEARCH_FIELDS)
    return parsed or set(VALID_TMDB_SEARCH_FIELDS)


def _item_matches_field(item: dict[str, Any], q_low: str, field: str) -> bool:
    tokens = [t for t in q_low.split() if t]
    if not tokens:
        return True
    if field == "paese":
        codes = " ".join(item.get("origin_country_codes") or [])
        haystack = f"{item.get('paese') or ''} {codes}".lower()
    elif field == "anno":
        haystack = str(item.get("anno") or "").lower()
    else:
        haystack = str(item.get(field) or "").lower()
    return all(tok in haystack for tok in tokens)


def _item_matches_any_field(item: dict[str, Any], q_low: str, allowed_fields: set[str]) -> bool:
    return any(_item_matches_field(item, q_low, f) for f in allowed_fields)

_COUNTRY_ALIASES = {
    "italia": "IT",
    "italy": "IT",
    "usa": "US",
    "stati uniti": "US",
    "united states": "US",
    "francia": "FR",
    "france": "FR",
    "regno unito": "GB",
    "uk": "GB",
    "gran bretagna": "GB",
    "germania": "DE",
    "germany": "DE",
    "spagna": "ES",
    "spain": "ES",
    "giappone": "JP",
    "japan": "JP",
    "canada": "CA",
    "brasile": "BR",
    "corea del sud": "KR",
}


def _extract_year(release_date: str | None) -> int | None:
    if release_date and len(release_date) >= 4 and release_date[:4].isdigit():
        return int(release_date[:4])
    return None


def _pick_best_trailer(videos_payload: Any, original_language: str = "") -> dict[str, Any] | None:
    """Select the best YouTube trailer/teaser prioritizing Italian, then original/English, then any language."""
    if not isinstance(videos_payload, dict):
        return None
    results = videos_payload.get("results")
    if not isinstance(results, list) or not results:
        return None

    orig_lang = str(original_language or "").strip().lower()
    yt_videos: list[dict[str, Any]] = []
    for v in results:
        if not isinstance(v, dict):
            continue
        if str(v.get("site") or "").strip().lower() != "youtube":
            continue
        key = str(v.get("key") or "").strip()
        if not key:
            continue
        yt_videos.append(v)

    if not yt_videos:
        return None

    def _lang_rank(lang: str) -> int:
        if lang == "it":
            return 0
        if orig_lang and lang == orig_lang:
            return 1
        if lang == "en":
            return 2
        return 3

    def _sort_key(v: dict[str, Any]) -> tuple[int, int, int]:
        vtype = str(v.get("type") or "").strip().lower()
        type_rank = 0 if vtype == "trailer" else (1 if vtype == "teaser" else 2)
        lang = str(v.get("iso_639_1") or "").strip().lower()
        official_rank = 0 if v.get("official") else 1
        return (type_rank, _lang_rank(lang), official_rank)

    candidates = [v for v in yt_videos if str(v.get("type") or "").strip().lower() in ("trailer", "teaser")]
    if not candidates:
        return None

    best = sorted(candidates, key=_sort_key)[0]
    key = str(best.get("key") or "").strip()
    lang = str(best.get("iso_639_1") or "").strip().lower()
    vtype = str(best.get("type") or "").strip()
    return {
        "key": key,
        "name": str(best.get("name") or "").strip(),
        "type": vtype,
        "lang": lang,
        "official": bool(best.get("official")),
        "url": f"https://www.youtube.com/watch?v={key}",
        "embed_url": f"https://www.youtube.com/embed/{key}?autoplay=1",
    }


def _tmdb_get_all_videos(path: str, api_key: str) -> dict[str, Any]:
    """Fetch /movie/{id}/videos or /tv/{id}/videos without a language filter."""
    url = f"{TMDB_API_BASE}{path}?{urllib.parse.urlencode({'api_key': api_key})}"
    return _http_get_json(url, timeout=9.0)


def _merge_video_payloads(primary: Any, fallback: Any) -> dict[str, Any]:
    seen: set[str] = set()
    merged: list[dict[str, Any]] = []
    for src in (primary, fallback):
        if not isinstance(src, dict):
            continue
        for v in src.get("results") or []:
            if not isinstance(v, dict):
                continue
            vid = str(v.get("id") or v.get("key") or "")
            if vid and vid in seen:
                continue
            if vid:
                seen.add(vid)
            merged.append(v)
    return {"results": merged}


def _normalize_tmdb_movie(movie: dict[str, Any]) -> dict[str, Any]:
    """Convert a TMDB movie detail payload (with optional credits) into the UI card/detail shape."""
    mid = movie.get("id")
    credits = movie.get("credits") or {}
    crew = credits.get("crew") or []
    cast = credits.get("cast") or []

    directors = [c.get("name", "").strip() for c in crew if c.get("job") == "Director" and c.get("name")]
    director_objs: list[dict[str, Any]] = []
    seen_dir_ids: set[int] = set()
    for c in crew:
        if c.get("job") != "Director":
            continue
        d_name = str(c.get("name") or "").strip()
        d_id = c.get("id")
        try:
            d_id_int = int(d_id)
        except (ValueError, TypeError):
            d_id_int = 0
        if d_name and d_id_int > 0 and d_id_int not in seen_dir_ids:
            seen_dir_ids.add(d_id_int)
            director_objs.append({"id": d_id_int, "name": d_name})
    cast_names = [c.get("name", "").strip() for c in cast[:12] if c.get("name")]
    countries = [c.get("name", "").strip() for c in (movie.get("production_countries") or []) if c.get("name")]
    countries = [c.get("name", "").strip() for c in (movie.get("production_countries") or []) if c.get("name")]
    country_codes = [c.get("iso_3166_1", "").strip().upper() for c in (movie.get("production_countries") or []) if c.get("iso_3166_1")]
    genres = [g.get("name", "").strip() for g in (movie.get("genres") or []) if g.get("name")]
    genre_ids = [int(g["id"]) for g in (movie.get("genres") or []) if g.get("id")]

    vote_avg = movie.get("vote_average")
    vote_cnt = movie.get("vote_count") or 0
    tmdb_vote = round(float(vote_avg), 1) if (vote_avg and vote_cnt > 0) else None
    poster_path = str(movie.get("poster_path") or "").strip()
    poster_url = f"https://image.tmdb.org/t/p/w342{poster_path}" if poster_path else ""
    poster_hd_url = f"https://image.tmdb.org/t/p/original{poster_path}" if poster_path else ""
    orig_lang = str(movie.get("original_language") or "").strip().lower()
    trailer = _pick_best_trailer(movie.get("videos"), orig_lang)

    return {
        "id": mid,
        "source": "tmdb",
        "titolo_it": movie.get("title") or movie.get("original_title") or "(Senza titolo)",
        "titolo_orig": movie.get("original_title") or "",
        "original_language": orig_lang,
        "anno": _extract_year(movie.get("release_date")),
        "release_date": str(movie.get("release_date") or "").strip(),
        "durata_min": movie.get("runtime") or None,
        "paese": ", ".join(countries),
        "origin_country_codes": country_codes,
        "generi": ", ".join(genres),
        "genre_ids": genre_ids,
        "regista": ", ".join(dict.fromkeys(directors)),
        "director_ids": director_objs,
        "cast": ", ".join(dict.fromkeys(cast_names)),
        "recensione": (movie.get("overview") or "").strip(),
        "tmdb_vote": tmdb_vote,
        "tmdb_vote_count": int(vote_cnt),
        "poster_path": poster_path,
        "poster_url": poster_url,
        "poster_hd_url": poster_hd_url,
        "trailer": trailer,
        "tmdb_url": f"https://www.themoviedb.org/movie/{mid}" if mid else "https://www.themoviedb.org/",
    }


def _tmdb_get(path: str, api_key: str, extra_params: dict[str, Any] | None = None) -> dict[str, Any]:
    params: dict[str, Any] = {"api_key": api_key, "language": "it-IT"}
    if extra_params:
        params.update(extra_params)
    url = f"{TMDB_API_BASE}{path}?{urllib.parse.urlencode(params)}"
    return _http_get_json(url, timeout=9.0)


_MOVIE_GENRE_IT_OVERRIDES: dict[int, str] = {
    10770: "Film per la TV",
}
_TV_GENRE_IT_OVERRIDES: dict[int, str] = {
    10759: "Azione e Avventura",
    10762: "Bambini e Ragazzi",
    10765: "Fantascienza e Fantasy",
    10768: "Guerra e Politica",
}
_TV_DISCOVER_EXCLUDED_GENRE_IDS: set[int] = {10763, 10764, 10766, 10767}
_TV_WITHOUT_GENRES_PARAM = "10763,10764,10766,10767"
ANIMATION_GENRE_ID = 16
VALID_MEDIA_TYPES = ("movie", "tv", "anime")
VALID_TECNICA_VALUES = ("all", "live", "animation")


def normalize_media_type(media_type: Any, *, default: str = "movie") -> str:
    """Normalize app-level media_type to 'movie', 'tv', or 'anime'."""
    raw = str(media_type or "").strip().lower()
    if raw in VALID_MEDIA_TYPES:
        return raw
    return default if default in VALID_MEDIA_TYPES else "movie"


def is_tv_like(media_type: Any) -> bool:
    """Return True for serial TV-backed modes ('tv' and 'anime')."""
    return normalize_media_type(media_type) in ("tv", "anime")


def to_tmdb_media_type(media_type: Any) -> str:
    """Map app-level media_type to TMDB v3 endpoint media type ('movie' or 'tv')."""
    return "tv" if is_tv_like(media_type) else "movie"


def normalize_tecnica(raw: Any) -> str:
    """Normalize optional Film technique filter ('all' | 'live' | 'animation')."""
    val = str(raw or "").strip().lower()
    return val if val in VALID_TECNICA_VALUES else "all"


def _extract_stub_genre_ids(stub: dict[str, Any]) -> list[int] | None:
    """Extract numeric genre IDs from a TMDB stub/detail, checking in-memory TV cache without HTTP."""
    if not isinstance(stub, dict):
        return None
    if "genre_ids" in stub and stub.get("genre_ids") is not None:
        out: list[int] = []
        for gid in stub.get("genre_ids") or []:
            try:
                out.append(int(gid))
            except (ValueError, TypeError):
                continue
        return out
    if "genres" in stub and isinstance(stub.get("genres"), list):
        out = []
        for g in stub["genres"]:
            if isinstance(g, dict) and g.get("id") is not None:
                try:
                    out.append(int(g["id"]))
                except (ValueError, TypeError):
                    continue
        return out
    sid = stub.get("id")
    if sid is not None:
        try:
            sid_int = int(sid)
            with _TV_DETAIL_CACHE_LOCK:
                now = time.monotonic()
                for (_, cached_id), (ts, payload) in _TV_DETAIL_CACHE.items():
                    if cached_id == sid_int and (now - ts) < _TV_DETAIL_CACHE_TTL_SEC:
                        gids = payload.get("genre_ids")
                        if isinstance(gids, list):
                            return [int(x) for x in gids if str(x).isdigit()]
                        break
        except (ValueError, TypeError):
            pass
    return None


def _stub_matches_tv_media_type(stub: dict[str, Any], media_type: str) -> bool:
    """Enforce genre 16 separation between 'tv' (exclude 16) and 'anime' (require 16)."""
    mtype = normalize_media_type(media_type)
    if mtype == "movie":
        return True
    gids = _extract_stub_genre_ids(stub)
    if gids is None:
        # Fail-closed for anime (must confirm genre 16), fail-open for tv (avoid 429 storms / false negatives)
        return mtype == "tv"
    has_anim = ANIMATION_GENRE_ID in gids
    return has_anim if mtype == "anime" else (not has_anim)


def _stub_matches_movie_tecnica(stub: dict[str, Any], tecnica: str) -> bool:
    """Enforce optional 'tecnica' ('all' | 'live' | 'animation') on movie stubs/items."""
    tech = normalize_tecnica(tecnica)
    if tech == "all":
        return True
    gids = _extract_stub_genre_ids(stub)
    if gids is None:
        return tech == "live"
    has_anim = ANIMATION_GENRE_ID in gids
    return has_anim if tech == "animation" else (not has_anim)


def _fetch_paginated_search_stubs(
    path: str,
    key: str,
    query: str,
    *,
    mtype: str,
    target_count: int,
    max_pages: int = 3,
    first_page_data: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Collect /search/{movie|tv} stubs with genre 16 post-filtering and cautious compensatory pagination."""
    data = (
        first_page_data
        if first_page_data is not None
        else _tmdb_get(path, key, {"query": query, "include_adult": "false", "page": 1})
    )
    is_tv = is_tv_like(mtype)
    total_pages = max(1, int(data.get("total_pages") or 1))
    filtered: list[dict[str, Any]] = []
    seen: set[int] = set()

    def _absorb(page_results: list[Any]) -> None:
        for stub in page_results:
            if not isinstance(stub, dict):
                continue
            try:
                rid = int(stub.get("id"))
            except (ValueError, TypeError):
                continue
            if rid <= 0 or rid in seen:
                continue
            if is_tv and not _stub_matches_tv_media_type(stub, mtype):
                continue
            seen.add(rid)
            filtered.append(stub)

    _absorb(data.get("results") or [])
    if is_tv and len(filtered) < target_count and total_pages > 1:
        cap_pages = min(total_pages, max_pages)
        for pg in range(2, cap_pages + 1):
            try:
                more = _tmdb_get(path, key, {"query": query, "include_adult": "false", "page": pg})
            except Exception:
                break
            _absorb(more.get("results") or [])
            if len(filtered) >= target_count:
                break
    return filtered, data


def _capitalize_genre_label(raw_name: str) -> str:
    txt = str(raw_name or "").strip()
    if not txt:
        return txt
    return txt[0].upper() + txt[1:] if txt[0].islower() else txt


def _localize_movie_genre_name(genre_id: Any, raw_name: str) -> str:
    try:
        gid = int(genre_id)
    except (ValueError, TypeError):
        return _capitalize_genre_label(raw_name)
    if gid in _MOVIE_GENRE_IT_OVERRIDES:
        return _MOVIE_GENRE_IT_OVERRIDES[gid]
    return _capitalize_genre_label(raw_name)


def _localize_tv_genre_name(genre_id: Any, raw_name: str) -> str:
    try:
        gid = int(genre_id)
    except (ValueError, TypeError):
        return _capitalize_genre_label(raw_name)
    if gid in _TV_GENRE_IT_OVERRIDES:
        return _TV_GENRE_IT_OVERRIDES[gid]
    return _capitalize_genre_label(raw_name)


def _format_person_role_it(dept: str, gender: Any, is_tv: bool) -> str:
    d = str(dept or "").strip().lower()
    g = int(gender) if str(gender or "").isdigit() else 0
    if d == "directing":
        return "Regista"
    if d in ("creator", "writing") and is_tv:
        return "Creatrice" if g == 1 else ("Creatore" if g == 2 else "Creatore/Regista")
    if d == "acting":
        return "Attrice" if g == 1 else ("Attore" if g == 2 else "Attore/Attrice")
    return "Creatore/Regista" if is_tv else "Regista"


def _is_relevant_discover_person(person: dict[str, Any], is_tv: bool) -> bool:
    dept = str(person.get("known_for_department") or "").strip().lower()
    allowed = {"acting", "directing", "creator", "writing"} if is_tv else {"acting", "directing"}
    if dept in allowed:
        return True
    if not dept:
        kf = person.get("known_for") or []
        target_media = "tv" if is_tv else "movie"
        return any(isinstance(k, dict) and k.get("media_type") == target_media for k in kf)
    return False


def _filter_person_credits_for_discover(cdata: dict[str, Any], is_tv: bool) -> list[dict[str, Any]]:
    """Keep only acting roles and directing/creating roles from TMDB person credits."""
    crew = cdata.get("crew") or []
    if is_tv:
        key_crew = [s for s in crew if isinstance(s, dict) and s.get("job") in ("Director", "Creator", "Series Director")]
    else:
        key_crew = [m for m in crew if isinstance(m, dict) and m.get("job") == "Director"]
    cast = [c for c in (cdata.get("cast") or []) if isinstance(c, dict)]
    return key_crew + cast


def suggest_tmdb_titles(
    query: str,
    api_key: str,
    media_type: str = "movie",
    limit: int = 8,
    include_people: bool = False,
) -> dict[str, Any]:
    """Lightweight TMDB autocomplete for 'Simili a...' (titles) and 'Cerca' (titles + people)."""
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "missing_key": True, "error": "API Key TMDB non configurata.", "items": [], "people": []}
    q = str(query or "").strip()
    if len(q) < 2:
        return {"ok": True, "items": [], "people": []}
    mtype = normalize_media_type(media_type)
    is_tv = is_tv_like(mtype)
    tmdb_mtype = to_tmdb_media_type(mtype)
    path = f"/search/{tmdb_mtype}"
    cap = max(1, min(int(limit or (5 if include_people else 8)), 15))
    person_data: dict[str, Any] = {}
    try:
        if include_people:
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_titles = pool.submit(_tmdb_get, path, key, {"query": q, "include_adult": "false", "page": 1})
                f_people = pool.submit(_tmdb_get, "/search/person", key, {"query": q, "include_adult": "false", "page": 1})
                data = f_titles.result()
                try:
                    person_data = f_people.result()
                except Exception:
                    person_data = {}
        else:
            data = _tmdb_get(path, key, {"query": q, "include_adult": "false", "page": 1})
        raw_results, _ = _fetch_paginated_search_stubs(
            path, key, q, mtype=mtype, target_count=cap, max_pages=3, first_page_data=data
        )
    except WikiHttpError as exc:
        if exc.status == 401:
            return {"ok": False, "missing_key": True, "error": "API Key TMDB non valida (401).", "items": [], "people": []}
        return {"ok": False, "error": f"Errore TMDB (HTTP {exc.status}).", "items": [], "people": []}
    except Exception as exc:
        return {"ok": False, "error": f"Errore connessione TMDB: {exc}", "items": [], "people": []}

    seen_ids: set[int] = set()
    items: list[dict[str, Any]] = []
    for stub in raw_results:
        if not isinstance(stub, dict):
            continue
        rid = stub.get("id")
        try:
            rid_int = int(rid)
        except (ValueError, TypeError):
            continue
        if rid_int <= 0 or rid_int in seen_ids:
            continue
        seen_ids.add(rid_int)
        title_it = str(
            (stub.get("name") if is_tv else stub.get("title"))
            or (stub.get("original_name") if is_tv else stub.get("original_title"))
            or ""
        ).strip()
        if not title_it:
            continue
        title_orig = str((stub.get("original_name") if is_tv else stub.get("original_title")) or "").strip()
        date_val = str((stub.get("first_air_date") if is_tv else stub.get("release_date")) or "").strip()
        poster_path = str(stub.get("poster_path") or "").strip()
        items.append(
            {
                "kind": "title",
                "id": rid_int,
                "media_type": mtype,
                "titolo_it": title_it,
                "titolo_orig": title_orig,
                "anno": _extract_year(date_val),
                "poster_url": f"https://image.tmdb.org/t/p/w92{poster_path}" if poster_path else "",
            }
        )
        if len(items) >= cap:
            break

    people: list[dict[str, Any]] = []
    if include_people:
        seen_pids: set[int] = set()
        for p in (person_data.get("results") or []):
            if not isinstance(p, dict) or not _is_relevant_discover_person(p, is_tv):
                continue
            try:
                pid_int = int(p.get("id"))
            except (ValueError, TypeError):
                continue
            if pid_int <= 0 or pid_int in seen_pids:
                continue
            name = str(p.get("name") or "").strip()
            if not name:
                continue
            seen_pids.add(pid_int)
            kf_all = [k for k in (p.get("known_for") or []) if isinstance(k, dict)]
            kf_matching = [k for k in kf_all if k.get("media_type") == tmdb_mtype]
            kf_src = kf_matching or kf_all
            kf_titles: list[str] = []
            for k in kf_src:
                kt = str(k.get("title") or k.get("name") or k.get("original_title") or k.get("original_name") or "").strip()
                if kt and kt not in kf_titles:
                    kf_titles.append(kt)
                if len(kf_titles) >= 2:
                    break
            profile_path = str(p.get("profile_path") or "").strip()
            people.append(
                {
                    "kind": "person",
                    "id": pid_int,
                    "media_type": mtype,
                    "name": name,
                    "role": _format_person_role_it(str(p.get("known_for_department") or ""), p.get("gender"), is_tv),
                    "known_for": ", ".join(kf_titles),
                    "profile_url": f"https://image.tmdb.org/t/p/w92{profile_path}" if profile_path else "",
                }
            )
            if len(people) >= 3:
                break

    res: dict[str, Any] = {"ok": True, "media_type": mtype, "items": items}
    if include_people:
        res["people"] = people
    return res


def search_tmdb_for_discover(
    query: str,
    api_key: str,
    media_type: str = "movie",
    person_id: int | None = None,
    limit: int = 30,
) -> dict[str, Any]:
    """Search TMDB strictly by title, director/creator, and actor/actress formatted as Discover cards."""
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "missing_key": True, "error": "API Key TMDB non configurata.", "items": []}
    mtype = normalize_media_type(media_type)
    is_tv = is_tv_like(mtype)
    tmdb_mtype = to_tmdb_media_type(mtype)
    cap = max(1, min(int(limit or 30), 50))
    q = str(query or "").strip()

    pid: int | None = None
    if person_id is not None and str(person_id).strip():
        try:
            pid_val = int(person_id)
            if pid_val > 0:
                pid = pid_val
        except (ValueError, TypeError):
            pid = None

    if pid is None and not q:
        return {"ok": True, "media_type": mtype, "items": [], "total": 0, "total_results": 0, "missing_summary_ids": []}

    raw_title_stubs: list[dict[str, Any]] = []
    raw_person_stubs: list[dict[str, Any]] = []

    try:
        if pid is not None:
            credits_path = f"/person/{pid}/{'tv_credits' if is_tv else 'movie_credits'}"
            cdata = _tmdb_get(credits_path, key)
            raw_person_stubs = _filter_person_credits_for_discover(cdata, is_tv)
            if is_tv:
                raw_person_stubs = [s for s in raw_person_stubs if _stub_matches_tv_media_type(s, mtype)]
        else:
            search_path = f"/search/{tmdb_mtype}"
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_titles = pool.submit(_tmdb_get, search_path, key, {"query": q, "include_adult": "false", "page": 1})
                f_people = pool.submit(_tmdb_get, "/search/person", key, {"query": q, "include_adult": "false", "page": 1})
                title_res = f_titles.result()
                try:
                    person_res = f_people.result()
                except Exception:
                    person_res = {}

            raw_title_stubs, _ = _fetch_paginated_search_stubs(
                search_path, key, q, mtype=mtype, target_count=cap, max_pages=3, first_page_data=title_res
            )
            relevant_people = [
                p for p in (person_res.get("results") or [])
                if isinstance(p, dict) and p.get("id") and _is_relevant_discover_person(p, is_tv)
            ][:3]

            if relevant_people:
                credits_suffix = "tv_credits" if is_tv else "movie_credits"
                with ThreadPoolExecutor(max_workers=3) as pool:
                    futs = [
                        pool.submit(_tmdb_get, f"/person/{int(p['id'])}/{credits_suffix}", key)
                        for p in relevant_people
                    ]
                    for fut in futs:
                        try:
                            cdata = fut.result()
                        except Exception:
                            continue
                        credits_stubs = _filter_person_credits_for_discover(cdata, is_tv)
                        if is_tv:
                            credits_stubs = [s for s in credits_stubs if _stub_matches_tv_media_type(s, mtype)]
                        raw_person_stubs.extend(credits_stubs)
    except WikiHttpError as exc:
        if exc.status == 401:
            return {"ok": False, "missing_key": True, "error": "API Key TMDB non valida (401).", "items": []}
        if exc.status == 429:
            return {"ok": False, "error": "Limite richieste TMDB superato (429). Riprova tra poco.", "items": []}
        return {"ok": False, "error": f"Errore TMDB (HTTP {exc.status}).", "items": []}
    except Exception as exc:
        return {"ok": False, "error": f"Errore connessione TMDB: {exc}", "items": []}

    # Deduplicate by TMDB id, keeping track of match origin for relevance ordering
    merged_by_id: dict[int, tuple[dict[str, Any], bool, bool]] = {}
    for stub in raw_title_stubs:
        try:
            rid = int(stub.get("id"))
        except (ValueError, TypeError):
            continue
        if rid <= 0:
            continue
        if rid not in merged_by_id:
            merged_by_id[rid] = (stub, True, False)

    for stub in raw_person_stubs:
        try:
            rid = int(stub.get("id"))
        except (ValueError, TypeError):
            continue
        if rid <= 0:
            continue
        if rid in merged_by_id:
            prev_stub, from_t, _ = merged_by_id[rid]
            merged_by_id[rid] = (prev_stub, from_t, True)
        else:
            merged_by_id[rid] = (stub, False, True)

    q_low = q.lower()

    def _rank_key(entry: tuple[dict[str, Any], bool, bool]) -> tuple[int, float, int]:
        stub, from_title, from_person = entry
        pop = float(stub.get("popularity") or 0.0)
        votes = int(stub.get("vote_count") or 0)
        if pid is not None:
            return (0, -pop, -votes)
        t_it = str((stub.get("name") if is_tv else stub.get("title")) or "").strip().lower()
        t_orig = str((stub.get("original_name") if is_tv else stub.get("original_title")) or "").strip().lower()
        if q_low and (t_it == q_low or t_orig == q_low):
            tier = 0
        elif from_person or (q_low and (q_low in t_it or q_low in t_orig)):
            tier = 1
        elif from_title:
            tier = 2
        else:
            tier = 3
        return (tier, -pop, -votes)

    ranked_stubs = [e[0] for e in sorted(merged_by_id.values(), key=_rank_key)][:cap]

    try:
        genres_list = get_tmdb_genres(key, media_type=mtype)
    except Exception:
        genres_list = []
    genre_map = {int(g["id"]): str(g["name"]) for g in genres_list if g.get("id") and g.get("name")}

    items: list[dict[str, Any]] = []
    missing_summary_ids: list[int] = []
    for stub in ranked_stubs:
        rid_int = int(stub["id"])
        item = _format_discover_movie_as_unified(stub, genre_map, media_type=mtype)
        if is_tv:
            cached_tv = _get_cached_tv_summary(rid_int)
            if cached_tv is not None:
                item["stagioni"] = cached_tv.get("stagioni")
                item["episodi"] = cached_tv.get("episodi")
                item["seasons"] = cached_tv.get("seasons") or []
                if cached_tv.get("last_episode_air_date"):
                    item["last_episode_air_date"] = cached_tv["last_episode_air_date"]
                if cached_tv.get("durata_min"):
                    item["durata_min"] = cached_tv["durata_min"]
                item["popularity"] = float(cached_tv.get("popularity") or stub.get("popularity") or 0.0)
                item["summary_cached"] = True
            else:
                item["summary_cached"] = False
                missing_summary_ids.append(rid_int)
        else:
            cached_m = _get_cached_movie_summary(rid_int)
            if cached_m is not None:
                if cached_m.get("regista"):
                    item["regista"] = cached_m["regista"]
                if cached_m.get("durata_min"):
                    item["durata_min"] = cached_m["durata_min"]
                if cached_m.get("paese"):
                    item["paese"] = cached_m["paese"]
                item["summary_cached"] = True
            else:
                item["summary_cached"] = False
                missing_summary_ids.append(rid_int)
        items.append(item)

    return {
        "ok": True,
        "media_type": mtype,
        "items": items,
        "total": len(items),
        "total_results": len(items),
        "missing_summary_ids": missing_summary_ids,
    }


def _collect_filtered_recommendations(
    item_id: int,
    key: str,
    mtype: str,
    *,
    target_count: int,
    similar_threshold: int,
    raise_on_401: bool = False,
) -> list[dict[str, Any]]:
    """Collect /recommendations (and /similar fallback) filtered on genre 16 with max 3 compensatory pages."""
    is_tv = is_tv_like(mtype)
    tmdb_mtype = to_tmdb_media_type(mtype)
    rec_path = f"/{tmdb_mtype}/{int(item_id)}/recommendations"
    sim_path = f"/{tmdb_mtype}/{int(item_id)}/similar"
    seen_ids: set[int] = {int(item_id)}
    collected: list[dict[str, Any]] = []

    def _absorb(results: list[Any]) -> None:
        for stub in results:
            if not isinstance(stub, dict):
                continue
            try:
                rid_int = int(stub.get("id"))
            except (ValueError, TypeError):
                continue
            if rid_int <= 0 or rid_int in seen_ids:
                continue
            if is_tv and not _stub_matches_tv_media_type(stub, mtype):
                continue
            seen_ids.add(rid_int)
            collected.append(stub)

    rec_total_pages = 1
    try:
        rec_data = _tmdb_get(rec_path, key, {"page": 1})
        rec_total_pages = max(1, int(rec_data.get("total_pages") or 1))
        _absorb(rec_data.get("results") or [])
    except WikiHttpError as exc:
        if raise_on_401 and exc.status == 401:
            raise
    except Exception:
        pass

    if is_tv and len(collected) < target_count and rec_total_pages > 1:
        for pg in range(2, min(rec_total_pages, 3) + 1):
            try:
                more = _tmdb_get(rec_path, key, {"page": pg})
            except Exception:
                break
            _absorb(more.get("results") or [])
            if len(collected) >= target_count:
                break

    if len(collected) < similar_threshold:
        sim_total_pages = 1
        try:
            sim_data = _tmdb_get(sim_path, key, {"page": 1})
            sim_total_pages = max(1, int(sim_data.get("total_pages") or 1))
            _absorb(sim_data.get("results") or [])
        except Exception:
            pass
        if is_tv and len(collected) < target_count and sim_total_pages > 1:
            for pg in range(2, min(sim_total_pages, 3) + 1):
                try:
                    more = _tmdb_get(sim_path, key, {"page": pg})
                except Exception:
                    break
                _absorb(more.get("results") or [])
                if len(collected) >= target_count:
                    break

    return collected


def get_tmdb_recommendations_for_discover(
    item_id: int,
    api_key: str,
    media_type: str = "movie",
    limit: int = 20,
) -> dict[str, Any]:
    """Fetch TMDB recommendations (fallback /similar) formatted as full Discover cards."""
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "missing_key": True, "error": "API Key TMDB non configurata.", "items": []}
    mtype = normalize_media_type(media_type)
    is_tv = is_tv_like(mtype)
    cap = max(1, min(int(limit or 20), 40))

    try:
        raw_items = _collect_filtered_recommendations(
            item_id, key, mtype, target_count=cap, similar_threshold=6, raise_on_401=True
        )
    except WikiHttpError as exc:
        if exc.status == 401:
            return {"ok": False, "missing_key": True, "error": "API Key TMDB non valida (401).", "items": []}
        raw_items = []

    try:
        genres_list = get_tmdb_genres(key, media_type=mtype)
    except Exception:
        genres_list = []
    genre_map = {int(g["id"]): str(g["name"]) for g in genres_list if g.get("id") and g.get("name")}

    items: list[dict[str, Any]] = []
    missing_summary_ids: list[int] = []

    for stub in raw_items:
        rid_int = int(stub["id"])
        item = _format_discover_movie_as_unified(stub, genre_map, media_type=mtype)
        if is_tv:
            cached_tv = _get_cached_tv_summary(rid_int)
            if cached_tv is not None:
                item["stagioni"] = cached_tv.get("stagioni")
                item["episodi"] = cached_tv.get("episodi")
                item["seasons"] = cached_tv.get("seasons") or []
                if cached_tv.get("last_episode_air_date"):
                    item["last_episode_air_date"] = cached_tv["last_episode_air_date"]
                if cached_tv.get("durata_min"):
                    item["durata_min"] = cached_tv["durata_min"]
                item["popularity"] = float(cached_tv.get("popularity") or stub.get("popularity") or 0.0)
                item["summary_cached"] = True
            else:
                item["summary_cached"] = False
                missing_summary_ids.append(rid_int)
        else:
            cached_m = _get_cached_movie_summary(rid_int)
            if cached_m is not None:
                if cached_m.get("regista"):
                    item["regista"] = cached_m["regista"]
                if cached_m.get("durata_min"):
                    item["durata_min"] = cached_m["durata_min"]
                if cached_m.get("paese"):
                    item["paese"] = cached_m["paese"]
                item["summary_cached"] = True
            else:
                item["summary_cached"] = False
                missing_summary_ids.append(rid_int)
        items.append(item)
        if len(items) >= cap:
            break

    return {
        "ok": True,
        "media_type": mtype,
        "items": items,
        "total": len(items),
        "total_results": len(items),
        "missing_summary_ids": missing_summary_ids,
    }


def get_tmdb_recommendations(
    item_id: int,
    api_key: str,
    media_type: str = "movie",
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Fetch up to `limit` TMDB recommendations (integrating /similar when fewer than 4)."""
    key = (api_key or "").strip()
    if not key:
        return []
    mtype = normalize_media_type(media_type)
    is_tv = is_tv_like(mtype)
    raw_items = _collect_filtered_recommendations(
        item_id, key, mtype, target_count=limit, similar_threshold=4, raise_on_401=False
    )

    out: list[dict[str, Any]] = []
    for stub in raw_items:
        rid_int = int(stub["id"])
        title_it = str((stub.get("name") if is_tv else stub.get("title")) or (stub.get("original_name") if is_tv else stub.get("original_title")) or "").strip()
        if not title_it:
            continue
        title_orig = str((stub.get("original_name") if is_tv else stub.get("original_title")) or "").strip()
        date_val = str((stub.get("first_air_date") if is_tv else stub.get("release_date")) or "").strip()
        vote_avg = stub.get("vote_average")
        vote_cnt = int(stub.get("vote_count") or 0)
        tmdb_vote = round(float(vote_avg), 1) if (vote_avg and vote_cnt > 0) else None
        poster_path = str(stub.get("poster_path") or "").strip()
        out.append(
            {
                "id": rid_int,
                "media_type": mtype,
                "titolo_it": title_it,
                "titolo_orig": title_orig,
                "anno": _extract_year(date_val),
                "tmdb_vote": tmdb_vote,
                "tmdb_vote_count": vote_cnt,
                "poster_path": poster_path,
                "poster_url": f"https://image.tmdb.org/t/p/w185{poster_path}" if poster_path else "",
                "poster_hd_url": f"https://image.tmdb.org/t/p/original{poster_path}" if poster_path else "",
            }
        )
        if len(out) >= limit:
            break
    return out


def get_tmdb_movie_detail(movie_id: int, api_key: str) -> dict[str, Any]:
    """Fetch full TMDB movie details including Italian overview, runtime, credits, and best trailer."""
    key = (api_key or "").strip()
    if not key:
        raise ValueError("API Key TMDB non configurata.")
    data = _tmdb_get(
        f"/movie/{int(movie_id)}",
        key,
        {"append_to_response": "credits,videos", "include_video_language": "it,en,null"},
    )
    orig_lang = str(data.get("original_language") or "").strip().lower()
    trailer = _pick_best_trailer(data.get("videos"), orig_lang)
    if not trailer or trailer.get("lang") != "it":
        try:
            all_videos = _tmdb_get_all_videos(f"/movie/{int(movie_id)}/videos", key)
            data["videos"] = _merge_video_payloads(data.get("videos"), all_videos)
        except Exception:
            pass
    return _normalize_tmdb_movie(data)


def _extract_released_seasons(raw_seasons: Any, today_str: str | None = None) -> list[dict[str, Any]]:
    """Extract released TV seasons (excluding Specials, 0 episodes, and future air_dates), sorted asc."""
    if not isinstance(raw_seasons, list):
        return []
    cutoff = today_str or datetime.now().strftime("%Y-%m-%d")
    out: list[dict[str, Any]] = []
    for s in raw_seasons:
        if not isinstance(s, dict):
            continue
        snum = s.get("season_number")
        try:
            snum_int = int(snum)
        except (ValueError, TypeError):
            continue
        if snum_int <= 0:
            continue
        ep_cnt = s.get("episode_count")
        try:
            ep_cnt_int = int(ep_cnt)
        except (ValueError, TypeError):
            ep_cnt_int = 0
        if ep_cnt_int <= 0:
            continue
        air_date = str(s.get("air_date") or "").strip()
        if air_date and air_date > cutoff:
            continue
        out.append(
            {
                "season_number": snum_int,
                "episode_count": ep_cnt_int,
                "air_date": air_date,
                "year": _extract_year(air_date),
                "name": str(s.get("name") or "").strip(),
            }
        )
    out.sort(key=lambda item: item["season_number"])
    return out


def _normalize_tmdb_tv(show: dict[str, Any]) -> dict[str, Any]:
    """Convert a TMDB TV show payload (with optional credits) into the UI card/detail shape."""
    sid = show.get("id")
    credits = show.get("credits") or {}
    cast = credits.get("cast") or []

    creators = [c.get("name", "").strip() for c in (show.get("created_by") or []) if c.get("name")]
    creator_objs: list[dict[str, Any]] = []
    seen_cr_ids: set[int] = set()
    for c in (show.get("created_by") or []):
        if not isinstance(c, dict):
            continue
        c_name = str(c.get("name") or "").strip()
        try:
            c_id_int = int(c.get("id"))
        except (ValueError, TypeError):
            c_id_int = 0
        if c_name and c_id_int > 0 and c_id_int not in seen_cr_ids:
            seen_cr_ids.add(c_id_int)
            creator_objs.append({"id": c_id_int, "name": c_name})
    cast_names = [c.get("name", "").strip() for c in cast[:12] if c.get("name")]
    countries = [c.get("name", "").strip() for c in (show.get("production_countries") or []) if c.get("name")]
    country_codes = [
        c.get("iso_3166_1", "").strip().upper()
        for c in (show.get("production_countries") or [])
        if c.get("iso_3166_1")
    ]
    if not country_codes:
        country_codes = [str(c).strip().upper() for c in (show.get("origin_country") or []) if str(c).strip()]
    if not countries and country_codes:
        countries = list(country_codes)
    genres = [
        _localize_tv_genre_name(g.get("id"), str(g.get("name") or "").strip())
        for g in (show.get("genres") or [])
        if g.get("name")
    ]
    genre_ids = [int(g["id"]) for g in (show.get("genres") or []) if g.get("id")]

    first_air = str(show.get("first_air_date") or "").strip()
    vote_avg = show.get("vote_average")
    vote_cnt = int(show.get("vote_count") or 0)
    tmdb_vote = round(float(vote_avg), 1) if (vote_avg and vote_cnt > 0) else None
    poster_path = str(show.get("poster_path") or "").strip()
    poster_url = f"https://image.tmdb.org/t/p/w342{poster_path}" if poster_path else ""
    poster_hd_url = f"https://image.tmdb.org/t/p/original{poster_path}" if poster_path else ""
    orig_lang = str(show.get("original_language") or "").strip().lower()
    trailer = _pick_best_trailer(show.get("videos"), orig_lang)
    seasons_count = show.get("number_of_seasons")
    episodes = show.get("number_of_episodes")
    today_str = datetime.now().strftime("%Y-%m-%d")
    released_seasons = _extract_released_seasons(show.get("seasons"), today_str=today_str)
    last_ep = show.get("last_episode_to_air")
    last_ep_air_date = str(last_ep.get("air_date") or "").strip() if isinstance(last_ep, dict) else ""

    return {
        "id": sid,
        "media_type": "tv",
        "source": "tmdb",
        "titolo_it": str(show.get("name") or show.get("original_name") or "(Senza titolo)"),
        "titolo_orig": str(show.get("original_name") or ""),
        "original_language": orig_lang,
        "anno": _extract_year(first_air),
        "release_date": first_air,
        "last_episode_air_date": last_ep_air_date,
        "popularity": float(show.get("popularity") or 0.0),
        "durata_min": None,
        "stagioni": int(seasons_count) if isinstance(seasons_count, int) and seasons_count > 0 else None,
        "episodi": int(episodes) if isinstance(episodes, int) and episodes > 0 else None,
        "seasons": released_seasons,
        "paese": ", ".join(countries),
        "origin_country_codes": country_codes,
        "generi": ", ".join(genres),
        "genre_ids": genre_ids,
        "regista": ", ".join(dict.fromkeys(creators)),
        "creator_ids": creator_objs,
        "cast": ", ".join(dict.fromkeys(cast_names)),
        "recensione": (show.get("overview") or "").strip(),
        "tmdb_vote": tmdb_vote,
        "tmdb_vote_count": vote_cnt,
        "poster_path": poster_path,
        "poster_url": poster_url,
        "poster_hd_url": poster_hd_url,
        "trailer": trailer,
        "tmdb_url": f"https://www.themoviedb.org/tv/{sid}" if sid else "https://www.themoviedb.org/",
    }


def _get_cached_tv_detail(tv_id: int, api_key: str) -> dict[str, Any] | None:
    cache_key = (api_key, int(tv_id))
    now = time.monotonic()
    with _TV_DETAIL_CACHE_LOCK:
        entry = _TV_DETAIL_CACHE.get(cache_key)
        if entry and (now - entry[0]) < _TV_DETAIL_CACHE_TTL_SEC:
            return dict(entry[1])
    return None


def _set_cached_tv_detail(tv_id: int, api_key: str, detail: dict[str, Any]) -> None:
    cache_key = (api_key, int(tv_id))
    with _TV_DETAIL_CACHE_LOCK:
        _TV_DETAIL_CACHE[cache_key] = (time.monotonic(), dict(detail))


def get_tmdb_tv_detail(tv_id: int, api_key: str) -> dict[str, Any]:
    """Fetch full TMDB TV show details including Italian overview, seasons/episodes, credits, and best trailer."""
    key = (api_key or "").strip()
    if not key:
        raise ValueError("API Key TMDB non configurata.")
    cached = _get_cached_tv_detail(int(tv_id), key)
    if cached is not None:
        return cached
    data = _tmdb_get(
        f"/tv/{int(tv_id)}",
        key,
        {"append_to_response": "credits,videos", "include_video_language": "it,en,null"},
    )
    orig_lang = str(data.get("original_language") or "").strip().lower()
    trailer = _pick_best_trailer(data.get("videos"), orig_lang)
    if not trailer or trailer.get("lang") != "it":
        try:
            all_videos = _tmdb_get_all_videos(f"/tv/{int(tv_id)}/videos", key)
            data["videos"] = _merge_video_payloads(data.get("videos"), all_videos)
        except Exception:
            pass
    norm = _normalize_tmdb_tv(data)
    _set_cached_tv_detail(int(tv_id), key, norm)
    return norm


def _get_tv_summary_cache_path():
    return get_user_data_dir() / "cache" / "tv_summary.json"


def _load_tv_summary_cache_locked() -> None:
    global _TV_SUMMARY_CACHE_LOADED
    if _TV_SUMMARY_CACHE_LOADED:
        return
    _TV_SUMMARY_CACHE_LOADED = True
    path = _get_tv_summary_cache_path()
    if not path.is_file():
        return
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(raw, dict):
        return
    now = time.time()
    for k, v in raw.items():
        if not isinstance(v, dict):
            continue
        try:
            updated_at = float(v.get("updated_at") or 0.0)
        except (ValueError, TypeError):
            continue
        if (now - updated_at) < _TV_SUMMARY_CACHE_TTL_SEC:
            raw_dur = v.get("durata_min")
            _TV_SUMMARY_CACHE[str(k)] = {
                "stagioni": v.get("stagioni"),
                "episodi": v.get("episodi"),
                "seasons": v.get("seasons") if isinstance(v.get("seasons"), list) else [],
                "last_episode_air_date": str(v.get("last_episode_air_date") or "").strip(),
                "durata_min": int(raw_dur) if isinstance(raw_dur, (int, float)) and int(raw_dur) > 0 else None,
                "popularity": float(v.get("popularity") or 0.0),
                "updated_at": updated_at,
            }


def _save_tv_summary_cache_locked() -> None:
    path = _get_tv_summary_cache_path()
    now = time.time()
    payload: dict[str, dict[str, Any]] = {}
    for k, v in list(_TV_SUMMARY_CACHE.items()):
        try:
            updated_at = float(v.get("updated_at") or 0.0)
        except (ValueError, TypeError):
            del _TV_SUMMARY_CACHE[k]
            continue
        if (now - updated_at) < _TV_SUMMARY_CACHE_TTL_SEC:
            raw_dur = v.get("durata_min")
            payload[str(k)] = {
                "stagioni": v.get("stagioni"),
                "episodi": v.get("episodi"),
                "seasons": v.get("seasons") if isinstance(v.get("seasons"), list) else [],
                "last_episode_air_date": str(v.get("last_episode_air_date") or "").strip(),
                "durata_min": int(raw_dur) if isinstance(raw_dur, (int, float)) and int(raw_dur) > 0 else None,
                "popularity": float(v.get("popularity") or 0.0),
                "updated_at": updated_at,
            }
        else:
            del _TV_SUMMARY_CACHE[k]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, path)
    except OSError:
        pass


def _get_cached_tv_summary(tv_id: int) -> dict[str, Any] | None:
    sid = str(int(tv_id))
    now = time.time()
    with _TV_SUMMARY_CACHE_LOCK:
        _load_tv_summary_cache_locked()
        entry = _TV_SUMMARY_CACHE.get(sid)
        if not entry:
            return None
        if (now - float(entry.get("updated_at") or 0.0)) < _TV_SUMMARY_CACHE_TTL_SEC:
            return dict(entry)
        _TV_SUMMARY_CACHE.pop(sid, None)
        return None


def _extract_tv_episode_runtime(data: dict[str, Any]) -> int | None:
    raw_list = data.get("episode_run_time")
    if isinstance(raw_list, list):
        valid = [int(x) for x in raw_list if isinstance(x, (int, float)) and int(x) > 0]
        if valid:
            return round(sum(valid) / len(valid))
    last_ep = data.get("last_episode_to_air")
    if isinstance(last_ep, dict):
        rt = last_ep.get("runtime")
        if isinstance(rt, (int, float)) and int(rt) > 0:
            return int(rt)
    return None


def _extract_tv_summary_fields(data: dict[str, Any], today_str: str | None = None) -> dict[str, Any]:
    seasons_count = data.get("number_of_seasons")
    episodes = data.get("number_of_episodes")
    last_ep = data.get("last_episode_to_air")
    last_ep_air_date = str(last_ep.get("air_date") or "").strip() if isinstance(last_ep, dict) else ""
    cutoff = today_str or datetime.now().strftime("%Y-%m-%d")
    released_seasons = _extract_released_seasons(data.get("seasons"), today_str=cutoff)
    return {
        "stagioni": int(seasons_count) if isinstance(seasons_count, int) and seasons_count > 0 else None,
        "episodi": int(episodes) if isinstance(episodes, int) and episodes > 0 else None,
        "seasons": released_seasons,
        "last_episode_air_date": last_ep_air_date,
        "durata_min": _extract_tv_episode_runtime(data),
        "popularity": float(data.get("popularity") or 0.0),
        "updated_at": time.time(),
    }


def _set_cached_tv_summary(tv_id: int, summary: dict[str, Any], persist: bool = True) -> None:
    sid = str(int(tv_id))
    raw_dur = summary.get("durata_min")
    minimal = {
        "stagioni": summary.get("stagioni"),
        "episodi": summary.get("episodi"),
        "seasons": summary.get("seasons") if isinstance(summary.get("seasons"), list) else [],
        "last_episode_air_date": str(summary.get("last_episode_air_date") or "").strip(),
        "durata_min": int(raw_dur) if isinstance(raw_dur, (int, float)) and int(raw_dur) > 0 else None,
        "popularity": float(summary.get("popularity") or 0.0),
        "updated_at": float(summary.get("updated_at") or time.time()),
    }
    with _TV_SUMMARY_CACHE_LOCK:
        _load_tv_summary_cache_locked()
        _TV_SUMMARY_CACHE[sid] = minimal
        if persist:
            _save_tv_summary_cache_locked()


def _get_tmdb_tv_summary_cached(tv_id: int, api_key: str, persist: bool = True) -> dict[str, Any] | None:
    """Lightweight /tv/{id}?language=it-IT fetch using dedicated disk-backed summary cache."""
    key = (api_key or "").strip()
    if not key:
        return None
    cached = _get_cached_tv_summary(int(tv_id))
    if cached is not None:
        return cached
    try:
        data = _tmdb_get(f"/tv/{int(tv_id)}", key)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    summary = _extract_tv_summary_fields(data)
    _set_cached_tv_summary(int(tv_id), summary, persist=persist)
    return summary


def fetch_tmdb_tv_summaries_batch(ids: list[int], api_key: str) -> dict[str, Any]:
    """Return minimal TV summaries for given IDs, fetching only cache misses and persisting once."""
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "missing_key": True, "error": "API Key TMDB non configurata.", "summaries": {}}

    clean_ids: list[int] = []
    seen: set[int] = set()
    for raw in ids:
        try:
            iid = int(raw)
        except (ValueError, TypeError):
            continue
        if iid <= 0 or iid in seen:
            continue
        seen.add(iid)
        clean_ids.append(iid)
        if len(clean_ids) >= 60:
            break

    summaries: dict[str, dict[str, Any]] = {}
    missing: list[int] = []
    for sid in clean_ids:
        cached = _get_cached_tv_summary(sid)
        if cached is not None:
            summaries[str(sid)] = cached
        else:
            missing.append(sid)

    cached_count = len(summaries)
    fetched_count = 0
    if missing:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = {sid: pool.submit(_tmdb_get, f"/tv/{sid}", key) for sid in missing}
            new_entries: dict[int, dict[str, Any]] = {}
            today_str = datetime.now().strftime("%Y-%m-%d")
            for sid, fut in futs.items():
                try:
                    data = fut.result()
                except Exception:
                    continue
                if isinstance(data, dict):
                    summary = _extract_tv_summary_fields(data, today_str=today_str)
                    new_entries[sid] = summary
                    summaries[str(sid)] = summary
            if new_entries:
                fetched_count = len(new_entries)
                with _TV_SUMMARY_CACHE_LOCK:
                    _load_tv_summary_cache_locked()
                    for sid, summary in new_entries.items():
                        _TV_SUMMARY_CACHE[str(sid)] = summary
                    _save_tv_summary_cache_locked()

    return {
        "ok": True,
        "summaries": summaries,
        "cached": cached_count,
        "fetched": fetched_count,
    }


def _get_movie_summary_cache_path():
    return get_user_data_dir() / "cache" / "movie_summary.json"


def _load_movie_summary_cache_locked() -> None:
    global _MOVIE_SUMMARY_CACHE_LOADED
    if _MOVIE_SUMMARY_CACHE_LOADED:
        return
    _MOVIE_SUMMARY_CACHE_LOADED = True
    path = _get_movie_summary_cache_path()
    if not path.is_file():
        return
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(raw, dict):
        return
    now = time.time()
    for k, v in raw.items():
        if not isinstance(v, dict):
            continue
        try:
            updated_at = float(v.get("updated_at") or 0.0)
        except (ValueError, TypeError):
            continue
        if (now - updated_at) < _MOVIE_SUMMARY_CACHE_TTL_SEC:
            raw_dur = v.get("durata_min")
            _MOVIE_SUMMARY_CACHE[str(k)] = {
                "regista": str(v.get("regista") or "").strip(),
                "durata_min": int(raw_dur) if isinstance(raw_dur, (int, float)) and int(raw_dur) > 0 else None,
                "paese": str(v.get("paese") or "").strip(),
                "release_date": str(v.get("release_date") or "").strip(),
                "updated_at": updated_at,
            }


def _save_movie_summary_cache_locked() -> None:
    path = _get_movie_summary_cache_path()
    now = time.time()
    payload: dict[str, dict[str, Any]] = {}
    for k, v in list(_MOVIE_SUMMARY_CACHE.items()):
        try:
            updated_at = float(v.get("updated_at") or 0.0)
        except (ValueError, TypeError):
            del _MOVIE_SUMMARY_CACHE[k]
            continue
        if (now - updated_at) < _MOVIE_SUMMARY_CACHE_TTL_SEC:
            raw_dur = v.get("durata_min")
            payload[str(k)] = {
                "regista": str(v.get("regista") or "").strip(),
                "durata_min": int(raw_dur) if isinstance(raw_dur, (int, float)) and int(raw_dur) > 0 else None,
                "paese": str(v.get("paese") or "").strip(),
                "release_date": str(v.get("release_date") or "").strip(),
                "updated_at": updated_at,
            }
        else:
            del _MOVIE_SUMMARY_CACHE[k]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, path)
    except OSError:
        pass


def _get_cached_movie_summary(movie_id: int) -> dict[str, Any] | None:
    mid = str(int(movie_id))
    now = time.time()
    with _MOVIE_SUMMARY_CACHE_LOCK:
        _load_movie_summary_cache_locked()
        entry = _MOVIE_SUMMARY_CACHE.get(mid)
        if not entry:
            return None
        if (now - float(entry.get("updated_at") or 0.0)) < _MOVIE_SUMMARY_CACHE_TTL_SEC:
            return dict(entry)
        _MOVIE_SUMMARY_CACHE.pop(mid, None)
        return None


def _extract_movie_summary_fields(data: dict[str, Any]) -> dict[str, Any]:
    credits = data.get("credits") or {}
    crew = credits.get("crew") or []
    directors = [str(c.get("name") or "").strip() for c in crew if c.get("job") == "Director" and c.get("name")]
    countries = [str(c.get("name") or "").strip() for c in (data.get("production_countries") or []) if c.get("name")]
    raw_rt = data.get("runtime")
    return {
        "regista": ", ".join(dict.fromkeys(directors)),
        "durata_min": int(raw_rt) if isinstance(raw_rt, (int, float)) and int(raw_rt) > 0 else None,
        "paese": ", ".join(countries),
        "release_date": str(data.get("release_date") or "").strip(),
        "updated_at": time.time(),
    }


def fetch_tmdb_movie_summaries_batch(ids: list[int], api_key: str) -> dict[str, Any]:
    """Return minimal movie summaries (director, runtime, countries) using a disk-backed cache."""
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "missing_key": True, "error": "API Key TMDB non configurata.", "summaries": {}}

    clean_ids: list[int] = []
    seen: set[int] = set()
    for raw in ids:
        try:
            iid = int(raw)
        except (ValueError, TypeError):
            continue
        if iid <= 0 or iid in seen:
            continue
        seen.add(iid)
        clean_ids.append(iid)
        if len(clean_ids) >= 60:
            break

    summaries: dict[str, dict[str, Any]] = {}
    missing: list[int] = []
    for mid in clean_ids:
        cached = _get_cached_movie_summary(mid)
        if cached is not None:
            summaries[str(mid)] = cached
        else:
            missing.append(mid)

    cached_count = len(summaries)
    fetched_count = 0
    if missing:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = {
                mid: pool.submit(_tmdb_get, f"/movie/{mid}", key, {"append_to_response": "credits"})
                for mid in missing
            }
            new_entries: dict[int, dict[str, Any]] = {}
            for mid, fut in futs.items():
                try:
                    data = fut.result()
                except Exception:
                    continue
                if isinstance(data, dict):
                    summary = _extract_movie_summary_fields(data)
                    new_entries[mid] = summary
                    summaries[str(mid)] = summary
            if new_entries:
                fetched_count = len(new_entries)
                with _MOVIE_SUMMARY_CACHE_LOCK:
                    _load_movie_summary_cache_locked()
                    for mid, summary in new_entries.items():
                        _MOVIE_SUMMARY_CACHE[str(mid)] = summary
                    _save_movie_summary_cache_locked()

    return {
        "ok": True,
        "summaries": summaries,
        "cached": cached_count,
        "fetched": fetched_count,
    }


def _safe_tv_detail(show_stub: dict[str, Any], api_key: str) -> dict[str, Any]:
    sid = show_stub.get("id")
    if not sid:
        return _normalize_tmdb_tv(show_stub)
    try:
        return get_tmdb_tv_detail(int(sid), api_key)
    except Exception:
        return _normalize_tmdb_tv(show_stub)


def _matches_tv_filters(item: dict[str, Any], flt: dict[str, Any], mtype: str) -> bool:
    """Apply optional TV/Anime filters app-side."""
    if not _stub_matches_tv_media_type(item, mtype):
        return False
    y_min = int(flt["year_min"]) if str(flt.get("year_min") or "").strip().isdigit() else None
    y_max = int(flt["year_max"]) if str(flt.get("year_max") or "").strip().isdigit() else None
    genre_id = int(flt["genre"]) if str(flt.get("genre") or "").strip().isdigit() else None
    country_q = _normalize_country_code(str(flt.get("country") or flt.get("paese") or ""))
    vote_min_raw = str(flt.get("vote_min") or "").strip()
    try:
        vote_min = float(vote_min_raw) if vote_min_raw else None
    except ValueError:
        vote_min = None
    person_q = str(flt.get("person") or "").strip().lower()

    if y_min is not None and (item.get("anno") is None or int(item["anno"]) < y_min):
        return False
    if y_max is not None and (item.get("anno") is None or int(item["anno"]) > y_max):
        return False
    if genre_id is not None and genre_id not in (item.get("genre_ids") or []):
        return False
    if country_q:
        codes = item.get("origin_country_codes") or []
        paese_str = str(item.get("paese") or "").upper()
        if country_q not in codes and country_q not in paese_str:
            return False
    if vote_min is not None and (item.get("tmdb_vote") is None or float(item["tmdb_vote"]) < vote_min):
        return False
    if person_q:
        creators = str(item.get("creatori_regia") or item.get("regista") or "")
        if mtype == "anime":
            haystack = creators.lower()
        else:
            haystack = f"{creators} {item.get('cast') or ''}".lower()
        if person_q not in haystack:
            return False
    return True


def _discover_tmdb_tv(api_key: str, filters: dict[str, Any], mtype: str) -> dict[str, Any]:
    """Filter-only discovery for TV/Anime via /discover/tv (or /person/{id}/tv_credits when person is set)."""
    person_name = str(filters.get("person") or "").strip()
    group_label = "Anime (TMDB)" if mtype == "anime" else "Serie TV (TMDB)"

    if person_name:
        pdata = _tmdb_get("/search/person", api_key, {"query": person_name, "include_adult": "false"})
        p_results = (pdata.get("results") or [])[:2]
        if not p_results:
            return {"groups": [], "media_type": mtype}
        raw_stubs: list[dict[str, Any]] = []
        seen_sids: set[int] = set()
        crew_sids: set[int] = set()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = [
                pool.submit(_tmdb_get, f"/person/{int(p['id'])}/tv_credits", api_key)
                for p in p_results
                if p.get("id")
            ]
            for fut in futs:
                try:
                    cdata = fut.result()
                except Exception:
                    continue
                for s in (cdata.get("crew") or []):
                    sid = s.get("id")
                    if sid and _stub_matches_tv_media_type(s, mtype):
                        crew_sids.add(int(sid))
                        if sid not in seen_sids:
                            seen_sids.add(sid)
                            raw_stubs.append(s)
                if mtype != "anime":
                    for s in (cdata.get("cast") or []):
                        sid = s.get("id")
                        if sid and sid not in seen_sids and _stub_matches_tv_media_type(s, mtype):
                            seen_sids.add(sid)
                            raw_stubs.append(s)
        raw_stubs = [s for s in raw_stubs if _stub_matches_pre_filters(s, filters, is_tv=True)]
        raw_stubs.sort(
            key=lambda s: (
                1 if (s.get("id") and int(s["id"]) in crew_sids) else 0,
                float(s.get("popularity") or 0),
                int(s.get("vote_count") or 0),
            ),
            reverse=True,
        )
        raw_stubs = raw_stubs[:20]
        if not raw_stubs:
            return {"groups": [], "media_type": mtype}
        with ThreadPoolExecutor(max_workers=8) as pool:
            enriched_all = [f.result() for f in [pool.submit(_safe_tv_detail, s, api_key) for s in raw_stubs]]
        flt_no_person = {k: v for k, v in filters.items() if k != "person"}
        items: list[dict[str, Any]] = []
        for it in enriched_all:
            if _matches_tv_filters(it, flt_no_person, mtype):
                copy_it = dict(it)
                copy_it["media_type"] = mtype
                items.append(copy_it)
        if not items:
            return {"groups": [], "media_type": mtype}
        return {
            "groups": [{
                "field": "discover",
                "label": group_label,
                "color": "#1d4ed8",
                "items": items,
                "limit": 20,
                "total_count": len(items),
                "truncated": False,
            }],
            "media_type": mtype,
        }

    params: dict[str, Any] = {"include_adult": "false", "sort_by": "popularity.desc"}
    ymin = str(filters.get("year_min") or "").strip()
    ymax = str(filters.get("year_max") or "").strip()
    if ymin and ymax and ymin == ymax and ymin.isdigit():
        params["first_air_date_year"] = ymin
    else:
        if ymin.isdigit():
            params["first_air_date.gte"] = f"{ymin}-01-01"
        if ymax.isdigit():
            params["first_air_date.lte"] = f"{ymax}-12-31"

    genre = str(filters.get("genre") or "").strip()
    if mtype == "anime":
        if genre and genre != str(ANIMATION_GENRE_ID):
            params["with_genres"] = f"{ANIMATION_GENRE_ID},{genre}"
        else:
            params["with_genres"] = str(ANIMATION_GENRE_ID)
    else:
        if genre == str(ANIMATION_GENRE_ID):
            return {"groups": [], "media_type": mtype}
        params["without_genres"] = str(ANIMATION_GENRE_ID)
        if genre:
            params["with_genres"] = genre

    country = _normalize_country_code(str(filters.get("country") or filters.get("paese") or ""))
    if country:
        params["with_origin_country"] = country

    vote_min = str(filters.get("vote_min") or "").strip()
    if vote_min:
        params["vote_average.gte"] = vote_min
        params["vote_count.gte"] = "20"

    disc_res = _tmdb_get("/discover/tv", api_key, params)
    raw_shows = list(disc_res.get("results") or [])[:20]
    if not raw_shows:
        return {"groups": [], "media_type": mtype}

    with ThreadPoolExecutor(max_workers=8) as pool:
        enriched_raw = [f.result() for f in [pool.submit(_safe_tv_detail, s, api_key) for s in raw_shows if s.get("id")]]

    items = []
    for it in enriched_raw:
        if _stub_matches_tv_media_type(it, mtype):
            copy_it = dict(it)
            copy_it["media_type"] = mtype
            items.append(copy_it)
    if not items:
        return {"groups": [], "media_type": mtype}

    total_api = int(disc_res.get("total_results") or len(items))
    truncated = total_api > len(items)
    return {
        "groups": [{
            "field": "discover",
            "label": group_label,
            "color": "#1d4ed8",
            "items": items,
            "limit": 20,
            "total_count": total_api if truncated else len(items),
            "truncated": truncated,
        }],
        "media_type": mtype,
    }


def search_tmdb_tv(query: str, api_key: str, filters: dict[str, Any] | None = None) -> dict[str, Any]:
    """Search TMDB TV/Anime shows and creators/actors, or run /discover/tv when query is empty with filters."""
    key = (api_key or "").strip()
    if not key:
        return {
            "groups": [],
            "missing_key": True,
            "error": "API Key TMDB non configurata.",
        }
    q = (query or "").strip()
    flt = filters or {}
    raw_mtype = normalize_media_type(flt.get("media_type") or "tv", default="tv")
    mtype = raw_mtype if is_tv_like(raw_mtype) else "tv"

    has_filters = any(
        str(flt.get(k) or "").strip()
        for k in ("year_min", "year_max", "genre", "country", "paese", "vote_min", "person")
    )
    if not q and not has_filters:
        return {"groups": [], "media_type": mtype}

    allowed_fields = _parse_allowed_fields(flt.get("fields"))
    if mtype == "anime":
        allowed_fields = allowed_fields - {"cast"}
        if not allowed_fields:
            allowed_fields = VALID_TMDB_SEARCH_FIELDS - {"cast"}
    fields_restricted = bool(str(flt.get("fields") or "").strip()) and (
        allowed_fields != (VALID_TMDB_SEARCH_FIELDS - {"cast"} if mtype == "anime" else VALID_TMDB_SEARCH_FIELDS)
    )
    need_people = (not fields_restricted) or bool(allowed_fields & {"regista", "cast"})

    def _safe_search(path: str) -> dict[str, Any]:
        return _tmdb_get(path, key, {"query": q, "include_adult": "false", "page": 1})

    try:
        if not q and has_filters:
            return _discover_tmdb_tv(key, flt, mtype)
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_tv = pool.submit(_safe_search, "/search/tv")
            f_person = pool.submit(_safe_search, "/search/person") if need_people else None
            tv_res = f_tv.result()
            try:
                person_res = f_person.result() if f_person is not None else {}
            except Exception:
                person_res = {}
    except WikiHttpError as exc:
        code = getattr(exc, "status_code", None)
        if code == 401:
            return {"groups": [], "missing_key": True, "error": "API Key TMDB non valida (401)."}
        if code == 404:
            return {"groups": [], "error": "Endpoint TMDB non trovato (404)."}
        if code == 429:
            return {"groups": [], "error": "Limite richieste TMDB superato (429). Riprova tra poco."}
        return {"groups": [], "error": f"Errore TMDB (HTTP {code})."}
    except Exception:
        return {"groups": [], "error": "Impossibile contattare TMDB. Verifica la connessione internet e riprova."}

    raw_shows_all, _ = _fetch_paginated_search_stubs(
        "/search/tv", key, q, mtype=mtype, target_count=15, max_pages=3, first_page_data=tv_res
    )
    raw_people = (person_res.get("results") or [])[:3]

    person_show_stubs: list[dict[str, Any]] = []
    seen_person_sids: set[int] = set()
    crew_sids: set[int] = set()
    if raw_people:
        with ThreadPoolExecutor(max_workers=3) as pool:
            credit_futures = [
                pool.submit(_tmdb_get, f"/person/{int(p['id'])}/tv_credits", key)
                for p in raw_people
                if p.get("id")
            ]
            for fut in credit_futures:
                try:
                    cdata = fut.result()
                except Exception:
                    continue
                for s in (cdata.get("crew") or []):
                    sid = s.get("id")
                    if sid and _stub_matches_tv_media_type(s, mtype):
                        crew_sids.add(int(sid))
                        if sid not in seen_person_sids:
                            seen_person_sids.add(sid)
                            person_show_stubs.append(s)
                if mtype != "anime":
                    for s in (cdata.get("cast") or []):
                        sid = s.get("id")
                        if sid and sid not in seen_person_sids and _stub_matches_tv_media_type(s, mtype):
                            seen_person_sids.add(sid)
                            person_show_stubs.append(s)

    has_pre_filters = any(
        str(flt.get(k) or "").strip()
        for k in ("year_min", "year_max", "genre", "vote_min")
    ) or (normalize_tecnica(flt.get("tecnica")) != "all")
    if has_pre_filters:
        raw_shows_all = [s for s in raw_shows_all if _stub_matches_pre_filters(s, flt, is_tv=True)]
        person_show_stubs = [s for s in person_show_stubs if _stub_matches_pre_filters(s, flt, is_tv=True)]

    raw_shows = raw_shows_all[:15]
    person_show_stubs.sort(
        key=lambda s: (
            1 if (s.get("id") and int(s["id"]) in crew_sids) else 0,
            float(s.get("popularity") or 0),
            int(s.get("vote_count") or 0),
        ),
        reverse=True,
    )
    person_show_stubs = person_show_stubs[:15]

    all_stubs: dict[int, dict[str, Any]] = {}
    for s in raw_shows + person_show_stubs:
        sid = s.get("id")
        if sid and sid not in all_stubs:
            all_stubs[int(sid)] = s

    enriched: dict[int, dict[str, Any]] = {}
    if all_stubs:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = {sid: pool.submit(_safe_tv_detail, stub, key) for sid, stub in all_stubs.items()}
            for sid, fut in futs.items():
                enriched[sid] = fut.result()

    q_low = q.lower()

    title_items = []
    for s in raw_shows:
        sid = s.get("id")
        if sid and int(sid) in enriched and _matches_tv_filters(enriched[int(sid)], flt, mtype):
            it = dict(enriched[int(sid)])
            it["media_type"] = mtype
            if (not fields_restricted) or _item_matches_any_field(it, q_low, allowed_fields):
                title_items.append(it)
    person_items = []
    for s in person_show_stubs:
        sid = s.get("id")
        if sid and int(sid) in enriched and _matches_tv_filters(enriched[int(sid)], flt, mtype):
            it = dict(enriched[int(sid)])
            it["media_type"] = mtype
            if (not fields_restricted) or _item_matches_any_field(it, q_low, allowed_fields):
                person_items.append(it)

    groups: list[dict[str, Any]] = []
    if title_items:
        groups.append({"field": "titolo_it", "label": "Anime" if mtype == "anime" else "Serie TV", "color": "#1d4ed8", "items": title_items, "total_count": len(title_items), "truncated": False})
    if person_items:
        groups.append({"field": "cast", "label": "Creatori" if mtype == "anime" else "Creatori / Cast", "color": "#7c3aed", "items": person_items, "total_count": len(person_items), "truncated": False})
    return {"groups": groups, "media_type": mtype}


def _safe_movie_detail(movie_stub: dict[str, Any], api_key: str) -> dict[str, Any]:
    mid = movie_stub.get("id")
    if not mid:
        return _normalize_tmdb_movie(movie_stub)
    try:
        return get_tmdb_movie_detail(int(mid), api_key)
    except Exception:
        return _normalize_tmdb_movie(movie_stub)


_GENRES_CACHE: dict[str, list[dict[str, Any]]] = {}


def get_tmdb_genres(api_key: str, media_type: str = "movie") -> list[dict[str, Any]]:
    """Fetch official TMDB movie or TV genres in Italian (excluding technical genre 16 Animation)."""
    key = (api_key or "").strip()
    if not key:
        return []
    tmdb_mtype = to_tmdb_media_type(media_type)
    cache_key = f"{key}:{tmdb_mtype}"
    if cache_key in _GENRES_CACHE:
        return _GENRES_CACHE[cache_key]
    endpoint = "/genre/tv/list" if tmdb_mtype == "tv" else "/genre/movie/list"
    data = _tmdb_get(endpoint, key)
    raw_genres = data.get("genres") or []
    genres: list[dict[str, Any]] = []
    for g in raw_genres:
        if not isinstance(g, dict) or not g.get("id") or not g.get("name"):
            continue
        gid = int(g["id"])
        if gid == ANIMATION_GENRE_ID:
            continue
        name = str(g["name"]).strip()
        if tmdb_mtype == "tv":
            name = _localize_tv_genre_name(gid, name)
        else:
            name = _localize_movie_genre_name(gid, name)
        genres.append({"id": gid, "name": name})
    if genres:
        _GENRES_CACHE[cache_key] = genres
    return genres


def _format_discover_movie_as_unified(
    movie: dict[str, Any],
    genre_map: dict[int, str],
    media_type: str = "movie",
) -> dict[str, Any]:
    """Normalize a TMDB /discover/movie or /discover/tv stub into the unified card/modal shape."""
    mid = movie.get("id")
    mtype = normalize_media_type(media_type)
    is_tv = is_tv_like(mtype)
    release_date = str((movie.get("first_air_date") if is_tv else movie.get("release_date")) or "").strip()
    anno = _extract_year(release_date)
    genre_ids = [int(gid) for gid in (movie.get("genre_ids") or []) if str(gid).isdigit()]
    genre_names = [genre_map[gid] for gid in genre_ids if gid in genre_map]
    origin_codes = [str(c).strip().upper() for c in (movie.get("origin_country") or []) if str(c).strip()]
    vote_avg = movie.get("vote_average")
    vote_cnt = int(movie.get("vote_count") or 0)
    tmdb_vote = round(float(vote_avg), 1) if (vote_avg and vote_cnt > 0) else None
    poster_path = str(movie.get("poster_path") or "").strip()
    poster_url = f"https://image.tmdb.org/t/p/w342{poster_path}" if poster_path else ""
    tmdb_url = f"https://www.themoviedb.org/{'tv' if is_tv else 'movie'}/{mid}" if mid else "https://www.themoviedb.org/"
    overview = str(movie.get("overview") or "").strip()
    title_it = str((movie.get("name") if is_tv else movie.get("title")) or (movie.get("original_name") if is_tv else movie.get("original_title")) or "(Senza titolo)")
    title_orig = str((movie.get("original_name") if is_tv else movie.get("original_title")) or "")

    ratings: list[dict[str, Any]] = []
    if tmdb_vote is not None:
        ratings.append({
            "source": "tmdb",
            "label": "TMDB",
            "value": f"{tmdb_vote:.1f}/10",
            "votes": vote_cnt,
        })
    reviews: list[dict[str, Any]] = []
    if overview:
        reviews.append({
            "source": "tmdb",
            "label": "Sinossi TMDB",
            "text": overview,
            "url": tmdb_url,
        })

    return {
        "id": mid,
        "media_type": mtype,
        "source": "unified",
        "sources": ["tmdb"],
        "titolo_it": title_it,
        "titolo_orig": title_orig,
        "anno": anno,
        "release_date": release_date,
        "durata_min": None,
        "paese": ", ".join(origin_codes),
        "origin_country_codes": origin_codes,
        "generi": ", ".join(genre_names),
        "genre_ids": genre_ids,
        "regista": "",
        "cast": "",
        "recensione": overview,
        "tmdb_vote": tmdb_vote,
        "tmdb_vote_count": vote_cnt,
        "poster_url": poster_url,
        "tmdb_url": tmdb_url,
        "ratings": ratings,
        "reviews": reviews,
        "discrepancies": [],
        "field_sources": {"titolo_orig": "TMDB"} if title_orig else {},
        "local_match_status": "none",
        "local_film": None,
    }


_NOVITA_DECADE_RANGES: dict[str, tuple[str | None, str]] = {
    "2010s": ("2010-01-01", "2019-12-31"),
    "2000s": ("2000-01-01", "2009-12-31"),
    "1990s": ("1990-01-01", "1999-12-31"),
    "1980s": ("1980-01-01", "1989-12-31"),
    "1970s": ("1970-01-01", "1979-12-31"),
    "pre-1970": (None, "1969-12-31"),
}


def _sort_discover_stubs(stubs: list[dict[str, Any]], sort_by: str, date_field: str) -> list[dict[str, Any]]:
    """Sort merged TMDB /discover stubs consistently with the requested sort_by."""
    sb = str(sort_by or "").strip().lower()
    if sb == "vote_average.desc":
        return sorted(
            stubs,
            key=lambda s: (float(s.get("vote_average") or 0.0), int(s.get("vote_count") or 0), float(s.get("popularity") or 0.0)),
            reverse=True,
        )
    if sb.endswith(".asc"):
        return sorted(
            stubs,
            key=lambda s: (str(s.get(date_field) or "9999-99-99"), -float(s.get("popularity") or 0.0)),
        )
    if sb in ("first_air_date.desc", "primary_release_date.desc"):
        return sorted(
            stubs,
            key=lambda s: (str(s.get(date_field) or ""), float(s.get("popularity") or 0.0)),
            reverse=True,
        )
    return sorted(
        stubs,
        key=lambda s: (float(s.get("popularity") or 0.0), int(s.get("vote_count") or 0)),
        reverse=True,
    )


def _fetch_discover_page(
    discover_path: str,
    key: str,
    base_params: dict[str, Any],
    page_num: int,
    *,
    parallel_anim_genres: list[str] | None = None,
    postfilter_or_genre_ints: set[int] | None = None,
    sort_by: str = "",
    date_field: str = "release_date",
) -> dict[str, Any]:
    """Fetch a single /discover page, safely handling 16 AND (A OR B) without TMDB boolean traps."""
    if parallel_anim_genres and len(parallel_anim_genres) >= 2:
        def _fetch_one(gid: str) -> dict[str, Any]:
            p = {**base_params, "with_genres": f"{ANIMATION_GENRE_ID},{gid}", "page": page_num}
            return _tmdb_get(discover_path, key, p)

        with ThreadPoolExecutor(max_workers=min(4, len(parallel_anim_genres))) as pool:
            payloads = list(pool.map(_fetch_one, parallel_anim_genres))

        merged_by_id: dict[int, dict[str, Any]] = {}
        overlap_count = 0
        sum_totals = 0
        max_total_pages = 1
        for pdata in payloads:
            sum_totals += int(pdata.get("total_results") or 0)
            max_total_pages = max(max_total_pages, int(pdata.get("total_pages") or 1))
            for stub in (pdata.get("results") or []):
                if not isinstance(stub, dict) or stub.get("id") is None:
                    continue
                sid = int(stub["id"])
                if sid in merged_by_id:
                    overlap_count += 1
                    continue
                merged_by_id[sid] = stub

        merged_list = _sort_discover_stubs(list(merged_by_id.values()), sort_by, date_field)
        est_total = len(merged_list) if max_total_pages <= 1 else max(len(merged_list), sum_totals - overlap_count)
        return {
            "results": merged_list,
            "total_results": est_total,
            "total_pages": max_total_pages,
        }

    data = _tmdb_get(discover_path, key, {**base_params, "page": page_num})
    if postfilter_or_genre_ints:
        raw_res = data.get("results") or []
        kept = [
            s for s in raw_res
            if isinstance(s, dict) and any(int(g) in postfilter_or_genre_ints for g in (s.get("genre_ids") or []) if str(g).isdigit())
        ]
        return {
            **data,
            "results": kept,
            "total_results": len(kept) if int(data.get("total_pages") or 1) <= 1 else int(data.get("total_results") or len(kept)),
        }
    return data


def discover_latest_tmdb_movies(
    api_key: str,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fetch latest 60 TMDB releases (unfiltered) or paginated filtered results (movie/tv/anime)."""
    key = (api_key or "").strip()
    if not key:
        return {
            "ok": False,
            "missing_key": True,
            "error": "API Key TMDB non configurata.",
            "items": [],
            "genres": [],
        }

    flt = filters or {}
    media_type = normalize_media_type(flt.get("media_type"))
    is_tv = is_tv_like(media_type)
    tmdb_mtype = to_tmdb_media_type(media_type)
    tecnica = normalize_tecnica(flt.get("tecnica")) if media_type == "movie" else "all"
    discover_path = f"/discover/{tmdb_mtype}"
    date_field = "first_air_date" if is_tv else "release_date"
    date_lte_key = "first_air_date.lte" if is_tv else "primary_release_date.lte"
    date_gte_key = "first_air_date.gte" if is_tv else "primary_release_date.gte"
    year_key = "first_air_date_year" if is_tv else "primary_release_year"
    default_sort = "first_air_date.desc" if is_tv else "primary_release_date.desc"

    now_dt = datetime.now()
    today_str = now_dt.strftime("%Y-%m-%d")
    current_year = now_dt.year

    try:
        req_page = max(1, int(str(flt.get("page") or "1").strip() or "1"))
    except ValueError:
        req_page = 1

    # Parse filters
    raw_genres = str(flt.get("genres") or "").strip()
    genre_ids_param = list(dict.fromkeys(g.strip() for g in raw_genres.split(",") if g.strip().isdigit()))

    raw_years = str(flt.get("years") or "").strip()
    selected_years: list[int] = []
    for y in raw_years.split(","):
        ys = y.strip()
        if len(ys) == 4 and ys.isdigit():
            yi = int(ys)
            if yi not in selected_years:
                selected_years.append(yi)
    selected_years_set = set(selected_years)

    raw_decade = str(flt.get("decade") or "").strip().lower()
    decade_bounds = _NOVITA_DECADE_RANGES.get(raw_decade)

    def _parse_year_opt(val: Any) -> int | None:
        s = str(val or "").strip()
        if len(s) == 4 and s.isdigit():
            yi = int(s)
            if 1890 <= yi <= current_year + 2:
                return yi
        return None

    year_from = _parse_year_opt(flt.get("year_from"))
    year_to = _parse_year_opt(flt.get("year_to"))

    raw_vmin = str(flt.get("vote_min") or "").strip()
    raw_vmax = str(flt.get("vote_max") or "").strip()
    raw_countries = str(flt.get("countries") or "").strip()
    country_codes = list(dict.fromkeys(c.strip().upper() for c in raw_countries.split(",") if len(c.strip()) == 2 and c.strip().isalpha()))

    has_year_filter = bool(year_from is not None or year_to is not None or decade_bounds is not None or selected_years)
    has_filters = bool(genre_ids_param or has_year_filter or raw_vmin or raw_vmax or country_codes or (media_type == "movie" and tecnica != "all"))

    raw_preset = str(flt.get("preset") or "").strip().lower()
    valid_presets = (
        {"latest", "top_rated", "hidden_gems", "miniseries", "classics", "catalog", "advanced"}
        if is_tv
        else {"latest", "top_rated", "hidden_gems", "short", "classics", "catalog", "advanced"}
    )
    active_preset = raw_preset if raw_preset in valid_presets else "latest"

    requested_sort = str(flt.get("sort_by") or "").strip().lower()
    has_custom_sort = bool(requested_sort and requested_sort != "preset")

    # Determine preset base constraints (always combined in AND with manual filters)
    preset_default_sort = default_sort
    preset_date_lte: str | None = today_str
    preset_vote_min: float | None = None
    preset_vote_count_min: int | None = None
    preset_vote_count_max: int | None = None
    preset_extra: dict[str, Any] = {}
    use_tv_without_genres = is_tv

    if active_preset == "advanced":
        # Standalone catalog search: no editorial constraints from presets
        preset_default_sort = default_sort
        preset_date_lte = today_str
    elif active_preset == "catalog":
        preset_default_sort = "popularity.desc"
        preset_date_lte = None
    elif active_preset == "top_rated":
        preset_default_sort = "vote_average.desc"
        preset_vote_count_min = 250 if is_tv else 400
    elif active_preset == "hidden_gems":
        preset_default_sort = "vote_average.desc"
        preset_vote_min = 7.3
        preset_vote_count_min = 30 if is_tv else 80
        preset_vote_count_max = 250 if is_tv else 600
    elif active_preset == "short" and not is_tv:
        preset_default_sort = "vote_average.desc"
        preset_extra["with_runtime.gte"] = 60
        preset_extra["with_runtime.lte"] = 95
        preset_vote_count_min = 150
    elif active_preset == "miniseries" and is_tv:
        preset_default_sort = "vote_average.desc"
        preset_extra["with_type"] = 2
        preset_vote_count_min = 20 if media_type == "anime" else 50
    elif active_preset == "classics":
        preset_default_sort = "vote_average.desc"
        preset_date_lte = "1999-12-31" if is_tv else "1989-12-31"
        preset_vote_count_min = 80 if is_tv else 250
    else:
        # "latest"
        preset_default_sort = default_sort
        preset_date_lte = today_str

    oldest_sort = "first_air_date.asc" if is_tv else "primary_release_date.asc"
    if has_custom_sort:
        if requested_sort in ("rating", "vote_average.desc"):
            sort_by = "vote_average.desc"
        elif requested_sort in ("oldest", "primary_release_date.asc", "first_air_date.asc"):
            sort_by = oldest_sort
        elif requested_sort in ("latest", "year", "primary_release_date.desc", "first_air_date.desc", "seasons", "episodes"):
            sort_by = default_sort
        elif requested_sort in ("popularity", "popularity.desc"):
            sort_by = "popularity.desc"
        else:
            sort_by = preset_default_sort
    else:
        sort_by = preset_default_sort

    if active_preset == "latest":
        preset_vote_count_min = 20 if ((has_filters or has_custom_sort) and sort_by == "vote_average.desc") else 5
    elif active_preset == "advanced" and sort_by == "vote_average.desc":
        preset_vote_count_min = 10

    # Compute user date bounds and intersect in AND with preset_date_lte
    user_gte: str | None = None
    user_lte: str | None = None
    exact_year: int | None = None
    apply_exact_years_postfilter = False
    empty_intersection = False

    if year_from is not None or year_to is not None:
        if year_from is not None and year_to is not None:
            lo, hi = (year_from, year_to) if year_from <= year_to else (year_to, year_from)
            if lo == hi:
                exact_year = lo
            else:
                user_gte = f"{lo}-01-01"
                user_lte = min(today_str, f"{hi}-12-31")
        elif year_from is not None:
            user_gte = f"{year_from}-01-01"
            user_lte = today_str
        elif year_to is not None:
            user_lte = min(today_str, f"{year_to}-12-31")
    elif decade_bounds is not None:
        d_gte, d_lte = decade_bounds
        if d_gte:
            user_gte = d_gte
        user_lte = min(today_str, d_lte)
    elif len(selected_years) == 1:
        exact_year = selected_years[0]
        apply_exact_years_postfilter = True
    elif len(selected_years) > 1:
        if preset_date_lte:
            max_preset_y = int(preset_date_lte[:4])
            selected_years_set = {y for y in selected_years_set if y <= max_preset_y}
        if not selected_years_set:
            empty_intersection = True
        else:
            min_y, max_y = min(selected_years_set), max(selected_years_set)
            user_gte = f"{min_y}-01-01"
            user_lte = min(today_str, f"{max_y}-12-31")
            apply_exact_years_postfilter = True

    params: dict[str, Any] = {
        "language": "it-IT",
        "include_adult": "false",
        "sort_by": sort_by,
    }
    params.update(preset_extra)

    raw_vcount_min = str(flt.get("vote_count_min") or "").strip()
    user_vcount_min = int(raw_vcount_min) if raw_vcount_min.isdigit() else None
    if preset_vote_count_min is not None:
        eff_vcount_min = max(preset_vote_count_min, user_vcount_min) if user_vcount_min is not None else preset_vote_count_min
        params["vote_count.gte"] = eff_vcount_min
    elif user_vcount_min is not None:
        params["vote_count.gte"] = user_vcount_min
    if preset_vote_count_max is not None:
        params["vote_count.lte"] = preset_vote_count_max

    if exact_year is not None:
        if preset_date_lte and f"{exact_year}-01-01" > preset_date_lte:
            empty_intersection = True
        else:
            params[year_key] = exact_year
            if preset_date_lte and preset_date_lte < f"{exact_year}-12-31":
                params[date_lte_key] = preset_date_lte
    else:
        eff_gte = user_gte
        if preset_date_lte and user_lte:
            eff_lte: str | None = min(preset_date_lte, user_lte)
        else:
            eff_lte = preset_date_lte or user_lte
        if eff_gte and eff_lte and eff_gte > eff_lte:
            empty_intersection = True
        else:
            if active_preset == "advanced" and sort_by == oldest_sort and not eff_gte:
                eff_gte = "1890-01-01"
            if eff_gte:
                params[date_gte_key] = eff_gte
            if eff_lte:
                params[date_lte_key] = eff_lte

    if is_tv and active_preset == "latest":
        thirty_days_ago_str = (now_dt - timedelta(days=30)).strftime("%Y-%m-%d")
        params["air_date.gte"] = thirty_days_ago_str
        params["air_date.lte"] = today_str

    require_animation = (media_type == "anime") or (media_type == "movie" and tecnica == "animation")
    narrative_genres = [g for g in genre_ids_param if g != str(ANIMATION_GENRE_ID)]
    parallel_anim_genres: list[str] | None = None
    postfilter_or_genre_ints: set[int] | None = None

    if require_animation:
        if not narrative_genres:
            params["with_genres"] = str(ANIMATION_GENRE_ID)
        elif len(narrative_genres) == 1:
            params["with_genres"] = f"{ANIMATION_GENRE_ID},{narrative_genres[0]}"
        elif len(narrative_genres) <= 4:
            parallel_anim_genres = narrative_genres
        else:
            params["with_genres"] = str(ANIMATION_GENRE_ID)
            postfilter_or_genre_ints = {int(g) for g in narrative_genres if g.isdigit()}
    elif narrative_genres:
        params["with_genres"] = "|".join(narrative_genres)

    excluded_genres: set[int] = set()
    if use_tv_without_genres:
        requested_genre_ints = {int(g) for g in narrative_genres if g.isdigit()}
        excluded_genres.update(_TV_DISCOVER_EXCLUDED_GENRE_IDS - requested_genre_ints)
        if media_type == "tv":
            excluded_genres.add(ANIMATION_GENRE_ID)
    elif media_type == "movie" and tecnica == "live":
        excluded_genres.add(ANIMATION_GENRE_ID)

    if excluded_genres:
        params["without_genres"] = ",".join(str(g) for g in sorted(excluded_genres))

    user_vmin_f: float | None = None
    user_vmax_f: float | None = None
    if raw_vmin:
        try:
            user_vmin_f = float(raw_vmin)
        except ValueError:
            pass
    if raw_vmax:
        try:
            user_vmax_f = float(raw_vmax)
        except ValueError:
            pass

    eff_vmin = (
        max(preset_vote_min, user_vmin_f)
        if (preset_vote_min is not None and user_vmin_f is not None)
        else (preset_vote_min if preset_vote_min is not None else user_vmin_f)
    )
    eff_vmax = user_vmax_f
    if eff_vmin is not None and eff_vmax is not None and eff_vmin > eff_vmax:
        empty_intersection = True
    else:
        if eff_vmin is not None:
            params["vote_average.gte"] = eff_vmin
        if eff_vmax is not None:
            params["vote_average.lte"] = eff_vmax

    if country_codes:
        params["with_origin_country"] = "|".join(country_codes)

    try:
        genres_list_all = get_tmdb_genres(key, media_type=media_type)
    except Exception:
        genres_list_all = []
    genre_map = {int(g["id"]): str(g["name"]) for g in genres_list_all if g.get("id") and g.get("name")}
    genres_list = genres_list_all

    if empty_intersection:
        return {
            "ok": True,
            "mode": "filtered" if has_filters else "preset",
            "preset": "" if active_preset == "latest" else active_preset,
            "media_type": media_type,
            "sort_by": sort_by,
            "page": req_page,
            "total_pages": 1,
            "total_results": 0,
            "has_more": False,
            "missing_summary_ids": [],
            "items": [],
            "total": 0,
            "genres": genres_list,
        }

    # TV 'latest' with preset default sort (unfiltered OR filtered):
    # always stays inside the 30-day air_date window (max 3 pages = 60 titles)
    # and sorts by last_episode_to_air.air_date desc.
    fast_mode = str(flt.get("fast") or "").strip().lower() in ("1", "true", "yes")
    if is_tv and active_preset == "latest" and not has_custom_sort:
        tv_latest_params = dict(params)
        tv_latest_params["sort_by"] = "popularity.desc"

        if fast_mode:
            try:
                data = _fetch_discover_page(
                    discover_path,
                    key,
                    tv_latest_params,
                    req_page,
                    parallel_anim_genres=parallel_anim_genres,
                    postfilter_or_genre_ints=postfilter_or_genre_ints,
                    sort_by="popularity.desc",
                    date_field=date_field,
                )
            except WikiHttpError as exc:
                if exc.status == 401:
                    return {"ok": False, "error": "API Key TMDB non valida (401).", "items": [], "genres": genres_list}
                return {"ok": False, "error": f"Errore TMDB (HTTP {exc.status}).", "items": [], "genres": genres_list}
            except Exception as exc:
                return {"ok": False, "error": f"Errore connessione TMDB: {exc}", "items": [], "genres": genres_list}

            raw_results = data.get("results") or []
            raw_total_results = int(data.get("total_results") or len(raw_results))
            raw_total_pages = max(1, int(data.get("total_pages") or 1))
            total_pages_api = max(1, min(3, raw_total_pages))
            capped = raw_total_pages > 3 or raw_total_results > 60
            seen_tv_ids_fast: set[int] = set()
            tv_items_fast: list[dict[str, Any]] = []
            missing_summary_ids: list[int] = []
            for stub in raw_results:
                sid = stub.get("id")
                if sid is None:
                    continue
                sid_int = int(sid)
                if sid_int in seen_tv_ids_fast:
                    continue
                seen_tv_ids_fast.add(sid_int)
                if apply_exact_years_postfilter and selected_years_set:
                    y_val = _extract_year(stub.get(date_field))
                    if y_val not in selected_years_set:
                        continue
                base_item = _format_discover_movie_as_unified(stub, genre_map, media_type=media_type)
                cached = _get_cached_tv_summary(sid_int)
                if cached is not None:
                    last_air = str(cached.get("last_episode_air_date") or "").strip()
                    if not last_air or last_air > today_str:
                        continue
                    base_item["stagioni"] = cached.get("stagioni")
                    base_item["episodi"] = cached.get("episodi")
                    base_item["seasons"] = cached.get("seasons") or []
                    base_item["last_episode_air_date"] = last_air
                    if cached.get("durata_min"):
                        base_item["durata_min"] = cached.get("durata_min")
                    base_item["popularity"] = float(cached.get("popularity") or stub.get("popularity") or 0.0)
                    base_item["summary_cached"] = True
                else:
                    base_item["popularity"] = float(stub.get("popularity") or 0.0)
                    base_item["summary_cached"] = False
                    missing_summary_ids.append(sid_int)
                tv_items_fast.append(base_item)
                if len(tv_items_fast) >= 20:
                    break

            if not missing_summary_ids:
                tv_items_fast.sort(
                    key=lambda it: (
                        str(it.get("last_episode_air_date") or ""),
                        float(it.get("popularity") or 0.0),
                    ),
                    reverse=True,
                )

            return {
                "ok": True,
                "mode": "latest60_fast",
                "preset": "",
                "media_type": media_type,
                "sort_by": "last_episode_air_date.desc" if not missing_summary_ids else "popularity.desc",
                "page": req_page,
                "total_pages": total_pages_api,
                "total_results": len(tv_items_fast),
                "tmdb_total_results": raw_total_results,
                "capped": capped,
                "has_more": req_page < total_pages_api,
                "missing_summary_ids": missing_summary_ids,
                "items": tv_items_fast,
                "total": len(tv_items_fast),
                "genres": genres_list,
            }

        def _fetch_tv_latest_page(page_num: int) -> list[dict[str, Any]]:
            pdata = _fetch_discover_page(
                discover_path,
                key,
                tv_latest_params,
                page_num,
                parallel_anim_genres=parallel_anim_genres,
                postfilter_or_genre_ints=postfilter_or_genre_ints,
                sort_by="popularity.desc",
                date_field=date_field,
            )
            return pdata.get("results") or []

        try:
            page1_data = _fetch_discover_page(
                discover_path,
                key,
                tv_latest_params,
                1,
                parallel_anim_genres=parallel_anim_genres,
                postfilter_or_genre_ints=postfilter_or_genre_ints,
                sort_by="popularity.desc",
                date_field=date_field,
            )
            page1_results = page1_data.get("results") or []
            raw_total_results = int(page1_data.get("total_results") or len(page1_results))
            raw_total_pages = max(1, int(page1_data.get("total_pages") or 1))
            max_pages_sync = min(3, raw_total_pages)
            capped = raw_total_pages > 3 or raw_total_results > 60
            pages: list[list[dict[str, Any]]] = [page1_results]
            if max_pages_sync > 1:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    pages.extend(list(pool.map(_fetch_tv_latest_page, range(2, max_pages_sync + 1))))
        except WikiHttpError as exc:
            if exc.status == 401:
                return {"ok": False, "error": "API Key TMDB non valida (401).", "items": [], "genres": genres_list}
            return {"ok": False, "error": f"Errore TMDB (HTTP {exc.status}).", "items": [], "genres": genres_list}
        except Exception as exc:
            return {"ok": False, "error": f"Errore connessione TMDB: {exc}", "items": [], "genres": genres_list}

        seen_tv_ids: set[int] = set()
        tv_stubs: list[dict[str, Any]] = []
        for page_items in pages:
            for stub in page_items:
                sid = stub.get("id")
                if sid is None or int(sid) in seen_tv_ids:
                    continue
                if apply_exact_years_postfilter and selected_years_set:
                    y_val = _extract_year(stub.get(date_field))
                    if y_val not in selected_years_set:
                        continue
                seen_tv_ids.add(int(sid))
                tv_stubs.append(stub)
                if len(tv_stubs) >= 60:
                    break
            if len(tv_stubs) >= 60:
                break

        any_new_summary = False

        def _enrich_tv_stub(stub: dict[str, Any]) -> dict[str, Any] | None:
            nonlocal any_new_summary
            sid = stub.get("id")
            if sid is None:
                return None
            sid_int = int(sid)
            cached = _get_cached_tv_summary(sid_int)
            if cached is not None:
                det = cached
            else:
                det = _get_tmdb_tv_summary_cached(sid_int, key, persist=False)
                if det is not None:
                    any_new_summary = True
            if not det:
                return None
            last_air = str(det.get("last_episode_air_date") or "").strip()
            if not last_air or last_air > today_str:
                return None
            base_item = _format_discover_movie_as_unified(stub, genre_map, media_type=media_type)
            base_item["stagioni"] = det.get("stagioni")
            base_item["episodi"] = det.get("episodi")
            base_item["seasons"] = det.get("seasons") or []
            base_item["last_episode_air_date"] = last_air
            if det.get("durata_min"):
                base_item["durata_min"] = det.get("durata_min")
            base_item["popularity"] = float(det.get("popularity") or stub.get("popularity") or 0.0)
            return base_item

        tv_items: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=6) as pool:
            for enriched in pool.map(_enrich_tv_stub, tv_stubs):
                if enriched is not None:
                    tv_items.append(enriched)

        if any_new_summary:
            with _TV_SUMMARY_CACHE_LOCK:
                _load_tv_summary_cache_locked()
                _save_tv_summary_cache_locked()

        tv_items.sort(
            key=lambda it: (
                str(it.get("last_episode_air_date") or ""),
                float(it.get("popularity") or 0.0),
            ),
            reverse=True,
        )

        return {
            "ok": True,
            "mode": "latest60",
            "preset": "",
            "media_type": media_type,
            "sort_by": "last_episode_air_date.desc",
            "page": 1,
            "total_pages": 1,
            "total_results": len(tv_items),
            "tmdb_total_results": raw_total_results,
            "capped": capped,
            "has_more": False,
            "items": tv_items,
            "total": len(tv_items),
            "genres": genres_list,
        }

    # Unfiltered initial Film view -> pages 1, 2, 3 -> up to 60 titles
    if not is_tv and not has_filters and not has_custom_sort and active_preset == "latest":

        def _fetch_page_init(page_num: int) -> list[dict[str, Any]]:
            data = _tmdb_get(discover_path, key, {**params, "page": page_num})
            return data.get("results") or []

        try:
            with ThreadPoolExecutor(max_workers=3) as pool:
                pages = list(pool.map(_fetch_page_init, (1, 2, 3)))
        except WikiHttpError as exc:
            if exc.status == 401:
                return {"ok": False, "error": "API Key TMDB non valida (401).", "items": [], "genres": genres_list}
            return {"ok": False, "error": f"Errore TMDB (HTTP {exc.status}).", "items": [], "genres": genres_list}
        except Exception as exc:
            return {"ok": False, "error": f"Errore connessione TMDB: {exc}", "items": [], "genres": genres_list}

        seen_ids: set[int] = set()
        items: list[dict[str, Any]] = []
        missing_movie_ids: list[int] = []
        for page_items in pages:
            for stub in page_items:
                mid = stub.get("id")
                if mid in seen_ids:
                    continue
                if mid is not None:
                    seen_ids.add(mid)
                item = _format_discover_movie_as_unified(stub, genre_map, media_type=media_type)
                if not is_tv and mid is not None:
                    cached_m = _get_cached_movie_summary(int(mid))
                    if cached_m is not None:
                        if cached_m.get("regista"):
                            item["regista"] = cached_m["regista"]
                        if cached_m.get("durata_min"):
                            item["durata_min"] = cached_m["durata_min"]
                        if cached_m.get("paese"):
                            item["paese"] = cached_m["paese"]
                        item["summary_cached"] = True
                    else:
                        item["summary_cached"] = False
                        missing_movie_ids.append(int(mid))
                items.append(item)
                if len(items) >= 60:
                    break
            if len(items) >= 60:
                break

        return {
            "ok": True,
            "mode": "latest60",
            "media_type": media_type,
            "sort_by": sort_by,
            "page": 1,
            "total_pages": 1,
            "total_results": len(items),
            "has_more": False,
            "missing_summary_ids": missing_movie_ids,
            "items": items,
            "total": len(items),
            "genres": genres_list,
        }

    # Filtered view -> remove 60 limit, return requested page with total_results & total_pages
    try:
        data = _fetch_discover_page(
            discover_path,
            key,
            params,
            req_page,
            parallel_anim_genres=parallel_anim_genres,
            postfilter_or_genre_ints=postfilter_or_genre_ints,
            sort_by=sort_by,
            date_field=date_field,
        )
    except WikiHttpError as exc:
        if exc.status == 401:
            return {"ok": False, "error": "API Key TMDB non valida (401).", "items": [], "genres": genres_list}
        return {"ok": False, "error": f"Errore TMDB (HTTP {exc.status}).", "items": [], "genres": genres_list}
    except Exception as exc:
        return {"ok": False, "error": f"Errore connessione TMDB: {exc}", "items": [], "genres": genres_list}

    raw_results = data.get("results") or []
    total_results = int(data.get("total_results") or len(raw_results))
    total_pages = int(data.get("total_pages") or 1)
    # TMDB API caps paginated access at page 500
    total_pages = max(1, min(total_pages, 500))

    seen_ids_f: set[int] = set()
    items_f: list[dict[str, Any]] = []
    missing_summary_ids_f: list[int] = []
    for stub in raw_results:
        mid = stub.get("id")
        if mid in seen_ids_f:
            continue
        if mid is not None:
            seen_ids_f.add(mid)
        if apply_exact_years_postfilter and selected_years_set:
            y_val = _extract_year(stub.get(date_field))
            if y_val not in selected_years_set:
                continue
        item_f = _format_discover_movie_as_unified(stub, genre_map, media_type=media_type)
        if mid is not None:
            if is_tv:
                cached_tv = _get_cached_tv_summary(int(mid))
                if cached_tv is not None:
                    item_f["stagioni"] = cached_tv.get("stagioni")
                    item_f["episodi"] = cached_tv.get("episodi")
                    item_f["seasons"] = cached_tv.get("seasons") or []
                    if cached_tv.get("last_episode_air_date"):
                        item_f["last_episode_air_date"] = cached_tv["last_episode_air_date"]
                    if cached_tv.get("durata_min"):
                        item_f["durata_min"] = cached_tv["durata_min"]
                    item_f["popularity"] = float(cached_tv.get("popularity") or stub.get("popularity") or 0.0)
                    item_f["summary_cached"] = True
                else:
                    item_f["summary_cached"] = False
                    missing_summary_ids_f.append(int(mid))
            else:
                cached_m = _get_cached_movie_summary(int(mid))
                if cached_m is not None:
                    if cached_m.get("regista"):
                        item_f["regista"] = cached_m["regista"]
                    if cached_m.get("durata_min"):
                        item_f["durata_min"] = cached_m["durata_min"]
                    if cached_m.get("paese"):
                        item_f["paese"] = cached_m["paese"]
                    item_f["summary_cached"] = True
                else:
                    item_f["summary_cached"] = False
                    missing_summary_ids_f.append(int(mid))
        items_f.append(item_f)

    return {
        "ok": True,
        "mode": "filtered" if has_filters else "preset",
        "preset": "" if active_preset == "latest" else active_preset,
        "media_type": media_type,
        "sort_by": sort_by,
        "page": req_page,
        "total_pages": total_pages,
        "total_results": total_results,
        "has_more": req_page < total_pages,
        "missing_summary_ids": missing_summary_ids_f,
        "items": items_f,
        "total": len(items_f),
        "genres": genres_list,
    }


def _normalize_country_code(raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    low = val.lower()
    if low in _COUNTRY_ALIASES:
        return _COUNTRY_ALIASES[low]
    return val.upper()


def _discover_tmdb(query: str, api_key: str, filters: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {"include_adult": "false", "sort_by": "popularity.desc"}

    ymin = str(filters.get("year_min") or "").strip()
    ymax = str(filters.get("year_max") or "").strip()
    if ymin and ymax and ymin == ymax and ymin.isdigit():
        params["primary_release_year"] = ymin
    else:
        if ymin.isdigit():
            params["primary_release_date.gte"] = f"{ymin}-01-01"
        if ymax.isdigit():
            params["primary_release_date.lte"] = f"{ymax}-12-31"

    genre = str(filters.get("genre") or "").strip()
    tecnica = normalize_tecnica(filters.get("tecnica"))
    if tecnica == "live":
        if genre == str(ANIMATION_GENRE_ID):
            return {"groups": []}
        params["without_genres"] = str(ANIMATION_GENRE_ID)
        if genre:
            params["with_genres"] = genre
    elif tecnica == "animation":
        if genre and genre != str(ANIMATION_GENRE_ID):
            params["with_genres"] = f"{ANIMATION_GENRE_ID},{genre}"
        else:
            params["with_genres"] = str(ANIMATION_GENRE_ID)
    elif genre:
        params["with_genres"] = genre

    country = _normalize_country_code(str(filters.get("country") or ""))
    if country:
        params["with_origin_country"] = country

    vote_min = str(filters.get("vote_min") or "").strip()
    if vote_min:
        params["vote_average.gte"] = vote_min
        params["vote_count.gte"] = "20"

    dmin = str(filters.get("dur_min") or "").strip()
    dmax = str(filters.get("dur_max") or "").strip()
    if dmin.isdigit():
        params["with_runtime.gte"] = dmin
    if dmax.isdigit():
        params["with_runtime.lte"] = dmax

    person_name = str(filters.get("person") or "").strip()
    if person_name:
        pdata = _tmdb_get("/search/person", api_key, {"query": person_name, "include_adult": "false"})
        p_results = pdata.get("results") or []
        if not p_results:
            return {"groups": []}
        pid = p_results[0].get("id")
        if pid:
            params["with_people"] = str(pid)

    show_all = str(filters.get("show_all") or "").strip().lower() in ("1", "true", "yes")
    export_all = str(filters.get("export_all") or "").strip().lower() in ("1", "true", "yes")
    disc_res = _tmdb_get("/discover/movie", api_key, params)
    all_raw = list(disc_res.get("results") or [])
    total_pages = int(disc_res.get("total_pages") or 1)
    max_pages = 10 if export_all else (3 if show_all else 1)
    if (show_all or export_all) and total_pages > 1:
        for pg in range(2, min(total_pages, max_pages) + 1):
            try:
                more = _tmdb_get("/discover/movie", api_key, {**params, "page": pg})
                all_raw.extend(more.get("results") or [])
            except Exception:
                break
    raw_movies = all_raw if export_all else (all_raw[:60] if show_all else all_raw[:20])
    if not raw_movies:
        return {"groups": []}

    enriched: list[dict[str, Any]] = []
    if len(raw_movies) <= 60:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = [pool.submit(_safe_movie_detail, m, api_key) for m in raw_movies if m.get("id")]
            for fut in futs:
                enriched.append(fut.result())
    else:
        enriched = [_normalize_tmdb_movie(m) for m in raw_movies]

    q_low = (query or "").strip().lower()
    allowed_fields = _parse_allowed_fields(filters.get("fields"))
    if q_low:
        enriched = [item for item in enriched if _item_matches_any_field(item, q_low, allowed_fields)]

    if not enriched:
        return {"groups": []}

    total_api = int(disc_res.get("total_results") or len(all_raw))
    truncated = (not q_low) and (total_api > len(enriched))
    api_limit_note = ""
    if export_all and total_api > len(enriched):
        api_limit_note = f"Nota API TMDB: recuperati {len(enriched)} risultati su {total_api} totali (limite massimo di paginazione TMDB per esportazione: {max_pages} pagine)."
    return {
        "api_limit_note": api_limit_note,
        "groups": [
            {
                "field": "discover",
                "label": "Risultati (TMDB)",
                "color": "#2563eb",
                "items": enriched,
                "limit": len(enriched) if export_all else (60 if show_all else 20),
                "total_count": total_api if truncated else len(enriched),
                "truncated": truncated,
            }
        ]
    }


def _stub_matches_pre_filters(stub: dict[str, Any], filters: dict[str, Any], *, is_tv: bool = False) -> bool:
    """Fast pre-filter on raw TMDB search/credit stubs before slicing to top-N.

    Only rejects a stub when the corresponding field is present on the stub;
    missing fields are deferred to `_matches_tmdb_filters` after detail enrichment.
    """
    date_key = "first_air_date" if is_tv else "release_date"
    ymin = str(filters.get("year_min") or "").strip()
    ymax = str(filters.get("year_max") or "").strip()
    if (ymin.isdigit() or ymax.isdigit()) and (date_key in stub):
        raw_date = str(stub.get(date_key) or "").strip()
        year_int = int(raw_date[:4]) if len(raw_date) >= 4 and raw_date[:4].isdigit() else None
        if ymin.isdigit() and (year_int is None or year_int < int(ymin)):
            return False
        if ymax.isdigit() and (year_int is None or year_int > int(ymax)):
            return False

    genre = str(filters.get("genre") or "").strip()
    if genre.isdigit() and ("genre_ids" in stub):
        if int(genre) not in (stub.get("genre_ids") or []):
            return False

    if not is_tv:
        tecnica = normalize_tecnica(filters.get("tecnica"))
        if tecnica != "all" and ("genre_ids" in stub) and not _stub_matches_movie_tecnica(stub, tecnica):
            return False

    vote_min = str(filters.get("vote_min") or "").strip()
    if vote_min and ("vote_average" in stub) and stub.get("vote_average") is not None:
        try:
            vmin = float(vote_min)
            if float(stub["vote_average"]) < vmin:
                return False
        except ValueError:
            pass

    return True


def _matches_tmdb_filters(item: dict[str, Any], filters: dict[str, Any]) -> bool:
    """Apply advanced filters in-app on results returned by /search/movie or /search/person."""
    ymin = str(filters.get("year_min") or "").strip()
    ymax = str(filters.get("year_max") or "").strip()
    anno = item.get("anno")
    if ymin.isdigit() and (anno is None or int(anno) < int(ymin)):
        return False
    if ymax.isdigit() and (anno is None or int(anno) > int(ymax)):
        return False

    genre = str(filters.get("genre") or "").strip()
    if genre.isdigit():
        if int(genre) not in (item.get("genre_ids") or []):
            return False

    tecnica = normalize_tecnica(filters.get("tecnica"))
    if tecnica != "all" and not _stub_matches_movie_tecnica(item, tecnica):
        return False

    country = _normalize_country_code(str(filters.get("country") or ""))
    if country:
        codes = item.get("origin_country_codes") or []
        paese_str = (item.get("paese") or "").upper()
        if country not in codes and country not in paese_str:
            return False

    vote_min = str(filters.get("vote_min") or "").strip()
    if vote_min:
        try:
            vmin = float(vote_min)
            tv = item.get("tmdb_vote")
            if tv is None or float(tv) < vmin:
                return False
        except ValueError:
            pass

    dmin = str(filters.get("dur_min") or "").strip()
    dmax = str(filters.get("dur_max") or "").strip()
    dur = item.get("durata_min")
    if dmin.isdigit() and (dur is None or int(dur) < int(dmin)):
        return False
    if dmax.isdigit() and (dur is None or int(dur) > int(dmax)):
        return False

    person = str(filters.get("person") or "").strip().lower()
    if person:
        haystack = f"{item.get('regista') or ''} {item.get('cast') or ''}".lower()
        if person not in haystack:
            return False

    return True


def search_tmdb(query: str, api_key: str, filters: dict[str, Any] | None = None) -> dict[str, Any]:
    """Search TMDB by movie/person (applying any filters in-app) or via /discover/movie when query is empty."""
    key = (api_key or "").strip()
    if not key:
        return {
            "groups": [],
            "missing_key": True,
            "error": "API Key TMDB non configurata. Inseriscila nelle Impostazioni per cercare su TMDB.",
        }

    flt = filters or {}
    show_all = str(flt.get("show_all") or "").strip().lower() in ("1", "true", "yes")
    export_all = str(flt.get("export_all") or "").strip().lower() in ("1", "true", "yes")
    allowed_fields = _parse_allowed_fields(flt.get("fields"))
    fields_restricted = allowed_fields != VALID_TMDB_SEARCH_FIELDS
    has_filters = any(
        str(flt.get(k) or "").strip()
        for k in ("year_min", "year_max", "genre", "country", "vote_min", "person", "dur_min", "dur_max")
    ) or (normalize_tecnica(flt.get("tecnica")) != "all")

    q = (query or "").strip()
    if not q and not has_filters:
        return {"groups": []}

    need_people = (not fields_restricted) or bool(allowed_fields & {"regista", "cast"})

    try:
        if not q and has_filters:
            return _discover_tmdb("", key, flt)
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_movies = pool.submit(_tmdb_get, "/search/movie", key, {"query": q, "include_adult": "false"})
            f_people = (
                pool.submit(_tmdb_get, "/search/person", key, {"query": q, "include_adult": "false"})
                if need_people
                else None
            )
            movie_res = f_movies.result()
            person_res = f_people.result() if f_people is not None else {}
    except WikiHttpError as exc:
        if exc.status_code == 401:
            return {
                "groups": [],
                "missing_key": True,
                "error": "API Key TMDB non valida (HTTP 401). Verifica la chiave nelle Impostazioni.",
            }
        return {"groups": [], "error": str(exc)}
    except (urllib.error.URLError, TimeoutError, OSError):
        return {
            "groups": [],
            "error": "Impossibile contattare TMDB. Verifica la connessione internet e riprova.",
        }

    all_raw_movies = list(movie_res.get("results") or [])
    movie_total_pages = int(movie_res.get("total_pages") or 1)
    max_pages = 10 if export_all else (3 if show_all else 1)
    if (show_all or export_all) and movie_total_pages > 1:
        for pg in range(2, min(movie_total_pages, max_pages) + 1):
            try:
                more = _tmdb_get("/search/movie", key, {"query": q, "include_adult": "false", "page": pg})
                all_raw_movies.extend(more.get("results") or [])
            except Exception:
                break
    has_pre_filters = any(
        str(flt.get(k) or "").strip()
        for k in ("year_min", "year_max", "genre", "vote_min")
    ) or (normalize_tecnica(flt.get("tecnica")) != "all")
    if has_pre_filters:
        all_raw_movies = [m for m in all_raw_movies if _stub_matches_pre_filters(m, flt, is_tv=False)]
    raw_movies = all_raw_movies if export_all else (all_raw_movies[:60] if show_all else all_raw_movies[:15])
    raw_people = (person_res.get("results") or [])[:3]

    person_movie_stubs: list[dict[str, Any]] = []
    seen_person_mids: set[int] = set()
    directed_mids: set[int] = set()
    total_person_movies = 0
    if raw_people:
        with ThreadPoolExecutor(max_workers=3) as pool:
            credit_futures = [
                pool.submit(_tmdb_get, f"/person/{int(p['id'])}/movie_credits", key)
                for p in raw_people
                if p.get("id")
            ]
            for fut in credit_futures:
                try:
                    cdata = fut.result()
                except Exception:
                    continue
                directed = [m for m in (cdata.get("crew") or []) if m.get("job") == "Director"]
                acted = cdata.get("cast") or []
                for m in directed:
                    mid = m.get("id")
                    if mid:
                        directed_mids.add(int(mid))
                        if mid not in seen_person_mids:
                            seen_person_mids.add(mid)
                            person_movie_stubs.append(m)
                for m in acted:
                    mid = m.get("id")
                    if mid and mid not in seen_person_mids:
                        seen_person_mids.add(mid)
                        person_movie_stubs.append(m)

        if has_pre_filters:
            person_movie_stubs = [
                m for m in person_movie_stubs if _stub_matches_pre_filters(m, flt, is_tv=False)
            ]
        person_movie_stubs.sort(
            key=lambda m: (
                1 if (m.get("id") and int(m["id"]) in directed_mids) else 0,
                float(m.get("popularity") or 0),
                int(m.get("vote_count") or 0),
            ),
            reverse=True,
        )
        total_person_movies = len(person_movie_stubs)
        person_movie_stubs = person_movie_stubs if export_all else (person_movie_stubs[:60] if show_all else person_movie_stubs[:15])

    # Enrich unique stubs in parallel (skip slow per-movie fetch on very large exports)
    all_stubs_by_id: dict[int, dict[str, Any]] = {}
    for m in raw_movies + person_movie_stubs:
        mid = m.get("id")
        if mid and mid not in all_stubs_by_id:
            all_stubs_by_id[int(mid)] = m

    enriched_by_id: dict[int, dict[str, Any]] = {}
    if all_stubs_by_id:
        if len(all_stubs_by_id) <= 60:
            with ThreadPoolExecutor(max_workers=8) as pool:
                futs = {mid: pool.submit(_safe_movie_detail, stub, key) for mid, stub in all_stubs_by_id.items()}
                for mid, fut in futs.items():
                    enriched_by_id[mid] = fut.result()
        else:
            for mid, stub in all_stubs_by_id.items():
                enriched_by_id[mid] = _normalize_tmdb_movie(stub)

    movie_items = [enriched_by_id[int(m["id"])] for m in raw_movies if m.get("id") and int(m["id"]) in enriched_by_id]
    person_items = [
        enriched_by_id[int(m["id"])]
        for m in person_movie_stubs
        if m.get("id") and int(m["id"]) in enriched_by_id
    ]

    if has_filters:
        movie_items = [it for it in movie_items if _matches_tmdb_filters(it, flt)]
        person_items = [it for it in person_items if _matches_tmdb_filters(it, flt)]

    if fields_restricted:
        q_low = q.lower()
        movie_items = [it for it in movie_items if _item_matches_any_field(it, q_low, allowed_fields)]
        person_items = [it for it in person_items if _item_matches_any_field(it, q_low, allowed_fields)]

    groups: list[dict[str, Any]] = []
    if movie_items:
        total_movies_api = int(movie_res.get("total_results") or len(all_raw_movies))
        movie_truncated = (not has_filters) and (not fields_restricted) and (total_movies_api > len(movie_items))
        groups.append({
            "field": "titolo_it",
            "label": "Trovato nel titolo (TMDB)",
            "color": "#2563eb",
            "items": movie_items,
            "limit": 60 if show_all else 15,
            "total_count": total_movies_api if movie_truncated else len(movie_items),
            "truncated": movie_truncated,
        })
    if person_items:
        person_truncated = (not has_filters) and (not fields_restricted) and (total_person_movies > len(person_items))
        groups.append({
            "field": "regista",
            "label": "Trovato nel regista / cast (TMDB)",
            "color": "#7c3aed",
            "items": person_items,
            "limit": 60 if show_all else 15,
            "total_count": total_person_movies if person_truncated else len(person_items),
            "truncated": person_truncated,
        })

    api_limit_note = ""
    if export_all:
        total_movies_api = int(movie_res.get("total_results") or len(all_raw_movies))
        if movie_items and total_movies_api > len(movie_items):
            api_limit_note = f"Nota API TMDB: recuperati {len(movie_items)} titoli su {total_movies_api} totali (limite paginazione esportazione: {max_pages} pagine)."

    return {"groups": groups, "api_limit_note": api_limit_note}


def _norm_lookup_title(raw: str | None) -> str:
    import re as _re
    import unicodedata as _ud

    txt = str(raw or "").strip().lower()
    if not txt:
        return ""
    txt = _ud.normalize("NFKD", txt)
    txt = "".join(ch for ch in txt if not _ud.combining(ch))
    txt = _re.sub(r"[^a-z0-9]+", " ", txt)
    return _re.sub(r"\s+", " ", txt).strip()


def find_tmdb_id_for_title(
    title_it: str,
    title_orig: str = "",
    year: int | str | None = None,
    media_type: str = "movie",
    api_key: str = "",
) -> int | None:
    """Resolve a reliable TMDB ID for a local title using /search/movie or /search/tv."""
    key = (api_key or "").strip()
    if not key:
        return None
    mtype = to_tmdb_media_type(media_type)
    is_tv = mtype == "tv"
    path = "/search/tv" if is_tv else "/search/movie"

    queries: list[str] = []
    for t in (title_it, title_orig):
        cleaned = str(t or "").strip()
        if cleaned and cleaned not in queries:
            queries.append(cleaned)
    if not queries:
        return None

    year_int: int | None = None
    if year not in (None, ""):
        try:
            year_int = int(str(year).strip()[:4])
        except ValueError:
            year_int = None

    norm_targets = [_norm_lookup_title(q) for q in queries if _norm_lookup_title(q)]
    best_id: int | None = None
    best_score = 0

    for q in queries:
        params: dict[str, Any] = {"query": q, "include_adult": "false", "page": 1}
        if year_int is not None:
            params["first_air_date_year" if is_tv else "year"] = year_int
        try:
            data = _tmdb_get(path, key, params)
            results = data.get("results") or []
            if not results and year_int is not None:
                # Retry once without strict year filter to allow ±1 tolerance
                params.pop("first_air_date_year" if is_tv else "year", None)
                data = _tmdb_get(path, key, params)
                results = data.get("results") or []
        except Exception:
            continue

        for item in results[:10]:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            cand_titles = [
                _norm_lookup_title(item.get("name") if is_tv else item.get("title")),
                _norm_lookup_title(item.get("original_name") if is_tv else item.get("original_title")),
            ]
            cand_titles = [c for c in cand_titles if c]
            exact_title = any(nt in cand_titles for nt in norm_targets)
            if not exact_title:
                continue
            cand_date = str((item.get("first_air_date") if is_tv else item.get("release_date")) or "")
            cand_year = _extract_year(cand_date)
            score = 10
            if year_int is not None:
                if cand_year is not None and cand_year == year_int:
                    score += 5
                elif cand_year is not None and abs(cand_year - year_int) <= 1:
                    score += 3
                elif cand_year is not None:
                    # Reject mismatched year (> ±1)
                    continue
            if score > best_score:
                best_score = score
                best_id = int(item["id"])
        if best_id is not None and best_score >= 15:
            return best_id

    return best_id


_WATCH_PROVIDERS_CACHE_TTL_SEC: float = 1800.0  # 30 minutes
_WATCH_PROVIDERS_CACHE_MAX_ENTRIES: int = 512
_WATCH_PROVIDERS_CACHE: dict[tuple[str, int], tuple[float, dict[str, Any]]] = {}
_WATCH_PROVIDERS_CACHE_LOCK = threading.Lock()


def clear_tmdb_watch_providers_cache() -> None:
    """Clear in-memory TMDB watch/providers cache (used by tests)."""
    with _WATCH_PROVIDERS_CACHE_LOCK:
        _WATCH_PROVIDERS_CACHE.clear()


def get_tmdb_watch_providers_it(
    tmdb_id: int,
    media_type: str = "movie",
    api_key: str = "",
) -> dict[str, Any]:
    """Fetch TMDB watch/providers for Italy (results.IT) plus full results dict for foreign fallback.

    Uses a thread-safe in-memory TTL cache (30 min, capped, keyed without api_key).
    Errors, timeouts, and HTTP 429 responses are never cached.
    """
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "error": "API Key TMDB non configurata.", "it": {}, "results": {}}
    norm_mtype = normalize_media_type(media_type)
    tmdb_mtype = to_tmdb_media_type(norm_mtype)
    tid = int(tmdb_id)
    cache_key = (tmdb_mtype, tid)
    now = time.monotonic()
    with _WATCH_PROVIDERS_CACHE_LOCK:
        cached = _WATCH_PROVIDERS_CACHE.get(cache_key)
        if cached is not None:
            ts, payload = cached
            if (now - ts) < _WATCH_PROVIDERS_CACHE_TTL_SEC:
                return {
                    "ok": True,
                    "tmdb_id": tid,
                    "media_type": norm_mtype,
                    "it": dict(payload.get("it") or {}),
                    "results": dict(payload.get("results") or {}),
                }
            _WATCH_PROVIDERS_CACHE.pop(cache_key, None)

    url = f"{TMDB_API_BASE}/{tmdb_mtype}/{tid}/watch/providers?{urllib.parse.urlencode({'api_key': key})}"
    try:
        data = _http_get_json(url, timeout=6.0)
        results = data.get("results") if isinstance(data, dict) and isinstance(data.get("results"), dict) else {}
        it_data = results.get("IT") if isinstance(results.get("IT"), dict) else {}
        with _WATCH_PROVIDERS_CACHE_LOCK:
            if len(_WATCH_PROVIDERS_CACHE) >= _WATCH_PROVIDERS_CACHE_MAX_ENTRIES:
                # Evict expired entries first, then oldest
                expired_keys = [
                    k for k, (ets, _) in _WATCH_PROVIDERS_CACHE.items()
                    if (now - ets) >= _WATCH_PROVIDERS_CACHE_TTL_SEC
                ]
                for ek in expired_keys:
                    _WATCH_PROVIDERS_CACHE.pop(ek, None)
                if len(_WATCH_PROVIDERS_CACHE) >= _WATCH_PROVIDERS_CACHE_MAX_ENTRIES:
                    oldest_k = min(_WATCH_PROVIDERS_CACHE.items(), key=lambda kv: kv[1][0])[0]
                    _WATCH_PROVIDERS_CACHE.pop(oldest_k, None)
            _WATCH_PROVIDERS_CACHE[cache_key] = (
                time.monotonic(),
                {"it": dict(it_data), "results": dict(results)},
            )
        return {"ok": True, "tmdb_id": tid, "media_type": norm_mtype, "it": it_data, "results": results}
    except WikiHttpError as exc:
        return {"ok": False, "error": f"Errore TMDB (HTTP {exc.status_code}).", "it": {}, "results": {}}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "it": {}, "results": {}}


_PROVIDERS_CATALOG_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_PROVIDERS_CATALOG_TTL_SEC: float = 12 * 3600.0


def get_tmdb_watch_providers_catalog(
    api_key: str = "",
    *,
    region: str = "IT",
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Fetch and merge TMDB watch/providers catalogs for movie and tv (IT + global non-IT)."""
    key = (api_key or "").strip()
    if not key:
        return {
            "ok": False,
            "missing_key": True,
            "error": "API Key TMDB non configurata.",
            "it_providers": [],
            "foreign_providers": [],
        }
    reg = str(region or "IT").strip().upper() or "IT"
    cache_key = f"{reg}|catalog"
    now = time.monotonic()
    if not force_refresh and cache_key in _PROVIDERS_CATALOG_CACHE:
        ts, cached = _PROVIDERS_CATALOG_CACHE[cache_key]
        if (now - ts) < _PROVIDERS_CATALOG_TTL_SEC:
            return cached

    def _fetch_list(mtype: str, watch_region: str | None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"api_key": key, "language": "it-IT"}
        if watch_region:
            params["watch_region"] = watch_region
        url = f"{TMDB_API_BASE}/watch/providers/{mtype}?{urllib.parse.urlencode(params)}"
        data = _http_get_json(url, timeout=8.0)
        res = data.get("results") if isinstance(data, dict) else None
        return res if isinstance(res, list) else []

    try:
        it_by_id: dict[int, dict[str, Any]] = {}
        for mtype in ("movie", "tv"):
            for entry in _fetch_list(mtype, reg):
                if not isinstance(entry, dict):
                    continue
                pid = entry.get("provider_id")
                pname = str(entry.get("provider_name") or "").strip()
                if not isinstance(pid, int) or not pname:
                    continue
                prio = entry.get("display_priority")
                prio_val = int(prio) if isinstance(prio, (int, float)) else 9999
                if pid not in it_by_id:
                    it_by_id[pid] = {
                        "provider_id": pid,
                        "provider_name": pname,
                        "display_priority": prio_val,
                    }
                elif prio_val < it_by_id[pid]["display_priority"]:
                    it_by_id[pid]["display_priority"] = prio_val

        global_by_id: dict[int, dict[str, Any]] = {}
        for mtype in ("movie", "tv"):
            for entry in _fetch_list(mtype, None):
                if not isinstance(entry, dict):
                    continue
                pid = entry.get("provider_id")
                pname = str(entry.get("provider_name") or "").strip()
                if not isinstance(pid, int) or not pname:
                    continue
                if pid in it_by_id:
                    continue
                prio = entry.get("display_priority")
                prio_val = int(prio) if isinstance(prio, (int, float)) else 9999
                if pid not in global_by_id:
                    global_by_id[pid] = {
                        "provider_id": pid,
                        "provider_name": pname,
                        "display_priority": prio_val,
                    }
                elif prio_val < global_by_id[pid]["display_priority"]:
                    global_by_id[pid]["display_priority"] = prio_val

        it_list = sorted(it_by_id.values(), key=lambda x: (x["display_priority"], x["provider_name"].lower()))
        foreign_list = sorted(global_by_id.values(), key=lambda x: (x["display_priority"], x["provider_name"].lower()))
        payload = {
            "ok": True,
            "region": reg,
            "it_providers": it_list,
            "foreign_providers": foreign_list,
        }
        _PROVIDERS_CATALOG_CACHE[cache_key] = (now, payload)
        return payload
    except WikiHttpError as exc:
        return {
            "ok": False,
            "error": f"Errore TMDB (HTTP {exc.status}).",
            "it_providers": [],
            "foreign_providers": [],
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
            "it_providers": [],
            "foreign_providers": [],
        }


_CREATOR_WORKS_CACHE_TTL_SEC = 1800.0
_CREATOR_WORKS_CACHE: dict[tuple[Any, ...], tuple[float, list[dict[str, Any]]]] = {}
_CREATOR_WORKS_CACHE_LOCK = threading.Lock()


def _resolve_tmdb_person_id_by_name(name: str, api_key: str) -> tuple[int, str] | None:
    q = str(name or "").strip()
    if not q or not api_key:
        return None
    try:
        data = _tmdb_get("/search/person", api_key, {"query": q, "include_adult": "false", "page": 1})
    except Exception:
        return None
    results = [p for p in (data.get("results") or []) if isinstance(p, dict) and p.get("id")]
    if not results:
        return None
    q_low = q.lower()
    # Prefer exact name match + Directing department
    results.sort(
        key=lambda p: (
            0 if str(p.get("name") or "").strip().lower() == q_low else 1,
            0 if str(p.get("known_for_department") or "").strip().lower() == "directing" else 1,
            -float(p.get("popularity") or 0.0),
        )
    )
    best = results[0]
    try:
        return int(best["id"]), str(best.get("name") or q).strip()
    except (ValueError, TypeError):
        return None


def get_tmdb_director_movies(
    director_ids: list[int] | None,
    director_names: list[str] | None,
    api_key: str,
) -> list[dict[str, Any]]:
    """Fetch TMDB movies strictly directed (job == 'Director') by up to 3 directors, with TTL cache."""
    key = (api_key or "").strip()
    if not key:
        return []

    resolved_ids: list[int] = []
    for pid in (director_ids or []):
        try:
            pid_int = int(pid)
        except (ValueError, TypeError):
            continue
        if pid_int > 0 and pid_int not in resolved_ids:
            resolved_ids.append(pid_int)
        if len(resolved_ids) >= 3:
            break

    if not resolved_ids and director_names:
        for name in (director_names or [])[:3]:
            found = _resolve_tmdb_person_id_by_name(name, key)
            if found and found[0] not in resolved_ids:
                resolved_ids.append(found[0])

    if not resolved_ids:
        return []

    cache_key = ("movie", tuple(sorted(resolved_ids)))
    now = time.monotonic()
    with _CREATOR_WORKS_CACHE_LOCK:
        cached = _CREATOR_WORKS_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _CREATOR_WORKS_CACHE_TTL_SEC:
            return [dict(x) for x in cached[1]]

    def _fetch_one(pid: int) -> list[dict[str, Any]]:
        try:
            data = _tmdb_get(f"/person/{pid}/movie_credits", key)
        except Exception:
            return []
        return [
            m for m in (data.get("crew") or [])
            if isinstance(m, dict) and m.get("job") == "Director" and m.get("id")
        ]

    raw_movies: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(3, len(resolved_ids))) as pool:
        for batch in pool.map(_fetch_one, resolved_ids):
            raw_movies.extend(batch)

    seen: set[int] = set()
    out: list[dict[str, Any]] = []
    for stub in raw_movies:
        try:
            mid = int(stub["id"])
        except (ValueError, TypeError):
            continue
        if mid <= 0 or mid in seen:
            continue
        seen.add(mid)
        title_it = str(stub.get("title") or stub.get("original_title") or "").strip()
        if not title_it:
            continue
        title_orig = str(stub.get("original_title") or "").strip()
        rel_date = str(stub.get("release_date") or "").strip()
        vote_avg = stub.get("vote_average")
        vote_cnt = int(stub.get("vote_count") or 0)
        tmdb_vote = round(float(vote_avg), 1) if (vote_avg and vote_cnt > 0) else None
        poster_path = str(stub.get("poster_path") or "").strip()
        out.append(
            {
                "tmdb_id": mid,
                "media_type": "movie",
                "titolo_it": title_it,
                "titolo_orig": title_orig,
                "anno": _extract_year(rel_date),
                "release_date": rel_date,
                "tmdb_vote": tmdb_vote,
                "tmdb_vote_count": vote_cnt,
                "poster_url": f"https://image.tmdb.org/t/p/w185{poster_path}" if poster_path else "",
            }
        )

    with _CREATOR_WORKS_CACHE_LOCK:
        _CREATOR_WORKS_CACHE[cache_key] = (time.monotonic(), [dict(x) for x in out])
    return out


def get_tmdb_creator_tv_shows(
    creator_ids: list[int] | None,
    api_key: str,
    *,
    exclude_tv_id: int | None = None,
    media_type: str = "tv",
) -> list[dict[str, Any]]:
    """Fetch TMDB TV shows genuinely created by `creator_ids` without false positives, with TTL cache.

    Step 1: Take all crew entries with job/department == 'Creator' from /person/{id}/tv_credits.
    Step 2: If a creator has fewer than 6 direct 'Creator' credits, verify up to 10 top
            Executive Producer / Writer candidates against cached /tv/{id} `created_by`.
    """
    key = (api_key or "").strip()
    if not key:
        return []
    raw_mtype = normalize_media_type(media_type, default="tv")
    target_mtype = raw_mtype if is_tv_like(raw_mtype) else "tv"

    resolved_ids: list[int] = []
    for pid in (creator_ids or []):
        try:
            pid_int = int(pid)
        except (ValueError, TypeError):
            continue
        if pid_int > 0 and pid_int not in resolved_ids:
            resolved_ids.append(pid_int)
        if len(resolved_ids) >= 3:
            break

    if not resolved_ids:
        return []

    def _filter_for_caller(items_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
        filtered_out: list[dict[str, Any]] = []
        for x in items_list:
            if exclude_tv_id is not None and int(x.get("tmdb_id") or 0) == int(exclude_tv_id):
                continue
            if not _stub_matches_tv_media_type(x, target_mtype):
                continue
            copied = dict(x)
            copied["media_type"] = target_mtype
            filtered_out.append(copied)
        return filtered_out

    cache_key = ("tv", tuple(sorted(resolved_ids)))
    now = time.monotonic()
    with _CREATOR_WORKS_CACHE_LOCK:
        cached = _CREATOR_WORKS_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _CREATOR_WORKS_CACHE_TTL_SEC:
            return _filter_for_caller(cached[1])

    creator_id_set = set(resolved_ids)
    direct_by_id: dict[int, dict[str, Any]] = {}
    verify_candidates: dict[int, dict[str, Any]] = {}

    def _fetch_credits(pid: int) -> list[dict[str, Any]]:
        try:
            data = _tmdb_get(f"/person/{pid}/tv_credits", key)
        except Exception:
            return []
        return [s for s in (data.get("crew") or []) if isinstance(s, dict) and s.get("id")]

    with ThreadPoolExecutor(max_workers=min(3, len(resolved_ids))) as pool:
        per_creator_crew = list(pool.map(_fetch_credits, resolved_ids))

    for crew_list in per_creator_crew:
        direct_for_creator = 0
        ep_writer_for_creator: list[dict[str, Any]] = []
        for s in crew_list:
            try:
                sid = int(s["id"])
            except (ValueError, TypeError):
                continue
            if sid <= 0:
                continue
            job = str(s.get("job") or "").strip().lower()
            dept = str(s.get("department") or "").strip().lower()
            if job == "creator" or dept == "creator":
                direct_by_id[sid] = s
                direct_for_creator += 1
            elif job in ("executive producer", "writer", "showrunner", "screenplay", "teleplay"):
                ep_writer_for_creator.append(s)

        if direct_for_creator < 6 and ep_writer_for_creator:
            ep_writer_for_creator.sort(
                key=lambda x: (int(x.get("vote_count") or 0), float(x.get("popularity") or 0.0)),
                reverse=True,
            )
            added = 0
            for cand in ep_writer_for_creator:
                try:
                    cid = int(cand["id"])
                except (ValueError, TypeError):
                    continue
                if cid in direct_by_id or cid in verify_candidates:
                    continue
                if exclude_tv_id is not None and cid == int(exclude_tv_id):
                    continue
                verify_candidates[cid] = cand
                added += 1
                if added >= 10:
                    break

    # Step 2: Verify candidate shows via cached get_tmdb_tv_detail -> creator_ids
    if verify_candidates:
        def _is_created_by_target(sid: int) -> bool:
            try:
                det = get_tmdb_tv_detail(sid, key)
            except Exception:
                return False
            cids = {int(c["id"]) for c in (det.get("creator_ids") or []) if isinstance(c, dict) and c.get("id")}
            return bool(cids & creator_id_set)

        cand_ids = list(verify_candidates.keys())[:12]
        with ThreadPoolExecutor(max_workers=min(4, len(cand_ids))) as pool:
            flags = list(pool.map(_is_created_by_target, cand_ids))
        for sid, ok in zip(cand_ids, flags):
            if ok:
                direct_by_id[sid] = verify_candidates[sid]

    out: list[dict[str, Any]] = []
    for sid, stub in direct_by_id.items():
        title_it = str(stub.get("name") or stub.get("original_name") or "").strip()
        if not title_it:
            continue
        title_orig = str(stub.get("original_name") or "").strip()
        first_air = str(stub.get("first_air_date") or "").strip()
        vote_avg = stub.get("vote_average")
        vote_cnt = int(stub.get("vote_count") or 0)
        tmdb_vote = round(float(vote_avg), 1) if (vote_avg and vote_cnt > 0) else None
        poster_path = str(stub.get("poster_path") or "").strip()
        raw_gids = _extract_stub_genre_ids(stub)
        entry: dict[str, Any] = {
            "tmdb_id": sid,
            "media_type": "tv",
            "titolo_it": title_it,
            "titolo_orig": title_orig,
            "anno": _extract_year(first_air),
            "release_date": first_air,
            "tmdb_vote": tmdb_vote,
            "tmdb_vote_count": vote_cnt,
            "poster_url": f"https://image.tmdb.org/t/p/w185{poster_path}" if poster_path else "",
            "sources": ["tmdb"],
        }
        if raw_gids is not None:
            entry["genre_ids"] = raw_gids
        out.append(entry)

    with _CREATOR_WORKS_CACHE_LOCK:
        _CREATOR_WORKS_CACHE[cache_key] = (time.monotonic(), [dict(x) for x in out])

    return _filter_for_caller(out)


_ANIME_LATIN_TITLES_TTL_SEC: float = 12 * 3600.0
_ANIME_LATIN_TITLES_CACHE: dict[int, tuple[float, list[str]]] = {}
_ANIME_LATIN_TITLES_LOCK = threading.Lock()
_ANIME_SEASON_VARIANT_RE = re.compile(
    r"\b(?:season\s*\d+|\d+(?:st|nd|rd|th)\s+season|part\s*\d+|cour\s*\d+|stagione\s*\d+|parte\s*\d+)\b",
    re.IGNORECASE,
)


def _norm_latin_dedup_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").strip().lower()).strip()


def _is_usable_latin_anime_title(text: str) -> bool:
    s = str(text or "").strip()
    if not s or not re.search(r"[A-Za-z]", s):
        return False
    # Skip non-Latin-heavy strings (e.g., Kanji/Kana with a stray ASCII token)
    latin_cnt = len(re.findall(r"[A-Za-z]", s))
    non_latin_letters = len(re.findall(r"[^\x00-\x7F\u00C0-\u024F]", s))
    if non_latin_letters > latin_cnt:
        return False
    norm = _norm_latin_dedup_key(s)
    if len(norm.replace(" ", "")) < 3:
        return False
    if _ANIME_SEASON_VARIANT_RE.search(s):
        return False
    return True


def get_tmdb_anime_latin_titles(
    title_it: str,
    *,
    year: int | str | None = None,
    tmdb_id: int | str | None = None,
    api_key: str = "",
    timeout: float = 4.0,
) -> list[str]:
    """Fetch on-demand Latin titles (en-US + alternative_titles) for an anime from TMDB with 12h TTL cache."""
    key = (api_key or "").strip()
    if not key:
        return []

    resolved_id: int | None = None
    if tmdb_id not in (None, ""):
        try:
            cand = int(str(tmdb_id).strip())
            if cand > 0:
                resolved_id = cand
        except (ValueError, TypeError):
            resolved_id = None

    if resolved_id is None:
        q_title = str(title_it or "").strip()
        if not q_title:
            return []
        try:
            resolved_id = find_tmdb_id_for_title(q_title, year=year, media_type="tv", api_key=key)
        except Exception:
            resolved_id = None

    if resolved_id is None:
        return []

    now = time.monotonic()
    with _ANIME_LATIN_TITLES_LOCK:
        cached = _ANIME_LATIN_TITLES_CACHE.get(resolved_id)
        if cached and (now - cached[0]) < _ANIME_LATIN_TITLES_TTL_SEC:
            return list(cached[1])

    params = urllib.parse.urlencode(
        {
            "api_key": key,
            "language": "en-US",
            "append_to_response": "alternative_titles",
        }
    )
    url = f"{TMDB_API_BASE}/tv/{resolved_id}?{params}"
    try:
        data = _http_get_json(url, timeout=timeout)
    except Exception:
        return []

    if not isinstance(data, dict):
        return []

    out: list[str] = []
    seen_norm: set[str] = set()

    def _add(raw_title: Any) -> None:
        s = str(raw_title or "").strip()
        if not _is_usable_latin_anime_title(s):
            return
        nk = _norm_latin_dedup_key(s)
        if not nk or nk in seen_norm:
            return
        seen_norm.add(nk)
        out.append(s)

    # 1. Primary en-US title first
    _add(data.get("name"))

    # 2. Alternative titles prioritized: JP Romaji -> JP Latin -> US/GB -> IT -> others
    alt_block = data.get("alternative_titles")
    alt_results = alt_block.get("results") if isinstance(alt_block, dict) else []
    if isinstance(alt_results, list):
        scored: list[tuple[int, int, str]] = []
        for idx, item in enumerate(alt_results):
            if not isinstance(item, dict):
                continue
            cand_title = str(item.get("title") or "").strip()
            if not _is_usable_latin_anime_title(cand_title):
                continue
            cc = str(item.get("iso_3166_1") or "").strip().upper()
            ttype = str(item.get("type") or "").strip().lower()
            if cc == "JP" and "romaji" in ttype:
                prio = 0
            elif cc == "JP":
                prio = 1
            elif cc in ("US", "GB"):
                prio = 2
            elif cc == "IT":
                prio = 3
            else:
                prio = 4
            scored.append((prio, idx, cand_title))
        scored.sort(key=lambda x: (x[0], x[1]))
        for _, _, cand_title in scored:
            _add(cand_title)

    with _ANIME_LATIN_TITLES_LOCK:
        _ANIME_LATIN_TITLES_CACHE[resolved_id] = (time.monotonic(), list(out))
    return out


def get_tmdb_wikidata_id(
    tmdb_id: int,
    media_type: str = "movie",
    api_key: str = "",
    *,
    timeout: float = 4.0,
) -> str:
    """Resolve Wikidata QID on demand via TMDB /{movie|tv}/{id}/external_ids."""
    key = (api_key or "").strip()
    if not key:
        return ""
    try:
        tid = int(tmdb_id)
    except (TypeError, ValueError):
        return ""
    if tid <= 0:
        return ""
    mtype = normalize_media_type(media_type)
    kind = "tv" if is_tv_like(mtype) else "movie"
    url = f"{TMDB_API_BASE}/{kind}/{tid}/external_ids?{urllib.parse.urlencode({'api_key': key})}"
    try:
        data = _http_get_json(url, timeout=timeout)
    except Exception:
        return ""
    qid = str((data or {}).get("wikidata_id") or "").strip().upper() if isinstance(data, dict) else ""
    return qid if re.match(r"^Q\d+$", qid) else ""

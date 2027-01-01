"""Live search and movie details via the Open Movie Database (OMDb) API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import threading
from typing import Any
import urllib.error
import urllib.parse

from app.config import get_user_data_dir
from app.tmdb import VALID_TMDB_SEARCH_FIELDS, _item_matches_any_field, _parse_allowed_fields
from app.wiki import WikiHttpError, _http_get_json

OMDB_API_BASE = "https://www.omdbapi.com/"
OMDB_DAILY_LIMIT = 1000
_OMDB_RATE_LIMIT_MSG = "Limite giornaliero OMDb raggiunto (1.000/1.000). Si riattiva a mezzanotte UTC."
_OMDB_STATE_LOCK = threading.Lock()
_OMDB_STATE: dict[str, Any] | None = None


class OmdbRateLimitError(RuntimeError):
    """Raised when OMDb reaches its daily request limit."""


def _today_utc_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _next_midnight_utc_iso() -> str:
    now = datetime.now(timezone.utc)
    nxt = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return nxt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _omdb_quota_path() -> Path:
    return get_user_data_dir() / "omdb_quota.json"


def _load_omdb_state_locked() -> dict[str, Any]:
    global _OMDB_STATE
    today = _today_utc_str()
    if _OMDB_STATE is None:
        path = _omdb_quota_path()
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    _OMDB_STATE = {
                        "date_utc": str(raw.get("date_utc") or today),
                        "count": int(raw.get("count") or 0),
                        "rate_limited_until": str(raw.get("rate_limited_until") or ""),
                    }
            except Exception:
                _OMDB_STATE = None
    if _OMDB_STATE is None or _OMDB_STATE.get("date_utc") != today:
        _OMDB_STATE = {"date_utc": today, "count": 0, "rate_limited_until": ""}
    # Auto-reset if pause window already elapsed
    until = str(_OMDB_STATE.get("rate_limited_until") or "").strip()
    if until:
        try:
            until_dt = datetime.fromisoformat(until.replace("Z", "+00:00"))
            if datetime.now(timezone.utc) >= until_dt:
                _OMDB_STATE["rate_limited_until"] = ""
        except ValueError:
            _OMDB_STATE["rate_limited_until"] = ""
    return _OMDB_STATE


def _save_omdb_state_locked(state: dict[str, Any]) -> None:
    try:
        path = _omdb_quota_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def get_omdb_quota_status() -> dict[str, Any]:
    """Return current UTC daily OMDb usage counter and rate-limit pause flag."""
    with _OMDB_STATE_LOCK:
        st = _load_omdb_state_locked()
        until = str(st.get("rate_limited_until") or "")
        return {
            "date_utc": st["date_utc"],
            "count": int(st.get("count") or 0),
            "limit": OMDB_DAILY_LIMIT,
            "rate_limited": bool(until),
            "rate_limited_until": until,
        }


def is_omdb_rate_limited() -> bool:
    return bool(get_omdb_quota_status().get("rate_limited"))


def record_omdb_rate_limit() -> dict[str, Any]:
    """Activate OMDb circuit breaker until the next UTC midnight."""
    with _OMDB_STATE_LOCK:
        st = _load_omdb_state_locked()
        st["date_utc"] = _today_utc_str()
        st["count"] = max(int(st.get("count") or 0), OMDB_DAILY_LIMIT)
        st["rate_limited_until"] = _next_midnight_utc_iso()
        _save_omdb_state_locked(st)
        return dict(st)


def _increment_omdb_count() -> None:
    with _OMDB_STATE_LOCK:
        st = _load_omdb_state_locked()
        st["count"] = int(st.get("count") or 0) + 1
        _save_omdb_state_locked(st)


def _is_limit_error_text(text: Any) -> bool:
    return "request limit reached" in str(text or "").lower()


def reset_omdb_quota_state_for_tests(*, persist: bool = False) -> None:
    """Reset in-memory OMDb quota state (used by unit tests)."""
    global _OMDB_STATE
    with _OMDB_STATE_LOCK:
        _OMDB_STATE = {"date_utc": _today_utc_str(), "count": 0, "rate_limited_until": ""}
        if persist:
            _save_omdb_state_locked(_OMDB_STATE)


def _omdb_get(params: dict[str, Any], api_key: str) -> dict[str, Any]:
    if is_omdb_rate_limited():
        raise OmdbRateLimitError(_OMDB_RATE_LIMIT_MSG)
    _increment_omdb_count()
    qp = {"apikey": api_key, **params}
    url = f"{OMDB_API_BASE}?{urllib.parse.urlencode(qp)}"
    try:
        data = _http_get_json(url, timeout=4.0)
    except WikiHttpError as exc:
        if _is_limit_error_text(exc):
            record_omdb_rate_limit()
            raise OmdbRateLimitError(_OMDB_RATE_LIMIT_MSG) from exc
        raise
    if isinstance(data, dict) and data.get("Response") != "True" and _is_limit_error_text(data.get("Error")):
        record_omdb_rate_limit()
        raise OmdbRateLimitError(_OMDB_RATE_LIMIT_MSG)
    return data


def _parse_int_year(raw: Any) -> int | None:
    s = str(raw or "").strip()
    m = re.match(r"(\d{4})", s)
    return int(m.group(1)) if m else None


def _parse_runtime(raw: Any) -> int | None:
    m = re.search(r"(\d+)", str(raw or ""))
    return int(m.group(1)) if m else None


def _normalize_omdb_movie(data: dict[str, Any]) -> dict[str, Any]:
    imdb_id = str(data.get("imdbID") or "").strip()
    title = str(data.get("Title") or "(Senza titolo)").strip()
    plot = str(data.get("Plot") or "").strip()
    if plot == "N/A":
        plot = ""
    director = str(data.get("Director") or "").strip()
    if director == "N/A":
        director = ""
    actors = str(data.get("Actors") or "").strip()
    if actors == "N/A":
        actors = ""
    country = str(data.get("Country") or "").strip()
    if country == "N/A":
        country = ""
    rating_raw = str(data.get("imdbRating") or "").strip()
    tmdb_vote: float | None = None
    if rating_raw and rating_raw != "N/A":
        try:
            tmdb_vote = round(float(rating_raw), 1)
        except ValueError:
            tmdb_vote = None

    imdb_rating = rating_raw if (rating_raw and rating_raw != "N/A") else ""
    rotten_tomatoes = ""
    metacritic = ""
    for r in (data.get("Ratings") or []):
        if not isinstance(r, dict):
            continue
        r_src = str(r.get("Source") or "").strip().lower()
        r_val = str(r.get("Value") or "").strip()
        if not r_val or r_val == "N/A":
            continue
        if "rotten tomatoes" in r_src:
            rotten_tomatoes = r_val
        elif "metacritic" in r_src:
            metacritic = r_val
    if not metacritic:
        mc_raw = str(data.get("Metascore") or "").strip()
        if mc_raw and mc_raw != "N/A":
            metacritic = f"{mc_raw}/100"

    poster_raw = str(data.get("Poster") or "").strip()
    poster_url = poster_raw if (poster_raw and poster_raw != "N/A" and poster_raw.startswith("http")) else ""

    return {
        "id": imdb_id or title,
        "source": "omdb",
        "titolo_it": title,
        "titolo_orig": "",
        "anno": _parse_int_year(data.get("Year")),
        "durata_min": _parse_runtime(data.get("Runtime")),
        "paese": country,
        "regista": director,
        "cast": actors,
        "recensione": plot,
        "tmdb_vote": tmdb_vote,
        "imdb_rating": imdb_rating,
        "rotten_tomatoes": rotten_tomatoes,
        "metacritic": metacritic,
        "poster_url": poster_url,
        "omdb_url": f"https://www.imdb.com/title/{imdb_id}/" if imdb_id else "https://www.omdbapi.com/",
    }


def _safe_omdb_detail(stub: dict[str, Any], api_key: str) -> dict[str, Any]:
    imdb_id = str(stub.get("imdbID") or "").strip()
    if not imdb_id:
        return _normalize_omdb_movie(stub)
    try:
        detail = _omdb_get({"i": imdb_id, "plot": "full"}, api_key)
        if detail.get("Response") == "True":
            return _normalize_omdb_movie(detail)
    except Exception:
        pass
    return _normalize_omdb_movie(stub)


def search_omdb(query: str, api_key: str, filters: dict[str, Any] | None = None) -> dict[str, Any]:
    """Search OMDb by title and enrich top results with full movie details."""
    key = (api_key or "").strip()
    if not key:
        return {
            "groups": [],
            "missing_key": True,
            "error": "API Key OMDb non configurata. Inseriscila per cercare su OMDb.",
        }

    q = (query or "").strip()
    if not q:
        return {"groups": []}

    if is_omdb_rate_limited():
        return {"groups": [], "rate_limited": True, "quota": get_omdb_quota_status()}

    flt = filters or {}
    show_all = str(flt.get("show_all") or "").strip().lower() in ("1", "true", "yes")
    export_all = str(flt.get("export_all") or "").strip().lower() in ("1", "true", "yes")
    allowed_fields = _parse_allowed_fields(flt.get("fields"))
    fields_restricted = allowed_fields != VALID_TMDB_SEARCH_FIELDS

    search_params: dict[str, Any] = {"s": q, "type": "movie"}
    ymin = str(flt.get("year_min") or "").strip()
    ymax = str(flt.get("year_max") or "").strip()
    if ymin and ymax and ymin == ymax and ymin.isdigit():
        search_params["y"] = ymin

    try:
        res = _omdb_get(search_params, key)
    except OmdbRateLimitError:
        return {"groups": [], "rate_limited": True, "quota": get_omdb_quota_status()}
    except WikiHttpError as exc:
        if _is_limit_error_text(exc):
            record_omdb_rate_limit()
            return {"groups": [], "rate_limited": True, "quota": get_omdb_quota_status()}
        if exc.status_code == 401:
            return {
                "groups": [],
                "missing_key": True,
                "error": "API Key OMDb non valida (HTTP 401). Verifica la chiave.",
            }
        return {"groups": [], "error": str(exc)}
    except (urllib.error.URLError, TimeoutError, OSError):
        return {
            "groups": [],
            "error": "Impossibile contattare OMDb. Verifica la connessione internet e riprova.",
        }

    if res.get("Response") != "True":
        err = str(res.get("Error") or "")
        if _is_limit_error_text(err):
            record_omdb_rate_limit()
            return {"groups": [], "rate_limited": True, "quota": get_omdb_quota_status()}
        if "invalid api key" in err.lower():
            return {
                "groups": [],
                "missing_key": True,
                "error": "API Key OMDb non valida. Verifica la chiave.",
            }
        return {"groups": [], "quota": get_omdb_quota_status()}

    raw_items = list(res.get("Search") or [])[:10]
    try:
        total_api = int(res.get("totalResults") or len(raw_items))
    except ValueError:
        total_api = len(raw_items)

    max_pages = 10 if export_all else 5
    if (show_all or export_all) and total_api > 10:
        limit_pages = min((total_api + 9) // 10, max_pages)
        for pg in range(2, limit_pages + 1):
            try:
                more = _omdb_get({**search_params, "page": pg}, key)
                if more.get("Response") == "True":
                    raw_items.extend(more.get("Search") or [])
            except Exception:
                break
        if not export_all:
            raw_items = raw_items[:50]

    if not raw_items:
        return {"groups": []}

    items: list[dict[str, Any]] = []
    if len(raw_items) <= 50:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(_safe_omdb_detail, stub, key) for stub in raw_items]
            for fut in futs:
                items.append(fut.result())
    else:
        items = [_normalize_omdb_movie(stub) for stub in raw_items]

    if fields_restricted:
        q_low = q.lower()
        items = [it for it in items if _item_matches_any_field(it, q_low, allowed_fields)]

    y_min_int = int(ymin) if ymin.isdigit() else None
    y_max_int = int(ymax) if ymax.isdigit() else None
    if y_min_int is not None or y_max_int is not None:
        filtered_by_year: list[dict[str, Any]] = []
        for it in items:
            raw_y = it.get("anno")
            try:
                yi = int(str(raw_y).strip()[:4]) if raw_y not in (None, "") else None
            except ValueError:
                yi = None
            if yi is None:
                continue
            if y_min_int is not None and yi < y_min_int:
                continue
            if y_max_int is not None and yi > y_max_int:
                continue
            filtered_by_year.append(it)
        items = filtered_by_year

    if not items:
        return {"groups": []}

    truncated = (not fields_restricted) and (y_min_int is None and y_max_int is None) and (total_api > len(items))
    api_limit_note = ""
    if export_all and total_api > len(items):
        api_limit_note = f"Nota API OMDb: recuperati {len(items)} risultati su {total_api} totali (limite paginazione esportazione: {max_pages} pagine da 10 risultati)."

    return {
        "api_limit_note": api_limit_note,
        "groups": [
            {
                "field": "titolo_it",
                "label": "Risultati (OMDb)",
                "color": "#0284c7",
                "items": items,
                "limit": len(items) if export_all else (50 if show_all else 10),
                "total_count": total_api if truncated else len(items),
                "truncated": truncated,
            }
        ]
    }

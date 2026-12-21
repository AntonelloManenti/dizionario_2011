"""Live search and movie details via the Open Movie Database (OMDb) API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import re
from typing import Any
import urllib.error
import urllib.parse

from app.tmdb import VALID_TMDB_SEARCH_FIELDS, _item_matches_any_field, _parse_allowed_fields
from app.wiki import WikiHttpError, _http_get_json

OMDB_API_BASE = "https://www.omdbapi.com/"


def _omdb_get(params: dict[str, Any], api_key: str) -> dict[str, Any]:
    qp = {"apikey": api_key, **params}
    url = f"{OMDB_API_BASE}?{urllib.parse.urlencode(qp)}"
    return _http_get_json(url, timeout=9.0)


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
    except WikiHttpError as exc:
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
        if "invalid api key" in err.lower():
            return {
                "groups": [],
                "missing_key": True,
                "error": "API Key OMDb non valida. Verifica la chiave.",
            }
        return {"groups": []}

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

    if not items:
        return {"groups": []}

    truncated = (not fields_restricted) and (total_api > len(items))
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

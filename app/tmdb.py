"""Live search and movie details via The Movie Database (TMDB) v3 API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any
import urllib.error
import urllib.parse

from app.wiki import WikiHttpError, _http_get_json

TMDB_API_BASE = "https://api.themoviedb.org/3"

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


def _normalize_tmdb_movie(movie: dict[str, Any]) -> dict[str, Any]:
    """Convert a TMDB movie payload (with optional credits) into the UI card/detail shape."""
    mid = movie.get("id")
    credits = movie.get("credits") or {}
    crew = credits.get("crew") or []
    cast = credits.get("cast") or []

    directors = [c.get("name", "").strip() for c in crew if c.get("job") == "Director" and c.get("name")]
    cast_names = [c.get("name", "").strip() for c in cast[:12] if c.get("name")]
    countries = [c.get("name", "").strip() for c in (movie.get("production_countries") or []) if c.get("name")]
    country_codes = [c.get("iso_3166_1", "").strip().upper() for c in (movie.get("production_countries") or []) if c.get("iso_3166_1")]
    genres = [g.get("name", "").strip() for g in (movie.get("genres") or []) if g.get("name")]
    genre_ids = [int(g["id"]) for g in (movie.get("genres") or []) if g.get("id")]

    vote_avg = movie.get("vote_average")
    vote_cnt = movie.get("vote_count") or 0
    tmdb_vote = round(float(vote_avg), 1) if (vote_avg and vote_cnt > 0) else None

    return {
        "id": mid,
        "source": "tmdb",
        "titolo_it": movie.get("title") or movie.get("original_title") or "(Senza titolo)",
        "titolo_orig": movie.get("original_title") or "",
        "anno": _extract_year(movie.get("release_date")),
        "durata_min": movie.get("runtime") or None,
        "paese": ", ".join(countries),
        "origin_country_codes": country_codes,
        "generi": ", ".join(genres),
        "genre_ids": genre_ids,
        "regista": ", ".join(dict.fromkeys(directors)),
        "cast": ", ".join(dict.fromkeys(cast_names)),
        "recensione": (movie.get("overview") or "").strip(),
        "tmdb_vote": tmdb_vote,
        "tmdb_vote_count": int(vote_cnt),
        "tmdb_url": f"https://www.themoviedb.org/movie/{mid}" if mid else "https://www.themoviedb.org/",
    }


def _tmdb_get(path: str, api_key: str, extra_params: dict[str, Any] | None = None) -> dict[str, Any]:
    params: dict[str, Any] = {"api_key": api_key, "language": "it-IT"}
    if extra_params:
        params.update(extra_params)
    url = f"{TMDB_API_BASE}{path}?{urllib.parse.urlencode(params)}"
    return _http_get_json(url, timeout=9.0)


def get_tmdb_movie_detail(movie_id: int, api_key: str) -> dict[str, Any]:
    """Fetch full TMDB movie details including Italian overview, runtime, and credits."""
    key = (api_key or "").strip()
    if not key:
        raise ValueError("API Key TMDB non configurata.")
    data = _tmdb_get(f"/movie/{int(movie_id)}", key, {"append_to_response": "credits"})
    return _normalize_tmdb_movie(data)


def _safe_movie_detail(movie_stub: dict[str, Any], api_key: str) -> dict[str, Any]:
    mid = movie_stub.get("id")
    if not mid:
        return _normalize_tmdb_movie(movie_stub)
    try:
        return get_tmdb_movie_detail(int(mid), api_key)
    except Exception:
        return _normalize_tmdb_movie(movie_stub)


def get_tmdb_genres(api_key: str) -> list[dict[str, Any]]:
    """Fetch official TMDB movie genres in Italian."""
    key = (api_key or "").strip()
    if not key:
        return []
    data = _tmdb_get("/genre/movie/list", key)
    return data.get("genres") or []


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
    if genre:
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

    disc_res = _tmdb_get("/discover/movie", api_key, params)
    raw_movies = (disc_res.get("results") or [])[:20]
    if not raw_movies:
        return {"groups": []}

    enriched: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(_safe_movie_detail, m, api_key) for m in raw_movies if m.get("id")]
        for fut in futs:
            enriched.append(fut.result())

    q_low = (query or "").strip().lower()
    if q_low:
        enriched = [
            item
            for item in enriched
            if q_low in (item.get("titolo_it") or "").lower()
            or q_low in (item.get("titolo_orig") or "").lower()
            or q_low in (item.get("regista") or "").lower()
            or q_low in (item.get("cast") or "").lower()
            or q_low in (item.get("recensione") or "").lower()
        ]

    if not enriched:
        return {"groups": []}

    return {
        "groups": [
            {
                "field": "discover",
                "label": "Risultati (TMDB)",
                "color": "#2563eb",
                "items": enriched,
            }
        ]
    }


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
    has_filters = any(
        str(flt.get(k) or "").strip()
        for k in ("year_min", "year_max", "genre", "country", "vote_min", "person", "dur_min", "dur_max")
    )

    q = (query or "").strip()
    if not q and not has_filters:
        return {"groups": []}

    try:
        if not q and has_filters:
            return _discover_tmdb("", key, flt)
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_movies = pool.submit(_tmdb_get, "/search/movie", key, {"query": q, "include_adult": "false"})
            f_people = pool.submit(_tmdb_get, "/search/person", key, {"query": q, "include_adult": "false"})
            movie_res = f_movies.result()
            person_res = f_people.result()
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

    raw_movies = (movie_res.get("results") or [])[:15]
    raw_people = (person_res.get("results") or [])[:3]

    person_movie_stubs: list[dict[str, Any]] = []
    seen_person_mids: set[int] = set()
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
                for m in directed + acted:
                    mid = m.get("id")
                    if mid and mid not in seen_person_mids:
                        seen_person_mids.add(mid)
                        person_movie_stubs.append(m)

        person_movie_stubs.sort(
            key=lambda m: (float(m.get("popularity") or 0), int(m.get("vote_count") or 0)),
            reverse=True,
        )
        person_movie_stubs = person_movie_stubs[:15]

    # Enrich all unique stubs in parallel to include runtime, director, cast, and overview
    all_stubs_by_id: dict[int, dict[str, Any]] = {}
    for m in raw_movies + person_movie_stubs:
        mid = m.get("id")
        if mid and mid not in all_stubs_by_id:
            all_stubs_by_id[int(mid)] = m

    enriched_by_id: dict[int, dict[str, Any]] = {}
    if all_stubs_by_id:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = {mid: pool.submit(_safe_movie_detail, stub, key) for mid, stub in all_stubs_by_id.items()}
            for mid, fut in futs.items():
                enriched_by_id[mid] = fut.result()

    movie_items = [enriched_by_id[int(m["id"])] for m in raw_movies if m.get("id") and int(m["id"]) in enriched_by_id]
    person_items = [
        enriched_by_id[int(m["id"])]
        for m in person_movie_stubs
        if m.get("id") and int(m["id"]) in enriched_by_id
    ]

    if has_filters:
        movie_items = [it for it in movie_items if _matches_tmdb_filters(it, flt)]
        person_items = [it for it in person_items if _matches_tmdb_filters(it, flt)]

    groups: list[dict[str, Any]] = []
    if movie_items:
        groups.append({
            "field": "titolo_it",
            "label": "Trovato nel titolo (TMDB)",
            "color": "#2563eb",
            "items": movie_items,
        })
    if person_items:
        groups.append({
            "field": "regista",
            "label": "Trovato nel regista / cast (TMDB)",
            "color": "#7c3aed",
            "items": person_items,
        })

    return {"groups": groups}


def gather_tmdb_context_for_ai(
    query: str,
    api_key: str,
    *,
    tmdb_film: dict[str, Any] | None = None,
    active_source: str = "local",
    local_found_count: int = 0,
) -> dict[str, Any]:
    """Gather live TMDB context for AI chat when active or needed."""
    key = (api_key or "").strip()
    if not key:
        if tmdb_film:
            return {"queried": False, "missing_key": True, "items": [tmdb_film], "note": "API Key TMDB non configurata nelle Impostazioni."}
        return {
            "queried": False,
            "missing_key": True,
            "items": [],
            "note": "API Key TMDB non configurata nelle Impostazioni: impossibile interrogare TMDB in tempo reale.",
        }

    # Query TMDB when user is on TMDB source, local DB had 0 results, or a TMDB card is open,
    # or query asks for recent/external details (e.g. years > 2010, vote, cast, genres).
    asks_external = bool(
        active_source == "tmdb"
        or tmdb_film is not None
        or local_found_count == 0
    )
    if not asks_external:
        # Still check if query mentions a year > 2010 or TMDB/voto/generi/recent
        import re as _re

        if _re.search(r"\b(201[1-9]|202[0-9]|tmdb|voto|gener[ei]|sinossi|attual|recent)\b", query or "", _re.IGNORECASE):
            asks_external = True

    if not asks_external:
        return {"queried": False, "missing_key": False, "items": [], "note": ""}

    items: list[dict[str, Any]] = []
    if tmdb_film:
        items.append(tmdb_film)

    q = (query or "").strip()
    if q and not tmdb_film:
        res = search_tmdb(q, key)
        if res.get("missing_key"):
            return {"queried": False, "missing_key": True, "items": [], "note": res.get("error", "")}
        if res.get("error"):
            return {"queried": True, "offline": True, "items": [], "note": res.get("error", "")}
        seen_ids: set[Any] = set()
        for g in res.get("groups") or []:
            for it in g.get("items") or []:
                mid = it.get("id")
                if mid not in seen_ids:
                    seen_ids.add(mid)
                    items.append(it)
                if len(items) >= 6:
                    break
            if len(items) >= 6:
                break

    return {"queried": True, "missing_key": False, "items": items, "note": ""}

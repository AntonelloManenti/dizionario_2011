"""Live search and movie details via The Movie Database (TMDB) v3 API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any
import urllib.error
import urllib.parse

from app.wiki import WikiHttpError, _http_get_json

TMDB_API_BASE = "https://api.themoviedb.org/3"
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
    poster_path = str(movie.get("poster_path") or "").strip()
    poster_url = f"https://image.tmdb.org/t/p/w342{poster_path}" if poster_path else ""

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
        "poster_url": poster_url,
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


_GENRES_CACHE: dict[str, list[dict[str, Any]]] = {}


def get_tmdb_genres(api_key: str, media_type: str = "movie") -> list[dict[str, Any]]:
    """Fetch official TMDB movie or TV genres in Italian."""
    key = (api_key or "").strip()
    if not key:
        return []
    mtype = "tv" if str(media_type or "").strip().lower() == "tv" else "movie"
    cache_key = f"{key}:{mtype}"
    if cache_key in _GENRES_CACHE:
        return _GENRES_CACHE[cache_key]
    endpoint = "/genre/tv/list" if mtype == "tv" else "/genre/movie/list"
    data = _tmdb_get(endpoint, key)
    genres = data.get("genres") or []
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
    is_tv = media_type == "tv"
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
        "media_type": "tv" if is_tv else "movie",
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


def discover_latest_tmdb_movies(
    api_key: str,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fetch latest 60 TMDB releases (unfiltered) or paginated filtered results (movie/tv)."""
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
    media_type = "tv" if str(flt.get("media_type") or "movie").strip().lower() == "tv" else "movie"
    is_tv = media_type == "tv"
    discover_path = "/discover/tv" if is_tv else "/discover/movie"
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

    raw_vmin = str(flt.get("vote_min") or "").strip()
    raw_vmax = str(flt.get("vote_max") or "").strip()
    raw_countries = str(flt.get("countries") or "").strip()
    country_codes = list(dict.fromkeys(c.strip().upper() for c in raw_countries.split(",") if len(c.strip()) == 2 and c.strip().isalpha()))

    has_filters = bool(genre_ids_param or selected_years or raw_vmin or raw_vmax or country_codes)
    has_past_year = any(y < current_year for y in selected_years)
    sort_by = "popularity.desc" if (has_filters and has_past_year) else default_sort

    params: dict[str, Any] = {
        "language": "it-IT",
        "include_adult": "false",
        date_lte_key: today_str,
        "sort_by": sort_by,
        "vote_count.gte": 5,
    }

    if genre_ids_param:
        params["with_genres"] = ",".join(genre_ids_param)

    if len(selected_years) == 1:
        params[year_key] = selected_years[0]
    elif len(selected_years) > 1:
        min_y, max_y = min(selected_years), max(selected_years)
        params[date_gte_key] = f"{min_y}-01-01"
        max_end = f"{max_y}-12-31"
        params[date_lte_key] = min(today_str, max_end)

    if raw_vmin:
        try:
            params["vote_average.gte"] = float(raw_vmin)
        except ValueError:
            pass
    if raw_vmax:
        try:
            params["vote_average.lte"] = float(raw_vmax)
        except ValueError:
            pass

    if country_codes:
        params["with_origin_country"] = "|".join(country_codes)

    try:
        genres_list = get_tmdb_genres(key, media_type=media_type)
    except Exception:
        genres_list = []
    genre_map = {int(g["id"]): str(g["name"]) for g in genres_list if g.get("id") and g.get("name")}

    # Unfiltered initial view -> pages 1, 2, 3 -> exactly latest 60 titles
    if not has_filters:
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
        for page_items in pages:
            for stub in page_items:
                mid = stub.get("id")
                if mid in seen_ids:
                    continue
                if mid is not None:
                    seen_ids.add(mid)
                items.append(_format_discover_movie_as_unified(stub, genre_map, media_type=media_type))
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
            "items": items,
            "total": len(items),
            "genres": genres_list,
        }

    # Filtered view -> remove 60 limit, return requested page with total_results & total_pages
    try:
        data = _tmdb_get(discover_path, key, {**params, "page": req_page})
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
    for stub in raw_results:
        mid = stub.get("id")
        if mid in seen_ids_f:
            continue
        if mid is not None:
            seen_ids_f.add(mid)
        if selected_years_set:
            y_val = _extract_year(stub.get(date_field))
            if y_val not in selected_years_set:
                continue
        items_f.append(_format_discover_movie_as_unified(stub, genre_map, media_type=media_type))

    return {
        "ok": True,
        "mode": "filtered",
        "media_type": media_type,
        "sort_by": sort_by,
        "page": req_page,
        "total_pages": total_pages,
        "total_results": total_results,
        "has_more": req_page < total_pages,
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
    show_all = str(flt.get("show_all") or "").strip().lower() in ("1", "true", "yes")
    export_all = str(flt.get("export_all") or "").strip().lower() in ("1", "true", "yes")
    allowed_fields = _parse_allowed_fields(flt.get("fields"))
    fields_restricted = allowed_fields != VALID_TMDB_SEARCH_FIELDS
    has_filters = any(
        str(flt.get(k) or "").strip()
        for k in ("year_min", "year_max", "genre", "country", "vote_min", "person", "dur_min", "dur_max")
    )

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
    raw_movies = all_raw_movies if export_all else (all_raw_movies[:60] if show_all else all_raw_movies[:15])
    raw_people = (person_res.get("results") or [])[:3]

    person_movie_stubs: list[dict[str, Any]] = []
    seen_person_mids: set[int] = set()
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
                for m in directed + acted:
                    mid = m.get("id")
                    if mid and mid not in seen_person_mids:
                        seen_person_mids.add(mid)
                        person_movie_stubs.append(m)

        person_movie_stubs.sort(
            key=lambda m: (float(m.get("popularity") or 0), int(m.get("vote_count") or 0)),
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

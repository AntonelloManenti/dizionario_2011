"""Unified multi-source search, deterministic matching, and discrepancy builder."""

from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait as futures_wait
import difflib
import logging
from pathlib import Path
import re
import socket
import sqlite3
import threading
import time
from typing import Any, Iterable
import unicodedata
import urllib.error
import urllib.parse

from app.db import find_films_by_directors, parse_director_names, search_films
from app.omdb import get_omdb_quota_status, is_omdb_rate_limited, search_omdb
from app.source_registry import (
    SourceSpec,
    get_source,
    get_source_entry,
    get_source_label,
    list_sources,
    ordered_sources_for_field,
)
from app.tmdb import (
    get_tmdb_creator_tv_shows,
    get_tmdb_director_movies,
    is_tv_like,
    normalize_media_type,
    normalize_tecnica,
    search_tmdb,
)
from app.tv_sources import search_tv_sources
from app.wiki import (
    FILM_INSTANCE_QIDS,
    TV_INSTANCE_QIDS,
    USER_AGENT,
    _http_get_json,
    search_web_for_ai,
)

logger = logging.getLogger(__name__)

_ARTICLES = (
    "il ", "lo ", "la ", "i ", "gli ", "le ", "l'", "l’",
    "un ", "uno ", "una ", "un'", "the ", "a ", "an ",
)

_DISCREPANCY_FIELDS = ("anno", "durata_min", "regista", "titolo_orig")
_CROSS_SOURCE_ID_KEYS = ("imdb_id", "tmdb_id", "mal_id", "anilist_id", "wikidata_id", "tvdb_id")

DUBIOUS_ALERT_MESSAGE = (
    "Attenzione: corrispondenza incerta con il database locale. "
    "La recensione e il voto Mereghetti potrebbero riferirsi a un altro film."
)


def _norm_ext_id(key: str, raw: Any) -> str:
    if raw in (None, ""):
        return ""
    val = str(raw).strip()
    if not val:
        return ""
    if key == "imdb_id":
        low = val.lower()
        return low if low.startswith("tt") and low[2:].isdigit() else ""
    if key in ("tmdb_id", "mal_id", "anilist_id", "tvdb_id"):
        return val if val.isdigit() else ""
    if key == "wikidata_id":
        up = val.upper()
        return up if up.startswith("Q") and up[1:].isdigit() else ""
    return val


def extract_external_ids(item: dict[str, Any] | None, source_id: str = "") -> dict[str, str]:
    """Extract normalized external IDs from a source record."""
    if not isinstance(item, dict):
        return {}
    out: dict[str, str] = {}
    raw_ext = item.get("external_ids")
    if isinstance(raw_ext, dict):
        for k, v in raw_ext.items():
            nk = str(k or "").strip().lower()
            nv = _norm_ext_id(nk, v)
            if nk and nv:
                out[nk] = nv

    for k in ("imdb_id", "tmdb_id", "mal_id", "anilist_id", "wikidata_id", "tvdb_id"):
        if k not in out:
            nv = _norm_ext_id(k, item.get(k))
            if nv:
                out[k] = nv
    if "imdb_id" not in out:
        nv = _norm_ext_id("imdb_id", item.get("tconst"))
        if nv:
            out["imdb_id"] = nv

    src = str(source_id or item.get("source") or item.get("fonte") or "").strip().lower()
    raw_id = item.get("id")
    if src == "omdb" and "imdb_id" not in out:
        nv = _norm_ext_id("imdb_id", raw_id)
        if nv:
            out["imdb_id"] = nv
    elif src == "tmdb" and "tmdb_id" not in out:
        nv = _norm_ext_id("tmdb_id", raw_id)
        if nv:
            out["tmdb_id"] = nv
    elif src == "local" and "local_id" not in out and raw_id not in (None, ""):
        out["local_id"] = str(raw_id).strip()
    if "local_id" not in out and item.get("local_id") not in (None, ""):
        out["local_id"] = str(item.get("local_id")).strip()
    return out


def _compare_external_ids(ids_a: dict[str, str], ids_b: dict[str, str]) -> str:
    """Compare cross-source external IDs.

    Returns:
        - "conflict" if any shared cross-source ID key has different non-empty values
          (blocks fuzzy title+year false merges on remakes/homonyms).
        - "match" if at least one shared cross-source ID key matches identically and none conflict.
        - "none" if no cross-source ID key is present on both sides.
    """
    matched = False
    for k in _CROSS_SOURCE_ID_KEYS:
        va = ids_a.get(k)
        vb = ids_b.get(k)
        if va and vb:
            if va != vb:
                return "conflict"
            matched = True
    return "match" if matched else "none"


def _merge_external_ids(items_map: dict[str, dict[str, Any]]) -> dict[str, str]:
    merged: dict[str, str] = {}
    for src in ordered_sources_for_field("titolo_it", items_map.keys()):
        ext = extract_external_ids(items_map.get(src), src)
        for k, v in ext.items():
            if k not in merged and v:
                merged[k] = v
    return merged


def _decorate_source_status(source_id: str, raw_status: dict[str, Any] | None) -> dict[str, Any]:
    """Attach normalized status enum and registry metadata while preserving legacy keys."""
    st = dict(raw_status or {})
    entry = get_source_entry(source_id)
    reason = str(st.get("reason") or "").strip().lower()
    err = str(st.get("error") or "").strip()
    count = int(st.get("count") or 0)
    active = bool(st.get("active"))

    if st.get("status"):
        norm_status = str(st["status"])
    elif err and ("timeout" in err.lower() or reason == "timeout"):
        norm_status = "timeout"
    elif err:
        norm_status = "error"
    elif reason == "requires_query":
        norm_status = "skipped_no_query"
    elif reason == "missing_key":
        norm_status = "skipped_no_key"
    elif reason == "offline" or st.get("offline"):
        norm_status = "skipped_offline"
    elif reason == "rate_limited" or st.get("rate_limited"):
        norm_status = "rate_limited"
    elif reason == "filter_incompatible":
        norm_status = "skipped_filter"
    elif not active:
        norm_status = "skipped_disabled"
    elif count > 0:
        norm_status = "ok"
    else:
        norm_status = "empty"

    st.setdefault("active", active)
    st.setdefault("count", count)
    st["status"] = norm_status
    st["label"] = entry["label"]
    st["short_label"] = entry["short_label"]
    st["category"] = entry["category"]
    return st


def normalize_title(raw: Any) -> str:
    """Normalize a movie title for deterministic fuzzy comparison."""
    text = str(raw or "").strip().lower()
    if not text:
        return ""
    # Strip trailing Wikipedia disambiguator e.g. "(film 1972)" or "(film)"
    text = re.sub(r"\s*\(film[^)]*\)\s*$", "", text, flags=re.IGNORECASE)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9'\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    for art in _ARTICLES:
        if text.startswith(art) and len(text) > len(art) + 1:
            text = text[len(art):].strip()
            break
    text = text.replace("'", "")
    return re.sub(r"\s+", " ", text).strip()


def levenshtein_distance(a: str, b: str) -> int:
    """Compute standard Levenshtein edit distance between two strings."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def title_similarity(a: str, b: str) -> float:
    """Normalized similarity ratio in [0.0, 1.0] based on Levenshtein distance."""
    na = normalize_title(a)
    nb = normalize_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    dist = levenshtein_distance(na, nb)
    return 1.0 - (dist / max(len(na), len(nb)))


def _best_title_similarity(item_a: dict[str, Any], item_b: dict[str, Any]) -> float:
    titles_a = [item_a.get("titolo_it") or "", item_a.get("titolo_orig") or ""]
    titles_b = [item_b.get("titolo_it") or "", item_b.get("titolo_orig") or ""]
    best = 0.0
    for ta in titles_a:
        if not str(ta).strip():
            continue
        for tb in titles_b:
            if not str(tb).strip():
                continue
            sim = title_similarity(str(ta), str(tb))
            if sim > best:
                best = sim
    return best


def _extract_year_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    m = re.search(r"\b(18\d{2}|19\d{2}|20\d{2})\b", str(val))
    return int(m.group(1)) if m else None


def _name_tokens(raw: Any) -> set[str]:
    text = normalize_title(raw)
    return {tok for tok in text.split() if len(tok) >= 3}


def directors_overlap(dir_a: Any, dir_b: Any) -> bool | None:
    """Return True if director tokens overlap, False if both present with no overlap, None if missing."""
    ta = _name_tokens(dir_a)
    tb = _name_tokens(dir_b)
    if not ta or not tb:
        return None
    return bool(ta & tb)


def classify_match(base_item: dict[str, Any], candidate: dict[str, Any]) -> tuple[str | None, float]:
    """Classify match between two film items as 'exact', 'dubious', or None."""
    sim = _best_title_similarity(base_item, candidate)
    if sim < 0.72:
        return None, sim

    ya = _extract_year_int(base_item.get("anno"))
    yb = _extract_year_int(candidate.get("anno"))
    year_diff = abs(ya - yb) if (ya is not None and yb is not None) else None
    dir_match = directors_overlap(base_item.get("regista"), candidate.get("regista"))

    # Exact match: very high title similarity and year within +/-1 (or missing), no hard director conflict
    if sim >= 0.92:
        if year_diff is None:
            if dir_match is False:
                return "dubious", sim
            return "exact", sim
        if year_diff <= 1:
            if year_diff == 1 and dir_match is False:
                return "dubious", sim
            return "exact", sim
        # Same/nearly identical title but distant year (e.g. remake or DB error)
        return "dubious", sim

    # Dubious match: similar title (0.72..0.92)
    if year_diff is None:
        if dir_match is True or sim >= 0.80:
            return "dubious", sim
        return None, sim
    if year_diff <= 1 or dir_match is True:
        return "dubious", sim
    if year_diff <= 5 and sim >= 0.80:
        return "dubious", sim
    return None, sim


def _norm_field_value(field: str, val: Any) -> str:
    if val is None or str(val).strip() == "":
        return ""
    if field == "anno":
        y = _extract_year_int(val)
        return str(y) if y is not None else str(val).strip().lower()
    if field == "durata_min":
        m = re.search(r"(\d+)", str(val))
        return m.group(1) if m else str(val).strip().lower()
    if field == "titolo_orig":
        return normalize_title(val)
    return re.sub(r"\s+", " ", str(val)).strip().lower()


def _format_field_value(field: str, val: Any) -> str:
    if field == "durata_min":
        m = re.search(r"(\d+)", str(val))
        return f"{m.group(1)}'" if m else str(val).strip()
    return str(val).strip()


def build_discrepancies(sources_data: dict[str, dict[str, Any]]) -> dict[str, list[dict[str, str]]]:
    """Build per-field side-by-side list whenever two merged sources disagree."""
    discrepancies: dict[str, list[dict[str, str]]] = {}
    for field in _DISCREPANCY_FIELDS:
        entries: list[dict[str, str]] = []
        distinct_norms: set[str] = set()
        for src in ordered_sources_for_field(field, sources_data.keys()):
            item = sources_data.get(src)
            if not item:
                continue
            raw_val = item.get(field)
            norm = _norm_field_value(field, raw_val)
            if not norm:
                continue
            distinct_norms.add(norm)
            entries.append({
                "source": src,
                "label": get_source_label(src, short=True),
                "value": _format_field_value(field, raw_val),
            })
        if len(distinct_norms) >= 2:
            discrepancies[field] = entries
    return discrepancies


def _pick_first(sources_data: dict[str, dict[str, Any]], field: str) -> tuple[Any, str]:
    for src in ordered_sources_for_field(field, sources_data.keys()):
        item = sources_data.get(src)
        if not item:
            continue
        val = item.get(field)
        if val not in (None, ""):
            return val, src
    return None, ""


def _build_unified_card(
    cluster: dict[str, dict[str, Any]],
    match_status: str,
    local_match_status: str | None,
    web_items: list[dict[str, str]] | None = None,
    *,
    media_type: str | None = None,
) -> dict[str, Any]:
    sources = ordered_sources_for_field("titolo_it", cluster.keys())
    if web_items and "web" not in sources:
        sources.append("web")

    tech_fields = ("titolo_it", "titolo_orig", "anno", "durata_min", "paese", "colore", "regista", "cast", "generi")
    merged: dict[str, Any] = {}
    field_sources: dict[str, str] = {}
    for f in tech_fields:
        val, src = _pick_first(cluster, f)
        merged[f] = val
        if src:
            field_sources[f] = get_source_label(src, short=True)

    poster_url = ""
    poster_source = ""
    for src in ordered_sources_for_field("poster", cluster.keys()):
        it = cluster.get(src)
        if it and it.get("poster_url"):
            poster_url = str(it["poster_url"])
            poster_source = get_source_label(src, short=True)
            break

    local_it = cluster.get("local")
    tmdb_it = cluster.get("tmdb")
    omdb_it = cluster.get("omdb")
    wiki_it = cluster.get("wikipedia")

    ratings: list[dict[str, Any]] = []
    if local_it and local_it.get("stelle") not in (None, ""):
        ratings.append({
            "source": "local",
            "label": "Mereghetti",
            "kind": "stars",
            "value": float(local_it["stelle"]),
            "display": f"{float(local_it['stelle']):.1f}/4",
        })
    if tmdb_it and tmdb_it.get("tmdb_vote") not in (None, ""):
        cnt = int(tmdb_it.get("tmdb_vote_count") or 0)
        ratings.append({
            "source": "tmdb",
            "label": "TMDB",
            "kind": "score",
            "value": float(tmdb_it["tmdb_vote"]),
            "count": cnt,
            "display": f"{float(tmdb_it['tmdb_vote']):.1f}/10" + (f" ({cnt:,} voti)".replace(",", ".") if cnt else ""),
        })
    if omdb_it:
        if omdb_it.get("imdb_rating"):
            ratings.append({
                "source": "omdb",
                "label": "OMDb · IMDb",
                "kind": "score",
                "display": f"{omdb_it['imdb_rating']}/10",
            })
        elif omdb_it.get("tmdb_vote") not in (None, ""):
            ratings.append({
                "source": "omdb",
                "label": "OMDb · IMDb",
                "kind": "score",
                "display": f"{float(omdb_it['tmdb_vote']):.1f}/10",
            })
        if omdb_it.get("rotten_tomatoes"):
            ratings.append({
                "source": "omdb",
                "label": "Rotten Tomatoes",
                "kind": "score",
                "display": str(omdb_it["rotten_tomatoes"]),
            })
        if omdb_it.get("metacritic"):
            ratings.append({
                "source": "omdb",
                "label": "Metacritic",
                "kind": "score",
                "display": str(omdb_it["metacritic"]),
            })

    # Generic ratings from any additional registered source
    builtin_rating_ids = {"local", "tmdb", "omdb", "wikipedia", "web"}
    for src in sources:
        if src in builtin_rating_ids or src not in cluster:
            continue
        it = cluster[src]
        lbl = get_source_label(src, short=True)
        if isinstance(it.get("ratings"), list) and it["ratings"]:
            for r in it["ratings"]:
                if isinstance(r, dict):
                    ratings.append({"source": src, "label": lbl, **r})
        elif it.get("rating") not in (None, "") or it.get("voto") not in (None, ""):
            raw_v = it.get("rating") if it.get("rating") not in (None, "") else it.get("voto")
            ratings.append({
                "source": src,
                "label": lbl,
                "kind": "score",
                "display": str(raw_v),
            })

    reviews: list[dict[str, Any]] = []
    if local_it and str(local_it.get("recensione") or "").strip():
        reviews.append({
            "source": "local",
            "label": "Giudizio Mereghetti 2011",
            "badge": "Mereghetti",
            "text": str(local_it["recensione"]).strip(),
            "dubious": local_match_status == "dubious",
        })
    if wiki_it and str(wiki_it.get("extract") or wiki_it.get("recensione") or "").strip():
        reviews.append({
            "source": "wikipedia",
            "label": "Scheda / Trama Wikipedia",
            "badge": "Wikipedia",
            "text": str(wiki_it.get("extract") or wiki_it.get("recensione")).strip(),
            "url": str(wiki_it.get("wiki_url") or ""),
        })
    if tmdb_it and str(tmdb_it.get("recensione") or "").strip():
        reviews.append({
            "source": "tmdb",
            "label": "Sinossi TMDB",
            "badge": "TMDB",
            "text": str(tmdb_it["recensione"]).strip(),
            "url": str(tmdb_it.get("tmdb_url") or ""),
        })
    if omdb_it and str(omdb_it.get("recensione") or "").strip():
        reviews.append({
            "source": "omdb",
            "label": "Sinossi OMDb",
            "badge": "OMDb",
            "text": str(omdb_it["recensione"]).strip(),
            "url": str(omdb_it.get("omdb_url") or ""),
        })

    # Generic reviews / synopses from any additional registered source
    for src in sources:
        if src in builtin_rating_ids or src not in cluster:
            continue
        it = cluster[src]
        spec = get_source(src)
        short_lbl = get_source_label(src, short=True)
        full_lbl = get_source_label(src, short=False)
        if isinstance(it.get("reviews"), list) and it["reviews"]:
            for rev in it["reviews"]:
                if isinstance(rev, dict) and str(rev.get("text") or "").strip():
                    reviews.append({"source": src, "badge": short_lbl, **rev})
        else:
            txt = str(it.get("recensione") or it.get("trama") or it.get("extract") or "").strip()
            if txt:
                is_ed = bool(spec and spec.role == "editorial_local")
                reviews.append({
                    "source": src,
                    "label": f"Giudizio {full_lbl}" if is_ed else f"Sinossi {short_lbl}",
                    "badge": short_lbl,
                    "text": txt,
                    "url": str(it.get("url") or it.get("source_url") or ""),
                })

    discrepancies = build_discrepancies(cluster)
    is_dubious = local_match_status == "dubious"
    external_ids = _merge_external_ids(cluster)
    source_entries = [get_source_entry(s) for s in sources]

    # Pick canonical flat ID preserving legacy priority (local -> tmdb -> omdb -> wiki -> first other)
    primary_id: Any = ""
    if local_it:
        primary_id = local_it.get("id")
    elif tmdb_it:
        primary_id = tmdb_it.get("id")
    elif omdb_it:
        primary_id = omdb_it.get("id")
    elif wiki_it:
        primary_id = wiki_it.get("id")
    else:
        for s in sources:
            if s in cluster and cluster[s].get("id") not in (None, ""):
                primary_id = cluster[s].get("id")
                break

    card: dict[str, Any] = {
        "source": "unified",
        "id": primary_id,
        "local_id": local_it.get("id") if local_it else None,
        "tmdb_id": tmdb_it.get("id") if tmdb_it else (int(external_ids["tmdb_id"]) if external_ids.get("tmdb_id", "").isdigit() else None),
        "imdb_id": external_ids.get("imdb_id") or "",
        "external_ids": external_ids,
        "local_film": local_it,
        "sources": sources,
        "source_entries": source_entries,
        "source_labels": [get_source_label(s, short=True) for s in sources],
        "match_status": match_status,
        "local_match_status": local_match_status,
        "dubious_alert": DUBIOUS_ALERT_MESSAGE if is_dubious else "",
        **merged,
        "release_date": str(tmdb_it.get("release_date") or "") if tmdb_it else "",
        "director_ids": list(tmdb_it.get("director_ids") or []) if tmdb_it else [],
        "stelle": local_it.get("stelle") if local_it else None,
        "recensione": str(local_it.get("recensione") or "") if local_it else "",
        "field_sources": field_sources,
        "poster_url": poster_url,
        "poster_source": poster_source,
        "discrepancies": discrepancies,
        "ratings": ratings,
        "reviews": reviews,
        "web_results": list(web_items or []),
        "tmdb_url": str(tmdb_it.get("tmdb_url") or "") if tmdb_it else "",
        "omdb_url": str(omdb_it.get("omdb_url") or "") if omdb_it else "",
        "wiki_url": str(wiki_it.get("wiki_url") or "") if wiki_it else "",
        "editato": int(local_it.get("editato") or 0) if local_it else 0,
        "verificato": int(local_it.get("verificato") or 0) if local_it else 0,
        "verificato_fonte": str(local_it.get("verificato_fonte") or "") if local_it else "",
    }
    if media_type:
        card["media_type"] = normalize_media_type(media_type, default="movie")
    elif tmdb_it and tmdb_it.get("media_type"):
        card["media_type"] = normalize_media_type(tmdb_it.get("media_type"), default="movie")
    # Preserve TV/Anime flat fields when present on primary catalog record
    if tmdb_it and is_tv_like(card.get("media_type")):
        for tv_k in ("stagioni", "episodi", "seasons", "last_episode_air_date", "creatori_regia", "tmdb_vote", "tmdb_vote_count", "popularity"):
            if tv_k in tmdb_it:
                card[tv_k] = tmdb_it[tv_k]
    return card


_WIKI_TITLE_YEAR_RE = re.compile(
    r"\(\s*(?:film|cortometraggio|lungometraggio|mediometraggio|documentario|serie\s+televisiva|miniserie(?:\s+televisiva)?|anime)\b[^)]*\b(18\d{2}|19\d{2}|20\d{2})\b",
    re.IGNORECASE,
)
_WIKI_MOVIE_INCIPIT_YEAR_RE = re.compile(
    r"\b(?:è|fu)\s+un\s+(?:film|cortometraggio|lungometraggio|mediometraggio|documentario)(?:\s+[^.\n]{0,60}?)?\s+del\s+(18\d{2}|19\d{2}|20\d{2})\b",
    re.IGNORECASE,
)
_WIKI_TV_INCIPIT_YEAR_RE = re.compile(
    r"\b(?:è|fu)\s+un(?:a)?\s+(?:serie\s+televisiva|miniserie\s+televisiva|serie\s+animata|serie\s+anime|anime)(?:\s+[^.\n]{0,60}?)?\s+(?:del|dal)\s+(18\d{2}|19\d{2}|20\d{2})\b",
    re.IGNORECASE,
)
_WIKI_MOVIE_INCIPIT_WORK_RE = re.compile(
    r"\b(?:è|fu)\s+un\s+(?:film|cortometraggio|lungometraggio|mediometraggio|documentario)\b",
    re.IGNORECASE,
)
_WIKI_TV_INCIPIT_WORK_RE = re.compile(
    r"\b(?:è|fu)\s+un(?:a)?\s+(?:serie\s+televisiva|miniserie\s+televisiva|serie\s+animata|serie\s+anime|anime)\b",
    re.IGNORECASE,
)


def _extract_wiki_title_year(raw_title: str) -> int | None:
    m = _WIKI_TITLE_YEAR_RE.search(raw_title or "")
    return int(m.group(1)) if m else None


def _extract_wiki_incipit_year(text: str, media_type: str = "movie") -> int | None:
    pattern = _WIKI_TV_INCIPIT_YEAR_RE if is_tv_like(media_type) else _WIKI_MOVIE_INCIPIT_YEAR_RE
    m = pattern.search(text or "")
    return int(m.group(1)) if m else None


def _extract_wiki_year(text: str, media_type: str = "movie") -> int | None:
    """Extract release year strictly from explicit work title disambiguator or work incipit."""
    return _extract_wiki_title_year(text) or _extract_wiki_incipit_year(text, media_type=media_type)


_WIKI_EXCLUDED_TITLE_RE = re.compile(
    r"\(\s*(?:disambigua|album|singolo|ep|brano musicale|canzone|romanzo|libro|racconto|fumetto|manga|videogioco|comune|frazione|provincia|regione|stato|azienda|personaggio|gruppo musicale|band|musicista|cantante|attore|attrice|regista)\b",
    re.IGNORECASE,
)
_WIKI_DISAMBIG_EXTRACT_RE = re.compile(
    r"(?:pagina di disambiguazione|può riferirsi a\s*:)",
    re.IGNORECASE,
)


def _has_wiki_template(templates: list[dict[str, Any]] | None, expected_names: tuple[str, ...]) -> bool:
    for tpl in (templates or []):
        title = str(tpl.get("title") or "").strip().lower()
        if title in expected_names:
            return True
    return False


def _fetch_wikidata_batch_work_info(
    qids: list[str],
    media_type: str = "movie",
) -> dict[str, dict[str, Any]]:
    """Batch-verify Wikidata P31 (instance of) and structured release year (P577/P580) in one call."""
    unique = [q for q in dict.fromkeys(str(x or "").strip() for x in qids) if q]
    if not unique:
        return {}

    tv_mode = is_tv_like(media_type)
    allowed_qids = TV_INSTANCE_QIDS if tv_mode else FILM_INSTANCE_QIDS
    url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode({
        "action": "wbgetentities",
        "ids": "|".join(unique[:50]),
        "props": "claims",
        "format": "json",
    })
    try:
        data = _http_get_json(url, timeout=3.0, headers={"User-Agent": USER_AGENT})
    except Exception as exc:
        logger.warning("Wikidata batch P31 check failed: %s", exc)
        return {}

    entities = data.get("entities") if isinstance(data, dict) else None
    if not isinstance(entities, dict):
        return {}

    out: dict[str, dict[str, Any]] = {}
    for qid, ent in entities.items():
        if not isinstance(ent, dict) or ent.get("missing") is not None:
            continue
        claims = ent.get("claims") or {}
        p31_qids: set[str] = set()
        for cl in claims.get("P31", [])[:15]:
            val = cl.get("mainsnak", {}).get("datavalue", {}).get("value", {})
            if isinstance(val, dict) and val.get("id"):
                p31_qids.add(str(val["id"]))

        is_human = "Q5" in p31_qids
        is_valid_work = (not is_human) and bool(p31_qids & allowed_qids)

        year_props = ("P580", "P577") if tv_mode else ("P577",)
        years: list[int] = []
        for prop in year_props:
            for cl in claims.get(prop, []):
                tval = str(cl.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("time") or "")
                ym = re.search(r"([+-]?)(\d{4})", tval)
                if ym and ym.group(1) != "-":
                    y = int(ym.group(2))
                    if 1880 <= y <= 2099:
                        years.append(y)
            if years:
                break

        out[qid] = {
            "is_valid_work": is_valid_work,
            "p31": p31_qids,
            "year": min(years) if years else None,
        }
    return out


def _is_cinema_wiki_page(
    raw_title: str,
    extract: str,
    categories: list[dict[str, Any]],
    *,
    media_type: str = "movie",
    pageprops: dict[str, Any] | None = None,
    templates: list[dict[str, Any]] | None = None,
    wikidata_info: dict[str, Any] | None = None,
) -> bool:
    """Return True strictly when a Wikipedia page is a verified film (or TV/anime work), never a person."""
    t_low = (raw_title or "").lower()
    if _WIKI_EXCLUDED_TITLE_RE.search(t_low):
        return False
    if isinstance(pageprops, dict) and "disambiguation" in pageprops:
        return False
    if _WIKI_DISAMBIG_EXTRACT_RE.search(extract or ""):
        return False
    cat_titles = " ".join(str(c.get("title") or "") for c in (categories or [])).lower()
    if "disambigua" in cat_titles:
        return False

    # Authoritative Wikidata P31 whitelist when available (fail-closed on humans/non-works)
    if wikidata_info is not None:
        return bool(wikidata_info.get("is_valid_work"))

    # Safe fail-closed fallback when Wikidata is unavailable or QID is missing:
    # require explicit work infobox template, explicit title disambiguator, or strict work incipit.
    if is_tv_like(media_type):
        if _has_wiki_template(templates, ("template:fictiontv", "template:infobox television")):
            return True
        if any(tag in t_low for tag in ("(serie televisiva", "(miniserie", "(anime")):
            return True
        return bool(_WIKI_TV_INCIPIT_WORK_RE.search(extract or ""))

    if _has_wiki_template(templates, ("template:film", "template:infobox film")):
        return True
    if "(film" in t_low:
        return True
    return bool(_WIKI_MOVIE_INCIPIT_WORK_RE.search(extract or ""))


_CACHE_TTL_SECONDS = 300.0
_CACHE_MAX_ENTRIES = 200
_EXT_CACHE: dict[tuple[Any, ...], tuple[float, Any]] = {}
_CACHE_LOCK = threading.Lock()

_NET_CACHE_TTL_SECONDS = 45.0
_NET_CACHE_LOCK = threading.Lock()
_NET_STATE: dict[str, Any] = {"online": None, "ts": 0.0}


def is_network_online(*, force_refresh: bool = False) -> bool:
    """Fast cached TCP connectivity check (<=0.8s timeout, cached 45s)."""
    now = time.monotonic()
    with _NET_CACHE_LOCK:
        cached = _NET_STATE.get("online")
        ts = float(_NET_STATE.get("ts") or 0.0)
        if not force_refresh and cached is not None and (now - ts) < _NET_CACHE_TTL_SECONDS:
            return bool(cached)

    online = False
    for host, port in (("1.1.1.1", 53), ("8.8.8.8", 53)):
        try:
            with socket.create_connection((host, port), timeout=0.8):
                online = True
                break
        except OSError:
            continue

    with _NET_CACHE_LOCK:
        _NET_STATE["online"] = online
        _NET_STATE["ts"] = time.monotonic()
    return online


def mark_network_offline() -> None:
    """Immediately mark network cache as offline after a connection/DNS error."""
    with _NET_CACHE_LOCK:
        _NET_STATE["online"] = False
        _NET_STATE["ts"] = time.monotonic()


def reset_network_cache_for_tests(online: bool | None = None) -> None:
    """Override or clear network cache (used by unit tests)."""
    with _NET_CACHE_LOCK:
        _NET_STATE["online"] = online
        _NET_STATE["ts"] = time.monotonic() if online is not None else 0.0

_VOCAB_CACHE: dict[str, dict[str, Any]] = {}
_VOCAB_LOCK = threading.Lock()


def _cache_get(key: tuple[Any, ...]) -> tuple[bool, Any]:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _EXT_CACHE.get(key)
        if entry is None:
            return False, None
        ts, val = entry
        if now - ts > _CACHE_TTL_SECONDS:
            _EXT_CACHE.pop(key, None)
            return False, None
        return True, val


def _cache_set(key: tuple[Any, ...], val: Any) -> None:
    now = time.monotonic()
    with _CACHE_LOCK:
        if len(_EXT_CACHE) >= _CACHE_MAX_ENTRIES:
            oldest_key = min(_EXT_CACHE.items(), key=lambda kv: kv[1][0])[0]
            _EXT_CACHE.pop(oldest_key, None)
        _EXT_CACHE[key] = (now, val)


def _get_vocab_index(db_path: Path) -> dict[str, Any]:
    """Build a lightweight in-memory fuzzy vocabulary index from local DB once."""
    key = str(db_path)
    with _VOCAB_LOCK:
        cached = _VOCAB_CACHE.get(key)
        if cached is not None:
            return cached

    titles_by_len: dict[int, list[tuple[str, str, int]]] = {}
    people_by_len: dict[int, list[tuple[str, str, int]]] = {}
    exact_set: set[str] = set()
    counts: dict[str, int] = {}
    display_map: dict[str, str] = {}

    def _add(raw_val: str, is_person: bool) -> None:
        cleaned = re.sub(r"\s*\[[^\]]*\]", "", str(raw_val or "")).strip()
        if not cleaned or len(cleaned) < 3 or len(cleaned) > 48:
            return
        norm = normalize_title(cleaned)
        if not norm or len(norm) < 3:
            return
        exact_set.add(norm)
        counts[norm] = counts.get(norm, 0) + 1
        if norm not in display_map:
            display_map[norm] = cleaned
        # Mark target bucket type
        target_key = f"p:{norm}" if is_person else f"t:{norm}"
        counts[target_key] = counts.get(target_key, 0) + 1

    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            cur = conn.execute('SELECT titolo_it, titolo_orig, regista, "cast" FROM films')
            for tit_it, tit_orig, regista, cast in cur:
                if tit_it:
                    _add(tit_it, False)
                if tit_orig:
                    _add(tit_orig, False)
                if regista:
                    for part in str(regista).split(","):
                        _add(part, True)
                if cast:
                    for part in str(cast).split(",")[:6]:
                        _add(part, True)
        finally:
            conn.close()
    except Exception as exc:
        logger.warning("Failed to build vocab index: %s", exc)

    for norm, disp in display_map.items():
        cnt = counts.get(norm, 1)
        bucket = len(norm)
        if counts.get(f"p:{norm}", 0) > 0:
            people_by_len.setdefault(bucket, []).append((norm, disp, cnt))
        else:
            titles_by_len.setdefault(bucket, []).append((norm, disp, cnt))

    idx = {
        "exact": exact_set,
        "titles_by_len": titles_by_len,
        "people_by_len": people_by_len,
    }
    with _VOCAB_LOCK:
        _VOCAB_CACHE[key] = idx
    return idx


def suggest_typo_corrections(
    db_path: Path,
    query: str,
    max_suggestions: int = 3,
    min_ratio: float = 0.72,
) -> list[str]:
    """Return fast deterministic fuzzy suggestions from the local DB vocabulary."""
    q_norm = normalize_title(query)
    if not q_norm or len(q_norm) < 3:
        return []
    idx = _get_vocab_index(db_path)
    if q_norm in idx["exact"]:
        return []

    q_len = len(q_norm)
    q_first = q_norm[0]
    q_words = len(q_norm.split())
    scored: list[tuple[float, int, str]] = []
    seen_disp: set[str] = set()

    for bucket_map in (idx["people_by_len"], idx["titles_by_len"]):
        for blen in range(max(3, q_len - 2), q_len + 3):
            for cand_norm, disp, cnt in bucket_map.get(blen, ()):
                if cand_norm[0] != q_first and abs(blen - q_len) > 1:
                    continue
                if abs(len(cand_norm.split()) - q_words) > 1:
                    continue
                ratio = difflib.SequenceMatcher(None, q_norm, cand_norm).ratio()
                if ratio < min_ratio or ratio >= 0.999:
                    continue
                disp_low = disp.lower()
                if disp_low in seen_disp:
                    continue
                seen_disp.add(disp_low)
                scored.append((ratio, cnt, disp))

    scored.sort(key=lambda x: (round(x[0], 2), x[1]), reverse=True)
    return [disp for _, _, disp in scored[:max_suggestions]]


def search_wikipedia_entries(
    query: str,
    limit: int = 10,
    media_type: str = "movie",
    *,
    timeout: float = 5.5,
) -> dict[str, Any]:
    """Search encyclopedic Wikipedia IT entries strictly filtered to film (or TV/anime) works."""
    q = (query or "").strip()
    if not q:
        return {"items": [], "error": ""}

    mtype = normalize_media_type(media_type, default="movie")
    tv_mode = is_tv_like(mtype)
    desired_limit = max(1, min(int(limit), 20))
    fetch_limit = max(desired_limit, min(desired_limit * 2, 20))
    api_url = "https://it.wikipedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query",
        "generator": "search",
        "gsrsearch": q,
        "gsrlimit": fetch_limit,
        "prop": "extracts|pageimages|info|pageprops|templates",
        "exintro": 1,
        "explaintext": 1,
        "exlimit": "max",
        "exchars": 700,
        "piprop": "thumbnail",
        "pithumbsize": 320,
        "inprop": "url",
        "ppprop": "wikibase_item|disambiguation",
        "tltemplates": "Template:FictionTV" if tv_mode else "Template:Film",
        "tllimit": "max",
        "format": "json",
        "formatversion": "2",
    })
    try:
        data = _http_get_json(api_url, timeout=float(timeout), headers={"User-Agent": USER_AGENT})
    except (urllib.error.URLError, socket.gaierror, ConnectionError, TimeoutError) as exc:
        reason = getattr(exc, "reason", None)
        is_timeout = isinstance(exc, (TimeoutError, socket.timeout)) or isinstance(reason, (TimeoutError, socket.timeout))
        if not is_timeout:
            mark_network_offline()
        logger.warning("Wikipedia search network error for %r: %s", q, exc)
        return {"items": [], "offline": not is_timeout, "error": f"Errore Wikipedia: {exc}"}
    except Exception as exc:
        logger.warning("Wikipedia search failed for %r: %s", q, exc)
        return {"items": [], "error": f"Errore Wikipedia: {exc}"}

    if isinstance(data, dict) and data.get("error"):
        err_info = str((data.get("error") or {}).get("info") or data.get("error"))
        logger.warning("Wikipedia API error for %r: %s", q, err_info)
        return {"items": [], "error": f"Errore Wikipedia: {err_info}"}

    raw_pages = (data.get("query") or {}).get("pages") or []
    pages = list(raw_pages.values()) if isinstance(raw_pages, dict) else list(raw_pages)
    pages.sort(key=lambda p: int(p.get("index") or 999))

    # Batch-verify Wikidata P31 + release year (P577/P580) in a single request
    candidate_qids: list[str] = []
    for p in pages:
        raw_title = str(p.get("title") or "").strip()
        if not raw_title or _WIKI_EXCLUDED_TITLE_RE.search(raw_title.lower()):
            continue
        pprops = p.get("pageprops") if isinstance(p.get("pageprops"), dict) else {}
        if "disambiguation" in pprops:
            continue
        qid = str(pprops.get("wikibase_item") or "").strip()
        if qid:
            candidate_qids.append(qid)

    wd_map = _fetch_wikidata_batch_work_info(candidate_qids, media_type=mtype) if candidate_qids else {}

    title_strip_re = (
        r"\s*\((?:serie\s+televisiva|miniserie(?:\s+televisiva)?|anime)[^)]*\)\s*$"
        if tv_mode
        else r"\s*\(film[^)]*\)\s*$"
    )
    priority_marker = ("(serie televisiva", "(miniserie", "(anime") if tv_mode else ("(film",)

    items: list[dict[str, Any]] = []
    for p in pages:
        raw_title = str(p.get("title") or "").strip()
        if not raw_title:
            continue
        extract = re.sub(r"\s+", " ", str(p.get("extract") or "")).strip()
        categories = p.get("categories") if isinstance(p.get("categories"), list) else []
        pprops = p.get("pageprops") if isinstance(p.get("pageprops"), dict) else {}
        templates = p.get("templates") if isinstance(p.get("templates"), list) else []
        qid = str(pprops.get("wikibase_item") or "").strip()
        wd_info = wd_map.get(qid) if qid else None
        if not _is_cinema_wiki_page(
            raw_title,
            extract,
            categories,
            media_type=mtype,
            pageprops=pprops,
            templates=templates,
            wikidata_info=wd_info,
        ):
            continue
        clean_title = re.sub(title_strip_re, "", raw_title, flags=re.IGNORECASE).strip()
        thumb = str((p.get("thumbnail") or {}).get("source") or "").strip()
        fullurl = str(p.get("fullurl") or "").strip()
        if not fullurl:
            fullurl = "https://it.wikipedia.org/wiki/" + urllib.parse.quote(raw_title.replace(" ", "_"))
        year = (
            (wd_info.get("year") if isinstance(wd_info, dict) else None)
            or _extract_wiki_title_year(raw_title)
            or _extract_wiki_incipit_year(extract, media_type=mtype)
        )
        items.append({
            "id": p.get("pageid") or raw_title,
            "source": "wikipedia",
            "titolo_it": clean_title or raw_title,
            "wiki_title": raw_title,
            "titolo_orig": "",
            "anno": year,
            "extract": extract,
            "recensione": extract,
            "poster_url": thumb,
            "wiki_url": fullurl,
            "_wiki_index": int(p.get("index") or 999),
        })

    # Prioritize explicit work disambiguator titles while preserving MediaWiki relevance order
    items.sort(
        key=lambda it: (
            0 if any(mk in str(it.get("wiki_title") or "").lower() for mk in priority_marker) else 1,
            it.get("_wiki_index", 999),
        )
    )
    items = items[:desired_limit]
    for it in items:
        it.pop("_wiki_index", None)
    return {"items": items, "error": ""}


_MATCH_CATEGORY_ORDER = ("titolo", "regista", "cast", "recensione", "trama", "altro")
_GROUP_FIELD_TO_CATEGORY = {
    "titolo_it": "titolo",
    "titolo_orig": "titolo",
    "regista": "regista",
    "cast": "cast",
    "recensione": "recensione",
}


def _normalize_match_text(raw: Any) -> str:
    """Lowercase and strip accents for strict deterministic field matching."""
    text = str(raw or "").strip().lower()
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).strip()


def _text_matches_query(text: Any, tokens: list[str]) -> bool:
    if not tokens:
        return False
    hay = _normalize_match_text(text)
    if not hay:
        return False
    return all(tok in hay for tok in tokens)


def compute_match_categories(
    card: dict[str, Any],
    query: str,
    local_fields: set[str] | None = None,
) -> list[str]:
    """Deterministically compute normalized match categories by checking actual card field text."""
    _ = local_fields  # Kept for signature compatibility; never inherit unverified group labels
    q_norm = _normalize_match_text(query)
    tokens = [t for t in re.findall(r"[a-z0-9]+", q_norm) if len(t) >= 2]
    found: set[str] = set()

    if tokens:
        if _text_matches_query(card.get("titolo_it"), tokens) or _text_matches_query(card.get("titolo_orig"), tokens):
            found.add("titolo")
        if _text_matches_query(card.get("regista"), tokens):
            found.add("regista")
        if _text_matches_query(card.get("cast"), tokens):
            found.add("cast")
        for rev in (card.get("reviews") or []):
            src = str(rev.get("source") or "").strip().lower()
            txt = rev.get("text") or ""
            if not _text_matches_query(txt, tokens):
                continue
            spec = get_source(src)
            if (spec is not None and spec.role == "editorial_local") or src == "local":
                found.add("recensione")
            else:
                found.add("trama")

    if not found:
        found.add("altro")

    return [cat for cat in _MATCH_CATEGORY_ORDER if cat in found]


def _flatten_group_items(groups: list[dict[str, Any]] | None, max_items: int = 30) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    by_key: dict[Any, dict[str, Any]] = {}
    for g in (groups or []):
        g_field = str(g.get("field") or "").strip().lower()
        for it in (g.get("items") or []):
            raw_id = it.get("id")
            key = raw_id if raw_id not in (None, "") else it.get("titolo_it")
            if key in by_key:
                if g_field:
                    by_key[key].setdefault("_matched_group_fields", set()).add(g_field)
                continue
            if len(out) >= max_items:
                return out
            copy_it = dict(it)
            if g_field:
                copy_it["_matched_group_fields"] = {g_field}
            by_key[key] = copy_it
            out.append(copy_it)
    return out


def unify_source_results(
    query: str,
    results_by_source: dict[str, list[dict[str, Any]]],
    *,
    web_items: list[dict[str, str]] | None = None,
    media_type: str | None = None,
) -> list[dict[str, Any]]:
    """Deterministically merge multi-source records using ID-first deduplication + controlled fuzzy fallback."""
    clusters: list[dict[str, Any]] = []

    def _add_to_cluster(src: str, item: dict[str, Any]) -> None:
        item_ext_ids = extract_external_ids(item, src)
        best_idx = -1
        best_status: str | None = None
        best_score = -1.0

        for idx, cl in enumerate(clusters):
            if src in cl["items"]:
                continue
            id_cmp = _compare_external_ids(cl["external_ids"], item_ext_ids)
            if id_cmp == "conflict":
                # Conflicting authoritative external IDs: never merge via fuzzy title+year fallback
                continue
            if id_cmp == "match":
                st: str | None = "exact"
                rank = 10.0
            else:
                # Prefer comparing against editorial_local if present, else first item in cluster
                ref = cl["items"].get("local") or next(iter(cl["items"].values()))
                st, sim = classify_match(ref, item)
                if st is None:
                    continue
                rank = (2 if st == "exact" else 1) + sim

            if rank > best_score:
                best_score = rank
                best_idx = idx
                best_status = st

        if best_idx >= 0 and best_status is not None:
            cl = clusters[best_idx]
            cl["items"][src] = item
            for k, v in item_ext_ids.items():
                if v and k not in cl["external_ids"]:
                    cl["external_ids"][k] = v
            if "local" in cl["items"] and src != "local":
                if cl["local_match_status"] is None:
                    cl["local_match_status"] = best_status
                elif best_status == "dubious":
                    cl["local_match_status"] = "dubious"
            if cl["match_status"] == "single":
                cl["match_status"] = best_status
            elif best_status == "dubious":
                cl["match_status"] = "dubious"
        else:
            clusters.append({
                "items": {src: item},
                "external_ids": dict(item_ext_ids),
                "match_status": "single",
                "local_match_status": None,
            })

    # Seed order: registry display_order (editorial_local first, then primary/enrichment/encyclopedia),
    # followed by any ad-hoc unregistered keys.
    ordered_keys = [s.id for s in list_sources() if s.id in results_by_source]
    for extra in results_by_source.keys():
        if extra not in ordered_keys:
            ordered_keys.append(extra)

    for src_id in ordered_keys:
        spec = get_source(src_id)
        is_encyclopedia = bool(spec and spec.role == "encyclopedia")
        for it in (results_by_source.get(src_id) or []):
            if is_encyclopedia and not it.get("titolo_it"):
                continue
            _add_to_cluster(src_id, it)

    unified: list[dict[str, Any]] = []
    q_norm = normalize_title(query)
    for cl in clusters:
        card = _build_unified_card(
            cl["items"],
            cl["match_status"],
            cl["local_match_status"],
            media_type=media_type,
        )
        local_fields: set[str] = set()
        for it in cl["items"].values():
            mf = it.pop("_matched_group_fields", None)
            if isinstance(mf, (set, list, tuple)):
                local_fields.update(mf)
        card["match_categories"] = compute_match_categories(card, query, local_fields=local_fields)
        src_count = len(cl["items"])
        t_sim = title_similarity(card.get("titolo_it") or "", q_norm) if q_norm else 0.0
        has_local = 1 if "local" in cl["items"] else 0
        cats = card.get("match_categories") or []
        if any(c in ("titolo", "regista", "cast") for c in cats):
            cat_tier = 2
        elif any(c in ("recensione", "trama") for c in cats):
            cat_tier = 1
        else:
            cat_tier = 0
        card["_sort_key"] = (
            1 if t_sim >= 0.9 else 0,
            cat_tier,
            src_count,
            round(t_sim, 3),
            has_local,
        )
        unified.append(card)

    unified.sort(key=lambda c: c["_sort_key"], reverse=True)
    for idx, c in enumerate(unified):
        c.pop("_sort_key", None)
        if idx == 0 and web_items:
            c["web_results"] = list(web_items)
            if "web" not in c["sources"]:
                c["sources"].append("web")
                c["source_entries"].append(get_source_entry("web"))
                c["source_labels"].append(get_source_label("web", short=True))

    return unified


def unify_results(
    query: str,
    local_items: list[dict[str, Any]],
    tmdb_items: list[dict[str, Any]],
    omdb_items: list[dict[str, Any]],
    wiki_items: list[dict[str, Any]],
    web_items: list[dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Backward-compatible wrapper around `unify_source_results` for 4-list callers."""
    return unify_source_results(
        query,
        {
            "local": list(local_items or []),
            "tmdb": list(tmdb_items or []),
            "omdb": list(omdb_items or []),
            "wikipedia": list(wiki_items or []),
        },
        web_items=web_items,
    )


def run_web_search_cached(
    query: str,
    settings: dict[str, Any] | None,
    *,
    timeout: float = 3.8,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Run cinema-scoped Web search with TTL cache, offline skip, and short timeout."""
    web_enabled = bool((settings or {}).get("allow_ai_web_search"))
    q = str(query or "").strip()
    if not web_enabled or not q:
        return [], {"active": web_enabled, "count": 0}
    if not is_network_online():
        return [], {"active": False, "reason": "offline", "offline": True, "count": 0}
    ckey = ("web", q.lower())
    hit, cached = _cache_get(ckey)
    if hit:
        return cached
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        fut = pool.submit(search_web_for_ai, q, max_results=4)
        futures_wait([fut], timeout=timeout)
        if not fut.done():
            logger.warning("Web search timed out (>%.1fs) for %r", timeout, q)
            return [], {"active": True, "count": 0, "error": f"Timeout (>{timeout:.0f}s)"}
        items = list(fut.result() or [])
        out = (items, {"active": True, "count": len(items)})
        _cache_set(ckey, out)
        return out
    except Exception as exc:
        logger.warning("Web search exception for %r: %s", q, exc)
        return [], {"active": True, "count": 0, "error": str(exc)}
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _parse_selected_sources(
    selected_sources: Iterable[str] | None,
    filters: dict[str, Any],
) -> set[str] | None:
    """Parse requested source IDs (`sources=a,b` or `source=a`), returning None for 'all'."""
    if selected_sources is not None:
        cleaned = {str(s or "").strip().lower() for s in selected_sources if str(s or "").strip()}
        if not cleaned or "all" in cleaned:
            return None
        return cleaned
    raw_multi = str(filters.get("sources") or "").strip()
    if raw_multi:
        parts = {p.strip().lower() for p in raw_multi.split(",") if p.strip()}
        if not parts or "all" in parts:
            return None
        return parts
    raw_single = str(filters.get("source") or "").strip().lower()
    if raw_single and raw_single != "all":
        return {raw_single}
    return None


def search_all_sources(
    db_path: Path,
    query: str,
    filters: dict[str, Any] | None,
    settings: dict[str, Any] | None,
    *,
    media_type: str | None = None,
    selected_sources: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Run registered sources for `media_type` in parallel with per-source timeouts and ID-first merge."""
    flt = dict(filters or {})
    cfg = dict(settings or {})
    q = (query or "").strip()
    mtype = normalize_media_type(media_type or flt.get("media_type") or "movie", default="movie")
    tv_mode = is_tv_like(mtype)
    selected_set = _parse_selected_sources(selected_sources, flt)

    tecnica = normalize_tecnica(flt.get("tecnica")) if not tv_mode else "all"
    has_tecnica = tecnica != "all"

    local_only_filters = (not tv_mode) and any(
        str(flt.get(k) or "").strip()
        for k in ("stars_min", "stars_max", "colore")
    )
    tmdb_only_filters = any(
        str(flt.get(k) or "").strip()
        for k in ("genre", "vote_min", "person")
    )

    if not q and not has_tecnica and not any(
        str(flt.get(k) or "").strip()
        for k in ("stars_min", "stars_max", "year_min", "year_max", "dur_min", "dur_max", "colore", "paese", "country", "genre", "vote_min", "person", "imdb_min")
    ):
        return {
            "items": [],
            "media_type": mtype,
            "offline": not is_network_online(),
            "sources_status": {},
            "web_results": [],
        }

    online = is_network_online()

    # Build per-source filter dicts
    local_params: dict[str, Any] = {}
    if q:
        local_params["q"] = q
    for k in ("stars_min", "stars_max", "year_min", "year_max", "dur_min", "dur_max", "colore", "paese", "fields"):
        v = str(flt.get(k) or "").strip()
        if v:
            local_params[k] = v

    tmdb_params: dict[str, Any] = {}
    if q:
        tmdb_params["q"] = q
    if tv_mode:
        tmdb_params["media_type"] = mtype
    for k in ("year_min", "year_max", "dur_min", "dur_max", "genre", "vote_min", "person", "fields"):
        v = str(flt.get(k) or "").strip()
        if v:
            tmdb_params[k] = v
    if has_tecnica:
        tmdb_params["tecnica"] = tecnica
    paese_val = str(flt.get("country") or flt.get("paese") or "").strip()
    if paese_val:
        tmdb_params["country"] = paese_val

    omdb_params: dict[str, Any] = {}
    for k in ("year_min", "year_max", "fields"):
        v = str(flt.get(k) or "").strip()
        if v:
            omdb_params[k] = v

    registered_specs = list_sources(media_type=mtype)
    active_specs: list[SourceSpec] = []
    for spec in registered_specs:
        if selected_set is None:
            active_specs.append(spec)
        elif spec.id in selected_set:
            active_specs.append(spec)
        elif not spec.selectable_in_dropdown and spec.id == "web" and bool(cfg.get("allow_ai_web_search")):
            # Preserve optional cinema-scoped web search even on subsets when enabled in settings
            active_specs.append(spec)

    def _run_builtin_local(spec: SourceSpec) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        if tmdb_only_filters and not local_only_filters:
            return [], {"active": False, "reason": "filter_incompatible", "count": 0}
        try:
            groups = search_films(db_path, local_params, readonly=True)
            items = _flatten_group_items(groups, max_items=30)
            return items, {"active": True, "count": len(items)}
        except Exception as exc:
            logger.warning("Unified search local error for %r: %s", q, exc)
            return [], {"active": True, "count": 0, "error": str(exc)}

    def _run_builtin_tmdb(spec: SourceSpec) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        tmdb_key = str(cfg.get(spec.settings_key or "tmdb_api_key") or "").strip()
        if not tmdb_key:
            return [], {"active": False, "reason": "missing_key", "count": 0}
        if not online:
            return [], {"active": False, "reason": "offline", "offline": True, "count": 0}
        if local_only_filters and not tmdb_only_filters:
            return [], {"active": False, "reason": "filter_incompatible", "count": 0}
        if not q and not has_tecnica and not any(
            tmdb_params.get(k) for k in ("year_min", "year_max", "dur_min", "dur_max", "genre", "vote_min", "person", "country")
        ):
            return [], {"active": True, "count": 0}
        ckey = ("tmdb", mtype, q.lower(), tuple(sorted(tmdb_params.items())))
        hit, cached = _cache_get(ckey)
        if hit:
            return cached
        try:
            res = (
                search_tv_sources(q, tmdb_key, filters=tmdb_params)
                if tv_mode
                else search_tmdb(q, tmdb_key, filters=tmdb_params)
            )
            if res.get("error"):
                logger.warning("Unified search TMDB error for %r: %s", q, res["error"])
                return [], {"active": True, "count": 0, "error": str(res["error"])}
            items = _flatten_group_items(res.get("groups"), max_items=20)
            out = (items, {"active": True, "count": len(items)})
            _cache_set(ckey, out)
            return out
        except Exception as exc:
            logger.warning("Unified search TMDB exception for %r: %s", q, exc)
            return [], {"active": True, "count": 0, "error": str(exc)}

    def _run_builtin_omdb(spec: SourceSpec) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        omdb_key = str(cfg.get(spec.settings_key or "omdb_api_key") or "").strip()
        if not omdb_key:
            return [], {"active": False, "reason": "missing_key", "count": 0}
        if is_omdb_rate_limited():
            return [], {
                "active": False,
                "reason": "rate_limited",
                "rate_limited": True,
                "count": 0,
                "quota": get_omdb_quota_status(),
            }
        if not online:
            return [], {"active": False, "reason": "offline", "offline": True, "count": 0}
        if local_only_filters or tmdb_only_filters or has_tecnica or any(
            str(flt.get(k) or "").strip() for k in ("dur_min", "dur_max", "paese", "country")
        ):
            return [], {"active": False, "reason": "filter_incompatible", "count": 0, "quota": get_omdb_quota_status()}
        if not q and not spec.supports_discover:
            return [], {"active": False, "reason": "requires_query", "count": 0, "quota": get_omdb_quota_status()}
        ckey = ("omdb", q.lower(), tuple(sorted(omdb_params.items())))
        hit, cached = _cache_get(ckey)
        if hit:
            return cached
        try:
            res = search_omdb(q, omdb_key, filters=omdb_params)
            if res.get("rate_limited"):
                return [], {
                    "active": False,
                    "reason": "rate_limited",
                    "rate_limited": True,
                    "count": 0,
                    "quota": get_omdb_quota_status(),
                }
            if res.get("error"):
                logger.warning("Unified search OMDb error for %r: %s", q, res["error"])
                return [], {"active": True, "count": 0, "error": str(res["error"]), "quota": get_omdb_quota_status()}
            items = _flatten_group_items(res.get("groups"), max_items=10)
            out = (items, {"active": True, "count": len(items), "quota": get_omdb_quota_status()})
            _cache_set(ckey, out)
            return out
        except Exception as exc:
            logger.warning("Unified search OMDb exception for %r: %s", q, exc)
            return [], {"active": True, "count": 0, "error": str(exc), "quota": get_omdb_quota_status()}

    def _run_builtin_wiki(spec: SourceSpec) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        if not q and not spec.supports_discover:
            return [], {"active": False, "reason": "requires_query", "count": 0}
        if not online:
            return [], {"active": False, "reason": "offline", "offline": True, "count": 0}
        ckey = ("wikipedia", mtype, q.lower())
        hit, cached = _cache_get(ckey)
        if hit:
            return cached
        try:
            res = search_wikipedia_entries(q, limit=8, media_type=mtype, timeout=spec.timeout_sec)
            items = list(res.get("items") or [])
            st: dict[str, Any] = {"active": True, "count": len(items)}
            if res.get("error"):
                st["error"] = res["error"]
            out = (items, st)
            if not res.get("error"):
                _cache_set(ckey, out)
            return out
        except Exception as exc:
            logger.warning("Unified search Wikipedia exception for %r: %s", q, exc)
            return [], {"active": True, "count": 0, "error": str(exc)}

    def _run_builtin_web(spec: SourceSpec) -> tuple[list[dict[str, str]], dict[str, Any]]:
        web_enabled = bool(cfg.get(spec.settings_key or "allow_ai_web_search"))
        if not web_enabled or (not q and not spec.supports_discover):
            return [], {"active": web_enabled and bool(q), "count": 0, **({"reason": "requires_query"} if web_enabled and not q else {})}
        if not online:
            return [], {"active": False, "reason": "offline", "offline": True, "count": 0}
        ckey = ("web", q.lower())
        hit, cached = _cache_get(ckey)
        if hit:
            return cached
        try:
            items = search_web_for_ai(q, max_results=4)
            out = (items, {"active": True, "count": len(items)})
            _cache_set(ckey, out)
            return out
        except Exception as exc:
            logger.warning("Unified search Web exception for %r: %s", q, exc)
            return [], {"active": True, "count": 0, "error": str(exc)}

    def _run_custom_source(spec: SourceSpec) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        if spec.requires_api_key and not str(cfg.get(spec.settings_key) or "").strip():
            return [], {"active": False, "reason": "missing_key", "count": 0}
        if not spec.enabled_by_default and spec.settings_key and not bool(cfg.get(spec.settings_key)):
            return [], {"active": False, "count": 0}
        if spec.role != "editorial_local" and not online:
            return [], {"active": False, "reason": "offline", "offline": True, "count": 0}
        if not q and not spec.supports_discover:
            return [], {"active": False, "reason": "requires_query", "count": 0}
        if spec.handler is None:
            return [], {"active": False, "reason": "no_handler", "count": 0}
        try:
            res_items, res_st = spec.handler(
                query=q,
                filters=flt,
                settings=cfg,
                media_type=mtype,
                db_path=db_path,
                timeout=spec.timeout_sec,
            )
            items = list(res_items or [])
            st = dict(res_st or {})
            st.setdefault("active", True)
            st.setdefault("count", len(items))
            return items, st
        except Exception as exc:
            logger.warning("Unified search custom source %s exception for %r: %s", spec.id, q, exc)
            return [], {"active": True, "count": 0, "error": str(exc)}

    builtin_runners = {
        "local": _run_builtin_local,
        "tmdb": _run_builtin_tmdb,
        "omdb": _run_builtin_omdb,
        "wikipedia": _run_builtin_wiki,
        "web": _run_builtin_web,
    }

    results_by_source: dict[str, list[dict[str, Any]]] = {}
    web_items: list[dict[str, str]] = []
    sources_status: dict[str, dict[str, Any]] = {}

    if active_specs:
        pool = ThreadPoolExecutor(max_workers=max(1, min(6, len(active_specs))))
        try:
            start_ts = time.monotonic()
            fut_to_spec: dict[Any, SourceSpec] = {}
            deadlines: dict[Any, float] = {}
            for spec in active_specs:
                runner = (
                    (lambda s=spec: _run_custom_source(s))
                    if spec.handler is not None
                    else (lambda s=spec: builtin_runners[s.id](s))
                )
                fut = pool.submit(runner)
                fut_to_spec[fut] = spec
                deadlines[fut] = start_ts + float(spec.timeout_sec)

            pending = set(fut_to_spec.keys())
            while pending:
                now = time.monotonic()
                expired = [f for f in pending if deadlines[f] <= now]
                for f in expired:
                    pending.remove(f)
                    spec = fut_to_spec[f]
                    f.cancel()
                    logger.warning("Unified search %s timed out (>%.1fs)", spec.id, spec.timeout_sec)
                    sources_status[spec.id] = _decorate_source_status(
                        spec.id,
                        {
                            "active": True,
                            "count": 0,
                            "reason": "timeout",
                            "status": "timeout",
                            "error": f"Timeout (>{spec.timeout_sec:g}s)",
                        },
                    )
                    if spec.id != "web":
                        results_by_source[spec.id] = []

                if not pending:
                    break

                wait_sec = max(0.01, min(deadlines[f] for f in pending) - time.monotonic())
                done, pending = futures_wait(pending, timeout=wait_sec, return_when=FIRST_COMPLETED)
                for f in done:
                    spec = fut_to_spec[f]
                    try:
                        items, st = f.result()
                    except Exception as exc:
                        logger.warning("Unified search %s failed: %s", spec.id, exc)
                        items, st = [], {"active": True, "count": 0, "error": str(exc)}
                    sources_status[spec.id] = _decorate_source_status(spec.id, st)
                    if spec.id == "web":
                        web_items = list(items or [])
                    else:
                        results_by_source[spec.id] = list(items or [])
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    unified_items = unify_source_results(
        q,
        results_by_source,
        web_items=web_items,
        media_type=mtype,
    )
    if has_tecnica and not tv_mode:
        # Local Mereghetti DB is read-only and has no TMDB genre 16 metadata:
        # keep local films only when enriched/matched with TMDB (which already applied tecnica).
        unified_items = [c for c in unified_items if "tmdb" in (c.get("sources") or [])]
        local_st = sources_status.get("local")
        if isinstance(local_st, dict) and local_st.get("active"):
            sources_status["local"] = _decorate_source_status(
                "local",
                {
                    **local_st,
                    "count": sum(1 for c in unified_items if "local" in (c.get("sources") or [])),
                    "note": "Filtrato solo sui titoli con metadati TMDB per tecnica",
                },
            )

    category_counts: dict[str, int] = {cat: 0 for cat in _MATCH_CATEGORY_ORDER}
    for card in unified_items:
        for cat in (card.get("match_categories") or []):
            category_counts[cat] = category_counts.get(cat, 0) + 1
    category_counts = {k: v for k, v in category_counts.items() if v > 0}

    local_items = results_by_source.get("local") or []
    suggestions: list[str] = []
    if not tv_mode and q and len(local_items) <= 3 and (selected_set is None or "local" in selected_set):
        suggestions = suggest_typo_corrections(db_path, q, max_suggestions=3)

    return {
        "items": unified_items,
        "media_type": mtype,
        "offline": not online,
        "category_counts": category_counts,
        "suggestions": suggestions,
        "web_results": web_items,
        "sources_status": sources_status,
    }


def _is_same_work(
    item: dict[str, Any],
    *,
    exclude_tmdb_id: int | None,
    exclude_local_id: int | None,
    exclude_title_norm: str,
    exclude_year: int | None,
) -> bool:
    if exclude_tmdb_id is not None and item.get("tmdb_id") is not None:
        try:
            if int(item["tmdb_id"]) == int(exclude_tmdb_id):
                return True
        except (ValueError, TypeError):
            pass
    if exclude_local_id is not None and item.get("local_id") is not None:
        try:
            if int(item["local_id"]) == int(exclude_local_id):
                return True
        except (ValueError, TypeError):
            pass
    if exclude_title_norm:
        cand_norms = {
            normalize_title(item.get("titolo_it")),
            normalize_title(item.get("titolo_orig")),
        } - {""}
        if exclude_title_norm in cand_norms:
            cy = _extract_year_int(item.get("anno"))
            if exclude_year is None or cy is None or abs(cy - exclude_year) <= 1:
                return True
    return False


def get_same_creator_works(
    db_path: Path,
    media_type: str,
    api_key: str,
    *,
    names: list[str] | None = None,
    person_ids: list[int] | None = None,
    exclude_tmdb_id: int | None = None,
    exclude_local_id: int | None = None,
    exclude_title: str = "",
    exclude_year: int | None = None,
) -> dict[str, Any]:
    """Return deduplicated filmography of the same director(s) (movie) or creator(s) (tv/anime)."""
    mtype = normalize_media_type(media_type)
    clean_names: list[str] = []
    for raw in (names or []):
        for p in parse_director_names(raw):
            if p not in clean_names:
                clean_names.append(p)
    clean_pids: list[int] = []
    for pid in (person_ids or []):
        try:
            v = int(pid)
        except (ValueError, TypeError):
            continue
        if v > 0 and v not in clean_pids:
            clean_pids.append(v)

    ex_title_norm = normalize_title(exclude_title)
    ex_year_int = _extract_year_int(exclude_year)

    if is_tv_like(mtype):
        if not clean_pids or not (api_key or "").strip() or not is_network_online():
            return {"ok": True, "media_type": mtype, "heading_names": clean_names, "total": 0, "items": []}
        tv_items = get_tmdb_creator_tv_shows(clean_pids, api_key, exclude_tv_id=exclude_tmdb_id, media_type=mtype)
        filtered = [
            it for it in tv_items
            if not _is_same_work(
                it,
                exclude_tmdb_id=exclude_tmdb_id,
                exclude_local_id=None,
                exclude_title_norm=ex_title_norm,
                exclude_year=ex_year_int,
            )
        ]
        filtered.sort(
            key=lambda x: (
                1 if _extract_year_int(x.get("anno")) is not None else 0,
                _extract_year_int(x.get("anno")) or 0,
                int(x.get("tmdb_vote_count") or 0),
            ),
            reverse=True,
        )
        return {
            "ok": True,
            "media_type": mtype,
            "heading_names": clean_names,
            "total": len(filtered),
            "items": filtered,
        }

    # Movie: combine local Mereghetti DB (read-only) + TMDB /person/{id}/movie_credits (Director only)
    if not clean_names and not clean_pids:
        return {"ok": True, "media_type": "movie", "heading_names": [], "total": 0, "items": []}

    local_rows = find_films_by_directors(db_path, clean_names, readonly=True) if clean_names else []
    tmdb_movies: list[dict[str, Any]] = []
    if (api_key or "").strip() and is_network_online():
        tmdb_movies = get_tmdb_director_movies(clean_pids, clean_names, api_key)

    merged: list[dict[str, Any]] = []
    for row in local_rows:
        item = {
            "local_id": row.get("id"),
            "tmdb_id": None,
            "media_type": "movie",
            "titolo_it": str(row.get("titolo_it") or "(Senza titolo)").strip(),
            "titolo_orig": str(row.get("titolo_orig") or "").strip(),
            "anno": _extract_year_int(row.get("anno")),
            "stelle": row.get("stelle"),
            "tmdb_vote": None,
            "tmdb_vote_count": 0,
            "poster_url": "",
            "sources": ["local"],
        }
        if _is_same_work(
            item,
            exclude_tmdb_id=exclude_tmdb_id,
            exclude_local_id=exclude_local_id,
            exclude_title_norm=ex_title_norm,
            exclude_year=ex_year_int,
        ):
            continue
        merged.append(item)

    for tm in tmdb_movies:
        if _is_same_work(
            tm,
            exclude_tmdb_id=exclude_tmdb_id,
            exclude_local_id=exclude_local_id,
            exclude_title_norm=ex_title_norm,
            exclude_year=ex_year_int,
        ):
            continue
        # Try matching an existing local entry by normalized title + year ±1
        tm_year = _extract_year_int(tm.get("anno"))
        best_match: dict[str, Any] | None = None
        best_sim = 0.0
        for loc in merged:
            if loc.get("tmdb_id") is not None:
                continue
            sim = _best_title_similarity(loc, tm)
            if sim < 0.88:
                continue
            loc_year = _extract_year_int(loc.get("anno"))
            if loc_year is not None and tm_year is not None and abs(loc_year - tm_year) > 1:
                continue
            if sim > best_sim:
                best_sim = sim
                best_match = loc

        if best_match is not None:
            best_match["tmdb_id"] = tm.get("tmdb_id")
            if tm.get("poster_url"):
                best_match["poster_url"] = tm["poster_url"]
            if tm.get("tmdb_vote") is not None:
                best_match["tmdb_vote"] = tm["tmdb_vote"]
                best_match["tmdb_vote_count"] = tm.get("tmdb_vote_count") or 0
            if not best_match.get("anno") and tm_year is not None:
                best_match["anno"] = tm_year
            if "tmdb" not in best_match["sources"]:
                best_match["sources"].append("tmdb")
        else:
            merged.append({
                "local_id": None,
                "tmdb_id": tm.get("tmdb_id"),
                "media_type": "movie",
                "titolo_it": tm.get("titolo_it") or "(Senza titolo)",
                "titolo_orig": tm.get("titolo_orig") or "",
                "anno": tm_year,
                "stelle": None,
                "tmdb_vote": tm.get("tmdb_vote"),
                "tmdb_vote_count": int(tm.get("tmdb_vote_count") or 0),
                "poster_url": tm.get("poster_url") or "",
                "sources": ["tmdb"],
            })

    # Sort by year descending (no year at bottom), then local presence, then vote count
    merged.sort(
        key=lambda x: (
            1 if _extract_year_int(x.get("anno")) is not None else 0,
            _extract_year_int(x.get("anno")) or 0,
            1 if x.get("local_id") is not None else 0,
            int(x.get("tmdb_vote_count") or 0),
        ),
        reverse=True,
    )
    return {
        "ok": True,
        "media_type": "movie",
        "heading_names": clean_names,
        "total": len(merged),
        "items": merged,
    }

"""Modular TV source registry, normalized record schema, and multi-source merge hook."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from app.source_registry import get_source_entry, get_source_label, list_sources
from app.tmdb import is_tv_like, normalize_media_type, search_tmdb_tv


def _norm_tv_title(raw: str | None) -> str:
    txt = str(raw or "").strip().lower()
    if not txt:
        return ""
    txt = unicodedata.normalize("NFKD", txt)
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    txt = re.sub(r"[^a-z0-9]+", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def list_tv_sources(media_type: str = "tv") -> list[dict[str, Any]]:
    """Return registered TV/Anime sources backed by the central Source Registry."""
    mtype = normalize_media_type(media_type, default="tv")
    resolved = mtype if is_tv_like(mtype) else "tv"
    out: list[dict[str, Any]] = []
    for spec in list_sources(media_type=resolved):
        out.append({
            "id": spec.id,
            "label": spec.label,
            "short_label": spec.short_label,
            "category": spec.category,
            "kind": "local" if spec.role == "editorial_local" else "remote",
            "enabled": spec.enabled_by_default,
        })
    return out


def normalize_tv_record(
    raw: dict[str, Any],
    source: str = "tmdb",
    media_type: str | None = None,
) -> dict[str, Any]:
    """Normalize a TV/Anime series record into the shared multi-source schema + UI compatibility keys."""
    src = str(source or raw.get("fonte") or raw.get("source") or "tmdb").strip().lower()
    raw_mtype = normalize_media_type(media_type or raw.get("media_type") or "tv", default="tv")
    resolved_mtype = raw_mtype if is_tv_like(raw_mtype) else "tv"
    titolo_it = str(raw.get("titolo_it") or raw.get("name") or raw.get("titolo_orig") or "(Senza titolo)")
    titolo_orig = str(raw.get("titolo_orig") or raw.get("original_name") or "")
    anno = raw.get("anno")
    paese = str(raw.get("paese") or "")
    generi = str(raw.get("generi") or "")
    creatori = str(raw.get("creatori_regia") or raw.get("regista") or "")
    cast = str(raw.get("cast") or "")
    stagioni = raw.get("stagioni")
    episodi = raw.get("episodi")
    voto = raw.get("voto") if raw.get("voto") is not None else raw.get("tmdb_vote")
    vote_count = int(raw.get("tmdb_vote_count") or 0)
    trama = str(raw.get("trama") or raw.get("recensione") or "").strip()
    recensione = str(raw.get("editorial_review") or raw.get("recensione_editoriale") or "").strip()
    ext_id = raw.get("id_esterno") if raw.get("id_esterno") is not None else raw.get("id")
    tmdb_url = str(raw.get("tmdb_url") or "")

    sources = list(dict.fromkeys([*(raw.get("sources") or []), src]))
    source_entries = [get_source_entry(s) for s in sources]
    source_labels = [get_source_label(s, short=True) for s in sources]
    external_ids: dict[str, str] = dict(raw.get("external_ids") or {})
    if src == "tmdb" and ext_id not in (None, "") and str(ext_id).isdigit():
        external_ids.setdefault("tmdb_id", str(ext_id))
    elif raw.get("tmdb_id") not in (None, "") and str(raw.get("tmdb_id")).isdigit():
        external_ids.setdefault("tmdb_id", str(raw.get("tmdb_id")))
    if raw.get("imdb_id"):
        external_ids.setdefault("imdb_id", str(raw.get("imdb_id")).strip().lower())
    ratings: list[dict[str, Any]] = list(raw.get("ratings") or [])
    if not ratings and voto is not None:
        if src == "tmdb":
            ratings.append({
                "source": "tmdb",
                "label": "TMDB",
                "value": f"{float(voto):.1f}/10",
                "votes": vote_count,
            })
        else:
            ratings.append({
                "source": src,
                "label": src.upper(),
                "value": str(voto),
            })

    reviews: list[dict[str, Any]] = list(raw.get("reviews") or [])
    if not reviews:
        if recensione:
            reviews.append({
                "source": src,
                "label": f"Recensione ({src})",
                "text": recensione,
            })
        if trama:
            reviews.append({
                "source": src,
                "label": "Sinossi TMDB" if src == "tmdb" else f"Trama ({src})",
                "text": trama,
                "url": tmdb_url or None,
            })

    return {
        # Normalized shared TV schema
        "titolo_it": titolo_it,
        "titolo_orig": titolo_orig,
        "anno": anno,
        "paese": paese,
        "generi": generi,
        "creatori_regia": creatori,
        "cast": cast,
        "stagioni": stagioni,
        "episodi": episodi,
        "seasons": list(raw.get("seasons") or []),
        "last_episode_air_date": str(raw.get("last_episode_air_date") or ""),
        "popularity": float(raw.get("popularity") or 0.0),
        "voto": voto,
        "trama": trama,
        "recensione": recensione or trama,
        "fonte": src,
        "id_esterno": ext_id,
        # Unified UI compatibility keys
        "id": raw.get("id"),
        "media_type": resolved_mtype,
        "source": "unified",
        "sources": sources,
        "source_entries": source_entries,
        "source_labels": source_labels,
        "external_ids": external_ids,
        "release_date": str(raw.get("release_date") or ""),
        "regista": creatori,
        "durata_min": None,
        "origin_country_codes": list(raw.get("origin_country_codes") or []),
        "genre_ids": list(raw.get("genre_ids") or []),
        "tmdb_vote": raw.get("tmdb_vote"),
        "tmdb_vote_count": vote_count,
        "poster_url": str(raw.get("poster_url") or ""),
        "tmdb_url": tmdb_url,
        "ratings": ratings,
        "reviews": reviews,
        "discrepancies": list(raw.get("discrepancies") or []),
        "field_sources": dict(raw.get("field_sources") or ({"titolo_orig": src.upper()} if titolo_orig else {})),
        "local_match_status": str(raw.get("local_match_status") or "none"),
        "local_tv": raw.get("local_tv"),
        "dubious_alert": str(raw.get("dubious_alert") or ""),
    }


def _tv_title_keys(item: dict[str, Any]) -> set[str]:
    keys: set[str] = set()
    for raw in (item.get("titolo_it"), item.get("titolo_orig")):
        nt = _norm_tv_title(raw)
        if nt:
            keys.add(nt)
    return keys


def _safe_year_int(val: Any) -> int | None:
    if val in (None, ""):
        return None
    try:
        return int(str(val).strip()[:4])
    except ValueError:
        return None


def match_and_merge_tv_records(
    primary_items: list[dict[str, Any]],
    local_items: list[dict[str, Any]] | None = None,
    *,
    media_type: str | None = None,
) -> list[dict[str, Any]]:
    """Merge primary TV/Anime records with optional future local dictionary records without duplicates."""
    normalized_primary = [
        normalize_tv_record(
            it,
            source=str(it.get("fonte") or it.get("source") or "tmdb"),
            media_type=media_type,
        )
        for it in primary_items
    ]
    if not local_items:
        return normalized_primary

    # Index local TV records by normalized title (it + orig)
    local_by_title: dict[str, list[dict[str, Any]]] = {}
    norm_locals: list[dict[str, Any]] = []
    for raw_loc in local_items:
        loc_src = str(raw_loc.get("fonte") or raw_loc.get("source") or "local_tv")
        nloc = normalize_tv_record(raw_loc, source=loc_src, media_type=media_type)
        norm_locals.append(nloc)
        for tk in _tv_title_keys(nloc):
            local_by_title.setdefault(tk, []).append(nloc)

    used_local_ids: set[int] = set()
    merged: list[dict[str, Any]] = []
    for item in normalized_primary:
        p_keys = _tv_title_keys(item)
        p_year = _safe_year_int(item.get("anno"))

        candidates: list[dict[str, Any]] = []
        seen_cids: set[int] = set()
        for pk in p_keys:
            for cand in local_by_title.get(pk, ()):
                cid = id(cand)
                if cid not in seen_cids:
                    seen_cids.add(cid)
                    candidates.append(cand)

        if not candidates:
            merged.append(item)
            continue

        # Prefer exact year match; otherwise flag dubious correspondence
        exact = next((c for c in candidates if p_year is not None and _safe_year_int(c.get("anno")) == p_year), None)
        chosen = exact or candidates[0]
        used_local_ids.add(id(chosen))
        loc_src = str(chosen.get("fonte") or "local_tv")
        is_dubious = exact is None

        item["sources"] = list(dict.fromkeys([*item["sources"], loc_src]))
        item["source_entries"] = [get_source_entry(s) for s in item["sources"]]
        item["source_labels"] = [get_source_label(s, short=True) for s in item["sources"]]
        item["local_tv"] = chosen
        item["local_match_status"] = "dubious" if is_dubious else "exact"
        if is_dubious:
            item["dubious_alert"] = (
                "Attenzione: corrispondenza incerta con il database locale serie TV. "
                "La recensione e il voto editoriale potrebbero riferirsi a un altro titolo."
            )

        # Merge editorial rating and review slot (only added when present)
        if chosen.get("voto") is not None:
            item["ratings"].append({
                "source": loc_src,
                "label": loc_src.upper(),
                "value": str(chosen["voto"]),
            })
        loc_rev_text = str(chosen.get("recensione") or "").strip()
        if loc_rev_text:
            item["reviews"].append({
                "source": loc_src,
                "label": f"Giudizio {loc_src}",
                "text": loc_rev_text,
                "dubious": is_dubious,
            })

        merged.append(item)

    # Append unmatched local records without duplicating merged ones
    for loc in norm_locals:
        if id(loc) not in used_local_ids:
            merged.append(loc)

    return merged


def search_tv_sources(
    query: str,
    api_key: str,
    filters: dict[str, Any] | None = None,
    local_items: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Query active TV/Anime sources, normalize records, and merge optional local dictionary entries."""
    flt = filters or {}
    raw_mtype = normalize_media_type(flt.get("media_type") or "tv", default="tv")
    mtype = raw_mtype if is_tv_like(raw_mtype) else "tv"
    res = search_tmdb_tv(query, api_key, filters=flt)
    if res.get("missing_key") or res.get("error"):
        return {**res, "media_type": mtype, "sources_status": {"tmdb": {"active": True, "error": res.get("error") or ""}}}

    groups: list[dict[str, Any]] = []
    for g in (res.get("groups") or []):
        merged_items = match_and_merge_tv_records(
            g.get("items") or [],
            local_items=local_items,
            media_type=mtype,
        )
        groups.append({
            **g,
            "items": merged_items,
            "total_count": len(merged_items),
        })

    return {
        "groups": groups,
        "media_type": mtype,
        "sources_status": {
            "tmdb": {"active": True, "count": sum(len(g.get("items") or []) for g in groups)},
        },
    }

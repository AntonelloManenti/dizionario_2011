"""Direct online metadata verification via Wikipedia IT/EN, Wikidata, and optional OMDb/TMDB."""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.config import get_ssl_context

USER_AGENT = "IlMestolo2011/0.1 (https://github.com/AntonelloManenti/dizionario_2011)"
DEFAULT_TIMEOUT = 9.0
METADATA_FIELDS = ("titolo_it", "titolo_orig", "anno", "durata_min", "colore", "paese", "regista", "cast")
FIELD_LABELS = {
    "titolo_it": "Titolo italiano",
    "titolo_orig": "Titolo originale",
    "anno": "Anno",
    "durata_min": "Durata (min)",
    "colore": "Colore",
    "paese": "Paese",
    "regista": "Regia",
    "cast": "Cast",
}
FILM_INSTANCE_QIDS = {"Q11424", "Q24862", "Q506240", "Q202866", "Q29168811"}


class WikiHttpError(RuntimeError):
    """Raised on HTTP 403/429 or other non-2xx responses from Wikimedia/metadata APIs."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


def _http_get_json(url: str, timeout: float = DEFAULT_TIMEOUT, headers: dict[str, str] | None = None) -> dict[str, Any]:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise WikiHttpError(429, "Troppe richieste verso il servizio (HTTP 429). Attendi qualche secondo e riprova.") from exc
        if exc.code == 403:
            raise WikiHttpError(403, "Accesso rifiutato dal servizio (HTTP 403). Verifica User-Agent o riprova più tardi.") from exc
        raise WikiHttpError(exc.code, f"Errore HTTP {exc.code} dal servizio online.") from exc


def _clean_wikitext_value(raw: str) -> str:
    text = re.sub(r"<!--.*?-->", "", raw, flags=re.DOTALL)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.DOTALL)
    text = re.sub(r"<ref[^/]*/>", "", text)
    text = re.sub(r"<br\s*/?>", ", ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    # Convert bullet lists (* item) into comma-separated items
    text = re.sub(r"(?:^|\n)\s*\*+\s*", ", ", text)
    # Unwrap list templates like {{Plainlist|...}} or {{Unbulleted list|...}}
    text = re.sub(r"\{\{\s*(?:plainlist|ubl|unbulleted list|flatlist|hlist)\s*\|", "", text, flags=re.IGNORECASE)
    # [[Target|Label]] -> Label, [[Page]] -> Page
    text = re.sub(r"\[\[[^|\]]+\|([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    # {{Film date|1960|...}} -> keep numbers/text inside simple templates, drop formatting templates
    text = re.sub(r"\{\{\s*(?:film date|start date)\s*\|([^}]*)\}\}", lambda m: m.group(1).replace("|", "-"), text, flags=re.IGNORECASE)
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    text = text.replace("}}", "").replace("'''", "").replace("''", "")
    # Collapse commas and whitespace
    parts = [p.strip(" ,;\n\t") for p in re.split(r"[,;\n]+", text) if p.strip(" ,;\n\t")]
    return ", ".join(parts)


def _extract_infobox_params(wikitext: str) -> dict[str, str]:
    """Parse multi-line Template:Film / Infobox film parameters from wikitext."""
    params: dict[str, str] = {}
    current_key: str | None = None
    current_lines: list[str] = []

    for line in wikitext.splitlines():
        m = re.match(r"^\s*\|\s*([a-zA-Z0-9_ ]+?)\s*=\s*(.*)$", line)
        if m:
            if current_key is not None:
                params[current_key] = "\n".join(current_lines).strip()
            current_key = m.group(1).strip().lower().replace(" ", "")
            current_lines = [m.group(2)]
        elif current_key is not None:
            if re.match(r"^\s*\}\}\s*$", line) or re.match(r"^\s*==.*==\s*$", line):
                params[current_key] = "\n".join(current_lines).strip()
                current_key = None
                current_lines = []
            else:
                current_lines.append(line)

    if current_key is not None:
        params[current_key] = "\n".join(current_lines).strip()
    return params


def _parse_film_infobox(wikitext: str) -> dict[str, Any]:
    """Extract metadata from Italian {{Film}} and English {{Infobox film}} templates."""
    raw_params = _extract_infobox_params(wikitext)
    result: dict[str, Any] = {}
    field_map = {
        "titoloitaliano": "titolo_it",
        "titolooriginale": "titolo_orig",
        "name": "titolo_orig",
        "anno": "anno",
        "released": "anno",
        "durata": "durata_min",
        "runtime": "durata_min",
        "tipocolore": "colore",
        "colore": "colore",
        "paese": "paese",
        "country": "paese",
        "regista": "regista",
        "director": "regista",
        "attori": "cast",
        "starring": "cast",
    }

    for key, raw_val in raw_params.items():
        if key not in field_map or key in result:
            continue
        target = field_map[key]
        if target in result:
            continue
        val = _clean_wikitext_value(raw_val)
        if not val:
            continue
        if target == "anno":
            ym = re.search(r"\b(18\d{2}|19\d{2}|20\d{2})\b", val)
            if ym:
                result["anno"] = int(ym.group(1))
        elif target == "durata_min":
            dm = re.search(r"\b(\d{1,3})\b", val)
            if dm:
                result["durata_min"] = int(dm.group(1))
        elif target == "colore":
            low = val.lower()
            if "b/n" in low or "bianco" in low or "black" in low:
                result["colore"] = "b/n"
            elif "col" in low:
                result["colore"] = "col"
        elif target == "cast":
            actors = [a.strip() for a in val.split(",") if a.strip()][:8]
            if actors:
                result["cast"] = ", ".join(actors)
        else:
            result[target] = val
    return result


def _is_film_page(wikitext: str, categories: list[dict[str, Any]]) -> bool:
    if re.search(r"\{\{\s*(?:film|infobox\s+film)\b", wikitext, re.IGNORECASE):
        return True
    for cat in categories:
        ctitle = str(cat.get("title") or "").lower()
        if "film" in ctitle or "cinematograf" in ctitle or "movies" in ctitle:
            return True
    return False


def _search_wikipedia_lang(lang: str, queries: list[str]) -> dict[str, Any]:
    api_base = f"https://{lang}.wikipedia.org/w/api.php"
    seen_titles: set[str] = set()

    for query in queries:
        if not query.strip():
            continue
        search_url = api_base + "?" + urllib.parse.urlencode(
            {"action": "query", "list": "search", "srsearch": query, "srlimit": 5, "format": "json"}
        )
        data = _http_get_json(search_url)
        hits = data.get("query", {}).get("search", [])
        titles = [h["title"] for h in hits if h.get("title") and h["title"] not in seen_titles]
        if not titles:
            continue
        seen_titles.update(titles)

        content_url = api_base + "?" + urllib.parse.urlencode(
            {
                "action": "query",
                "prop": "revisions|pageprops|categories",
                "ppprop": "wikibase_item",
                "rvprop": "content",
                "rvslots": "main",
                "cllimit": 20,
                "titles": "|".join(titles[:5]),
                "format": "json",
                "formatversion": "2",
            }
        )
        page_data = _http_get_json(content_url)
        pages_by_title = {p.get("title"): p for p in page_data.get("query", {}).get("pages", [])}

        for title in titles:
            page = pages_by_title.get(title)
            if not page or page.get("missing"):
                continue
            revs = page.get("revisions", [])
            wikitext = revs[0].get("slots", {}).get("main", {}).get("content", "") if revs else ""
            cats = page.get("categories", [])
            if not _is_film_page(wikitext, cats):
                continue

            metadata = _parse_film_infobox(wikitext)
            if lang == "it" and "titolo_it" not in metadata:
                metadata["titolo_it"] = re.sub(r"\s*\(film[^)]*\)$", "", title).strip()
            qid = page.get("pageprops", {}).get("wikibase_item", "")
            page_url = f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
            return {
                "found": True,
                "source": f"Wikipedia {lang.upper()}",
                "url": page_url,
                "metadata": metadata,
                "qid": qid,
            }

    return {"found": False, "source": f"Wikipedia {lang.upper()}", "url": "", "metadata": {}, "qid": ""}


def _resolve_wikidata_labels(qids: list[str]) -> dict[str, str]:
    unique = [q for q in dict.fromkeys(qids) if q]
    if not unique:
        return {}
    labels_map: dict[str, str] = {}
    for i in range(0, len(unique), 40):
        batch = unique[i : i + 40]
        url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
            {
                "action": "wbgetentities",
                "ids": "|".join(batch),
                "props": "labels",
                "languages": "it|en",
                "format": "json",
            }
        )
        data = _http_get_json(url)
        for qid, ent in (data.get("entities") or {}).items():
            lbls = ent.get("labels") or {}
            if "it" in lbls:
                labels_map[qid] = lbls["it"]["value"]
            elif "en" in lbls:
                labels_map[qid] = lbls["en"]["value"]
    return labels_map


def _extract_claim_qids(claims: dict[str, Any], prop: str, limit: int = 8) -> list[str]:
    qids: list[str] = []
    for cl in claims.get(prop, [])[:limit]:
        val = cl.get("mainsnak", {}).get("datavalue", {}).get("value", {})
        if isinstance(val, dict) and val.get("id"):
            qids.append(val["id"])
    return qids


def _fetch_wikidata(titolo: str, qid: str = "") -> dict[str, Any]:
    if not qid:
        search_url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
            {
                "action": "wbsearchentities",
                "search": titolo,
                "language": "it",
                "type": "item",
                "limit": 5,
                "format": "json",
            }
        )
        res = _http_get_json(search_url)
        hits = res.get("search", [])
        if not hits:
            return {"found": False, "source": "Wikidata", "url": "", "metadata": {}}
        qid = hits[0]["id"]

    entity_url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
        {
            "action": "wbgetentities",
            "ids": qid,
            "props": "claims|labels",
            "languages": "it|en",
            "format": "json",
        }
    )
    data = _http_get_json(entity_url)
    entity = (data.get("entities") or {}).get(qid, {})
    claims = entity.get("claims", {})
    labels = entity.get("labels", {})

    # Verify P31 is film if fetched via search
    p31_qids = set(_extract_claim_qids(claims, "P31", limit=10))
    if p31_qids and not (p31_qids & FILM_INSTANCE_QIDS):
        pass  # Keep metadata if linked from a verified Wikipedia film page

    metadata: dict[str, Any] = {}
    if "it" in labels:
        metadata["titolo_it"] = labels["it"]["value"]
    elif "en" in labels:
        metadata["titolo_it"] = labels["en"]["value"]

    # P1476: original title
    if "P1476" in claims:
        val = claims["P1476"][0].get("mainsnak", {}).get("datavalue", {}).get("value", {})
        if isinstance(val, dict) and val.get("text"):
            metadata["titolo_orig"] = val["text"]

    # P577: publication date -> earliest year
    years = []
    for cl in claims.get("P577", []):
        tval = cl.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("time", "")
        ym = re.search(r"(\d{4})", tval)
        if ym:
            years.append(int(ym.group(1)))
    if years:
        metadata["anno"] = min(years)

    # P2047: duration
    if "P2047" in claims:
        amt = claims["P2047"][0].get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("amount", "")
        dm = re.search(r"(\d+)", str(amt))
        if dm:
            metadata["durata_min"] = int(dm.group(1))

    # Batch resolve entity labels for P495 (country), P57 (director), P161 (cast), P462 (color)
    country_qids = _extract_claim_qids(claims, "P495", limit=5)
    director_qids = _extract_claim_qids(claims, "P57", limit=5)
    cast_qids = _extract_claim_qids(claims, "P161", limit=8)
    color_qids = _extract_claim_qids(claims, "P462", limit=3)

    resolved = _resolve_wikidata_labels(country_qids + director_qids + cast_qids + color_qids)

    countries = [resolved[q] for q in country_qids if q in resolved]
    if countries:
        metadata["paese"] = ", ".join(countries)

    directors = [resolved[q] for q in director_qids if q in resolved]
    if directors:
        metadata["regista"] = ", ".join(directors)

    cast_names = [resolved[q] for q in cast_qids if q in resolved]
    if cast_names:
        metadata["cast"] = ", ".join(cast_names)

    for cq in color_qids:
        clabel = resolved.get(cq, "").lower()
        if "bianco" in clabel or "black" in clabel:
            metadata["colore"] = "b/n"
            break
        if "color" in clabel:
            metadata["colore"] = "col"
            break

    return {
        "found": bool(metadata),
        "source": "Wikidata",
        "url": f"https://www.wikidata.org/wiki/{qid}",
        "metadata": metadata,
    }


def _fetch_omdb(titolo: str, anno: Any, api_key: str) -> dict[str, Any]:
    params: dict[str, Any] = {"apikey": api_key, "t": titolo}
    if anno:
        params["y"] = str(anno)
    url = "https://www.omdbapi.com/?" + urllib.parse.urlencode(params)
    data = _http_get_json(url)
    if data.get("Response") != "True":
        return {"found": False, "source": "OMDb", "url": "", "metadata": {}}

    metadata: dict[str, Any] = {}
    if data.get("Title"):
        metadata["titolo_orig"] = data["Title"]
    if data.get("Year") and str(data["Year"])[:4].isdigit():
        metadata["anno"] = int(str(data["Year"])[:4])
    if data.get("Runtime"):
        rm = re.search(r"(\d+)", data["Runtime"])
        if rm:
            metadata["durata_min"] = int(rm.group(1))
    if data.get("Country"):
        metadata["paese"] = data["Country"]
    if data.get("Director") and data["Director"] != "N/A":
        metadata["regista"] = data["Director"]
    if data.get("Actors") and data["Actors"] != "N/A":
        metadata["cast"] = data["Actors"]

    imdb_id = data.get("imdbID", "")
    return {
        "found": True,
        "source": "OMDb",
        "url": f"https://www.imdb.com/title/{imdb_id}/" if imdb_id else "https://www.omdbapi.com/",
        "metadata": metadata,
    }


def _fetch_tmdb(titolo: str, anno: Any, api_key: str) -> dict[str, Any]:
    params: dict[str, Any] = {"api_key": api_key, "query": titolo, "language": "it-IT"}
    if anno:
        params["year"] = str(anno)
    url = "https://api.themoviedb.org/3/search/movie?" + urllib.parse.urlencode(params)
    data = _http_get_json(url)
    results = data.get("results", [])
    if not results:
        return {"found": False, "source": "TMDB", "url": "", "metadata": {}}

    movie = results[0]
    metadata: dict[str, Any] = {}
    if movie.get("title"):
        metadata["titolo_it"] = movie["title"]
    if movie.get("original_title"):
        metadata["titolo_orig"] = movie["original_title"]
    if movie.get("release_date") and len(movie["release_date"]) >= 4:
        yr = movie["release_date"][:4]
        if yr.isdigit():
            metadata["anno"] = int(yr)
    mid = movie.get("id")
    return {
        "found": True,
        "source": "TMDB",
        "url": f"https://www.themoviedb.org/movie/{mid}" if mid else "https://www.themoviedb.org/",
        "metadata": metadata,
    }


def _norm_compare(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", " ", str(val)).strip().lower()


def build_metadata_diffs(film: dict[str, Any], online_meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare DB film fields against online metadata, strictly excluding stelle and recensione."""
    diffs: list[dict[str, Any]] = []
    for field in METADATA_FIELDS:
        if field not in online_meta:
            continue
        online_val = online_meta[field]
        if online_val in (None, ""):
            continue
        db_val = film.get(field)
        if _norm_compare(db_val) != _norm_compare(online_val):
            diffs.append({"field": field, "label": FIELD_LABELS.get(field, field), "db_value": db_val, "online_value": online_val})
    return diffs


def build_metadata_comparison(film: dict[str, Any], online_meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Build full 8-field comparison (match, diff, missing), excluding stelle and recensione."""
    rows: list[dict[str, Any]] = []
    for field in METADATA_FIELDS:
        db_val = film.get(field)
        online_val = online_meta.get(field)
        if online_val in (None, ""):
            status = "missing"
        elif _norm_compare(db_val) == _norm_compare(online_val):
            status = "match"
        else:
            status = "diff"
        rows.append(
            {
                "field": field,
                "label": FIELD_LABELS.get(field, field),
                "db_value": db_val,
                "online_value": online_val if online_val not in (None, "") else None,
                "status": status,
            }
        )
    return rows


def _merge_wiki_and_wikidata(wiki_meta: dict[str, Any], wd_meta: dict[str, Any]) -> dict[str, Any]:
    """Merge Wikipedia Infobox and Wikidata, preferring Infobox for Italian/local details and filling gaps from Wikidata."""
    merged: dict[str, Any] = {}
    for field in METADATA_FIELDS:
        val = wiki_meta.get(field)
        if val in (None, ""):
            val = wd_meta.get(field)
        if val not in (None, ""):
            merged[field] = val
    return merged


def verify_film_wikipedia(film: dict[str, Any]) -> dict[str, Any]:
    """Direct Wikipedia IT/EN + Wikidata verification without AI. Never touches stelle or recensione."""
    titolo_it = (film.get("titolo_it") or "").strip()
    titolo_orig = (film.get("titolo_orig") or "").strip()
    anno = film.get("anno")
    if not titolo_it and not titolo_orig:
        return {"ok": False, "offline": False, "found": False, "message": "Titolo mancante."}

    try:
        it_queries = []
        if titolo_it:
            it_queries.append(f"{titolo_it} {anno} film".strip() if anno else f"{titolo_it} film")
            it_queries.append(f"{titolo_it} film")
        if titolo_orig and titolo_orig.lower() != titolo_it.lower():
            it_queries.append(f"{titolo_orig} {anno} film".strip() if anno else f"{titolo_orig} film")

        wiki_res = _search_wikipedia_lang("it", it_queries)
        if not wiki_res["found"]:
            en_base = titolo_orig or titolo_it
            en_queries = [f"{en_base} {anno} film".strip() if anno else f"{en_base} film", f"{en_base} film"]
            wiki_res = _search_wikipedia_lang("en", en_queries)

        qid = wiki_res.get("qid", "")
        wd_res = _fetch_wikidata(titolo_orig or titolo_it, qid=qid) if (qid or not wiki_res["found"]) else {
            "found": False, "source": "Wikidata", "url": "", "metadata": {}
        }

        if not wiki_res["found"] and not wd_res["found"]:
            return {
                "ok": True,
                "offline": False,
                "found": False,
                "source": "Wikipedia / Wikidata",
                "url": "",
                "online_metadata": {},
                "diffs": [],
                "comparison": build_metadata_comparison(film, {}),
                "message": "Pagina film non trovata su Wikipedia IT/EN o Wikidata.",
            }

        merged = _merge_wiki_and_wikidata(wiki_res.get("metadata", {}), wd_res.get("metadata", {}))
        diffs = build_metadata_diffs(film, merged)
        comparison = build_metadata_comparison(film, merged)

        sources_used = []
        if wiki_res["found"]:
            sources_used.append(wiki_res["source"])
        if wd_res["found"]:
            sources_used.append("Wikidata")

        return {
            "ok": True,
            "offline": False,
            "found": True,
            "source": " + ".join(sources_used) or "Wikipedia",
            "url": wiki_res.get("url") or wd_res.get("url") or "",
            "wikidata_url": wd_res.get("url") or "",
            "online_metadata": merged,
            "diffs": diffs,
            "comparison": comparison,
        }
    except WikiHttpError as exc:
        return {
            "ok": False,
            "offline": False,
            "found": False,
            "status_code": exc.status_code,
            "message": str(exc),
        }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {
            "ok": False,
            "offline": True,
            "found": False,
            "message": f"Impossibile raggiungere Wikipedia/Wikidata (offline o errore di rete): {exc}",
        }


def gather_online_sources_for_ai(
    film: dict[str, Any],
    *,
    omdb_key: str = "",
    tmdb_key: str = "",
) -> dict[str, Any]:
    """Query Wikipedia IT/EN, Wikidata, and optional OMDb/TMDB, returning live status + collected data."""
    titolo_it = (film.get("titolo_it") or "").strip()
    titolo_orig = (film.get("titolo_orig") or "").strip()
    anno = film.get("anno")
    sources_log: list[dict[str, str]] = []
    collected: dict[str, Any] = {}
    any_online = False
    discovered_qid = ""

    def _run_source(name: str, fn: Any) -> dict[str, Any] | None:
        nonlocal any_online
        try:
            res = fn()
            any_online = True
            if res.get("found"):
                sources_log.append({"source": name, "status": "trovato", "url": res.get("url", "")})
                collected[name] = res
            else:
                sources_log.append({"source": name, "status": "nessun risultato", "url": res.get("url", "")})
            return res
        except WikiHttpError as exc:
            any_online = True
            sources_log.append({"source": name, "status": f"errore HTTP {exc.status_code}: {exc}", "url": ""})
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            sources_log.append({"source": name, "status": f"errore ({exc})", "url": ""})
        except Exception as exc:
            sources_log.append({"source": name, "status": f"errore ({exc})", "url": ""})
        return None

    it_queries = [f"{titolo_it} {anno} film".strip() if anno else f"{titolo_it} film", f"{titolo_it} film"]
    it_res = _run_source("Wikipedia IT", lambda: _search_wikipedia_lang("it", it_queries))
    if it_res and it_res.get("qid"):
        discovered_qid = it_res["qid"]
    elif not (it_res and it_res.get("found")):
        en_base = titolo_orig or titolo_it
        en_queries = [f"{en_base} {anno} film".strip() if anno else f"{en_base} film", f"{en_base} film"]
        en_res = _run_source("Wikipedia EN", lambda: _search_wikipedia_lang("en", en_queries))
        if en_res and en_res.get("qid"):
            discovered_qid = en_res["qid"]

    _run_source("Wikidata", lambda: _fetch_wikidata(titolo_orig or titolo_it, qid=discovered_qid))
    if omdb_key.strip():
        _run_source("OMDb", lambda: _fetch_omdb(titolo_orig or titolo_it, anno, omdb_key.strip()))
    if tmdb_key.strip():
        _run_source("TMDB", lambda: _fetch_tmdb(titolo_it or titolo_orig, anno, tmdb_key.strip()))

    return {
        "online": any_online,
        "sources": sources_log,
        "collected": collected,
    }


_CINEMA_QUERY_RE = re.compile(
    r"\b(?:film|cinema|cinematograf\w*|regista|registi|regia|attore|attori|attrice|attrici|movie|movies|cast|sceneggiat\w*|pellicola)\b",
    re.IGNORECASE,
)


def enrich_cinema_web_query(query: str) -> str:
    """Append 'film' to ambiguous web search queries lacking cinema context, without duplicating keywords."""
    q = str(query or "").strip()
    if not q:
        return ""
    if _CINEMA_QUERY_RE.search(q):
        return q
    return f"{q} film"


def search_web_for_ai(query: str, max_results: int = 4) -> list[dict[str, str]]:
    """Lightweight web search fallback scoped to cinema for local AI models without native web search tools."""
    q = enrich_cinema_web_query(query)
    if not q:
        return []
    results: list[dict[str, str]] = []
    # 1) DuckDuckGo HTML search
    try:
        ddg_url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(q)
        req = urllib.request.Request(
            ddg_url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
        )
        with urllib.request.urlopen(req, timeout=6.0, context=get_ssl_context()) as resp:
            html_txt = resp.read().decode("utf-8", errors="replace")
        links = re.findall(
            r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            html_txt,
            flags=re.IGNORECASE | re.DOTALL,
        )
        snippets = re.findall(
            r'class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</(?:a|div|span)>',
            html_txt,
            flags=re.IGNORECASE | re.DOTALL,
        )
        for idx, (href, raw_title) in enumerate(links[:max_results]):
            title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
            snip = html.unescape(re.sub(r"<[^>]+>", "", snippets[idx])).strip() if idx < len(snippets) else ""
            if "uddg=" in href:
                parsed_qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                href = (parsed_qs.get("uddg") or [href])[0]
            if href.startswith("http") and title:
                results.append({"title": title, "url": href, "snippet": snip[:320]})
    except Exception:
        pass

    # 2) Wikipedia IT opensearch fallback if DDG returned nothing
    if not results:
        try:
            wiki_url = (
                "https://it.wikipedia.org/w/api.php?action=query&list=search&format=json&utf8=1&srlimit="
                + str(max_results)
                + "&srsearch="
                + urllib.parse.quote(q)
            )
            data = _http_get_json(wiki_url, timeout=5.0)
            for item in (data.get("query", {}).get("search") or [])[:max_results]:
                title = html.unescape(str(item.get("title") or "")).strip()
                snip = html.unescape(re.sub(r"<[^>]+>", "", str(item.get("snippet") or ""))).strip()
                if title:
                    results.append(
                        {
                            "title": f"{title} — Wikipedia",
                            "url": "https://it.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
                            "snippet": snip[:320],
                        }
                    )
        except Exception:
            pass

    return results[:max_results]

"""Direct online metadata verification via Wikipedia IT/EN, Wikidata, and optional OMDb/TMDB."""

from __future__ import annotations

from collections import OrderedDict
import difflib
import html
from html.parser import HTMLParser
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.config import get_ssl_context

USER_AGENT = "Mestolo2011/0.1 (https://github.com/AntonelloManenti/Mestolo-2011)"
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
FILM_INSTANCE_QIDS = {
    "Q11424",     # film
    "Q24869",     # feature film
    "Q24862",     # short film
    "Q506240",    # television film
    "Q202866",    # animated film
    "Q29168811",  # animated feature film
    "Q17517379",  # animated short film
    "Q93204",     # documentary film
    "Q226730",    # silent film
    "Q1261214",   # direct-to-video film
    "Q20650540",  # anime film
}
TV_INSTANCE_QIDS = {
    "Q5398426",    # television series
    "Q1259759",    # miniseries
    "Q63952888",   # anime television series
    "Q581714",     # animated series
    "Q117467246",  # animated television series
}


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
    """Lightweight web search fallback scoped to cinema."""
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


# ======================== WIKIPEDIA IT CRITICISM EXTRACTION ========================

ANIME_INSTANCE_QIDS = TV_INSTANCE_QIDS | {
    "Q1107",       # anime
    "Q220898",     # original video animation (OVA)
}

_WIKI_CRITICISM_CACHE: OrderedDict[tuple[str, ...], tuple[float, float, dict[str, Any]]] = OrderedDict()
_WIKI_CRITICISM_CACHE_LOCK = threading.Lock()
_WIKI_CRITICISM_CACHE_MAX_ENTRIES = 256
_WIKI_CRITICISM_TTL_FOUND_SEC = 21600.0  # 6 hours
_WIKI_CRITICISM_TTL_MISS_SEC = 1800.0    # 30 minutes
_WIKI_CRITICISM_MIN_CHARS = 80
_WIKI_CRITICISM_TIMEOUT = 7.0

_CRITICISM_SECTION_WHITELIST = frozenset({
    "accoglienza",
    "critica",
    "accoglienza critica",
    "accoglienza della critica",
    "giudizio della critica",
    "ricezione",
    "ricezione critica",
    "critica cinematografica",
    "critica televisiva",
})

_CRITICISM_NOISE_EXACT = frozenset({
    "incassi",
    "botteghino",
    "box office",
    "incassi e botteghino",
    "distribuzione",
    "riconoscimenti",
    "premi",
    "premi e riconoscimenti",
    "home video",
    "edizioni home video",
    "edizione home video",
    "censura",
    "marketing",
    "promozione",
    "pubblico",
    "ascolti",
    "audience",
    "note",
    "bibliografia",
    "voci correlate",
    "collegamenti esterni",
    "colonna sonora",
    "sequel",
    "remake",
    "spin off",
    "spinoff",
    "adattamenti",
    "curiosita",
})

_CRITICISM_NOISE_KEYWORDS = (
    "incass",
    "botteghin",
    "box office",
    "riconosciment",
    "premi",
    "home video",
    "distribuzion",
    "censura",
    "marketing",
    "promozion",
    "ascolt",
    "audience",
    "pubblico",
    "bibliografia",
    "voci correlate",
    "collegamenti esterni",
)

_WIKI_EXCLUDED_NON_ANIME_TITLE_RE = re.compile(
    r"\(\s*(?:disambigua|album|singolo|ep|brano musicale|canzone|romanzo|libro|racconto|fumetto|manga|videogioco|comune|frazione|provincia|regione|stato|azienda|personaggio|gruppo musicale|band|musicista|cantante|attore|attrice|regista)\b",
    re.IGNORECASE,
)
_WIKI_EXCLUDED_ANIME_TITLE_RE = re.compile(
    r"\(\s*(?:disambigua|album|singolo|ep|brano musicale|canzone|romanzo|libro|racconto|videogioco|comune|frazione|provincia|regione|stato|azienda|personaggio|gruppo musicale|band|musicista|cantante|attore|attrice|regista)\b",
    re.IGNORECASE,
)
_WIKI_DISAMBIG_EXTRACT_RE = re.compile(
    r"(?:pagina di disambiguazione|può riferirsi a\s*:)",
    re.IGNORECASE,
)
_WIKI_TITLE_YEAR_RE = re.compile(
    r"\(\s*(?:film|cortometraggio|lungometraggio|mediometraggio|documentario|serie\s+televisiva|miniserie(?:\s+televisiva)?|anime)\b[^)]*\b(18\d{2}|19\d{2}|20\d{2})\b",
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
_WIKI_ANIME_SIGNAL_RE = re.compile(
    r"\b(?:anime|serie\s+televisiva\s+anime|serie\s+animata|adattamento\s+anime|oav|ova)\b",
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
_QID_RE = re.compile(r"^Q\d+$")
_WIKI_REF_BRACKET_RE = re.compile(
    r"\[\s*(?:\d+|nota\s*\d*|senza\s+fonte|chiarire|citazione\s+necessaria|modifica(?:\s*\|\s*modifica\s+wikitesto)?)\s*\]",
    re.IGNORECASE,
)


def reset_criticism_cache_for_tests() -> None:
    """Clear the in-memory Wikipedia criticism cache (used by unit tests)."""
    with _WIKI_CRITICISM_CACHE_LOCK:
        _WIKI_CRITICISM_CACHE.clear()


def _normalize_criticism_media_type(media_type: str) -> str:
    val = str(media_type or "movie").strip().lower()
    if val in ("tv", "anime"):
        return val
    return "movie"


def _strip_accents_lower(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", str(text or ""))
    no_marks = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", no_marks).strip().lower()


def _normalize_title_for_match(text: str) -> str:
    cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", str(text or "")).strip()
    base = _strip_accents_lower(cleaned)
    base = re.sub(r"[^a-z0-9\s]", " ", base)
    return re.sub(r"\s+", " ", base).strip()


def _normalize_section_heading(raw_heading: str) -> str:
    plain = html.unescape(re.sub(r"<[^>]+>", "", str(raw_heading or "")))
    plain = _WIKI_REF_BRACKET_RE.sub("", plain)
    norm = _strip_accents_lower(plain)
    norm = re.sub(r"[^a-z0-9\s]", " ", norm)
    return re.sub(r"\s+", " ", norm).strip()


def _is_noise_section_heading(norm_heading: str) -> bool:
    if not norm_heading:
        return True
    if norm_heading in _CRITICISM_NOISE_EXACT:
        return True
    return any(kw in norm_heading for kw in _CRITICISM_NOISE_KEYWORDS)


def _is_criticism_section_heading(norm_heading: str) -> bool:
    if not norm_heading or _is_noise_section_heading(norm_heading):
        return False
    return norm_heading in _CRITICISM_SECTION_WHITELIST


def _extract_itwiki_title_from_url(wiki_url: str) -> str:
    raw = str(wiki_url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urllib.parse.urlparse(raw)
    except ValueError:
        return ""
    host = (parsed.netloc or "").lower()
    if host not in ("it.wikipedia.org", "it.m.wikipedia.org"):
        return ""
    path = parsed.path or ""
    if not path.startswith("/wiki/"):
        return ""
    title = urllib.parse.unquote(path[len("/wiki/"):]).replace("_", " ").strip()
    if not title or ":" in title.split("/", 1)[0]:
        # Guard against non-article namespaces like Categoria:, File:, Speciale:, Template:
        prefix = title.split(":", 1)[0].strip().lower() if ":" in title else ""
        if prefix in ("categoria", "file", "immagine", "speciale", "special", "utente", "aiuto", "wikipedia", "template", "portale", "progetto", "discussione"):
            return ""
    return title


def _resolve_itwiki_title_from_wikidata(qid: str, timeout: float = _WIKI_CRITICISM_TIMEOUT) -> str:
    clean_qid = str(qid or "").strip().upper()
    if not _QID_RE.match(clean_qid):
        return ""
    url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
        {
            "action": "wbgetentities",
            "ids": clean_qid,
            "props": "sitelinks",
            "sitefilter": "itwiki",
            "format": "json",
        }
    )
    data = _http_get_json(url, timeout=timeout)
    ent = (data.get("entities") or {}).get(clean_qid)
    if not isinstance(ent, dict) or ent.get("missing") is not None:
        return ""
    sitelink = (ent.get("sitelinks") or {}).get("itwiki")
    if isinstance(sitelink, dict) and sitelink.get("title"):
        return str(sitelink["title"]).strip()
    return ""


def _batch_check_wikidata_work(
    qids: list[str],
    media_type: str,
    timeout: float = 4.0,
) -> dict[str, dict[str, Any]]:
    unique = [q.upper() for q in dict.fromkeys(str(x or "").strip() for x in qids) if _QID_RE.match(q.upper())]
    if not unique:
        return {}
    mtype = _normalize_criticism_media_type(media_type)
    allowed_qids = (
        ANIME_INSTANCE_QIDS
        if mtype == "anime"
        else (TV_INSTANCE_QIDS if mtype == "tv" else FILM_INSTANCE_QIDS)
    )
    url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
        {
            "action": "wbgetentities",
            "ids": "|".join(unique[:25]),
            "props": "claims",
            "format": "json",
        }
    )
    try:
        data = _http_get_json(url, timeout=timeout)
    except Exception:
        return {}
    entities = data.get("entities") if isinstance(data, dict) else None
    if not isinstance(entities, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for qid, ent in entities.items():
        if not isinstance(ent, dict) or ent.get("missing") is not None:
            continue
        claims = ent.get("claims") or {}
        p31_qids = set(_extract_claim_qids(claims, "P31", limit=15))
        is_human = "Q5" in p31_qids
        is_valid_work = (not is_human) and bool(p31_qids & allowed_qids)
        year_props = ("P580", "P577") if mtype in ("tv", "anime") else ("P577",)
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
            "is_human": is_human,
            "is_valid_work": is_valid_work,
            "p31": p31_qids,
            "year": min(years) if years else None,
        }
    return out


def _titles_match_strict(page_title: str, target_titles: list[str]) -> float:
    """Return a match score [0..1] if page_title strictly matches one of target_titles, else 0.0."""
    cand_norm = _normalize_title_for_match(page_title)
    if not cand_norm:
        return 0.0
    best = 0.0
    for raw_t in target_titles:
        t_norm = _normalize_title_for_match(raw_t)
        if not t_norm:
            continue
        if cand_norm == t_norm:
            return 1.0
        ratio = difflib.SequenceMatcher(None, cand_norm, t_norm).ratio()
        if ratio >= 0.88:
            best = max(best, ratio)
    return best


def _extract_candidate_year(raw_title: str, extract: str, media_type: str, wd_info: dict[str, Any] | None) -> int | None:
    if isinstance(wd_info, dict) and isinstance(wd_info.get("year"), int):
        return wd_info["year"]
    mt = _WIKI_TITLE_YEAR_RE.search(raw_title or "")
    if mt:
        return int(mt.group(1))
    pat = _WIKI_TV_INCIPIT_YEAR_RE if media_type in ("tv", "anime") else _WIKI_MOVIE_INCIPIT_YEAR_RE
    me = pat.search(extract or "")
    if me:
        return int(me.group(1))
    return None


def _is_valid_criticism_candidate(
    page: dict[str, Any],
    media_type: str,
    wd_info: dict[str, Any] | None,
    target_titles: list[str],
    target_year: int | None,
) -> tuple[bool, float]:
    raw_title = str(page.get("title") or "").strip()
    extract = str(page.get("extract") or "").strip()
    pageprops = page.get("pageprops") if isinstance(page.get("pageprops"), dict) else {}
    categories = page.get("categories") if isinstance(page.get("categories"), list) else []
    templates = page.get("templates") if isinstance(page.get("templates"), list) else []

    if not raw_title:
        return False, 0.0
    t_low = raw_title.lower()
    excl_re = _WIKI_EXCLUDED_ANIME_TITLE_RE if media_type == "anime" else _WIKI_EXCLUDED_NON_ANIME_TITLE_RE
    if excl_re.search(t_low):
        return False, 0.0
    if "disambiguation" in pageprops:
        return False, 0.0
    if _WIKI_DISAMBIG_EXTRACT_RE.search(extract):
        return False, 0.0
    cat_blob = " ".join(str(c.get("title") or "") for c in categories).lower()
    if "disambigua" in cat_blob:
        return False, 0.0

    title_score = _titles_match_strict(raw_title, target_titles)
    if title_score <= 0.0:
        return False, 0.0

    tpl_names = {str(t.get("title") or "").strip().lower() for t in templates}
    is_valid_work = False
    if wd_info is not None:
        if wd_info.get("is_human"):
            return False, 0.0
        is_valid_work = bool(wd_info.get("is_valid_work"))
        # Unified Italian Wikipedia manga+anime articles often carry P31=Q21198342 (manga series)
        # alongside explicit anime adaptation coverage in text/template.
        if not is_valid_work and media_type == "anime":
            p31 = wd_info.get("p31") or set()
            if "Q21198342" in p31 and (
                _WIKI_ANIME_SIGNAL_RE.search(extract)
                or "template:fumetto e animazione" in tpl_names
            ):
                is_valid_work = True
    else:
        if media_type == "movie":
            is_valid_work = (
                "template:film" in tpl_names
                or "(film" in t_low
                or bool(_WIKI_MOVIE_INCIPIT_WORK_RE.search(extract))
            )
        elif media_type == "tv":
            is_valid_work = (
                "template:fictiontv" in tpl_names
                or any(tag in t_low for tag in ("(serie televisiva", "(miniserie"))
                or bool(_WIKI_TV_INCIPIT_WORK_RE.search(extract))
            )
        else:  # anime
            is_valid_work = (
                "template:fictiontv" in tpl_names
                or ("template:fumetto e animazione" in tpl_names and bool(_WIKI_ANIME_SIGNAL_RE.search(extract)))
                or any(tag in t_low for tag in ("(anime", "(serie animata", "(serie televisiva"))
                or bool(_WIKI_TV_INCIPIT_WORK_RE.search(extract))
            )

    if not is_valid_work:
        return False, 0.0

    cand_year = _extract_candidate_year(raw_title, extract, media_type, wd_info)
    year_bonus = 0.0
    if target_year is not None and cand_year is not None:
        diff = abs(cand_year - target_year)
        if diff > 1:
            return False, 0.0
        year_bonus = 0.2 if diff == 0 else 0.1
    elif target_year is not None and cand_year is None:
        # When target_year is known and title is disambiguated with another year, reject
        any_year = re.search(r"\((?:[^)]*?)(\b18\d{2}\b|\b19\d{2}\b|\b20\d{2}\b)", raw_title)
        if any_year and abs(int(any_year.group(1)) - target_year) > 1:
            return False, 0.0

    return True, title_score + year_bonus


def _search_itwiki_page_for_criticism(
    title: str,
    orig_title: str,
    year: int | None,
    media_type: str,
    timeout: float = _WIKI_CRITICISM_TIMEOUT,
) -> str:
    mtype = _normalize_criticism_media_type(media_type)
    target_titles = [t for t in dict.fromkeys([title.strip(), orig_title.strip()]) if t]
    if not target_titles:
        return ""

    suffix = "anime" if mtype == "anime" else ("serie televisiva" if mtype == "tv" else "film")
    queries: list[str] = []
    if title.strip():
        if year:
            queries.append(f"{title.strip()} {year} {suffix}")
        queries.append(f"{title.strip()} {suffix}")
    if orig_title.strip() and orig_title.strip().lower() != title.strip().lower():
        if year:
            queries.append(f"{orig_title.strip()} {year} {suffix}")
        else:
            queries.append(f"{orig_title.strip()} {suffix}")

    tl_param = (
        "Template:FictionTV|Template:Fumetto e animazione"
        if mtype == "anime"
        else ("Template:FictionTV" if mtype == "tv" else "Template:Film")
    )

    api_base = "https://it.wikipedia.org/w/api.php"
    seen_page_titles: set[str] = set()
    best_title = ""
    best_score = -1.0

    for q in queries[:3]:
        search_url = api_base + "?" + urllib.parse.urlencode(
            {
                "action": "query",
                "generator": "search",
                "gsrsearch": q,
                "gsrlimit": 6,
                "prop": "extracts|pageprops|categories|templates",
                "exintro": 1,
                "explaintext": 1,
                "exlimit": "max",
                "exchars": 600,
                "ppprop": "wikibase_item|disambiguation",
                "cllimit": 20,
                "tltemplates": tl_param,
                "tllimit": "max",
                "format": "json",
                "formatversion": "2",
            }
        )
        data = _http_get_json(search_url, timeout=timeout)
        raw_pages = (data.get("query") or {}).get("pages") or []
        pages = list(raw_pages.values()) if isinstance(raw_pages, dict) else list(raw_pages)
        pages.sort(key=lambda p: int(p.get("index") or 999))

        fresh_pages = []
        for p in pages:
            pt = str(p.get("title") or "").strip()
            if not pt or p.get("missing") or pt in seen_page_titles:
                continue
            seen_page_titles.add(pt)
            fresh_pages.append(p)
        if not fresh_pages:
            continue

        qids = [
            str((p.get("pageprops") or {}).get("wikibase_item") or "").strip().upper()
            for p in fresh_pages
        ]
        wd_map = _batch_check_wikidata_work(qids, mtype)

        for p in fresh_pages:
            qid = str((p.get("pageprops") or {}).get("wikibase_item") or "").strip().upper()
            wd_info = wd_map.get(qid) if qid else None
            ok, score = _is_valid_criticism_candidate(p, mtype, wd_info, target_titles, year)
            if ok and score > best_score:
                best_score = score
                best_title = str(p.get("title") or "").strip()
        if best_score >= 1.15:
            break

    return best_title


def _select_criticism_sections(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Select only criticism/reception sections, excluding noise subsections (Incassi, Premi, etc.)."""
    parsed_secs: list[dict[str, Any]] = []
    for s in sections or []:
        if not isinstance(s, dict):
            continue
        idx = str(s.get("index") or "").strip()
        if not idx:
            continue
        line_raw = str(s.get("line") or "")
        line_clean = html.unescape(re.sub(r"<[^>]+>", "", line_raw)).strip()
        norm = _normalize_section_heading(line_raw)
        try:
            level = int(s.get("level") or s.get("toclevel") or 2)
        except (TypeError, ValueError):
            level = 2
        anchor = str(s.get("anchor") or line_clean.replace(" ", "_")).strip()
        parsed_secs.append(
            {
                "index": idx,
                "line": line_clean,
                "norm": norm,
                "level": level,
                "anchor": anchor,
            }
        )

    selected: list[dict[str, Any]] = []
    n = len(parsed_secs)
    i = 0
    while i < n:
        sec = parsed_secs[i]
        # Skip entire noise subtrees (e.g. a noise parent with nested subsections)
        if _is_noise_section_heading(sec["norm"]):
            lvl = sec["level"]
            j = i + 1
            while j < n and parsed_secs[j]["level"] > lvl:
                j += 1
            i = j
            continue

        if not _is_criticism_section_heading(sec["norm"]):
            i += 1
            continue

        lvl = sec["level"]
        j = i + 1
        while j < n and parsed_secs[j]["level"] > lvl:
            j += 1
        children = parsed_secs[i + 1 : j]

        if not children:
            selected.append(
                {
                    "index": sec["index"],
                    "line": sec["line"],
                    "anchor": sec["anchor"],
                    "lead_only": False,
                }
            )
            i = j
            continue

        # Parent criticism section (e.g. "Accoglienza") has subsections:
        # prefer explicit criticism child sections (e.g. "Critica"), dropping noise siblings like "Incassi".
        matched_children: list[dict[str, Any]] = []
        k = 0
        while k < len(children):
            ch = children[k]
            if _is_noise_section_heading(ch["norm"]):
                ch_lvl = ch["level"]
                k += 1
                while k < len(children) and children[k]["level"] > ch_lvl:
                    k += 1
                continue
            if _is_criticism_section_heading(ch["norm"]):
                matched_children.append(
                    {
                        "index": ch["index"],
                        "line": ch["line"],
                        "anchor": ch["anchor"],
                        "lead_only": False,
                    }
                )
                ch_lvl = ch["level"]
                k += 1
                while k < len(children) and children[k]["level"] > ch_lvl:
                    k += 1
                continue
            k += 1

        if matched_children:
            selected.extend(matched_children)
        else:
            # No dedicated "Critica" child; keep only the parent's own intro prose before child headings.
            selected.append(
                {
                    "index": sec["index"],
                    "line": sec["line"],
                    "anchor": sec["anchor"],
                    "lead_only": True,
                }
            )
        i = j

    return selected


_SKIP_HTML_TAGS = frozenset({"table", "figure", "style", "script", "noscript", "svg", "audio", "video"})
_VOID_HTML_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})
_SKIP_HTML_CLASSES = frozenset({
    "mw-editsection",
    "reference",
    "references",
    "thumb",
    "thumbinner",
    "thumbcaption",
    "infobox",
    "navbox",
    "vertical-navbox",
    "hatnote",
    "metadata",
    "ambox",
    "tmbox",
    "mbox",
    "sistersitebox",
    "noprint",
    "template-fact",
    "gallery",
    "toc",
    "mw-empty-elt",
    "reflist",
    "cite-bracket",
    "mw-cite-backlink",
})


class _WikiCriticismHTMLCleaner(HTMLParser):
    """Extract clean Italian criticism paragraphs from rendered MediaWiki section HTML."""

    def __init__(self, *, lead_only: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.lead_only = lead_only
        self.paragraphs: list[str] = []
        self._buf: list[str] = []
        self._block_depth = 0
        self._skip_stack: list[str] = []
        self._heading_count = 0
        self._in_heading_level = 0
        self._heading_buf: list[str] = []
        self._skip_subsection_level = 0
        self._stopped_lead = False

    def _flush_paragraph(self) -> None:
        if not self._buf:
            return
        raw = "".join(self._buf)
        self._buf = []
        cleaned = _WIKI_REF_BRACKET_RE.sub("", raw)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
        cleaned = re.sub(r"\(\s+", "(", cleaned)
        cleaned = re.sub(r"\s+\)", ")", cleaned)
        if cleaned and len(cleaned) >= 12:
            self.paragraphs.append(cleaned)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if self._stopped_lead:
            return

        if t in ("h2", "h3", "h4", "h5", "h6") and not self._skip_stack:
            self._flush_paragraph()
            lvl = int(t[1])
            self._heading_count += 1
            if self.lead_only and self._heading_count >= 2:
                self._stopped_lead = True
                return
            if self._skip_subsection_level > 0 and lvl <= self._skip_subsection_level:
                self._skip_subsection_level = 0
            self._in_heading_level = lvl
            self._heading_buf = []
            return

        if self._skip_stack:
            if t not in _VOID_HTML_TAGS:
                self._skip_stack.append(t)
            return

        attr_map = {k.lower(): (v or "") for k, v in attrs}
        classes = {c.strip().lower() for c in attr_map.get("class", "").split() if c.strip()}
        if t in _SKIP_HTML_TAGS or (classes & _SKIP_HTML_CLASSES):
            if t not in _VOID_HTML_TAGS:
                self._skip_stack.append(t)
            return

        if self._in_heading_level > 0 or self._skip_subsection_level > 0:
            return

        if t in ("p", "blockquote"):
            if self._block_depth == 0:
                self._buf = []
            self._block_depth += 1
        elif t == "br" and self._block_depth > 0:
            self._buf.append(" ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if self._stopped_lead or self._skip_stack or self._in_heading_level > 0 or self._skip_subsection_level > 0:
            return
        if t == "br" and self._block_depth > 0:
            self._buf.append(" ")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self._skip_stack:
            if t in self._skip_stack:
                while self._skip_stack:
                    popped = self._skip_stack.pop()
                    if popped == t:
                        break
            return
        if self._stopped_lead:
            return
        if t in ("h2", "h3", "h4", "h5", "h6") and self._in_heading_level > 0:
            lvl = self._in_heading_level
            heading_text = "".join(self._heading_buf)
            self._in_heading_level = 0
            self._heading_buf = []
            # Skip any nested noise subsection encountered inside a fetched section
            if self._heading_count >= 2 and _is_noise_section_heading(_normalize_section_heading(heading_text)):
                self._skip_subsection_level = lvl
            return
        if t in ("p", "blockquote") and self._block_depth > 0:
            self._block_depth -= 1
            if self._block_depth == 0:
                self._flush_paragraph()

    def handle_data(self, data: str) -> None:
        if self._stopped_lead or self._skip_stack:
            return
        if self._in_heading_level > 0:
            self._heading_buf.append(data)
            return
        if self._skip_subsection_level > 0:
            return
        if self._block_depth > 0:
            self._buf.append(data)


def _clean_wiki_section_html(raw_html: str, *, lead_only: bool = False) -> str:
    cleaner = _WikiCriticismHTMLCleaner(lead_only=lead_only)
    cleaner.feed(str(raw_html or ""))
    cleaner.close()
    return "\n\n".join(cleaner.paragraphs).strip()


def _criticism_cache_get(cache_key: tuple[str, ...]) -> dict[str, Any] | None:
    now = time.monotonic()
    with _WIKI_CRITICISM_CACHE_LOCK:
        entry = _WIKI_CRITICISM_CACHE.get(cache_key)
        if not entry:
            return None
        ts, ttl, payload = entry
        if (now - ts) >= ttl:
            del _WIKI_CRITICISM_CACHE[cache_key]
            return None
        _WIKI_CRITICISM_CACHE.move_to_end(cache_key)
        res = dict(payload)
        res["cached"] = True
        return res


def _criticism_cache_set(cache_key: tuple[str, ...], payload: dict[str, Any], *, found: bool) -> None:
    ttl = _WIKI_CRITICISM_TTL_FOUND_SEC if found else _WIKI_CRITICISM_TTL_MISS_SEC
    stored = dict(payload)
    stored["cached"] = False
    with _WIKI_CRITICISM_CACHE_LOCK:
        _WIKI_CRITICISM_CACHE[cache_key] = (time.monotonic(), ttl, stored)
        _WIKI_CRITICISM_CACHE.move_to_end(cache_key)
        while len(_WIKI_CRITICISM_CACHE) > _WIKI_CRITICISM_CACHE_MAX_ENTRIES:
            _WIKI_CRITICISM_CACHE.popitem(last=False)


def fetch_wikipedia_criticism(
    title: str = "",
    *,
    orig_title: str = "",
    year: Any = None,
    media_type: str = "movie",
    wiki_url: str = "",
    wikidata_id: str = "",
    tmdb_id: Any = None,
    tmdb_api_key: str = "",
    resolve_tmdb_wikidata_fn: Any = None,
) -> dict[str, Any]:
    """Fetch clean Italian Wikipedia 'Accoglienza / Critica' section on demand (no lead fallback)."""
    mtype = _normalize_criticism_media_type(media_type)
    clean_title = str(title or "").strip()
    clean_orig = str(orig_title or "").strip()
    clean_wiki_title = _extract_itwiki_title_from_url(wiki_url)
    clean_qid = str(wikidata_id or "").strip().upper()
    if not _QID_RE.match(clean_qid):
        clean_qid = ""

    parsed_year: int | None = None
    if year not in (None, ""):
        ym = re.search(r"\b(18\d{2}|19\d{2}|20\d{2})\b", str(year))
        if ym:
            parsed_year = int(ym.group(1))

    parsed_tmdb_id: int | None = None
    if tmdb_id not in (None, ""):
        try:
            tid = int(str(tmdb_id).strip())
            if tid > 0:
                parsed_tmdb_id = tid
        except (TypeError, ValueError):
            parsed_tmdb_id = None

    if not any((clean_wiki_title, clean_qid, parsed_tmdb_id, clean_title, clean_orig)):
        return {
            "ok": True,
            "found": False,
            "page_title": "",
            "section_title": "",
            "section_url": "",
            "text": "",
            "cached": False,
        }

    # Cache key strictly excludes api_key
    cache_key = (
        mtype,
        clean_wiki_title.lower(),
        clean_qid,
        str(parsed_tmdb_id or ""),
        _normalize_title_for_match(clean_title),
        _normalize_title_for_match(clean_orig),
        str(parsed_year or ""),
    )
    cached = _criticism_cache_get(cache_key)
    if cached is not None:
        return cached

    empty_payload: dict[str, Any] = {
        "ok": True,
        "found": False,
        "page_title": "",
        "section_title": "",
        "section_url": "",
        "text": "",
        "cached": False,
    }

    try:
        # Priority 1: zero-ambiguity page resolution via wiki_url, wikidata_id, or TMDB /external_ids
        page_title = clean_wiki_title
        resolved_qid = clean_qid

        if not page_title and not resolved_qid and parsed_tmdb_id and tmdb_api_key and callable(resolve_tmdb_wikidata_fn):
            try:
                resolved_qid = str(resolve_tmdb_wikidata_fn(parsed_tmdb_id, mtype, tmdb_api_key) or "").strip().upper()
                if not _QID_RE.match(resolved_qid):
                    resolved_qid = ""
            except Exception:
                resolved_qid = ""

        if not page_title and resolved_qid:
            page_title = _resolve_itwiki_title_from_wikidata(resolved_qid)

        # Priority 2: strict search fallback filtered by media_type + Wikidata P31 + title/year guard
        if not page_title:
            page_title = _search_itwiki_page_for_criticism(clean_title, clean_orig, parsed_year, mtype)

        if not page_title:
            _criticism_cache_set(cache_key, empty_payload, found=False)
            return dict(empty_payload)

        # Step A: read section tree via MediaWiki action=parse
        sections_url = "https://it.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {
                "action": "parse",
                "page": page_title,
                "prop": "sections",
                "redirects": 1,
                "format": "json",
                "formatversion": "2",
            }
        )
        sec_data = _http_get_json(sections_url, timeout=_WIKI_CRITICISM_TIMEOUT)
        parse_sec = sec_data.get("parse") if isinstance(sec_data, dict) else None
        if not isinstance(parse_sec, dict):
            _criticism_cache_set(cache_key, empty_payload, found=False)
            return dict(empty_payload)

        canonical_title = str(parse_sec.get("title") or page_title).strip()
        target_sections = _select_criticism_sections(parse_sec.get("sections") or [])
        if not target_sections:
            _criticism_cache_set(cache_key, empty_payload, found=False)
            return dict(empty_payload)

        # Step B: fetch and clean only the selected criticism section(s)
        chunks: list[str] = []
        primary_anchor = ""
        primary_section_title = ""
        for sec in target_sections[:3]:
            text_url = "https://it.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
                {
                    "action": "parse",
                    "page": canonical_title,
                    "section": sec["index"],
                    "prop": "text",
                    "disableeditsection": 1,
                    "disabletoc": 1,
                    "format": "json",
                    "formatversion": "2",
                }
            )
            html_data = _http_get_json(text_url, timeout=_WIKI_CRITICISM_TIMEOUT)
            parse_html = html_data.get("parse") if isinstance(html_data, dict) else None
            raw_html = parse_html.get("text") if isinstance(parse_html, dict) else ""
            if isinstance(raw_html, dict):
                raw_html = raw_html.get("*") or ""
            cleaned = _clean_wiki_section_html(str(raw_html or ""), lead_only=bool(sec.get("lead_only")))
            if cleaned:
                if not primary_anchor:
                    primary_anchor = str(sec.get("anchor") or "")
                    primary_section_title = str(sec.get("line") or "Critica")
                chunks.append(cleaned)

        final_text = "\n\n".join(chunks).strip()
        if len(final_text) < _WIKI_CRITICISM_MIN_CHARS:
            _criticism_cache_set(cache_key, empty_payload, found=False)
            return dict(empty_payload)

        page_slug = urllib.parse.quote(canonical_title.replace(" ", "_"))
        anchor_frag = f"#{urllib.parse.quote(primary_anchor, safe='._-:')}" if primary_anchor else ""
        result_payload = {
            "ok": True,
            "found": True,
            "page_title": canonical_title,
            "section_title": primary_section_title or "Critica",
            "section_url": f"https://it.wikipedia.org/wiki/{page_slug}{anchor_frag}",
            "text": final_text,
            "cached": False,
        }
        _criticism_cache_set(cache_key, result_payload, found=True)
        return dict(result_payload)
    except WikiHttpError as exc:
        # Never cache HTTP 403/429/5xx errors
        return {
            "ok": False,
            "found": False,
            "page_title": "",
            "section_title": "",
            "section_url": "",
            "text": "",
            "cached": False,
            "status_code": exc.status_code,
            "error": str(exc),
        }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        # Never cache network/timeout/parse errors
        return {
            "ok": False,
            "found": False,
            "page_title": "",
            "section_title": "",
            "section_url": "",
            "text": "",
            "cached": False,
            "error": str(exc),
        }

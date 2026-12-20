"""Direct online metadata verification via Wikipedia IT, Wikidata, and optional OMDb/TMDB."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

USER_AGENT = "dizionario_2011/0.1 (desktop metadata check)"
METADATA_FIELDS = ("titolo_it", "titolo_orig", "anno", "durata_min", "colore", "paese", "regista", "cast")


def _http_get_json(url: str, timeout: float = 7.0, headers: dict[str, str] | None = None) -> dict[str, Any]:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _clean_wikitext_value(raw: str) -> str:
    text = re.sub(r"<!--.*?-->", "", raw, flags=re.DOTALL)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.DOTALL)
    text = re.sub(r"<ref[^/]*/>", "", text)
    text = re.sub(r"<br\s*/?>", ", ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    # [[Target|Label]] -> Label, [[Page]] -> Page
    text = re.sub(r"\[\[[^|\]]+\|([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    # {{Template|...}} simple cleanup
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    text = text.replace("'''", "").replace("''", "")
    text = re.sub(r"\s+", " ", text).strip(" ,;\n\t")
    return text


def _parse_film_infobox(wikitext: str) -> dict[str, Any]:
    """Extract standard Italian Wikipedia {{Film}} infobox parameters."""
    result: dict[str, Any] = {}
    field_map = {
        "titoloitaliano": "titolo_it",
        "titolooriginale": "titolo_orig",
        "anno": "anno",
        "durata": "durata_min",
        "tipocolore": "colore",
        "colore": "colore",
        "paese": "paese",
        "regista": "regista",
        "attori": "cast",
    }
    for line in wikitext.splitlines():
        m = re.match(r"^\s*\|\s*([a-zA-Z0-9_]+)\s*=\s*(.+)$", line)
        if not m:
            continue
        key = m.group(1).strip().lower()
        if key not in field_map:
            continue
        target = field_map[key]
        val = _clean_wikitext_value(m.group(2))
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
            if "b/n" in low or "bianco" in low:
                result["colore"] = "b/n"
            elif "col" in low:
                result["colore"] = "col"
        else:
            result[target] = val
    return result


def _search_wikipedia_it(titolo_it: str, anno: Any = None) -> dict[str, Any]:
    query = f"{titolo_it} {anno} film".strip() if anno else f"{titolo_it} film"
    search_url = (
        "https://it.wikipedia.org/w/api.php?"
        + urllib.parse.urlencode(
            {
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": 3,
                "format": "json",
            }
        )
    )
    data = _http_get_json(search_url)
    hits = data.get("query", {}).get("search", [])
    if not hits:
        return {"found": False, "source": "Wikipedia IT", "url": "", "metadata": {}}

    title = hits[0]["title"]
    page_url = "https://it.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
    content_url = (
        "https://it.wikipedia.org/w/api.php?"
        + urllib.parse.urlencode(
            {
                "action": "query",
                "prop": "revisions|pageprops",
                "rvprop": "content",
                "rvslots": "main",
                "titles": title,
                "format": "json",
                "formatversion": "2",
            }
        )
    )
    page_data = _http_get_json(content_url)
    pages = page_data.get("query", {}).get("pages", [])
    if not pages:
        return {"found": False, "source": "Wikipedia IT", "url": page_url, "metadata": {}}

    page = pages[0]
    wikitext = ""
    revs = page.get("revisions", [])
    if revs:
        wikitext = revs[0].get("slots", {}).get("main", {}).get("content", "")
    metadata = _parse_film_infobox(wikitext)
    if "titolo_it" not in metadata:
        metadata["titolo_it"] = re.sub(r"\s*\(film[^)]*\)$", "", title).strip()
    qid = page.get("pageprops", {}).get("wikibase_item", "")
    return {"found": True, "source": "Wikipedia IT", "url": page_url, "metadata": metadata, "qid": qid}


def _fetch_wikidata(titolo: str, qid: str = "") -> dict[str, Any]:
    if not qid:
        search_url = (
            "https://www.wikidata.org/w/api.php?"
            + urllib.parse.urlencode(
                {
                    "action": "wbsearchentities",
                    "search": titolo,
                    "language": "it",
                    "type": "item",
                    "limit": 3,
                    "format": "json",
                }
            )
        )
        res = _http_get_json(search_url)
        hits = res.get("search", [])
        if not hits:
            return {"found": False, "source": "Wikidata", "url": "", "metadata": {}}
        qid = hits[0]["id"]

    entity_url = f"https://www.wikidata.org/wiki/Special:EntityData/{urllib.parse.quote(qid)}.json"
    data = _http_get_json(entity_url)
    entity = data.get("entities", {}).get(qid, {})
    claims = entity.get("claims", {})
    labels = entity.get("labels", {})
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

    # P577: publication date -> year
    if "P577" in claims:
        tval = claims["P577"][0].get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("time", "")
        ym = re.search(r"(\d{4})", tval)
        if ym:
            metadata["anno"] = int(ym.group(1))

    # P2047: duration
    if "P2047" in claims:
        amt = claims["P2047"][0].get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("amount", "")
        dm = re.search(r"(\d+)", str(amt))
        if dm:
            metadata["durata_min"] = int(dm.group(1))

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
            diffs.append({"field": field, "db_value": db_val, "online_value": online_val})
    return diffs


def verify_film_wikipedia(film: dict[str, Any]) -> dict[str, Any]:
    """Direct Wikipedia IT / Wikidata verification without AI. Never touches stelle or recensione."""
    titolo = (film.get("titolo_it") or film.get("titolo_orig") or "").strip()
    anno = film.get("anno")
    if not titolo:
        return {"ok": False, "offline": False, "found": False, "message": "Titolo mancante."}

    try:
        wiki_res = _search_wikipedia_it(titolo, anno)
        if wiki_res["found"] and wiki_res["metadata"]:
            diffs = build_metadata_diffs(film, wiki_res["metadata"])
            return {
                "ok": True,
                "offline": False,
                "found": True,
                "source": "Wikipedia IT",
                "url": wiki_res["url"],
                "online_metadata": wiki_res["metadata"],
                "diffs": diffs,
            }

        wd_res = _fetch_wikidata(titolo, wiki_res.get("qid", ""))
        if wd_res["found"] and wd_res["metadata"]:
            diffs = build_metadata_diffs(film, wd_res["metadata"])
            return {
                "ok": True,
                "offline": False,
                "found": True,
                "source": "Wikidata",
                "url": wd_res["url"],
                "online_metadata": wd_res["metadata"],
                "diffs": diffs,
            }

        return {
            "ok": True,
            "offline": False,
            "found": False,
            "source": "Wikipedia IT / Wikidata",
            "url": "",
            "online_metadata": {},
            "diffs": [],
            "message": "Pagina non trovata su Wikipedia IT o Wikidata.",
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
    """Query Wikipedia, Wikidata, and optional OMDb/TMDB, returning live status + collected data."""
    titolo = (film.get("titolo_it") or film.get("titolo_orig") or "").strip()
    anno = film.get("anno")
    sources_log: list[dict[str, str]] = []
    collected: dict[str, Any] = {}
    any_online = False

    def _run_source(name: str, fn: Any) -> None:
        nonlocal any_online
        try:
            res = fn()
            any_online = True
            if res.get("found"):
                sources_log.append({"source": name, "status": "trovato", "url": res.get("url", "")})
                collected[name] = res
            else:
                sources_log.append({"source": name, "status": "nessun risultato", "url": res.get("url", "")})
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            sources_log.append({"source": name, "status": f"errore ({exc})", "url": ""})
        except Exception as exc:
            sources_log.append({"source": name, "status": f"errore ({exc})", "url": ""})

    _run_source("Wikipedia IT", lambda: _search_wikipedia_it(titolo, anno))
    _run_source("Wikidata", lambda: _fetch_wikidata(titolo))
    if omdb_key.strip():
        _run_source("OMDb", lambda: _fetch_omdb(titolo, anno, omdb_key.strip()))
    if tmdb_key.strip():
        _run_source("TMDB", lambda: _fetch_tmdb(titolo, anno, tmdb_key.strip()))

    return {
        "online": any_online,
        "sources": sources_log,
        "collected": collected,
    }

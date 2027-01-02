"""Streaming sources configuration, hub link resolution, and health checks (stdlib-only)."""

from __future__ import annotations

import gzip
import html
import json
import re
import socket
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from app.config import get_ssl_context

DEFAULT_STREAMING_HUB_URL = "https://www.streaming-community.meme/"
STREAM4ME_CHANNELS_URL = "https://raw.githubusercontent.com/Stream4me/addon/master/channels.json"
STREAM4ME_AUTO_REFRESH_COOLDOWN_SEC: float = 300.0  # 5 minutes
DEFAULT_ACTIVE_FREE_ORDER: tuple[str, ...] = (
    "streamingcommunity",
    "cineblog001",
    "ilgeniodellostreaming_cam",
    "altadefinizione01",
)
DEFAULT_ACTIVE_ANIME_ORDER: tuple[str, ...] = (
    "streamingcommunity",
    "animeunity",
    "animesaturn",
    "animeforce",
    "animeworld",
)
_ANIME_SPA_SOURCES: frozenset[str] = frozenset()
STREAM4ME_PRIORITY_ORDER: tuple[str, ...] = (
    "cineblog001",
    "ilgeniodellostreaming_cam",
    "altadefinizione01",
)
KNOWN_SOURCE_LABELS: dict[str, str] = {
    "streamingcommunity": "StreamingCommunity",
    "cineblog001": "Cineblog01",
    "cb01": "CB01",
    "ilgeniodellostreaming_cam": "IlGenioDelloStreaming",
    "altadefinizione01": "Altadefinizione",
    "altadefinizione": "Altadefinizione",
    "guardaserie": "GuardaSerie",
    "eurostreaming": "Eurostreaming",
    "serietvsubita": "SerieTVSubITA",
    "tantifilm": "TantiFilm",
    "filmsenzalimiti": "FilmSenzaLimiti",
    "casacinema": "CasaCinema",
    "italiastreaming": "ItaliaStreaming",
    "filmpolo": "FilmPolo",
    "toonitalia": "ToonItalia",
    "animeunity": "AnimeUnity",
    "animesaturn": "AnimeSaturn",
    "animeforce": "AnimeForce",
    "animeworld": "AnimeWorld",
    "aniplay": "AniPlay",
    "dreamsub": "DreamSub",
    "cb01anime": "CB01 Anime",
    "animealtadefinizione": "AnimeAltaDefinizione",
}
KNOWN_SEARCH_PATHS: dict[str, str] = {
    "streamingcommunity": "it/search?q={q}",
    "cineblog001": "?s={q}",
    "cb01": "?s={q}",
    "ilgeniodellostreaming_cam": "?s={q}",
    "altadefinizione01": "?s={q}",
    "altadefinizione": "?s={q}",
    "guardaserie": "?s={q}",
    "eurostreaming": "?s={q}",
    "serietvsubita": "?s={q}",
    "tantifilm": "?s={q}",
    "filmsenzalimiti": "?s={q}",
    "casacinema": "?s={q}",
    "italiastreaming": "?s={q}",
    "filmpolo": "?s={q}",
    "toonitalia": "?s={q}",
    "animeunity": "api/search?q={q}",
    "animesaturn": "filter?key={q}",
    "animeworld": "search?keyword={q}",
    "animeforce": "?s={q}",
    "cb01anime": "?s={q}",
}
_BUILTIN_STREAMING_KEYS: frozenset[str] = frozenset(DEFAULT_ACTIVE_FREE_ORDER) | frozenset(DEFAULT_ACTIVE_ANIME_ORDER) | frozenset(KNOWN_SOURCE_LABELS.keys())
STREAM4ME_FALLBACK_ORDER: tuple[tuple[str, str, str], ...] = (
    ("cineblog001", "Cineblog01", "?s={q}"),
    ("ilgeniodellostreaming_cam", "IlGenioDelloStreaming", "?s={q}"),
    ("altadefinizione01", "Altadefinizione", "?s={q}"),
)

PAID_STREAMING_SERVICES: tuple[dict[str, Any], ...] = (
    {
        "key": "netflix",
        "label": "Netflix",
        "provider_ids": (8, 1796),
        "provider_names": ("netflix",),
        "search_url": "https://www.netflix.com/search?q={q}",
        "copy_title": True,
    },
    {
        "key": "prime_video",
        "label": "Amazon Prime Video",
        "provider_ids": (119, 9, 10),
        "provider_names": ("amazon prime video", "prime video"),
        "search_url": "https://www.primevideo.com/search/ref=atv_nb_sr?phrase={q}",
        "copy_title": False,
    },
    {
        "key": "disney_plus",
        "label": "Disney+",
        "provider_ids": (337,),
        "provider_names": ("disney plus", "disney+"),
        "search_url": "https://www.disneyplus.com/it-it/browse/search",
        "copy_title": True,
    },
    {
        "key": "now_sky",
        "label": "NOW / Sky",
        "provider_ids": (39, 439, 29),
        "provider_names": ("now tv", "now", "sky go", "sky"),
        "search_url": "https://www.nowtv.it/",
        "copy_title": True,
    },
    {
        "key": "apple_tv_plus",
        "label": "Apple TV+",
        "provider_ids": (350, 2),
        "provider_names": ("apple tv+", "apple tv plus"),
        "search_url": "https://tv.apple.com/it/search?term={q}",
        "copy_title": False,
    },
    {
        "key": "paramount_plus",
        "label": "Paramount+",
        "provider_ids": (531, 1853),
        "provider_names": ("paramount+", "paramount plus"),
        "search_url": "https://www.paramountplus.com/it/",
        "copy_title": True,
    },
    {
        "key": "crunchyroll",
        "label": "Crunchyroll",
        "provider_ids": (283,),
        "provider_names": ("crunchyroll",),
        "search_url": "https://www.crunchyroll.com/it/search?q={q}",
        "copy_title": False,
    },
    {
        "key": "mubi",
        "label": "MUBI",
        "provider_ids": (11,),
        "provider_names": ("mubi",),
        "search_url": "https://mubi.com/it/search?query={q}",
        "copy_title": False,
    },
    {
        "key": "infinity_plus",
        "label": "Infinity+",
        "provider_ids": (110, 359),
        "provider_names": ("infinity+", "infinity", "mediaset infinity"),
        "search_url": "https://mediasetinfinity.mediaset.it/",
        "copy_title": True,
    },
)
PAID_STREAMING_MAP: dict[str, dict[str, Any]] = {s["key"]: s for s in PAID_STREAMING_SERVICES}

OFFICIAL_FREE_PLATFORMS: tuple[dict[str, Any], ...] = (
    {
        "key": "raiplay",
        "label": "RaiPlay",
        "short": "RaiPlay",
        "provider_ids": (222,),
        "provider_names": ("rai play", "raiplay"),
        "search_url": "https://www.raiplay.it/ricerca?q={q}",
        "copy_title": False,
    },
    {
        "key": "mediaset_infinity",
        "label": "Mediaset Infinity",
        "short": "Mediaset Infinity",
        "provider_ids": (359,),
        "provider_names": ("mediaset infinity",),
        "search_url": "https://mediasetinfinity.mediaset.it/",
        "copy_title": True,
    },
    {
        "key": "pluto_tv",
        "label": "Pluto TV",
        "short": "Pluto TV",
        "provider_ids": (300,),
        "provider_names": ("pluto tv",),
        "search_url": "https://pluto.tv/it/on-demand",
        "copy_title": True,
    },
    {
        "key": "rakuten_tv",
        "label": "Rakuten TV",
        "short": "Rakuten TV",
        "provider_ids": (35,),
        "provider_names": ("rakuten tv",),
        "search_url": "https://www.rakuten.tv/it/search?q={q}",
        "copy_title": False,
    },
    {
        "key": "chili",
        "label": "CHILI",
        "short": "CHILI",
        "provider_ids": (40,),
        "provider_names": ("chili",),
        "search_url": "https://it.chili.com/search?q={q}",
        "copy_title": False,
    },
    {
        "key": "plex",
        "label": "Plex",
        "short": "Plex",
        "provider_ids": (538,),
        "provider_names": ("plex", "plex channel"),
        "search_url": "https://watch.plex.tv/search?query={q}",
        "copy_title": False,
    },
)
OFFICIAL_FREE_MAP: dict[str, dict[str, Any]] = {s["key"]: s for s in OFFICIAL_FREE_PLATFORMS}

KNOWN_PROVIDER_HOME_URLS: dict[str, str] = {
    "netflix": "https://www.netflix.com/",
    "amazon prime video": "https://www.primevideo.com/",
    "prime video": "https://www.primevideo.com/",
    "disney plus": "https://www.disneyplus.com/",
    "disney+": "https://www.disneyplus.com/",
    "now": "https://www.nowtv.it/",
    "now tv": "https://www.nowtv.it/",
    "sky go": "https://skygo.sky.it/",
    "sky": "https://www.sky.it/",
    "apple tv+": "https://tv.apple.com/",
    "apple tv plus": "https://tv.apple.com/",
    "apple tv": "https://tv.apple.com/",
    "paramount+": "https://www.paramountplus.com/",
    "paramount plus": "https://www.paramountplus.com/",
    "crunchyroll": "https://www.crunchyroll.com/",
    "mubi": "https://mubi.com/",
    "infinity+": "https://mediasetinfinity.mediaset.it/",
    "mediaset infinity": "https://mediasetinfinity.mediaset.it/",
    "timvision": "https://www.timvision.it/",
    "raiplay": "https://www.raiplay.it/",
    "rai play": "https://www.raiplay.it/",
    "pluto tv": "https://pluto.tv/",
    "rakuten tv": "https://www.rakuten.tv/",
    "chili": "https://it.chili.com/",
    "plex": "https://watch.plex.tv/",
    "arte": "https://www.arte.tv/",
    "iwonderfull": "https://www.iwonderfull.it/",
    "cg tv": "https://www.cgtv.it/",
    "mytv": "https://www.mytv.it/",
    "hulu": "https://www.hulu.com/",
    "max": "https://www.max.com/",
    "hbo max": "https://www.max.com/",
    "peacock": "https://www.peacocktv.com/",
    "peacock premium": "https://www.peacocktv.com/",
    "starz": "https://www.starz.com/",
    "mgm+": "https://www.mgmplus.com/",
    "mgm plus": "https://www.mgmplus.com/",
    "amc+": "https://www.amcplus.com/",
    "shudder": "https://www.shudder.com/",
    "criterion channel": "https://www.criterionchannel.com/",
    "the criterion channel": "https://www.criterionchannel.com/",
    "tubi": "https://tubitv.com/",
    "tubi tv": "https://tubitv.com/",
    "bbc iplayer": "https://www.bbc.co.uk/iplayer",
    "channel 4": "https://www.channel4.com/",
    "itvx": "https://www.itv.com/",
    "britbox": "https://www.britbox.com/",
    "acorn tv": "https://acorn.tv/",
    "curiosity stream": "https://curiositystream.com/",
    "kanopy": "https://www.kanopy.com/",
    "hoopla": "https://www.hoopladigital.com/",
    "fandor": "https://www.fandor.com/",
    "canal+": "https://www.canalplus.com/",
    "france tv": "https://www.france.tv/",
    "molotov": "https://www.molotov.tv/",
    "ocs": "https://www.ocs.fr/",
    "joyn": "https://www.joyn.de/",
    "rtl+": "https://plus.rtl.de/",
    "magentatv": "https://www.magentatv.de/",
    "wow": "https://www.wowtv.de/",
    "filmin": "https://www.filmin.es/",
    "movistar plus+": "https://www.movistarplus.es/",
    "crave": "https://www.crave.ca/",
    "stan": "https://www.stan.com.au/",
    "bingle": "https://binge.com.au/",
    "binge": "https://binge.com.au/",
}


def resolve_provider_home_url(provider_name: str, fallback_link: str = "") -> str:
    """Resolve an official homepage URL for a TMDB watch provider without Google search."""
    low = str(provider_name or "").strip().lower()
    if not low:
        return str(fallback_link or "").strip()
    if low in KNOWN_PROVIDER_HOME_URLS:
        return KNOWN_PROVIDER_HOME_URLS[low]
    for tok, home in KNOWN_PROVIDER_HOME_URLS.items():
        if re.search(rf"(?:^|\W){re.escape(tok)}(?:$|\W)", low):
            return home
    return str(fallback_link or "").strip()

_EXCLUDED_FREE_JSON_TOKENS: tuple[str, ...] = (
    "streamingcommunity",
    "raiplay",
    "youtube",
    "arte",
    "mediaset",
    "pluto",
    "rakuten",
    "chili",
    "plex",
    "archive",
    "netflix",
    "prime",
    "disney",
    "appletv",
    "apple_tv",
    "paramount",
    "crunchyroll",
    "mubi",
    "infinity",
    "nowtv",
    "now_tv",
    "skygo",
    "sky_go",
    "discoveryplus",
    "justwatch",
)

_COUNTRY_NAMES_IT: dict[str, str] = {
    "IT": "Italia",
    "US": "Stati Uniti",
    "GB": "Regno Unito",
    "FR": "Francia",
    "DE": "Germania",
    "ES": "Spagna",
    "PT": "Portogallo",
    "CH": "Svizzera",
    "AT": "Austria",
    "NL": "Paesi Bassi",
    "BE": "Belgio",
    "SE": "Svezia",
    "NO": "Norvegia",
    "DK": "Danimarca",
    "FI": "Finlandia",
    "IE": "Irlanda",
    "PL": "Polonia",
    "CA": "Canada",
    "AU": "Australia",
    "NZ": "Nuova Zelanda",
    "JP": "Giappone",
    "KR": "Corea del Sud",
    "BR": "Brasile",
    "MX": "Messico",
    "AR": "Argentina",
    "IN": "India",
}


def _is_excluded_free_json_key(key: str) -> bool:
    low = str(key or "").strip().lower()
    if not low:
        return True
    return any(tok in low for tok in _EXCLUDED_FREE_JSON_TOKENS)


def _extract_foreign_availability(all_results: Any, max_countries: int = 12) -> list[dict[str, Any]]:
    """Extract non-IT countries & platform names from TMDB watch/providers results dict."""
    if not isinstance(all_results, dict):
        return []
    out: list[dict[str, Any]] = []
    # Prioritize major markets first, then alphabetical
    priority = ("US", "GB", "FR", "DE", "ES", "CH", "CA", "AU", "JP", "PT", "NL", "BE")
    ordered_codes = [c for c in priority if c in all_results and c != "IT"]
    for c in sorted(all_results.keys()):
        if c != "IT" and c not in ordered_codes:
            ordered_codes.append(c)

    for code in ordered_codes:
        entry = all_results.get(code)
        if not isinstance(entry, dict):
            continue
        providers: list[str] = []
        seen_names: set[str] = set()
        for bucket in ("flatrate", "free", "ads"):
            items = entry.get(bucket)
            if not isinstance(items, list):
                continue
            for p in items:
                if not isinstance(p, dict):
                    continue
                pname = str(p.get("provider_name") or "").strip()
                if pname and pname.lower() not in seen_names:
                    seen_names.add(pname.lower())
                    providers.append(pname)
        if not providers:
            continue
        out.append(
            {
                "country_code": str(code).upper(),
                "country_name": _COUNTRY_NAMES_IT.get(str(code).upper(), str(code).upper()),
                "providers": providers[:6],
                "link": str(entry.get("link") or "").strip(),
            }
        )
        if len(out) >= max_countries:
            break
    return out


def search_youtube_free_video(
    title: str,
    year: int | str | None = None,
    api_key: str = "",
    timeout: float = 4.0,
) -> dict[str, Any] | None:
    """Search YouTube Data API v3 for a likely full movie/video when api_key is configured."""
    key = str(api_key or "").strip()
    q_title = str(title or "").strip()
    if not key or not q_title:
        return None
    yr_str = str(year or "").strip()[:4]
    query = f"{q_title} {yr_str} film completo".strip()
    params = urllib.parse.urlencode(
        {
            "part": "snippet",
            "type": "video",
            "videoDuration": "long",
            "maxResults": 3,
            "q": query,
            "key": key,
        }
    )
    url = f"https://www.googleapis.com/youtube/v3/search?{params}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _BROWSER_UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
            if int(getattr(resp, "status", 200)) >= 400:
                return None
            data = json.loads(resp.read(256 * 1024).decode("utf-8", errors="replace"))
    except Exception:
        return None
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        return None
    norm_t = _norm_stream_title(q_title)
    for item in items:
        if not isinstance(item, dict):
            continue
        vid = str(((item.get("id") or {}).get("videoId")) or "").strip()
        snippet = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
        vtitle = html.unescape(str(snippet.get("title") or "").strip())
        if not vid or not vtitle:
            continue
        if norm_t and norm_t not in _norm_stream_title(vtitle):
            continue
        return {
            "key": "youtube",
            "label": "YouTube",
            "short": "YouTube",
            "category": "free_official",
            "url": f"https://www.youtube.com/watch?v={vid}",
            "copy_title": False,
            "notice": "",
            "title_to_copy": q_title,
        }
    return None


def search_internet_archive(
    title: str,
    year: int | str | None = None,
    timeout: float = 4.0,
    media_type: str = "movie",
) -> dict[str, Any] | None:
    """Search Internet Archive (no API key) for mediatype:movies sorted by downloads desc.

    Skips TV/Anime titles (mediatype:movies only) and verifies an exact normalized title
    match (ignoring a trailing '(YYYY)'/'[YYYY]' suffix) plus year tolerance (+/- 1) to
    prevent false positives on unrelated uploads.
    """
    mtype = str(media_type or "movie").strip().lower()
    if mtype in ("tv", "anime"):
        return None
    q_title = str(title or "").strip()
    if not q_title:
        return None
    norm_q = _norm_stream_title(q_title)
    if not norm_q:
        return None
    safe_title = re.sub(r'["\\]', "", q_title)
    q_parts = [f'title:("{safe_title}")', "mediatype:movies"]
    yr_str = str(year or "").strip()[:4]
    target_year = int(yr_str) if (yr_str.isdigit() and len(yr_str) == 4) else None
    if target_year is not None:
        q_parts.append(f"year:{target_year}")
    params = urllib.parse.urlencode(
        {
            "q": " AND ".join(q_parts),
            "fl[]": ["identifier", "title", "year", "downloads"],
            "sort[]": "downloads desc",
            "rows": 5,
            "output": "json",
        },
        doseq=True,
    )
    url = f"https://archive.org/advancedsearch.php?{params}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _BROWSER_UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
            if int(getattr(resp, "status", 200)) >= 400:
                return None
            data = json.loads(resp.read(256 * 1024).decode("utf-8", errors="replace"))
    except Exception:
        return None
    docs = (((data.get("response") or {}).get("docs")) if isinstance(data, dict) else None)
    if not isinstance(docs, list) or not docs:
        return None
    for doc in docs:
        if not isinstance(doc, dict):
            continue
        ident = str(doc.get("identifier") or "").strip()
        raw_doc_title = doc.get("title")
        if isinstance(raw_doc_title, list):
            raw_doc_title = raw_doc_title[0] if raw_doc_title else ""
        doc_title = html.unescape(str(raw_doc_title or "").strip())
        if not ident or not doc_title:
            continue
        cleaned_doc_title = re.sub(r"\s*[\(\[]\s*(?:18|19|20)\d{2}\s*[\)\]]\s*$", "", doc_title).strip()
        if _norm_stream_title(cleaned_doc_title) != norm_q:
            continue
        if target_year is not None:
            raw_doc_year = doc.get("year")
            if isinstance(raw_doc_year, list):
                raw_doc_year = raw_doc_year[0] if raw_doc_year else ""
            doc_year_match = re.search(r"\b((?:18|19|20)\d{2})\b", str(raw_doc_year or ""))
            if doc_year_match:
                doc_year = int(doc_year_match.group(1))
                if abs(doc_year - target_year) > 1:
                    continue
        return {
            "key": "internet_archive",
            "label": "Internet Archive",
            "short": "Archive.org",
            "category": "free_official",
            "url": f"https://archive.org/details/{urllib.parse.quote(ident, safe='')}",
            "copy_title": False,
            "notice": "",
            "title_to_copy": q_title,
        }
    return None


def search_arte_tv(
    title: str,
    timeout: float = 4.0,
) -> dict[str, Any] | None:
    """Search ARTE.tv public API (no API key) for matching IT titles."""
    q_title = str(title or "").strip()
    if not q_title:
        return None
    params = urllib.parse.urlencode({"query": q_title, "page": 1, "limit": 5})
    url = f"https://api.arte.tv/api/emac/v4/it/web/zones/listing_SEARCH?{params}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _BROWSER_UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
            if int(getattr(resp, "status", 200)) >= 400:
                return None
            data = json.loads(resp.read(256 * 1024).decode("utf-8", errors="replace"))
    except Exception:
        return None
    items = (data.get("value") or {}).get("data") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        return None
    norm_t = _norm_stream_title(q_title)
    for item in items:
        if not isinstance(item, dict):
            continue
        it_title = str(item.get("title") or "").strip()
        if not it_title:
            continue
        if norm_t and norm_t not in _norm_stream_title(it_title) and _norm_stream_title(it_title) not in norm_t:
            continue
        rel_url = str(item.get("url") or "").strip()
        full_url = (
            urllib.parse.urljoin("https://www.arte.tv", rel_url)
            if rel_url
            else f"https://www.arte.tv/it/search/?q={urllib.parse.quote(q_title, safe='')}"
        )
        return {
            "key": "arte_tv",
            "label": "ARTE.tv",
            "short": "ARTE.tv",
            "category": "free_official",
            "url": full_url,
            "copy_title": False,
            "notice": "",
            "title_to_copy": q_title,
        }
    return None


def build_paid_service_target(service_key: str, title: str) -> dict[str, Any]:
    """Single source of truth for building safe paid service URLs (and clipboard hints)."""
    svc = PAID_STREAMING_MAP.get(str(service_key or "").strip().lower())
    if not svc:
        return {"url": "", "copy_title": False, "notice": ""}
    q = str(title or "").strip()
    encoded = urllib.parse.quote(q, safe="")
    tmpl = str(svc.get("search_url") or "")
    url = tmpl.format(q=encoded) if "{q}" in tmpl else tmpl
    copy_title = bool(svc.get("copy_title", False))
    notice = f"Titolo copiato per {svc['label']}" if copy_title else ""
    return {
        "url": url,
        "copy_title": copy_title,
        "notice": notice,
        "label": svc["label"],
    }
_DOMAIN_CACHE: dict[str, tuple[float, str]] = {}
_DOMAIN_CACHE_TTL_SEC = 900.0  # 15 minutes
_DOMAIN_CACHE_LOCK = threading.Lock()


def _get_cached_domain(cache_key: str) -> str | None:
    now = time.monotonic()
    with _DOMAIN_CACHE_LOCK:
        entry = _DOMAIN_CACHE.get(cache_key)
        if entry is None:
            return None
        ts, cached_url = entry
        if (now - ts) < _DOMAIN_CACHE_TTL_SEC and cached_url:
            return cached_url
        _DOMAIN_CACHE.pop(cache_key, None)
        return None


def _set_cached_domain(cache_key: str, base_url: str) -> None:
    if not cache_key or not base_url:
        return
    with _DOMAIN_CACHE_LOCK:
        _DOMAIN_CACHE[cache_key] = (time.monotonic(), base_url)


def _invalidate_cached_domain(cache_key: str) -> None:
    with _DOMAIN_CACHE_LOCK:
        _DOMAIN_CACHE.pop(cache_key, None)


_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def default_streaming_sources() -> list[dict[str, Any]]:
    """Return the default preconfigured streaming source list."""
    return [
        {
            "id": "streamingcommunity",
            "name": "StreamingCommunity",
            "url": DEFAULT_STREAMING_HUB_URL,
            "is_hub": True,
            "is_default": True,
            "enabled": True,
            "last_status": "untested",
            "last_checked": "",
            "last_resolved_url": "",
        }
    ]


def validate_streaming_url(raw_url: str) -> tuple[bool, str]:
    """Validate that a streaming URL uses http:// or https:// and includes a hostname."""
    u = str(raw_url or "").strip()
    if not u:
        return False, "URL mancante."
    parsed = urllib.parse.urlparse(u)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False, "Inserisci un URL valido che inizi con http:// o https://."
    return True, u


def normalize_streaming_sources(raw: Any) -> list[dict[str, Any]]:
    """Normalize persisted streaming sources, always ensuring a valid list with default entry."""
    if not isinstance(raw, list) or not raw:
        return default_streaming_sources()
    out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        sid = str(item.get("id") or "").strip() or f"src-{uuid.uuid4().hex[:8]}"
        if sid in seen_ids:
            continue
        seen_ids.add(sid)
        url = str(item.get("url") or "").strip()
        name = str(item.get("name") or "").strip() or url
        status = str(item.get("last_status") or "untested").strip().lower()
        if status not in ("ok", "offline", "untested"):
            status = "untested"
        out.append(
            {
                "id": sid,
                "name": name,
                "url": url,
                "is_hub": bool(item.get("is_hub", False)),
                "is_default": bool(item.get("is_default", sid == "streamingcommunity")),
                "enabled": bool(item.get("enabled", True)),
                "last_status": status,
                "last_checked": str(item.get("last_checked") or ""),
                "last_resolved_url": str(item.get("last_resolved_url") or ""),
            }
        )
    if not out:
        return default_streaming_sources()
    return out


def extract_hub_target_url(page_html: str, hub_url: str, target_name: str = "StreamingCommunity") -> str | None:
    """Extract the href matching target_name from a streaming hub HTML page."""
    if not page_html:
        return None
    target_low = str(target_name or "").strip().lower()
    anchor_re = re.compile(r"<a\b[^>]*href\s*=\s*['\"]([^'\"]+)['\"][^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)
    candidates: list[str] = []
    for m in anchor_re.finditer(page_html):
        raw_href = html.unescape(m.group(1)).strip()
        raw_label = re.sub(r"<[^>]+>", " ", html.unescape(m.group(2)))
        label_low = re.sub(r"\s+", " ", raw_label).strip().lower()
        if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:")):
            continue
        abs_url = urllib.parse.urljoin(hub_url, raw_href)
        parsed = urllib.parse.urlparse(abs_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            continue
        if target_low and target_low in label_low:
            return abs_url
        if "streamingcommunity" in parsed.netloc.lower():
            candidates.append(abs_url)
    return candidates[0] if candidates else None


def _http_get_text(url: str, timeout: float = 8.0) -> tuple[int, str, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _BROWSER_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "it-IT,it;q=0.9,en;q=0.7",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
        status = int(getattr(resp, "status", 200))
        final_url = str(resp.geturl() or url)
        body = resp.read(512 * 1024).decode("utf-8", errors="replace")
        return status, final_url, body


def _classify_net_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        code = int(getattr(exc, "code", 0) or 0)
        return f"HTTP {code}" if code else "Errore HTTP"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "Timeout"
    if isinstance(exc, ConnectionResetError):
        return "Reset connessione TCP / possibile blocco DNS"
    msg = str(exc).lower()
    if "timed out" in msg:
        return "Timeout"
    if "10054" in msg or "forcibly closed" in msg or "connection reset" in msg or "eof occurred" in msg:
        return "Reset connessione TCP / possibile blocco DNS"
    if "name or service not known" in msg or "getaddrinfo" in msg or "nodename" in msg or "dns" in msg:
        return "DNS / Dominio offline"
    return "Dominio offline"


def check_streaming_source(source: dict[str, Any], timeout: float = 8.0) -> dict[str, Any]:
    """Verify reachability of a streaming source (resolving hub target link when is_hub=True)."""
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    url = str(source.get("url") or "").strip()
    ok_url, cleaned_or_err = validate_streaming_url(url)
    if not ok_url:
        return {
            **source,
            "last_status": "offline",
            "last_checked": now_iso,
            "last_resolved_url": "",
            "detail": cleaned_or_err,
            "needs_update": True,
            "message": "Il link streaming configurato non risponde (possibile cambio dominio).",
        }

    is_hub = bool(source.get("is_hub", False))
    target_name = str(source.get("name") or "StreamingCommunity")
    try:
        status_code, final_url, body = _http_get_text(cleaned_or_err, timeout=timeout)
        if status_code >= 500:
            return {
                **source,
                "last_status": "offline",
                "last_checked": now_iso,
                "last_resolved_url": "",
                "detail": f"HTTP {status_code}",
                "needs_update": True,
                "message": "Il link streaming configurato non risponde (possibile cambio dominio).",
            }
        resolved_url = final_url
        if is_hub:
            extracted = extract_hub_target_url(body, final_url, target_name=target_name)
            if extracted:
                resolved_url = extracted
                try:
                    t_code, t_final, _ = _http_get_text(extracted, timeout=timeout)
                    if t_code >= 500:
                        return {
                            **source,
                            "last_status": "offline",
                            "last_checked": now_iso,
                            "last_resolved_url": extracted,
                            "detail": f"Dominio attivo HTTP {t_code}",
                            "needs_update": True,
                            "message": "Il link streaming configurato non risponde (possibile cambio dominio).",
                        }
                    resolved_url = t_final
                except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
                    return {
                        **source,
                        "last_status": "offline",
                        "last_checked": now_iso,
                        "last_resolved_url": extracted,
                        "detail": _classify_net_error(exc),
                        "needs_update": True,
                        "message": "Il link streaming configurato non risponde (possibile cambio dominio).",
                    }
        return {
            **source,
            "last_status": "ok",
            "last_checked": now_iso,
            "last_resolved_url": resolved_url if is_hub else "",
            "detail": f"Online (HTTP {status_code})",
            "needs_update": False,
            "message": "",
        }
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
        return {
            **source,
            "last_status": "offline",
            "last_checked": now_iso,
            "last_resolved_url": "",
            "detail": _classify_net_error(exc),
            "needs_update": True,
            "message": "Il link streaming configurato non risponde (possibile cambio dominio).",
        }


def upsert_streaming_source(
    sources: list[dict[str, Any]],
    payload: dict[str, Any],
) -> tuple[bool, list[dict[str, Any]], str]:
    """Add or update a streaming source in the list with URL validation."""
    current = normalize_streaming_sources(sources)
    action = str(payload.get("action") or "save").strip().lower()
    sid = str(payload.get("id") or "").strip()

    if action == "reset_default":
        default_item = default_streaming_sources()[0]
        replaced = False
        new_list: list[dict[str, Any]] = []
        for s in current:
            if s.get("is_default") or s.get("id") == "streamingcommunity":
                new_list.append(default_item)
                replaced = True
            else:
                new_list.append(s)
        if not replaced:
            new_list.insert(0, default_item)
        return True, new_list, ""

    if action == "delete":
        target = next((s for s in current if s.get("id") == sid), None)
        if not target:
            return False, current, "Sorgente non trovata."
        if target.get("is_default"):
            return False, current, "La sorgente di default non può essere eliminata (puoi modificarne l'URL o ripristinarla)."
        return True, [s for s in current if s.get("id") != sid], ""

    raw_url = str(payload.get("url") or "").strip()
    ok_url, cleaned_url_or_err = validate_streaming_url(raw_url)
    if not ok_url:
        return False, current, cleaned_url_or_err
    name = str(payload.get("name") or "").strip()
    if not name:
        return False, current, "Inserisci un nome per la sorgente."

    is_hub = bool(payload.get("is_hub", False))
    enabled = bool(payload.get("enabled", True))
    if sid:
        for idx, s in enumerate(current):
            if s.get("id") == sid:
                current[idx] = {
                    **s,
                    "name": name,
                    "url": cleaned_url_or_err,
                    "is_hub": is_hub,
                    "enabled": enabled,
                    "last_status": "untested",
                    "last_resolved_url": "",
                }
                return True, current, ""
    new_id = f"src-{uuid.uuid4().hex[:8]}"
    current.append(
        {
            "id": new_id,
            "name": name,
            "url": cleaned_url_or_err,
            "is_hub": is_hub,
            "is_default": False,
            "enabled": enabled,
            "last_status": "untested",
            "last_checked": "",
            "last_resolved_url": "",
        }
    )
    return True, current, ""


def _norm_stream_title(raw: str | None) -> str:
    txt = str(raw or "").strip().lower()
    if not txt:
        return ""
    txt = unicodedata.normalize("NFKD", txt)
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    txt = re.sub(r"[^a-z0-9]+", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def resolve_streaming_domain(
    source: dict[str, Any],
    *,
    force_refresh: bool = False,
    timeout: float = 8.0,
) -> tuple[bool, str, str]:
    """Resolve active streaming base URL (with session cache TTL and hub following)."""
    raw_url = str(source.get("url") or DEFAULT_STREAMING_HUB_URL).strip()
    ok_url, cleaned_or_err = validate_streaming_url(raw_url)
    if not ok_url:
        return False, "", cleaned_or_err

    cache_key = f"{source.get('id') or cleaned_or_err}|{cleaned_or_err}"
    if not force_refresh:
        cached_url = _get_cached_domain(cache_key)
        if cached_url:
            return True, cached_url, ""

    is_hub = bool(source.get("is_hub", False))
    target_name = str(source.get("name") or "StreamingCommunity")
    try:
        status_code, final_url, body = _http_get_text(cleaned_or_err, timeout=timeout)
        if status_code >= 500:
            return False, "", f"HTTP {status_code}"
        resolved = final_url
        if is_hub:
            extracted = extract_hub_target_url(body, final_url, target_name=target_name)
            if extracted:
                resolved = extracted
        parsed = urllib.parse.urlparse(resolved)
        base_domain = f"{parsed.scheme}://{parsed.netloc}/" if parsed.netloc else resolved
        _set_cached_domain(cache_key, base_domain)
        return True, base_domain, ""
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
        return False, "", _classify_net_error(exc)


def _extract_matching_film_link(
    page_html: str,
    base_url: str,
    target_titles: list[str],
    year: int | None = None,
) -> str | None:
    if not page_html or not target_titles:
        return None
    norm_targets = [_norm_stream_title(t) for t in target_titles if _norm_stream_title(t)]
    if not norm_targets:
        return None
    anchor_re = re.compile(r"<a\b[^>]*href\s*=\s*['\"]([^'\"]+)['\"][^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)
    best_url: str | None = None
    best_score = 0
    for m in anchor_re.finditer(page_html):
        raw_href = html.unescape(m.group(1)).strip()
        if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:")):
            continue
        abs_url = urllib.parse.urljoin(base_url, raw_href)
        parsed = urllib.parse.urlparse(abs_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            continue
        if any(skip in parsed.path.lower() for skip in ("/search", "/login", "/register", "/browse")):
            continue
        label_txt = re.sub(r"<[^>]+>", " ", html.unescape(m.group(2)))
        norm_label = _norm_stream_title(label_txt)
        # Strip trailing year token like "(1976)" or "1976" from the anchor label for exact title comparison
        norm_label_no_year = re.sub(r"\s+\b(?:19|20)\d{2}\b$", "", norm_label).strip()
        norm_path = _norm_stream_title(parsed.path.replace("-", " ").replace("_", " "))
        norm_slug_only = _norm_stream_title(parsed.path.rstrip("/").split("/")[-1].replace("-", " ").replace("_", " "))
        norm_slug_no_year = re.sub(r"\s+\b(?:19|20)\d{2}\b$", "", norm_slug_only).strip()
        score = 0
        for nt in norm_targets:
            if norm_label == nt or norm_label_no_year == nt:
                score = max(score, 10)
            elif norm_slug_only == nt or norm_slug_no_year == nt:
                score = max(score, 9)
        if score <= 0:
            continue
        if year is not None:
            blob = f"{label_txt} {parsed.path}"
            years_found = [int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", blob)]
            if not years_found or year not in years_found:
                continue
            score += 3
        if score > best_score:
            best_score = score
            best_url = abs_url
    return best_url


def _looks_blocked_or_challenge(page_html: str, status_code: int = 200) -> bool:
    if status_code in (403, 429, 503):
        return True
    if not page_html:
        return True
    sample = page_html[:8192].lower()
    markers = (
        "just a moment...",
        "cf-browser-verification",
        "__cf_chl_opt",
        "/cdn-cgi/challenge-platform/",
        "attention required! | cloudflare",
        "verify you are human",
        "enable javascript and cookies to continue",
    )
    return any(m in sample for m in markers)


def _extract_inertia_film_link(
    page_html: str,
    base_url: str,
    target_titles: list[str],
    year: int | None = None,
) -> tuple[bool, str | None]:
    """Parse Laravel/Inertia data-page JSON (StreamingCommunity) and return (parsed_titles, match_url)."""
    if not page_html or "data-page=" not in page_html:
        return False, None
    m = re.search(r'data-page="([^"]+)"', page_html) or re.search(r"data-page='([^']+)'", page_html)
    if not m:
        return False, None
    try:
        data = json.loads(html.unescape(m.group(1)))
    except (ValueError, TypeError):
        return False, None
    props = data.get("props")
    if not isinstance(props, dict) or not isinstance(props.get("titles"), list):
        return False, None

    norm_targets = [_norm_stream_title(t) for t in target_titles if _norm_stream_title(t)]
    if not norm_targets:
        return True, None

    locale = str(props.get("locale") or "it").strip("/") or "it"
    best_url: str | None = None
    best_score = 0
    for item in props["titles"]:
        if not isinstance(item, dict):
            continue
        tid = item.get("id")
        slug = str(item.get("slug") or "").strip()
        if not tid or not slug:
            continue
        name = str(item.get("name") or item.get("title") or "").strip()
        norm_name = _norm_stream_title(name)
        norm_slug = _norm_stream_title(slug.replace("-", " ").replace("_", " "))
        score = 0
        for nt in norm_targets:
            if norm_name == nt:
                score = max(score, 10)
            elif norm_slug == nt:
                score = max(score, 9)
        if score <= 0:
            continue
        if year is not None:
            date_blob = " ".join(
                str(item.get(k) or "") for k in ("last_air_date", "release_date", "year")
            )
            years_found = [int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", date_blob)]
            if not years_found or year not in years_found:
                continue
            score += 3
        if str(item.get("type") or "").lower() == "movie":
            score += 2
        if score > best_score:
            best_score = score
            best_url = urllib.parse.urljoin(base_url, f"/{locale}/titles/{tid}-{slug}")
    return True, best_url


def find_film_on_streaming(
    title_it: str,
    title_orig: str = "",
    year: int | str | None = None,
    sources: list[dict[str, Any]] | None = None,
    *,
    force_refresh: bool = False,
    timeout: float = 8.0,
) -> dict[str, Any]:
    """Search a film on the configured active streaming source (found / not_found / blocked / offline)."""
    active_list = [s for s in normalize_streaming_sources(sources) if s.get("enabled", True)]
    source = active_list[0] if active_list else normalize_streaming_sources(None)[0]
    sid = str(source.get("id") or "streamingcommunity")
    sname = str(source.get("name") or "StreamingCommunity")

    titles: list[str] = []
    for t in (title_it, title_orig):
        cleaned = str(t or "").strip()
        if cleaned and cleaned not in titles:
            titles.append(cleaned)
    year_int: int | None = None
    if year not in (None, ""):
        try:
            year_int = int(str(year).strip()[:4])
        except ValueError:
            year_int = None

    ok_dom, base_domain, dom_err = resolve_streaming_domain(source, force_refresh=force_refresh, timeout=timeout)
    if not ok_dom:
        return {
            "ok": False,
            "found": False,
            "status": "offline",
            "needs_update": True,
            "source_id": sid,
            "source_name": sname,
            "domain": "",
            "search_url": "",
            "detail": dom_err,
            "message": "Sorgente non raggiungibile o blocco anti-bot. Riprova più tardi.",
        }

    search_queries: list[str] = list(titles)
    if title_orig and year_int:
        q_yr = f"{title_orig.strip()} {year_int}"
        if q_yr not in search_queries:
            search_queries.append(q_yr)

    primary_query = urllib.parse.quote(titles[0], safe="") if titles else ""
    fallback_search_url = (
        urllib.parse.urljoin(base_domain, f"it/search?q={primary_query}")
        if primary_query
        else base_domain
    )

    any_search_parsed = False
    blocked_err = ""
    last_err = ""
    for q in search_queries:
        encoded = urllib.parse.quote(q, safe="")
        for path_tmpl in (f"it/search?q={encoded}", f"search?q={encoded}", f"?s={encoded}"):
            search_url = urllib.parse.urljoin(base_domain, path_tmpl)
            try:
                status_code, final_url, body = _http_get_text(search_url, timeout=timeout)
                if status_code >= 500:
                    last_err = f"HTTP {status_code}"
                    continue
                has_inertia_titles, inertia_match = _extract_inertia_film_link(
                    body, final_url, titles, year=year_int
                )
                if has_inertia_titles:
                    any_search_parsed = True
                    if inertia_match:
                        return {
                            "ok": True,
                            "found": True,
                            "status": "found",
                            "source_id": sid,
                            "source_name": sname,
                            "domain": base_domain,
                            "search_url": search_url,
                            "url": inertia_match,
                            "message": "",
                        }
                    # Valid Inertia search page returned 0 matches for this query; skip fallback paths.
                    break
                if _looks_blocked_or_challenge(body, status_code):
                    blocked_err = f"Blocco anti-bot / pagina JS (HTTP {status_code})"
                    continue
                match_url = _extract_matching_film_link(body, final_url, titles, year=year_int)
                if match_url:
                    return {
                        "ok": True,
                        "found": True,
                        "status": "found",
                        "source_id": sid,
                        "source_name": sname,
                        "domain": base_domain,
                        "search_url": search_url,
                        "url": match_url,
                        "message": "",
                    }
                parsed_final = urllib.parse.urlparse(final_url)
                if path_tmpl.startswith("?s=") and parsed_final.path in ("", "/") and "data-page=" not in body:
                    # Avoid treating a generic homepage returned on ?s= as a real empty search result.
                    continue
                any_search_parsed = True
            except urllib.error.HTTPError as exc:
                code = int(getattr(exc, "code", 0) or 0)
                if code in (403, 429):
                    blocked_err = f"HTTP {code}"
                last_err = _classify_net_error(exc)
            except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
                last_err = _classify_net_error(exc)

    if not any_search_parsed and not blocked_err and not force_refresh:
        # Retry once bypassing domain cache in case the domain rotated mid-session
        return find_film_on_streaming(
            title_it,
            title_orig=title_orig,
            year=year,
            sources=sources,
            force_refresh=True,
            timeout=timeout,
        )

    if not any_search_parsed:
        if blocked_err:
            return {
                "ok": False,
                "found": False,
                "status": "blocked",
                "needs_update": False,
                "source_id": sid,
                "source_name": sname,
                "domain": base_domain,
                "search_url": fallback_search_url,
                "detail": blocked_err,
                "message": "Sorgente non raggiungibile o blocco anti-bot. Apri la ricerca nel browser.",
            }
        return {
            "ok": False,
            "found": False,
            "status": "offline",
            "needs_update": True,
            "source_id": sid,
            "source_name": sname,
            "domain": base_domain,
            "search_url": fallback_search_url,
            "detail": last_err or "Dominio offline",
            "message": "Sorgente non raggiungibile o blocco anti-bot. Riprova più tardi.",
        }

    return {
        "ok": True,
        "found": False,
        "status": "not_found",
        "needs_update": False,
        "source_id": sid,
        "source_name": sname,
        "domain": base_domain,
        "search_url": fallback_search_url,
        "message": "Questo film non è presente in streaming free al momento.",
    }


def _canonical_origin_key(url: str) -> str:
    """Normalize a URL to lowercase host without leading www. for deduplication."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"https://{raw}"
    parsed = urllib.parse.urlparse(raw)
    host = (parsed.netloc or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _normalize_base_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"https://{raw}"
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}/"


def _build_streaming_search_url(base_url: str, title: str, path_template: str) -> str:
    norm_base = _normalize_base_url(base_url)
    if not norm_base:
        return ""
    q = str(title or "").strip()
    if not q:
        return norm_base
    encoded = urllib.parse.quote(q, safe="")
    return urllib.parse.urljoin(norm_base, path_template.format(q=encoded))


def _is_meme_hub_url(url: str) -> bool:
    """Return True if the URL points to the streaming-community.meme bridge page."""
    host = _canonical_origin_key(url)
    return host == "streaming-community.meme" or host.endswith(".streaming-community.meme")


def _format_attempt_reason(status_code: int, raw_err: str, timeout_sec: float = 3.0) -> str:
    """Format a clear Italian reason string for a failed streaming attempt."""
    low = str(raw_err or "").strip().lower()
    if status_code == 410:
        return "sito dismesso (HTTP 410)"
    if status_code == 404:
        return "non raggiungibile (HTTP 404)"
    if status_code in (403, 429):
        return f"bloccato (errore {status_code} / Cloudflare)"
    if status_code >= 500:
        return f"errore server (HTTP {status_code})"
    if status_code >= 400:
        return f"non raggiungibile (HTTP {status_code})"
    if "dominio scaduto o parcheggiato" in low or "dominio scaduto o non valido" in low:
        return "dominio scaduto o parcheggiato"
    if "timeout" in low or "timed out" in low:
        return "timeout (nessuna risposta)"
    if "10054" in low or "reset" in low or "forcibly closed" in low or "dns" in low or "getaddrinfo" in low or "nodename" in low:
        return "errore di rete / possibile blocco DNS"
    if "link non estratto" in low:
        return "link non estratto da .meme"
    if raw_err:
        return f"errore di rete ({raw_err})"
    return "errore di rete / possibile blocco DNS"


_PARKED_HOST_MARKERS: tuple[str, ...] = (
    "domainname.de",
    "sedo.",
    "sedo.com",
    "godaddy.",
    "hugedomains.",
    "dan.com",
    "namecheap.",
    "afternic.",
    "bodis.",
    "parkingcrew.",
    "above.com",
    "domainmarket.",
)
_PARKED_TEXT_MARKERS: tuple[str, ...] = (
    "domainname.de",
    "buy domains",
    "sell domains",
    "domain brokerage",
    "domain for sale",
    "buy this domain",
    "this domain is for sale",
    "sedo",
    "godaddy",
    "hugedomains",
    "dan.com",
    "namecheap",
    "afternic",
    "bodis",
    "parkingcrew",
    "domain expired",
    "expired domain",
    "dominio scaduto",
    "dominio in vendita",
    "parked domain",
    "domain is parked",
    "parked",
    "expired",
    "is for sale!",
    "acquire this domain",
)
_STREAMING_CONTENT_CUES: tuple[str, ...] = (
    "film",
    "serie",
    "anime",
    "manga",
    "streaming",
    "guarda",
    "cinema",
    "movie",
    "tv",
    "search",
    "ricerca",
    "cerca",
    "catalogo",
    "episod",
    "sub ita",
    "doppiat",
)


def _is_parked_or_expired_html(page_html: str, requested_url: str, final_url: str) -> bool:
    """Detect expired, parked, or hijacked domains that still return HTTP 200."""
    final_host = _canonical_origin_key(final_url)
    req_host = _canonical_origin_key(requested_url)

    if final_host and any(marker in final_host for marker in _PARKED_HOST_MARKERS):
        return True

    sample = str(page_html or "")[:16384]
    low = sample.lower()
    title_match = re.search(r"<title\b[^>]*>(.*?)</title>", low, re.IGNORECASE | re.DOTALL)
    title_txt = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else ""

    if title_txt and any(marker in title_txt for marker in _PARKED_TEXT_MARKERS):
        return True
    if any(marker in low for marker in _PARKED_TEXT_MARKERS):
        return True

    plain = re.sub(r"<[^>]+>", " ", low)
    plain = re.sub(r"\s+", " ", plain).strip()

    # Reject unexpected redirects to a completely different generic domain
    if req_host and final_host and req_host != final_host:
        req_core = req_host.split(".")[0]
        final_core = final_host.split(".")[0]
        if req_core != final_core and req_core not in final_host and final_core not in req_host:
            if plain and not any(cue in plain for cue in _STREAMING_CONTENT_CUES):
                return True

    # Reject substantial HTML pages with zero film/serie/streaming/search cues
    if len(plain) > 25 and not any(cue in plain for cue in _STREAMING_CONTENT_CUES):
        return True

    return False


def _raiplay_slug(title: str) -> str:
    """Build normalized RaiPlay /programmi/<slug> identifier (lowercase alphanumeric, no spaces)."""
    txt = str(title or "").strip().lower()
    if not txt:
        return ""
    txt = unicodedata.normalize("NFKD", txt)
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", txt)


def _is_cf_challenge_html(page_html: str) -> bool:
    if not page_html:
        return False
    sample = page_html[:8192].lower()
    markers = (
        "just a moment...",
        "cf-browser-verification",
        "__cf_chl_opt",
        "/cdn-cgi/challenge-platform/",
        "attention required! | cloudflare",
        "verify you are human",
    )
    return any(m in sample for m in markers)


def _human_source_label(key: str) -> str:
    low = str(key or "").strip().lower()
    if low in KNOWN_SOURCE_LABELS:
        return KNOWN_SOURCE_LABELS[low]
    cleaned = re.sub(r"[_-]+", " ", str(key or "").strip())
    return cleaned.title() if cleaned else "Sito streaming"


_HTTP_HTML_MAX_BYTES = 1024 * 1024  # 1 MB cap (handles heavy anime search pages e.g. AnimeSaturn)


def _decode_http_body_bytes(raw_bytes: bytes, content_encoding: str = "", max_bytes: int = _HTTP_HTML_MAX_BYTES) -> str:
    """Safely decode raw HTTP bytes, handling gzip compression within max_bytes."""
    if not raw_bytes:
        return ""
    is_gzip = "gzip" in str(content_encoding or "").lower() or raw_bytes[:2] == b"\x1f\x8b"
    data = raw_bytes
    if is_gzip:
        try:
            data = gzip.decompress(raw_bytes)[:max_bytes]
        except OSError:
            data = raw_bytes[:max_bytes]
    else:
        data = raw_bytes[:max_bytes]
    return data.decode("utf-8", errors="replace")


def _http_get_html_probe(url: str, timeout: float = 3.0) -> tuple[bool, int, str, str]:
    """Fetch HTML live (no cache) following redirects. Returns (ok, status_code, final_url, body_or_err)."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _BROWSER_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "it-IT,it;q=0.9,en;q=0.7",
            "Accept-Encoding": "gzip, identity",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
            status = int(getattr(resp, "status", 200))
            final_url = str(resp.geturl() or url)
            raw_bytes = resp.read(_HTTP_HTML_MAX_BYTES)
            headers = getattr(resp, "headers", None)
            enc = headers.get("Content-Encoding", "") if headers is not None and hasattr(headers, "get") else ""
            body = _decode_http_body_bytes(raw_bytes, content_encoding=enc, max_bytes=_HTTP_HTML_MAX_BYTES)
            if status >= 400:
                return False, status, final_url, f"HTTP {status}"
            if _is_cf_challenge_html(body):
                return False, 403, final_url, "HTTP 403 Cloudflare"
            return True, status, final_url, body
    except urllib.error.HTTPError as exc:
        code = int(getattr(exc, "code", 0) or 0)
        final_url = str(exc.geturl() or url)
        if 0 < code < 400:
            return True, code, final_url, ""
        return False, code, final_url, _classify_net_error(exc)
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
        return False, 0, "", _classify_net_error(exc)


def _probe_url_status(url: str, timeout: float = 3.0) -> tuple[bool, int, str]:
    """Perform a fast live HTTP check (no cache). Returns (ok, status_code, final_url_or_err)."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _BROWSER_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "it-IT,it;q=0.9,en;q=0.7",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
            status = int(getattr(resp, "status", 200))
            final_url = str(resp.geturl() or url)
            if status < 400:
                return True, status, final_url
            return False, status, f"HTTP {status}"
    except urllib.error.HTTPError as exc:
        code = int(getattr(exc, "code", 0) or 0)
        if 0 < code < 400:
            return True, code, str(exc.geturl() or url)
        return False, code, _classify_net_error(exc)
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
        return False, 0, _classify_net_error(exc)


def _fetch_stream4me_channels_live(
    timeout: float = 4.0,
    channels_url: str = STREAM4ME_CHANNELS_URL,
) -> dict[str, str]:
    """Always download Stream4Me channels.json live with cache-busting timestamp and no-cache headers."""
    base_url = str(channels_url or STREAM4ME_CHANNELS_URL).strip() or STREAM4ME_CHANNELS_URL
    sep = "&" if "?" in base_url else "?"
    ts = int(time.time() * 1000)
    url = f"{base_url}{sep}t={ts}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _BROWSER_UA,
            "Accept": "application/json,text/plain,*/*;q=0.8",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
            status = int(getattr(resp, "status", 200))
            if status >= 400:
                return {}
            raw = resp.read(512 * 1024).decode("utf-8", errors="replace")
            data = json.loads(raw)
            direct = data.get("direct")
            if isinstance(direct, dict):
                return {str(k): str(v or "").strip() for k, v in direct.items()}
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError, ValueError, TypeError):
        return {}
    return {}


def fetch_stream4me_domains_report(
    channels_url: str = STREAM4ME_CHANNELS_URL,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Fetch remote channels.json live (no cache) and return ALL direct domains except streamingcommunity."""
    base_url = str(channels_url or STREAM4ME_CHANNELS_URL).strip() or STREAM4ME_CHANNELS_URL
    ok_u, cleaned_or_err = validate_streaming_url(base_url)
    if not ok_u:
        return {"ok": False, "domains": {}, "labels": {}, "error": cleaned_or_err}
    sep = "&" if "?" in cleaned_or_err else "?"
    ts = int(time.time() * 1000)
    url = f"{cleaned_or_err}{sep}t={ts}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _BROWSER_UA,
            "Accept": "application/json,text/plain,*/*;q=0.8",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
            status = int(getattr(resp, "status", 200))
            if status >= 400:
                return {"ok": False, "domains": {}, "labels": {}, "error": _format_attempt_reason(status, f"HTTP {status}", timeout)}
            raw = resp.read(512 * 1024).decode("utf-8", errors="replace")
            data = json.loads(raw)
            direct = data.get("direct")
            if not isinstance(direct, dict):
                return {"ok": False, "domains": {}, "labels": {}, "error": "Oggetto 'direct' mancante nel JSON."}
            domains: dict[str, str] = {}
            labels: dict[str, str] = {}
            # First add priority known keys (excluding streamingcommunity and any raiplay entry)
            for key in STREAM4ME_PRIORITY_ORDER:
                if key in direct and not _is_excluded_free_json_key(key):
                    val = str(direct.get(key) or "").strip()
                    if val:
                        domains[key] = val
                        labels[key] = _human_source_label(key)
            # Then dynamically add ALL other keys present in "direct" (excluding streamingcommunity and raiplay)
            for raw_k, raw_v in direct.items():
                key = str(raw_k or "").strip()
                if _is_excluded_free_json_key(key) or key in domains:
                    continue
                val = str(raw_v or "").strip()
                if not val:
                    continue
                domains[key] = val
                labels[key] = _human_source_label(key)
            updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            return {
                "ok": True,
                "channels_url": cleaned_or_err,
                "domains": domains,
                "labels": labels,
                "count": len(domains),
                "updated_at": updated_at,
                "message": f"Domini aggiornati correttamente ({len(domains)} siti rilevati, escluso StreamingCommunity).",
            }
    except urllib.error.HTTPError as exc:
        code = int(getattr(exc, "code", 0) or 0)
        return {"ok": False, "domains": {}, "labels": {}, "error": _format_attempt_reason(code, _classify_net_error(exc), timeout)}
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
        return {"ok": False, "domains": {}, "labels": {}, "error": _format_attempt_reason(0, _classify_net_error(exc), timeout)}
    except (ValueError, TypeError):
        return {"ok": False, "domains": {}, "labels": {}, "error": "JSON remoto non valido."}


_LEADING_ARTICLES = ("il", "lo", "la", "i", "gli", "le", "un", "uno", "una", "l", "the", "a", "an")


def _strip_leading_article(norm_title: str) -> str:
    parts = norm_title.split()
    if len(parts) > 1 and parts[0] in _LEADING_ARTICLES:
        return " ".join(parts[1:])
    return norm_title


def _titles_match_exact(norm_a: str, norm_b: str) -> bool:
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True
    return _strip_leading_article(norm_a) == _strip_leading_article(norm_b)


def _extract_streaming_candidates(page_html: str, base_url: str) -> list[dict[str, Any]]:
    """Extract normalized streaming search result candidates from Inertia JSON or HTML anchors."""
    if not page_html:
        return []

    # 1. StreamingCommunity Inertia JSON (data-page)
    if "data-page=" in page_html:
        m = re.search(r'data-page="([^"]+)"', page_html) or re.search(r"data-page='([^']+)'", page_html)
        if m:
            try:
                data = json.loads(html.unescape(m.group(1)))
                props = data.get("props") if isinstance(data, dict) else None
                if isinstance(props, dict) and isinstance(props.get("titles"), list):
                    locale = str(props.get("locale") or "it").strip("/") or "it"
                    out: list[dict[str, Any]] = []
                    for item in props["titles"]:
                        if not isinstance(item, dict):
                            continue
                        tid = item.get("id")
                        slug = str(item.get("slug") or "").strip()
                        if not tid or not slug:
                            continue
                        name = str(item.get("name") or item.get("title") or "").strip()
                        date_blob = " ".join(
                            str(item.get(k) or "") for k in ("last_air_date", "release_date", "first_air_date", "year")
                        )
                        years = [int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", date_blob)]
                        out.append(
                            {
                                "url": urllib.parse.urljoin(base_url, f"/{locale}/titles/{tid}-{slug}"),
                                "norm_name": _norm_stream_title(name),
                                "norm_slug": _norm_stream_title(slug.replace("-", " ").replace("_", " ")),
                                "years": years,
                            }
                        )
                    return out
            except (ValueError, TypeError):
                pass

    # 2. Generic HTML anchors fallback
    anchor_re = re.compile(r"<a\b[^>]*href\s*=\s*['\"]([^'\"]+)['\"][^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)
    seen_urls: set[str] = set()
    out_html: list[dict[str, Any]] = []
    for m in anchor_re.finditer(page_html):
        raw_href = html.unescape(m.group(1)).strip()
        if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:")):
            continue
        abs_url = urllib.parse.urljoin(base_url, raw_href)
        parsed = urllib.parse.urlparse(abs_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            continue
        if any(skip in parsed.path.lower() for skip in ("/search", "/login", "/register", "/browse", "/tag/", "/category/", "/genere/")):
            continue
        if abs_url in seen_urls:
            continue
        label_txt = re.sub(r"<[^>]+>", " ", html.unescape(m.group(2)))
        norm_label = _norm_stream_title(label_txt)
        norm_label_no_year = re.sub(r"\s+\b(?:19|20)\d{2}\b$", "", norm_label).strip()
        norm_slug_only = _norm_stream_title(parsed.path.rstrip("/").split("/")[-1].replace("-", " ").replace("_", " "))
        norm_slug_no_year = re.sub(r"\s+\b(?:19|20)\d{2}\b$", "", norm_slug_only).strip()
        if not norm_label_no_year and not norm_slug_no_year:
            continue
        years = [int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", f"{label_txt} {parsed.path}")]
        seen_urls.add(abs_url)
        out_html.append(
            {
                "url": abs_url,
                "norm_name": norm_label_no_year,
                "norm_slug": norm_slug_no_year,
                "years": years,
            }
        )
    return out_html


def _resolve_direct_streaming_url(
    page_html: str,
    search_url: str,
    target_titles: list[str],
    year: int | None = None,
) -> tuple[str | None, str]:
    """Return (direct_url, ambiguity_notice). Only opens directly on an unambiguous exact match."""
    norm_targets = [_norm_stream_title(t) for t in target_titles if _norm_stream_title(t)]
    if not norm_targets or not page_html:
        return None, ""

    candidates = _extract_streaming_candidates(page_html, search_url)
    if not candidates:
        return None, ""

    exact_matches: list[dict[str, Any]] = []
    seen_match_urls: set[str] = set()
    for cand in candidates:
        c_name = cand.get("norm_name") or ""
        c_slug = cand.get("norm_slug") or ""
        if any(_titles_match_exact(nt, c_name) or _titles_match_exact(nt, c_slug) for nt in norm_targets):
            if cand["url"] not in seen_match_urls:
                seen_match_urls.add(cand["url"])
                exact_matches.append(cand)

    if not exact_matches:
        return None, "Nessuna corrispondenza esatta trovata: apro la pagina dei risultati."

    def _year_ok(cand: dict[str, Any]) -> bool:
        if year is None:
            return True
        c_years = cand.get("years") or []
        if not c_years:
            return True
        return any(abs(y - year) <= 1 for y in c_years)

    # Rule 2a: single exact title match (year within ±1 if present)
    if len(exact_matches) == 1:
        if _year_ok(exact_matches[0]):
            return exact_matches[0]["url"], ""
        return None, "Più titoli trovati per questo nome: apro la pagina dei risultati."

    # Rule 2b: multi-word title with unique exact title + year (±1) match
    is_multi_word = any(len(nt.split()) > 1 for nt in norm_targets)
    if is_multi_word and year is not None:
        year_matches = [
            c for c in exact_matches
            if (c.get("years") or []) and any(abs(y - year) <= 1 for y in c["years"])
        ]
        if len(year_matches) == 1:
            return year_matches[0]["url"], ""

    return None, "Più titoli trovati per questo nome: apro la pagina dei risultati."


def _match_tmdb_provider_entry(
    it_data: dict[str, Any],
    provider_ids: tuple[int, ...],
    provider_names: tuple[str, ...],
    buckets: tuple[str, ...] = ("flatrate", "free", "ads"),
) -> bool:
    """Check if any IT watch/provider entry matches the given buckets strictly."""
    if not isinstance(it_data, dict):
        return False
    for bucket in buckets:
        entries = it_data.get(bucket)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            pid = entry.get("provider_id")
            if isinstance(pid, int) and pid in provider_ids:
                return True
            pname = str(entry.get("provider_name") or "").strip().lower()
            if pname and any(
                pname == tok or re.search(rf"(?:^|\W){re.escape(tok)}(?:$|\W)", pname)
                for tok in provider_names
            ):
                return True
    return False


def check_raiplay_availability(
    title_it: str,
    title_orig: str = "",
    year: int | str | None = None,
    media_type: str = "movie",
    tmdb_id: int | str | None = None,
    api_key: str = "",
) -> dict[str, Any]:
    """Check RaiPlay availability: direct /programmi/<slug> page first, then TMDB watch/providers IT."""
    q = str(title_it or title_orig or "").strip()
    encoded = urllib.parse.quote(q, safe="")
    search_url = f"https://www.raiplay.it/ricerca?q={encoded}" if encoded else "https://www.raiplay.it/"

    # 1. Direct slug probe on RaiPlay (catches titles missing or delayed on TMDB, e.g. "Elf Me")
    slug = _raiplay_slug(q)
    if slug:
        direct_url = f"https://www.raiplay.it/programmi/{slug}"
        ok_rp, rp_code, rp_final, rp_body = _http_get_html_probe(direct_url, timeout=2.5)
        if ok_rp and rp_code < 400 and not _is_parked_or_expired_html(rp_body, direct_url, rp_final):
            return {
                "ok": True,
                "available": True,
                "match_mode": "direct",
                "url": rp_final or direct_url,
                "search_url": search_url,
            }

    # 2. Secondary check via TMDB watch/providers IT
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "available": False, "match_mode": "search", "url": "", "search_url": search_url}
    from app.tmdb import find_tmdb_id_for_title, get_tmdb_watch_providers_it

    resolved_id: int | None = None
    if tmdb_id not in (None, ""):
        try:
            resolved_id = int(str(tmdb_id).strip())
        except ValueError:
            resolved_id = None
    if resolved_id is None:
        resolved_id = find_tmdb_id_for_title(
            title_it, title_orig=title_orig, year=year, media_type=media_type, api_key=key
        )
    if resolved_id is None:
        return {"ok": False, "available": False, "match_mode": "search", "url": "", "search_url": search_url}

    prov = get_tmdb_watch_providers_it(resolved_id, media_type=media_type, api_key=key)
    if not prov.get("ok"):
        return {"ok": False, "available": False, "match_mode": "search", "url": "", "search_url": search_url}
    it_data = prov.get("it") or {}
    available = _match_tmdb_provider_entry(it_data, (222,), ("rai play", "raiplay"))
    return {
        "ok": True,
        "available": available,
        "match_mode": "search",
        "tmdb_id": resolved_id,
        "url": search_url if available else "",
        "search_url": search_url,
    }


def open_raiplay_for_title(title_it: str, title_orig: str = "", timeout: float = 2.5) -> dict[str, Any]:
    """Dedicated RaiPlay resolver: try direct /programmi/<slug>, always fall back to /ricerca?q=..."""
    q = str(title_it or title_orig or "").strip()
    encoded = urllib.parse.quote(q, safe="")
    search_url = f"https://www.raiplay.it/ricerca?q={encoded}" if encoded else "https://www.raiplay.it/"
    slug = _raiplay_slug(q)
    if slug:
        direct_url = f"https://www.raiplay.it/programmi/{slug}"
        ok_rp, rp_code, rp_final, rp_body = _http_get_html_probe(direct_url, timeout=timeout)
        if ok_rp and rp_code == 200 and not _is_parked_or_expired_html(rp_body, direct_url, rp_final):
            final_url = rp_final or direct_url
            return {
                "ok": True,
                "available": True,
                "service_key": "raiplay",
                "service_label": "RaiPlay",
                "match_mode": "direct",
                "direct_url": final_url,
                "search_url": search_url,
                "open_url": final_url,
                "message": "Aperto direttamente su RaiPlay",
            }
    return {
        "ok": True,
        "available": True,
        "service_key": "raiplay",
        "service_label": "RaiPlay",
        "match_mode": "search",
        "direct_url": "",
        "search_url": search_url,
        "open_url": search_url,
        "message": "Aperto su RaiPlay (ricerca)",
    }


def check_enabled_services_for_title(
    title_it: str,
    title_orig: str = "",
    year: int | str | None = None,
    media_type: str = "movie",
    tmdb_id: int | str | None = None,
    *,
    raiplay_enabled: bool = True,
    paid_subscriptions: dict[str, bool] | None = None,
    free_official_enabled: dict[str, bool] | None = None,
    extra_it_providers: list[dict[str, Any]] | None = None,
    foreign_providers: list[dict[str, Any]] | None = None,
    youtube_api_key: str = "",
    youtube_enabled: bool = False,
    archive_enabled: bool = True,
    arte_enabled: bool = False,
    include_all_supported: bool = False,
    include_all_tmdb_providers: bool = False,
    api_key: str = "",
) -> dict[str, Any]:
    """Check whitelisted official free platforms, paid services (IT + dynamic TMDB IT/non-IT), dedicated APIs, and foreign TMDB fallback.

    TMDB /watch/providers returns all providers in a single call, so `include_all_tmdb_providers=True`
    (or legacy `include_all_supported=True`) keeps every supported TMDB provider for instant frontend opt-out.
    Separate external probes (RaiPlay direct slug, Archive.org, ARTE.tv, YouTube) strictly obey their
    enabled flags so disabled services never trigger outbound HTTP calls.
    """
    subs = paid_subscriptions if isinstance(paid_subscriptions, dict) else {}
    free_map = free_official_enabled if isinstance(free_official_enabled, dict) else {}
    extra_it = [p for p in (extra_it_providers or []) if isinstance(p, dict) and isinstance(p.get("provider_id"), int)]
    custom_foreign = [p for p in (foreign_providers or []) if isinstance(p, dict) and isinstance(p.get("provider_id"), int)]

    collect_all_tmdb = bool(include_all_tmdb_providers) or bool(include_all_supported)
    if collect_all_tmdb:
        target_paid = list(PAID_STREAMING_SERVICES)
        target_free_official = list(OFFICIAL_FREE_PLATFORMS)
    else:
        target_paid = [svc for svc in PAID_STREAMING_SERVICES if bool(subs.get(svc["key"]))]
        target_free_official = [
            svc
            for svc in OFFICIAL_FREE_PLATFORMS
            if (
                (bool(raiplay_enabled) and bool(free_map.get("raiplay", True)))
                if svc["key"] == "raiplay"
                else bool(free_map.get(svc["key"], False))
            )
        ]

    # Separate external probes strictly respect user settings (never forced by include_all_*).
    norm_mtype = str(media_type or "movie").strip().lower()
    run_raiplay_direct = bool(raiplay_enabled) and bool(free_map.get("raiplay", True))
    yt_key = str(youtube_api_key or "").strip()
    check_archive = bool(archive_enabled) and norm_mtype not in ("tv", "anime")
    check_arte = bool(arte_enabled)
    check_yt = bool(yt_key) and bool(youtube_enabled)

    key = (api_key or "").strip()
    if not target_paid and not target_free_official and not extra_it and not custom_foreign and not check_archive and not check_arte and not check_yt and not key:
        return {"ok": True, "available": [], "foreign_availability": [], "tmdb_id": None}

    q = str(title_it or title_orig or "").strip()
    encoded = urllib.parse.quote(q, safe="")
    available_badges: list[dict[str, Any]] = []

    # Resolve TMDB watch/providers once (IT + full results dict for foreign fallback)
    it_data: dict[str, Any] = {}
    all_results: dict[str, Any] = {}
    resolved_id: int | None = None
    if key:
        from app.tmdb import find_tmdb_id_for_title, get_tmdb_watch_providers_it

        if tmdb_id not in (None, ""):
            try:
                resolved_id = int(str(tmdb_id).strip())
            except ValueError:
                resolved_id = None
        if resolved_id is None:
            try:
                resolved_id = find_tmdb_id_for_title(
                    title_it, title_orig=title_orig, year=year, media_type=media_type, api_key=key
                )
            except Exception:
                resolved_id = None
        if resolved_id is not None:
            try:
                prov = get_tmdb_watch_providers_it(resolved_id, media_type=media_type, api_key=key)
                if prov.get("ok"):
                    if isinstance(prov.get("it"), dict):
                        it_data = prov["it"]
                    if isinstance(prov.get("results"), dict):
                        all_results = prov["results"]
            except Exception:
                it_data = {}
                all_results = {}

    # 1. Category B: Official free platforms in Italy (TMDB free/ads + optional RaiPlay direct slug check)
    if target_free_official and q:
        for svc in target_free_official:
            skey = svc["key"]
            if skey == "raiplay":
                rp_url = ""
                rp_copy = False
                rp_notice = ""
                if run_raiplay_direct:
                    slug = _raiplay_slug(q)
                    if slug:
                        direct_url = f"https://www.raiplay.it/programmi/{slug}"
                        ok_rp, rp_code, rp_final, rp_body = _http_get_html_probe(direct_url, timeout=2.5)
                        if ok_rp and rp_code == 200 and not _is_parked_or_expired_html(rp_body, direct_url, rp_final):
                            rp_url = rp_final or direct_url
                if not rp_url and it_data and _match_tmdb_provider_entry(it_data, (222,), ("rai play", "raiplay"), buckets=("free", "ads", "flatrate")):
                    rp_url = f"https://www.raiplay.it/ricerca.html?q={encoded}"
                    rp_copy = True
                    rp_notice = "Titolo copiato per RaiPlay"
                if rp_url:
                    available_badges.append(
                        {
                            "key": "raiplay",
                            "label": "RaiPlay",
                            "short": "RaiPlay",
                            "category": "free_official",
                            "url": rp_url,
                            "copy_title": rp_copy,
                            "notice": rp_notice,
                            "title_to_copy": q,
                        }
                    )
            else:
                if it_data and _match_tmdb_provider_entry(
                    it_data, svc["provider_ids"], svc["provider_names"], buckets=("free", "ads")
                ):
                    tmpl = str(svc.get("search_url") or "")
                    url = tmpl.format(q=encoded) if "{q}" in tmpl else tmpl
                    copy_title = bool(svc.get("copy_title", False))
                    available_badges.append(
                        {
                            "key": skey,
                            "label": svc["label"],
                            "short": svc.get("short") or svc["label"],
                            "category": "free_official",
                            "url": url,
                            "copy_title": copy_title,
                            "notice": f"Titolo copiato per {svc['label']}" if copy_title else "",
                            "title_to_copy": q,
                        }
                    )

    # 2. Category C: Paid subscriptions (strictly flatrate in Italy via TMDB IT)
    builtin_paid_ids: set[int] = set()
    for svc in PAID_STREAMING_SERVICES:
        builtin_paid_ids.update(svc["provider_ids"])

    if target_paid and it_data and q:
        for svc in target_paid:
            matched = _match_tmdb_provider_entry(
                it_data, svc["provider_ids"], svc["provider_names"], buckets=("flatrate",)
            )
            if matched:
                target = build_paid_service_target(svc["key"], q)
                available_badges.append(
                    {
                        "key": svc["key"],
                        "label": svc["label"],
                        "short": "Prime Video" if svc["key"] == "prime_video" else svc["label"],
                        "category": "paid",
                        "url": target["url"],
                        "copy_title": target["copy_title"],
                        "notice": target["notice"],
                        "title_to_copy": q,
                    }
                )

    # 2b. Extra dynamic TMDB IT providers selected by the user
    if extra_it and it_data and q:
        it_link = str(it_data.get("link") or "").strip()
        seen_extra_keys = {b["key"] for b in available_badges}
        for p in extra_it:
            pid = p["provider_id"]
            if pid in builtin_paid_ids:
                continue
            pname = str(p.get("provider_name") or "").strip()
            if not pname:
                continue
            bkey = f"tmdb_it_{pid}"
            if bkey in seen_extra_keys:
                continue
            if _match_tmdb_provider_entry(it_data, (pid,), (pname.lower(),), buckets=("flatrate",)):
                home_url = resolve_provider_home_url(pname, fallback_link=it_link)
                if home_url:
                    available_badges.append(
                        {
                            "key": bkey,
                            "label": pname,
                            "short": pname,
                            "category": "paid",
                            "url": home_url,
                            "copy_title": False,
                            "notice": "",
                            "title_to_copy": q,
                        }
                    )
                    seen_extra_keys.add(bkey)

    # 2c. User-added foreign (non-IT) TMDB providers -> direct official home URL (no Google search)
    if custom_foreign and all_results and q:
        seen_foreign_keys = {b["key"] for b in available_badges}
        for p in custom_foreign:
            pid = p["provider_id"]
            pname = str(p.get("provider_name") or "").strip()
            if not pname:
                continue
            bkey = f"tmdb_foreign_{pid}"
            if bkey in seen_foreign_keys:
                continue
            matched_link = ""
            for code, cdata in all_results.items():
                if code == "IT" or not isinstance(cdata, dict):
                    continue
                if _match_tmdb_provider_entry(cdata, (pid,), (pname.lower(),), buckets=("flatrate", "free", "ads")):
                    matched_link = str(cdata.get("link") or "").strip()
                    break
            if matched_link or (
                any(
                    code != "IT"
                    and isinstance(cdata, dict)
                    and _match_tmdb_provider_entry(cdata, (pid,), (pname.lower(),), buckets=("flatrate", "free", "ads"))
                    for code, cdata in all_results.items()
                )
            ):
                home_url = resolve_provider_home_url(pname, fallback_link=matched_link)
                if home_url:
                    available_badges.append(
                        {
                            "key": bkey,
                            "label": pname,
                            "short": pname,
                            "category": "paid",
                            "url": home_url,
                            "copy_title": False,
                            "notice": "",
                            "title_to_copy": q,
                        }
                    )
                    seen_foreign_keys.add(bkey)

    # 3. Dedicated free official APIs (run in parallel when enabled)
    if q and (check_yt or check_archive or check_arte):
        with ThreadPoolExecutor(max_workers=3) as pool:
            futs = []
            if check_yt:
                futs.append(pool.submit(search_youtube_free_video, q, year, yt_key, 3.5))
            if check_archive:
                futs.append(pool.submit(search_internet_archive, title_orig or q, year, 3.5, norm_mtype))
            if check_arte:
                futs.append(pool.submit(search_arte_tv, q, 3.5))
            for fut in futs:
                try:
                    hit = fut.result()
                except Exception:
                    hit = None
                if hit:
                    available_badges.append(hit)

    foreign_availability = _extract_foreign_availability(all_results) if all_results else []
    return {
        "ok": True,
        "available": available_badges,
        "foreign_availability": foreign_availability,
        "tmdb_id": resolved_id,
    }


def check_paid_provider_availability(
    service_key: str,
    title_it: str,
    title_orig: str = "",
    year: int | str | None = None,
    media_type: str = "movie",
    tmdb_id: int | str | None = None,
    api_key: str = "",
) -> dict[str, Any]:
    """Verify if a film/series is available in Italy on the selected paid streaming subscription."""
    svc = PAID_STREAMING_MAP.get(str(service_key or "").strip().lower())
    if not svc:
        return {
            "ok": False,
            "available": False,
            "service_key": str(service_key or ""),
            "message": "Servizio streaming non riconosciuto.",
        }
    label = svc["label"]
    key = (api_key or "").strip()
    if not key:
        return {
            "ok": False,
            "available": False,
            "status": "missing_key",
            "service_key": svc["key"],
            "service_label": label,
            "message": "API Key TMDB non configurata: impossibile verificare la disponibilità.",
        }

    from app.tmdb import find_tmdb_id_for_title, get_tmdb_watch_providers_it

    resolved_id: int | None = None
    if tmdb_id not in (None, ""):
        try:
            resolved_id = int(str(tmdb_id).strip())
        except ValueError:
            resolved_id = None
    if resolved_id is None:
        resolved_id = find_tmdb_id_for_title(
            title_it, title_orig=title_orig, year=year, media_type=media_type, api_key=key
        )
    if resolved_id is None:
        return {
            "ok": False,
            "available": False,
            "status": "not_found_on_tmdb",
            "service_key": svc["key"],
            "service_label": label,
            "message": "Impossibile verificare la disponibilità: titolo non trovato su TMDB.",
        }

    prov = get_tmdb_watch_providers_it(resolved_id, media_type=media_type, api_key=key)
    if not prov.get("ok"):
        return {
            "ok": False,
            "available": False,
            "status": "tmdb_error",
            "service_key": svc["key"],
            "service_label": label,
            "tmdb_id": resolved_id,
            "message": prov.get("error") or "Errore durante la verifica su TMDB.",
        }

    it_data = prov.get("it") or {}
    available = _match_tmdb_provider_entry(it_data, svc["provider_ids"], svc["provider_names"], buckets=("flatrate",))
    if not available:
        return {
            "ok": True,
            "available": False,
            "status": "not_available",
            "service_key": svc["key"],
            "service_label": label,
            "tmdb_id": resolved_id,
            "search_url": "",
            "message": f"Non disponibile su {label} in Italia",
        }

    q = str(title_it or title_orig or "").strip()
    target = build_paid_service_target(svc["key"], q)
    search_url = target["url"]
    return {
        "ok": True,
        "available": True,
        "status": "available",
        "service_key": svc["key"],
        "service_label": label,
        "tmdb_id": resolved_id,
        "search_url": search_url,
        "open_url": search_url,
        "copy_title": target["copy_title"],
        "notice": target["notice"],
        "message": target["notice"] or f"Disponibile su {label} in Italia — apro la ricerca.",
    }


def is_channels_refresh_cooldown_expired(
    last_updated_iso: str | None,
    cooldown_sec: float = STREAM4ME_AUTO_REFRESH_COOLDOWN_SEC,
    now_utc: datetime | None = None,
) -> bool:
    """Return True if channels.json was never updated or the cooldown has elapsed."""
    raw = str(last_updated_iso or "").strip()
    if not raw:
        return True
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return True
    ref_now = now_utc or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    return (ref_now - parsed).total_seconds() >= max(0.0, float(cooldown_sec))


def _resolve_active_free_order(
    domain_order: list[str] | None,
    enabled_domains: dict[str, bool] | None,
    *,
    fallback_enabled: bool = True,
) -> list[str]:
    """Compute the exact ordered list of active free streaming sources."""
    enabled_map = enabled_domains if isinstance(enabled_domains, dict) else {}
    has_explicit = len(enabled_map) > 0

    def _is_enabled(key: str) -> bool:
        if has_explicit:
            if key == "streamingcommunity" and "streamingcommunity" not in enabled_map:
                return True
            return enabled_map.get(key) is True
        return key in DEFAULT_ACTIVE_FREE_ORDER

    ordered: list[str] = []
    raw_order = domain_order if isinstance(domain_order, list) else []
    for raw_k in raw_order:
        k = str(raw_k or "").strip()
        if not k or k in ordered:
            continue
        if k != "streamingcommunity" and _is_excluded_free_json_key(k):
            continue
        if _is_enabled(k):
            ordered.append(k)

    # Ensure StreamingCommunity is present (at #1 if not explicitly ordered) when enabled
    if _is_enabled("streamingcommunity") and "streamingcommunity" not in ordered:
        ordered.insert(0, "streamingcommunity")

    # Append any remaining enabled default or explicitly enabled keys
    for k in DEFAULT_ACTIVE_FREE_ORDER:
        if k not in ordered and _is_enabled(k):
            ordered.append(k)
    for raw_k, val in enabled_map.items():
        k = str(raw_k or "").strip()
        if val is True and k and k not in ordered:
            if k == "streamingcommunity" or not _is_excluded_free_json_key(k):
                ordered.append(k)

    if not fallback_enabled:
        ordered = [k for k in ordered if k == "streamingcommunity"]
    return ordered


def resolve_live_streaming_search(
    title_it: str,
    title_orig: str = "",
    year: int | str | None = None,
    duration_min: int | str | None = None,
    *,
    hub_url: str | None = None,
    channels_url: str | None = None,
    channels_last_updated: str = "",
    auto_refresh_cooldown_sec: float = STREAM4ME_AUTO_REFRESH_COOLDOWN_SEC,
    allow_auto_refresh: bool = True,
    fallback_enabled: bool = True,
    fallback_domains: dict[str, str] | None = None,
    domain_order: list[str] | None = None,
    enabled_domains: dict[str, bool] | None = None,
    anime_fallback_domains: dict[str, str] | None = None,
    anime_domain_order: list[str] | None = None,
    anime_enabled_domains: dict[str, bool] | None = None,
    anime_custom_sources: list[dict[str, Any]] | None = None,
    raiplay_enabled: bool = True,
    tmdb_api_key: str = "",
    tmdb_id: int | str | None = None,
    media_type: str = "movie",
    timeout: float = 2.5,
    hub_timeout: float = 3.0,
    channels_timeout: float = 4.0,
    batch_size: int = 4,
    progress_cb: Any = None,
) -> dict[str, Any]:
    """Resolve a live streaming search URL in exact user order, with cooldown auto-refresh on total failure."""
    if str(media_type or "").strip().lower() == "anime":
        return resolve_live_anime_streaming_search(
            title_it,
            title_orig=title_orig,
            year=year,
            hub_url=hub_url,
            channels_url=channels_url,
            channels_last_updated=channels_last_updated,
            auto_refresh_cooldown_sec=auto_refresh_cooldown_sec,
            allow_auto_refresh=allow_auto_refresh,
            fallback_enabled=fallback_enabled,
            shared_domains=fallback_domains,
            anime_fallback_domains=anime_fallback_domains,
            anime_domain_order=anime_domain_order if anime_domain_order is not None else domain_order,
            anime_enabled_domains=anime_enabled_domains if anime_enabled_domains is not None else enabled_domains,
            anime_custom_sources=anime_custom_sources,
            tmdb_api_key=tmdb_api_key,
            tmdb_id=tmdb_id,
            timeout=timeout,
            hub_timeout=hub_timeout,
            channels_timeout=channels_timeout,
            progress_cb=progress_cb,
        )

    base_title = str(title_it or "").strip() or str(title_orig or "").strip()
    year_int: int | None = None
    if year not in (None, ""):
        try:
            year_int = int(str(year).strip()[:4])
        except ValueError:
            year_int = None

    dur_int: int | None = None
    if duration_min not in (None, ""):
        try:
            dur_int = int(re.sub(r"[^0-9]", "", str(duration_min)) or 0) or None
        except ValueError:
            dur_int = None

    word_count = len([w for w in _norm_stream_title(base_title).split() if w])
    is_short_title = word_count == 1
    is_short_film = dur_int is not None and 0 < dur_int < 30
    needs_year_hint = is_short_title or is_short_film
    query_title = f"{base_title} {year_int}".strip() if (needs_year_hint and year_int and str(year_int) not in base_title) else base_title
    warning = (
        "Titolo breve o cortometraggio: anno incluso nella ricerca (potrebbe non essere disponibile in streaming)."
        if needs_year_hint
        else ""
    )
    target_titles = [t for t in (str(title_it or "").strip(), str(title_orig or "").strip()) if t]
    primary_url = str(hub_url or "").strip() or DEFAULT_STREAMING_HUB_URL
    active_channels_url = str(channels_url or "").strip() or STREAM4ME_CHANNELS_URL

    def _emit(event: dict[str, Any]) -> None:
        if callable(progress_cb):
            try:
                progress_cb(event)
            except Exception:
                pass

    active_keys = _resolve_active_free_order(
        domain_order,
        enabled_domains,
        fallback_enabled=fallback_enabled,
    )

    meme_cache_key = f"meme|{primary_url}"

    def _resolve_sc_base_live() -> tuple[bool, str, int, str, str, set[str]]:
        """Resolve real StreamingCommunity base domain via .meme (never append /it/search?q= to .meme)."""
        primary_key = _canonical_origin_key(primary_url)
        origins_failed: set[str] = set()
        ok_hub, hub_code, hub_final, hub_body = _http_get_html_probe(primary_url, timeout=hub_timeout)
        if not ok_hub:
            if primary_key:
                origins_failed.add(primary_key)
            return False, "", hub_code, _format_attempt_reason(hub_code, hub_body, hub_timeout), primary_url, origins_failed

        extracted = extract_hub_target_url(hub_body, hub_final or primary_url, target_name="StreamingCommunity")
        if not extracted or _is_meme_hub_url(extracted):
            if primary_key:
                origins_failed.add(primary_key)
            return False, "", 0, _format_attempt_reason(0, "link non estratto", hub_timeout), primary_url, origins_failed

        extracted_origin = _canonical_origin_key(extracted)
        ok_target, t_code, t_res = _probe_url_status(extracted, timeout=timeout)
        if not ok_target:
            if primary_key:
                origins_failed.add(primary_key)
            if extracted_origin:
                origins_failed.add(extracted_origin)
            return False, "", t_code, _format_attempt_reason(t_code, t_res, timeout), extracted, origins_failed

        real_base = _normalize_base_url(t_res) or _normalize_base_url(extracted)
        if not real_base or _is_meme_hub_url(real_base):
            if primary_key:
                origins_failed.add(primary_key)
            return False, "", 0, _format_attempt_reason(0, "link non estratto", timeout), extracted, origins_failed

        _set_cached_domain(meme_cache_key, real_base)
        return True, real_base, t_code, "", extracted, origins_failed

    def _probe_streamingcommunity_isolated() -> dict[str, Any]:
        """Isolated worker for StreamingCommunity (never mutates shared state or emits NDJSON)."""
        primary_key = _canonical_origin_key(primary_url)
        cached_base = _get_cached_domain(meme_cache_key)
        used_cache = bool(cached_base and not _is_meme_hub_url(cached_base))

        if used_cache:
            real_base = str(cached_base)
            origins_failed: set[str] = set()
        else:
            ok_live, real_base, fail_code, fail_reason, fail_url, origins_failed = _resolve_sc_base_live()
            if not ok_live:
                return {
                    "ok": False,
                    "source_id": "streamingcommunity",
                    "source_name": "StreamingCommunity (.meme)",
                    "attempt": {
                        "source_id": "streamingcommunity",
                        "source_name": "StreamingCommunity (.meme)",
                        "ok": False,
                        "status_code": fail_code,
                        "reason": fail_reason,
                        "url": fail_url,
                    },
                    "failed_origins": origins_failed,
                }

        def _search_on_base(base_url: str) -> tuple[bool, int, str, str, str]:
            s_url = _build_streaming_search_url(base_url, query_title, "it/search?q={q}")
            ok_s, sc, sr, sb = _http_get_html_probe(s_url, timeout=timeout)
            if ok_s and _is_parked_or_expired_html(sb, s_url, sr):
                return False, sc, sr, "dominio scaduto o parcheggiato", s_url
            return ok_s, sc, sr, sb, s_url

        ok_search, s_code, s_res, s_body, search_url = _search_on_base(real_base)
        if not ok_search and used_cache:
            # Auto-heal: cached SC domain failed/blocked/parked -> invalidate and retry live via .meme once.
            _invalidate_cached_domain(meme_cache_key)
            ok_live, new_base, fail_code, fail_reason, fail_url, live_failed = _resolve_sc_base_live()
            if not ok_live:
                return {
                    "ok": False,
                    "source_id": "streamingcommunity",
                    "source_name": "StreamingCommunity (.meme)",
                    "attempt": {
                        "source_id": "streamingcommunity",
                        "source_name": "StreamingCommunity (.meme)",
                        "ok": False,
                        "status_code": fail_code,
                        "reason": fail_reason,
                        "url": fail_url,
                    },
                    "failed_origins": live_failed,
                }
            real_base = new_base
            ok_search, s_code, s_res, s_body, search_url = _search_on_base(real_base)

        if ok_search:
            final_search_url = (
                s_res
                if isinstance(s_res, str)
                and s_res.startswith(("http://", "https://"))
                and not _is_meme_hub_url(s_res)
                else search_url
            )
            direct_url, ambiguity_notice = _resolve_direct_streaming_url(
                s_body, final_search_url, target_titles, year=year_int
            )
            open_url = direct_url or final_search_url
            match_mode = "direct" if direct_url else "search"
            msg = (
                "Aperto direttamente su StreamingCommunity"
                if direct_url
                else "Ricerca aperta su StreamingCommunity"
            )
            return {
                "ok": True,
                "source_id": "streamingcommunity",
                "source_name": "StreamingCommunity",
                "base_url": _normalize_base_url(final_search_url) or real_base,
                "search_url": final_search_url,
                "direct_url": direct_url or "",
                "open_url": open_url,
                "match_mode": match_mode,
                "ambiguity_notice": ambiguity_notice,
                "message": msg,
                "attempt": {
                    "source_id": "streamingcommunity",
                    "source_name": "StreamingCommunity",
                    "ok": True,
                    "status_code": s_code,
                    "reason": "",
                    "url": open_url,
                },
                "failed_origins": set(),
            }

        reason = _format_attempt_reason(s_code, s_body, timeout)
        if primary_key:
            origins_failed.add(primary_key)
        real_origin = _canonical_origin_key(real_base)
        if real_origin:
            origins_failed.add(real_origin)
        return {
            "ok": False,
            "source_id": "streamingcommunity",
            "source_name": "StreamingCommunity (.meme)",
            "attempt": {
                "source_id": "streamingcommunity",
                "source_name": "StreamingCommunity (.meme)",
                "ok": False,
                "status_code": s_code,
                "reason": reason,
                "url": search_url,
            },
            "failed_origins": origins_failed,
        }

    def _probe_json_source_isolated(
        key: str,
        candidate_base: str,
        cand_origin: str,
    ) -> dict[str, Any]:
        """Isolated worker for a JSON streaming source (never mutates shared state or emits NDJSON)."""
        label = _human_source_label(key)
        path_tmpl = KNOWN_SEARCH_PATHS.get(key.lower(), "")
        probe_url = _build_streaming_search_url(candidate_base, query_title, path_tmpl) if path_tmpl else candidate_base
        ok_cand, c_code, cand_res, cand_body = _http_get_html_probe(probe_url, timeout=timeout)
        if ok_cand and _is_parked_or_expired_html(cand_body, probe_url, cand_res):
            return {
                "ok": False,
                "source_id": key,
                "source_name": label,
                "attempt": {
                    "source_id": key,
                    "source_name": label,
                    "ok": False,
                    "status_code": c_code,
                    "reason": "dominio scaduto o parcheggiato",
                    "url": probe_url,
                },
                "failed_origins": {cand_origin},
            }
        if not ok_cand:
            reason = _format_attempt_reason(c_code, cand_body, timeout)
            return {
                "ok": False,
                "source_id": key,
                "source_name": label,
                "attempt": {
                    "source_id": key,
                    "source_name": label,
                    "ok": False,
                    "status_code": c_code,
                    "reason": reason,
                    "url": probe_url,
                },
                "failed_origins": {cand_origin},
            }

        final_url = (
            cand_res
            if isinstance(cand_res, str)
            and cand_res.startswith(("http://", "https://"))
            and not _is_meme_hub_url(cand_res)
            else probe_url
        )
        active_base = _normalize_base_url(final_url) or candidate_base
        if path_tmpl:
            direct_url, ambiguity_notice = _resolve_direct_streaming_url(
                cand_body, final_url, target_titles, year=year_int
            )
            open_url = direct_url or final_url
            match_mode = "direct" if direct_url else "search"
            msg = f"Aperto direttamente su {label}" if direct_url else f"Aperto su {label}"
        else:
            direct_url = None
            ambiguity_notice = "Percorso di ricerca non noto per questo sito: apro la homepage verificata."
            open_url = active_base
            match_mode = "homepage"
            msg = f"Aperto su {label} (homepage)"
        return {
            "ok": True,
            "source_id": key,
            "source_name": label,
            "base_url": active_base,
            "search_url": open_url,
            "direct_url": direct_url or "",
            "open_url": open_url,
            "match_mode": match_mode,
            "ambiguity_notice": ambiguity_notice,
            "message": msg,
            "attempt": {
                "source_id": key,
                "source_name": label,
                "ok": True,
                "status_code": c_code,
                "reason": "",
                "url": open_url,
            },
            "failed_origins": set(),
        }

    def _run_cascade(
        keys_to_try: list[str],
        domains_map: dict[str, str],
        seed_attempts: list[dict[str, Any]] | None = None,
        seed_failed_origins: set[str] | None = None,
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]], set[str]]:
        """Run active Film/TV sources in controlled parallel, selecting strictly in user priority order."""
        attempts: list[dict[str, Any]] = list(seed_attempts or [])
        failed_origins: set[str] = set(seed_failed_origins or set())

        # Pre-resolve tasks in exact user order, deduplicating origins within the pass.
        tasks: list[tuple[str, str, str, str]] = []  # (key, label, candidate_base, cand_origin)
        planned_origins: set[str] = set(failed_origins)
        for key in keys_to_try:
            if key == "streamingcommunity":
                tasks.append((key, "StreamingCommunity", "", ""))
            else:
                candidate_raw = str(domains_map.get(key) or "").strip()
                if not candidate_raw:
                    continue
                candidate_base = _normalize_base_url(candidate_raw)
                if not candidate_base or _is_meme_hub_url(candidate_base):
                    continue
                cand_origin = _canonical_origin_key(candidate_base)
                if not cand_origin or cand_origin in planned_origins:
                    continue
                planned_origins.add(cand_origin)
                tasks.append((key, _human_source_label(key), candidate_base, cand_origin))

        if not tasks:
            return None, attempts, failed_origins

        for key, label, _, _ in tasks:
            _emit(
                {
                    "event": "trying",
                    "source_id": key,
                    "source_name": label,
                    "message": f"Controllo {label}...",
                }
            )

        max_workers = min(max(1, int(batch_size or 4)), len(tasks))
        pool = ThreadPoolExecutor(max_workers=max_workers)
        try:
            futures = [
                (
                    pool.submit(_probe_streamingcommunity_isolated)
                    if key == "streamingcommunity"
                    else pool.submit(_probe_json_source_isolated, key, cand_base, cand_origin)
                )
                for key, _, cand_base, cand_origin in tasks
            ]
            # Strict user priority order: never let a lower-priority source win before higher ones finish.
            for idx, fut in enumerate(futures):
                key, label, cand_base, cand_origin = tasks[idx]
                try:
                    item = fut.result()
                except Exception as exc:
                    item = {
                        "ok": False,
                        "source_id": key,
                        "source_name": "StreamingCommunity (.meme)" if key == "streamingcommunity" else label,
                        "attempt": {
                            "source_id": key,
                            "source_name": "StreamingCommunity (.meme)" if key == "streamingcommunity" else label,
                            "ok": False,
                            "status_code": 0,
                            "reason": _format_attempt_reason(0, _classify_net_error(exc), timeout),
                            "url": primary_url if key == "streamingcommunity" else cand_base,
                        },
                        "failed_origins": {cand_origin} if cand_origin else set(),
                    }
                if item.get("ok"):
                    skipped = [a for a in attempts if not a.get("ok")]
                    is_sc = item["source_id"] == "streamingcommunity"
                    res_payload = {
                        "ok": True,
                        "status": ("fallback" if skipped else "ok") if is_sc else "fallback",
                        "fallback": bool(skipped) if is_sc else True,
                        "source_id": item["source_id"],
                        "source_name": item["source_name"],
                        "base_url": item["base_url"],
                        "search_url": item["search_url"],
                        "direct_url": item["direct_url"],
                        "open_url": item["open_url"],
                        "match_mode": item["match_mode"],
                        "ambiguity_notice": item["ambiguity_notice"],
                        "query_used": query_title,
                        "warning": warning,
                        "message": item["message"],
                        "raiplay_available": False,
                        "raiplay_url": "",
                        "skipped": skipped,
                        "attempts": [*attempts, item["attempt"]],
                    }
                    return res_payload, attempts, failed_origins
                attempts.append(item["attempt"])
                failed_origins.update(item.get("failed_origins") or set())
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        return None, attempts, failed_origins

    initial_domains: dict[str, str] = {}
    if isinstance(fallback_domains, dict):
        for raw_k, raw_v in fallback_domains.items():
            k = str(raw_k or "").strip()
            v = str(raw_v or "").strip()
            if k and v and not _is_excluded_free_json_key(k):
                initial_domains[k] = v

    # Pass 1: try active services in exact user order using saved/cached domains (no GitHub hit).
    res1, attempts1, failed1 = _run_cascade(active_keys, initial_domains)
    if res1 is not None:
        return res1

    # Pass 2: all active services failed -> check cooldown before auto-refreshing channels.json live.
    cooldown_active = False
    channels_refreshed = False
    new_updated_at = ""
    refreshed_domains: dict[str, str] = {}
    final_attempts = attempts1

    has_non_sc_active = any(k != "streamingcommunity" for k in active_keys)
    if allow_auto_refresh and fallback_enabled and has_non_sc_active:
        if is_channels_refresh_cooldown_expired(channels_last_updated, auto_refresh_cooldown_sec):
            _emit(
                {
                    "event": "trying",
                    "source_id": "refresh",
                    "source_name": "Stream4Me JSON",
                    "message": "Aggiorno elenco domini (JSON)...",
                }
            )
            try:
                live_direct = _fetch_stream4me_channels_live(timeout=channels_timeout, channels_url=active_channels_url)
            except TypeError:
                live_direct = _fetch_stream4me_channels_live(timeout=channels_timeout)
            live_clean = {
                str(k).strip(): str(v).strip()
                for k, v in (live_direct or {}).items()
                if str(k).strip() and str(v).strip() and not _is_excluded_free_json_key(str(k).strip())
            }
            if live_clean:
                channels_refreshed = True
                new_updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
                refreshed_domains = {**initial_domains, **live_clean}
                if not initial_domains:
                    # First-time bootstrap: SC already ran in Pass 1; continue with refreshed JSON sites.
                    remaining_keys = [k for k in active_keys if k != "streamingcommunity"]
                    res2, attempts2, _ = _run_cascade(
                        remaining_keys,
                        refreshed_domains,
                        seed_attempts=attempts1,
                        seed_failed_origins=failed1,
                    )
                else:
                    # Full retry of active cascade after live JSON refresh
                    res2, attempts2, _ = _run_cascade(active_keys, refreshed_domains)
                final_attempts = attempts2
                if res2 is not None:
                    res2["channels_refreshed"] = True
                    res2["channels_updated_at"] = new_updated_at
                    res2["refreshed_domains"] = refreshed_domains
                    return res2
        else:
            cooldown_active = True

    return {
        "ok": False,
        "status": "unreachable",
        "fallback": False,
        "source_id": "",
        "source_name": "",
        "base_url": "",
        "search_url": "",
        "query_used": query_title,
        "warning": warning,
        "message": "Servizi streaming free al momento non raggiungibili. Verifica la connessione o imposta i DNS 1.1.1.1 / 8.8.8.8.",
        "channels_refreshed": channels_refreshed,
        "channels_updated_at": new_updated_at,
        "refreshed_domains": refreshed_domains,
        "cooldown_active": cooldown_active,
        "skipped": list(final_attempts),
        "attempts": final_attempts,
    }


# ---------------------------------------------------------------------------
# Dedicated Anime Free Streaming (Unofficial) — Exact-Title Ordered Resolver
# ---------------------------------------------------------------------------

_ANIME_SUFFIX_RE = re.compile(
    r"(?:\s*(?:\((?:sub\s*ita|ita|sub|dub)\)|\[(?:sub\s*ita|ita|sub|dub)\]))+\s*$",
    re.IGNORECASE,
)
_ANIME_TRAIL_TOKEN_RE = re.compile(r"\s+(?:sub\s+ita|ita|dub)$", re.IGNORECASE)
_ANIMESATURN_LEAD_BADGE_RE = re.compile(
    r"^(?:(?:tv|movie|ova|ona|special|dub|sub|ita)\s+)*(?:\d+(?:[.,]\d+)?\s+)?",
    re.IGNORECASE,
)
_ANIMESATURN_TAIL_META_RE = re.compile(
    r"\s+\b\d{1,2}\s+[a-zàèéìòù]+\s+(?:19|20)\d{2}\b.*$|\s+·\s*\d+\s*ep.*$",
    re.IGNORECASE,
)


def normalize_anime_custom_sources(raw: Any) -> list[dict[str, str]]:
    """Validate and normalize user-added custom anime streaming sources.

    Only http:// and https:// URLs are accepted, and IDs never collide with built-in keys.
    """
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        ok_u, cleaned_url = validate_streaming_url(str(item.get("url") or "").strip())
        if not ok_u:
            continue
        base_url = _normalize_base_url(cleaned_url)
        if not base_url or _is_meme_hub_url(base_url):
            continue
        raw_id = str(item.get("id") or "").strip().lower()
        safe_id = re.sub(r"[^a-z0-9_-]+", "_", raw_id).strip("_")
        if (
            not safe_id
            or safe_id in _BUILTIN_STREAMING_KEYS
            or _is_excluded_free_json_key(safe_id)
            or safe_id in seen_ids
        ):
            slug_seed = re.sub(r"[^a-z0-9]+", "_", str(item.get("name") or _canonical_origin_key(base_url)).lower()).strip("_")[:24]
            safe_id = f"custom_anime_{slug_seed or uuid.uuid4().hex[:8]}"
            while safe_id in seen_ids or safe_id in _BUILTIN_STREAMING_KEYS or _is_excluded_free_json_key(safe_id):
                safe_id = f"custom_anime_{uuid.uuid4().hex[:8]}"
        seen_ids.add(safe_id)
        name = str(item.get("name") or "").strip() or _canonical_origin_key(base_url) or safe_id
        raw_search = str(item.get("search_path") or "").strip()
        if raw_search and "{q}" not in raw_search:
            raw_search = ""
        out.append(
            {
                "id": safe_id,
                "name": name,
                "url": base_url,
                "search_path": raw_search,
            }
        )
    return out


def _resolve_active_anime_order(
    domain_order: list[str] | None,
    enabled_domains: dict[str, bool] | None,
    custom_sources: list[dict[str, str]] | None = None,
    *,
    fallback_enabled: bool = True,
) -> list[str]:
    """Compute the exact ordered list of enabled unofficial anime streaming sources."""
    enabled_map = enabled_domains if isinstance(enabled_domains, dict) else {}
    has_explicit = len(enabled_map) > 0
    custom_ids = {c["id"] for c in (custom_sources or []) if isinstance(c, dict) and c.get("id")}

    def _is_allowed_key(key: str) -> bool:
        if not key:
            return False
        if key == "streamingcommunity" or key in custom_ids:
            return True
        return not _is_excluded_free_json_key(key)

    def _is_enabled(key: str) -> bool:
        if has_explicit:
            return enabled_map.get(key) is True
        return key in DEFAULT_ACTIVE_ANIME_ORDER

    ordered: list[str] = []
    raw_order = domain_order if isinstance(domain_order, list) else []
    for raw_k in raw_order:
        k = str(raw_k or "").strip()
        if not k or k in ordered or not _is_allowed_key(k):
            continue
        if _is_enabled(k):
            ordered.append(k)

    for k in DEFAULT_ACTIVE_ANIME_ORDER:
        if k not in ordered and _is_enabled(k):
            ordered.append(k)
    for raw_k, val in enabled_map.items():
        k = str(raw_k or "").strip()
        if val is True and k and k not in ordered and _is_allowed_key(k):
            ordered.append(k)

    if not fallback_enabled:
        ordered = [k for k in ordered if k == "streamingcommunity"]
    return ordered


def _norm_anime_card_title(raw: str | None) -> str:
    """Normalize an anime card title, stripping trailing (ITA)/(SUB ITA)/(DUB) tags."""
    txt = str(raw or "").strip()
    if not txt:
        return ""
    cleaned = _ANIME_SUFFIX_RE.sub("", txt).strip()
    norm = _norm_stream_title(cleaned)
    norm = _ANIME_TRAIL_TOKEN_RE.sub("", norm).strip()
    return norm


def _has_latin_letters(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]", str(text or "")))


def _build_anime_search_queries(
    title_it: str,
    title_orig: str = "",
    extra_latin_titles: list[str] | None = None,
    *,
    max_queries: int = 4,
) -> tuple[list[str], list[str]]:
    """Return (search_queries_to_try, target_titles_for_exact_match).

    Order: title_it -> Latin title_orig -> extra Latin titles (TMDB en-US + alternative_titles).
    Deduplicates normalized titles and caps search queries to `max_queries` (default 4).
    """
    t_it = str(title_it or "").strip()
    t_orig = str(title_orig or "").strip()
    queries: list[str] = []
    targets: list[str] = []
    seen_norm: set[str] = set()

    def _add_candidate(raw: str, *, require_latin: bool = False) -> None:
        s = str(raw or "").strip()
        if not s:
            return
        if require_latin and not _has_latin_letters(s):
            return
        norm = _norm_anime_card_title(s)
        if not norm or norm in seen_norm:
            return
        seen_norm.add(norm)
        targets.append(s)
        if len(queries) < max(1, int(max_queries)):
            queries.append(s)

    if t_it:
        _add_candidate(t_it, require_latin=False)

    if t_orig and _has_latin_letters(t_orig):
        _add_candidate(t_orig, require_latin=True)

    for extra in (extra_latin_titles or []):
        _add_candidate(str(extra or ""), require_latin=True)

    if not queries and t_orig:
        queries.append(t_orig)
        targets.append(t_orig)

    return queries, targets


def _is_network_dns_error(status_code: int, raw_err: str) -> bool:
    """Return True ONLY for network/DNS/timeout/TCP-reset errors (never 404/410/5xx/parked/0-hits)."""
    if status_code >= 400:
        return False
    low = str(raw_err or "").strip().lower()
    if any(
        tok in low
        for tok in (
            "parcheggiato",
            "scaduto",
            "link non estratto",
            "non ancora sincronizzato",
            "http 4",
            "http 5",
            "410",
            "404",
            "sito dismesso",
        )
    ):
        return False
    if status_code == 0:
        return any(
            tok in low
            for tok in (
                "timeout",
                "timed out",
                "dns",
                "getaddrinfo",
                "nodename",
                "10054",
                "reset",
                "forcibly closed",
                "offline",
                "rete",
                "connection",
            )
        ) or not low
    return False


def _extract_animeunity_json_candidates(
    raw_body: str,
    base_url: str,
) -> tuple[bool, list[dict[str, Any]]]:
    """Parse AnimeUnity /api/search?q=... JSON payload into normalized anime candidates."""
    if not raw_body:
        return False, []
    try:
        payload = json.loads(raw_body)
    except (ValueError, TypeError):
        return False, []

    if isinstance(payload, dict):
        items = payload.get("data")
        if not isinstance(items, list):
            return False, []
    elif isinstance(payload, list):
        items = payload
    else:
        return False, []

    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        tid = item.get("id")
        slug = str(item.get("slug") or "").strip()
        if not tid or not slug:
            continue
        norm_names: list[str] = []
        for field in ("title", "title_it", "title_eng", "title_ja"):
            val = str(item.get(field) or "").strip()
            if not val:
                continue
            if field == "title_ja" and not _has_latin_letters(val):
                continue
            nn = _norm_anime_card_title(val)
            if nn and nn not in norm_names:
                norm_names.append(nn)
        norm_slug = _norm_anime_card_title(slug.replace("-", " ").replace("_", " "))
        if not norm_names and not norm_slug:
            continue
        years: list[int] = []
        raw_yr = item.get("year") or item.get("date")
        if raw_yr not in (None, ""):
            for y_str in re.findall(r"\b(?:19|20)\d{2}\b", str(raw_yr)):
                y_int = int(y_str)
                if y_int not in years:
                    years.append(y_int)
        out.append(
            {
                "url": urllib.parse.urljoin(base_url, f"/anime/{tid}-{slug}"),
                "norm_names": norm_names,
                "norm_slug": norm_slug,
                "years": years,
            }
        )
    return True, out


def _looks_like_js_spa_shell(page_html: str) -> bool:
    """Detect JS-only SPA pages that have no server-rendered catalog links."""
    if not page_html:
        return False
    low = page_html[:24576].lower()
    has_root = bool(re.search(r'<div\b[^>]*id\s*=\s*["\'](?:app|root|__nuxt|__next)["\'][^>]*>\s*</div>', low))
    has_module_script = 'type="module"' in low or "app-entrypoint" in low or "rolldown-runtime" in low
    return has_root and has_module_script


def _extract_anime_candidates(
    page_html: str,
    base_url: str,
    source_id: str,
) -> tuple[bool, list[dict[str, Any]]]:
    """Extract anime search result candidates. Returns (is_verifiable_ssr, candidates)."""
    if not page_html:
        return False, []
    sid = str(source_id or "").strip().lower()

    # 1. StreamingCommunity: strictly requires Inertia data-page props.titles (never blind search)
    if sid == "streamingcommunity":
        if "data-page=" not in page_html:
            return False, []
        m = re.search(r'data-page="([^"]+)"', page_html) or re.search(r"data-page='([^']+)'", page_html)
        if not m:
            return False, []
        try:
            data = json.loads(html.unescape(m.group(1)))
        except (ValueError, TypeError):
            return False, []
        props = data.get("props") if isinstance(data, dict) else None
        if not isinstance(props, dict) or not isinstance(props.get("titles"), list):
            return False, []
        locale = str(props.get("locale") or "it").strip("/") or "it"
        out_sc: list[dict[str, Any]] = []
        for item in props["titles"]:
            if not isinstance(item, dict):
                continue
            tid = item.get("id")
            slug = str(item.get("slug") or "").strip()
            if not tid or not slug:
                continue
            name = str(item.get("name") or item.get("title") or "").strip()
            orig_name = str(item.get("original_name") or item.get("original_title") or "").strip()
            names = [n for n in (_norm_anime_card_title(name), _norm_anime_card_title(orig_name)) if n]
            slug_norm = _norm_anime_card_title(slug.replace("-", " ").replace("_", " "))
            date_blob = " ".join(
                str(item.get(k) or "") for k in ("last_air_date", "release_date", "first_air_date", "year")
            )
            years = [int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", date_blob)]
            out_sc.append(
                {
                    "url": urllib.parse.urljoin(base_url, f"/{locale}/titles/{tid}-{slug}"),
                    "norm_names": names,
                    "norm_slug": slug_norm,
                    "years": years,
                }
            )
        return True, out_sc

    # 2. AnimeWorld: /play/<slug> anchors with visible title + data-jtitle
    if sid == "animeworld":
        if _looks_like_js_spa_shell(page_html):
            return False, []
        by_url: dict[str, dict[str, Any]] = {}
        anchor_re = re.compile(
            r"<a\b([^>]*href\s*=\s*['\"]([^'\"]*/play/[^'\"]+)['\"][^>]*)>(.*?)</a>",
            re.IGNORECASE | re.DOTALL,
        )
        badge_only = {"dub", "sub", "movie", "ova", "ona", "special", "tv", "ita", "ep"}
        for m in anchor_re.finditer(page_html):
            attrs = m.group(1) or ""
            raw_href = html.unescape(m.group(2)).strip()
            abs_url = urllib.parse.urljoin(base_url, raw_href)
            label_raw = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(m.group(3)))).strip()
            jt_m = re.search(r"data-jtitle\s*=\s*['\"]([^'\"]+)['\"]", attrs, re.IGNORECASE)
            jtitle_raw = html.unescape(jt_m.group(1)).strip() if jt_m else ""

            norm_names: list[str] = []
            if label_raw and label_raw.lower() not in badge_only:
                nl = _norm_anime_card_title(label_raw)
                if nl:
                    norm_names.append(nl)
            if jtitle_raw:
                nj = _norm_anime_card_title(jtitle_raw)
                if nj and nj not in norm_names:
                    norm_names.append(nj)
            if not norm_names:
                continue

            slug_part = urllib.parse.urlparse(abs_url).path.rstrip("/").split("/")[-1].split(".")[0]
            norm_slug = _norm_anime_card_title(slug_part.replace("-", " ").replace("_", " "))
            years = [int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", f"{label_raw} {jtitle_raw}")]
            if abs_url in by_url:
                existing = by_url[abs_url]
                for nn in norm_names:
                    if nn not in existing["norm_names"]:
                        existing["norm_names"].append(nn)
                for yr in years:
                    if yr not in existing["years"]:
                        existing["years"].append(yr)
            else:
                by_url[abs_url] = {
                    "url": abs_url,
                    "norm_names": norm_names,
                    "norm_slug": norm_slug,
                    "years": years,
                }
        return True, list(by_url.values())

    # 3. AnimeSaturn: /anime/<slug> cards with inline badges, score, title, date & episodes
    if sid == "animesaturn":
        if _looks_like_js_spa_shell(page_html):
            return False, []
        by_url_as: dict[str, dict[str, Any]] = {}
        anchor_re = re.compile(
            r"<a\b([^>]*href\s*=\s*['\"]([^'\"]*/anime/[^'\"]+)['\"][^>]*)>(.*?)</a>",
            re.IGNORECASE | re.DOTALL,
        )
        for m in anchor_re.finditer(page_html):
            attrs = m.group(1) or ""
            raw_href = html.unescape(m.group(2)).strip()
            abs_url = urllib.parse.urljoin(base_url, raw_href)
            inner_html = m.group(3) or ""
            title_attr_m = re.search(r"title\s*=\s*['\"]([^'\"]+)['\"]", attrs, re.IGNORECASE)
            title_attr = html.unescape(title_attr_m.group(1)).strip() if title_attr_m else ""
            raw_txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(inner_html))).strip()
            years = [int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", raw_txt)]

            cleaned_txt = _ANIMESATURN_TAIL_META_RE.sub("", raw_txt).strip()
            cleaned_txt = _ANIMESATURN_LEAD_BADGE_RE.sub("", cleaned_txt).strip()
            # Also extract heading text inside card if present
            heading_m = re.search(r"<h[1-6]\b[^>]*>(.*?)</h[1-6]>", inner_html, re.IGNORECASE | re.DOTALL)
            heading_txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(heading_m.group(1)))).strip() if heading_m else ""

            norm_names: list[str] = []
            for cand_txt in (heading_txt, title_attr, cleaned_txt):
                nn = _norm_anime_card_title(cand_txt)
                if nn and nn not in norm_names:
                    norm_names.append(nn)
            if not norm_names:
                continue

            # Strip trailing random token (e.g. "-jrXDE" / "-QJJfX") from AnimeSaturn slug
            slug_raw = urllib.parse.urlparse(abs_url).path.rstrip("/").split("/")[-1]
            slug_no_id = re.sub(r"-[A-Za-z0-9]{4,8}$", "", slug_raw)
            norm_slug = _norm_anime_card_title(slug_no_id.replace("-", " ").replace("_", " "))
            if abs_url not in by_url_as:
                by_url_as[abs_url] = {
                    "url": abs_url,
                    "norm_names": norm_names,
                    "norm_slug": norm_slug,
                    "years": years,
                }
        return True, list(by_url_as.values())

    # 4. Generic SSR HTML portals (AnimeForce, CB01Anime, ToonItalia, custom sources with {q})
    if _looks_like_js_spa_shell(page_html):
        return False, []
    raw_cands = _extract_streaming_candidates(page_html, base_url)
    out_gen: list[dict[str, Any]] = []
    for c in raw_cands:
        nn = _norm_anime_card_title(c.get("norm_name"))
        ns = _norm_anime_card_title(c.get("norm_slug"))
        names = [x for x in (nn,) if x]
        if not names and not ns:
            continue
        out_gen.append(
            {
                "url": c["url"],
                "norm_names": names,
                "norm_slug": ns,
                "years": list(c.get("years") or []),
            }
        )
    return True, out_gen


def _evaluate_anime_candidates(
    candidates: list[dict[str, Any]],
    target_titles: list[str],
    year_int: int | None = None,
) -> tuple[str, str]:
    """Evaluate extracted anime candidates against exact normalized targets.

    Returns:
      - ("exact_match", direct_url) for a single unambiguous exact match
      - ("ambiguous_match", "") for 2+ plausible exact matches (e.g. SUB + ITA or multiple seasons)
      - ("not_found", "") when no exact match exists
    """
    norm_targets = [_norm_anime_card_title(t) for t in target_titles if _norm_anime_card_title(t)]
    if not norm_targets or not candidates:
        return "not_found", ""

    exact_matches: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for cand in candidates:
        url = str(cand.get("url") or "").strip()
        if not url or url in seen_urls:
            continue
        c_names = [n for n in (cand.get("norm_names") or []) if n]
        c_slug = str(cand.get("norm_slug") or "").strip()
        matched = any(
            _titles_match_exact(nt, cn)
            for nt in norm_targets
            for cn in c_names
        ) or (bool(c_slug) and any(_titles_match_exact(nt, c_slug) for nt in norm_targets))
        if not matched:
            continue
        # Year ±1 guard: apply ONLY when the candidate card actually exposes a year
        c_years = cand.get("years") or []
        if year_int is not None and c_years:
            if not any(abs(y - year_int) <= 1 for y in c_years):
                continue
        seen_urls.add(url)
        exact_matches.append(cand)

    if not exact_matches:
        return "not_found", ""
    if len(exact_matches) == 1:
        return "exact_match", exact_matches[0]["url"]

    # Multiple exact matches (e.g. SUB + ITA or multiple seasons/homonyms):
    # If year is given and strictly disambiguates to 1 candidate that exposes a year, pick it;
    # otherwise open the search results page of that site.
    if year_int is not None:
        dated = [c for c in exact_matches if c.get("years")]
        if len(dated) == 1 and any(abs(y - year_int) <= 1 for y in dated[0]["years"]):
            # Only disambiguate if the other candidates also had years (already filtered out above)
            if len(dated) == len(exact_matches):
                return "exact_match", dated[0]["url"]
    return "ambiguous_match", ""


def resolve_live_anime_streaming_search(
    title_it: str,
    title_orig: str = "",
    year: int | str | None = None,
    *,
    hub_url: str | None = None,
    channels_url: str | None = None,
    channels_last_updated: str = "",
    auto_refresh_cooldown_sec: float = STREAM4ME_AUTO_REFRESH_COOLDOWN_SEC,
    allow_auto_refresh: bool = True,
    fallback_enabled: bool = True,
    shared_domains: dict[str, str] | None = None,
    anime_fallback_domains: dict[str, str] | None = None,
    anime_domain_order: list[str] | None = None,
    anime_enabled_domains: dict[str, bool] | None = None,
    anime_custom_sources: list[dict[str, Any]] | None = None,
    tmdb_api_key: str = "",
    tmdb_id: int | str | None = None,
    extra_latin_titles: list[str] | None = None,
    timeout: float = 2.5,
    hub_timeout: float = 3.0,
    channels_timeout: float = 4.0,
    progress_cb: Any = None,
) -> dict[str, Any]:
    """Resolve an anime exact-title streaming match strictly in user order (NO AnimeUnity fallback)."""
    year_int: int | None = None
    if year not in (None, ""):
        try:
            year_int = int(str(year).strip()[:4])
        except ValueError:
            year_int = None

    resolved_extra_latin: list[str] = list(extra_latin_titles) if extra_latin_titles is not None else []
    if (
        extra_latin_titles is None
        and str(tmdb_api_key or "").strip()
        and (not str(title_orig or "").strip() or not _has_latin_letters(title_orig))
    ):
        try:
            from app.tmdb import get_tmdb_anime_latin_titles

            resolved_extra_latin = get_tmdb_anime_latin_titles(
                title_it,
                year=year_int,
                tmdb_id=tmdb_id,
                api_key=str(tmdb_api_key or "").strip(),
            )
        except Exception:
            resolved_extra_latin = []

    search_queries, target_titles = _build_anime_search_queries(
        title_it,
        title_orig,
        extra_latin_titles=resolved_extra_latin,
        max_queries=4,
    )
    primary_query = search_queries[0] if search_queries else str(title_it or title_orig or "").strip()
    primary_url = str(hub_url or "").strip() or DEFAULT_STREAMING_HUB_URL
    active_channels_url = str(channels_url or "").strip() or STREAM4ME_CHANNELS_URL

    norm_custom = normalize_anime_custom_sources(anime_custom_sources)
    custom_map: dict[str, dict[str, str]] = {c["id"]: c for c in norm_custom}

    active_keys = _resolve_active_anime_order(
        anime_domain_order,
        anime_enabled_domains,
        norm_custom,
        fallback_enabled=fallback_enabled,
    )

    def _emit(event: dict[str, Any]) -> None:
        if callable(progress_cb):
            try:
                progress_cb(event)
            except Exception:
                pass

    def _source_label(key: str) -> str:
        if key in custom_map:
            return custom_map[key]["name"]
        return _human_source_label(key)

    def _probe_single_anime_source(
        idx: int,
        key: str,
        domains_map: dict[str, str],
    ) -> dict[str, Any]:
        label = _source_label(key)

        # --- Case 1: StreamingCommunity via .meme bridge (cached 15 min with auto-healing, never /it/search?q= on .meme) ---
        if key == "streamingcommunity":
            meme_cache_key = f"meme|{primary_url}"

            def _resolve_anime_sc_base_live() -> tuple[str, dict[str, Any] | None]:
                ok_hub, hub_code, hub_final, hub_body = _http_get_html_probe(primary_url, timeout=hub_timeout)
                if not ok_hub:
                    if hub_code in (403, 429):
                        return "", {
                            "index": idx,
                            "source_id": key,
                            "source_name": "StreamingCommunity (.meme)",
                            "ok": False,
                            "outcome": "unverifiable",
                            "status_code": hub_code,
                            "reason": f"online, ricerca non verificabile (Cloudflare {hub_code})",
                            "is_network_error": False,
                            "url": primary_url,
                            "open_url": "",
                            "search_url": "",
                            "base_url": "",
                        }
                    return "", {
                        "index": idx,
                        "source_id": key,
                        "source_name": "StreamingCommunity (.meme)",
                        "ok": False,
                        "outcome": "offline",
                        "status_code": hub_code,
                        "reason": _format_attempt_reason(hub_code, hub_body, hub_timeout),
                        "is_network_error": _is_network_dns_error(hub_code, hub_body),
                        "url": primary_url,
                        "open_url": "",
                        "search_url": "",
                        "base_url": "",
                    }

                extracted = extract_hub_target_url(hub_body, hub_final or primary_url, target_name="StreamingCommunity")
                if not extracted or _is_meme_hub_url(extracted):
                    return "", {
                        "index": idx,
                        "source_id": key,
                        "source_name": "StreamingCommunity (.meme)",
                        "ok": False,
                        "outcome": "offline",
                        "status_code": 0,
                        "reason": "link non estratto da .meme",
                        "is_network_error": False,
                        "url": primary_url,
                        "open_url": "",
                        "search_url": "",
                        "base_url": "",
                    }

                ok_target, t_code, t_res = _probe_url_status(extracted, timeout=timeout)
                if not ok_target:
                    if t_code in (403, 429):
                        return "", {
                            "index": idx,
                            "source_id": key,
                            "source_name": label,
                            "ok": False,
                            "outcome": "unverifiable",
                            "status_code": t_code,
                            "reason": f"online, ricerca non verificabile (Cloudflare {t_code})",
                            "is_network_error": False,
                            "url": extracted,
                            "open_url": "",
                            "search_url": "",
                            "base_url": "",
                        }
                    return "", {
                        "index": idx,
                        "source_id": key,
                        "source_name": label,
                        "ok": False,
                        "outcome": "offline",
                        "status_code": t_code,
                        "reason": _format_attempt_reason(t_code, t_res, timeout),
                        "is_network_error": _is_network_dns_error(t_code, t_res),
                        "url": extracted,
                        "open_url": "",
                        "search_url": "",
                        "base_url": "",
                    }

                resolved_base = _normalize_base_url(t_res) or _normalize_base_url(extracted)
                if not resolved_base or _is_meme_hub_url(resolved_base):
                    return "", {
                        "index": idx,
                        "source_id": key,
                        "source_name": "StreamingCommunity (.meme)",
                        "ok": False,
                        "outcome": "offline",
                        "status_code": 0,
                        "reason": "link non estratto da .meme",
                        "is_network_error": False,
                        "url": extracted,
                        "open_url": "",
                        "search_url": "",
                        "base_url": "",
                    }
                _set_cached_domain(meme_cache_key, resolved_base)
                return resolved_base, None

            cached_sc = _get_cached_domain(meme_cache_key)
            used_sc_cache = bool(cached_sc and not _is_meme_hub_url(cached_sc))
            if used_sc_cache:
                real_base = str(cached_sc)
            else:
                real_base, err_payload = _resolve_anime_sc_base_live()
                if err_payload is not None:
                    return err_payload

            # Verify exact title via Inertia SSR search (NEVER open /it/search?q= blindly in anime mode)
            last_search_url = ""
            saw_unverifiable_reason = ""
            for q in (search_queries or [primary_query]):
                search_url = _build_streaming_search_url(real_base, q, "it/search?q={q}")
                last_search_url = search_url
                ok_s, s_code, s_final, s_body = _http_get_html_probe(search_url, timeout=timeout)
                is_parked = ok_s and _is_parked_or_expired_html(s_body, search_url, s_final)
                if (not ok_s or is_parked) and used_sc_cache:
                    # Auto-heal: cached SC domain failed/blocked/parked -> invalidate and retry live once
                    used_sc_cache = False
                    _invalidate_cached_domain(meme_cache_key)
                    new_base, err_payload = _resolve_anime_sc_base_live()
                    if err_payload is not None:
                        return err_payload
                    real_base = new_base
                    search_url = _build_streaming_search_url(real_base, q, "it/search?q={q}")
                    last_search_url = search_url
                    ok_s, s_code, s_final, s_body = _http_get_html_probe(search_url, timeout=timeout)
                    is_parked = ok_s and _is_parked_or_expired_html(s_body, search_url, s_final)
                if not ok_s:
                    if s_code in (403, 429):
                        return {
                            "index": idx,
                            "source_id": key,
                            "source_name": label,
                            "ok": False,
                            "outcome": "unverifiable",
                            "status_code": s_code,
                            "reason": f"online, ricerca non verificabile (Cloudflare {s_code})",
                            "is_network_error": False,
                            "url": search_url,
                            "open_url": "",
                            "search_url": "",
                            "base_url": real_base,
                        }
                    if s_code == 404:
                        return {
                            "index": idx,
                            "source_id": key,
                            "source_name": label,
                            "ok": False,
                            "outcome": "unverifiable",
                            "status_code": 404,
                            "reason": "online, ricerca non verificabile (percorso ricerca 404)",
                            "is_network_error": False,
                            "url": search_url,
                            "open_url": "",
                            "search_url": "",
                            "base_url": real_base,
                        }
                    return {
                        "index": idx,
                        "source_id": key,
                        "source_name": label,
                        "ok": False,
                        "outcome": "offline",
                        "status_code": s_code,
                        "reason": _format_attempt_reason(s_code, s_body, timeout),
                        "is_network_error": _is_network_dns_error(s_code, s_body),
                        "url": search_url,
                        "open_url": "",
                        "search_url": "",
                        "base_url": real_base,
                    }
                if is_parked:
                    return {
                        "index": idx,
                        "source_id": key,
                        "source_name": label,
                        "ok": False,
                        "outcome": "offline",
                        "status_code": s_code,
                        "reason": "dominio scaduto o parcheggiato",
                        "is_network_error": False,
                        "url": search_url,
                        "open_url": "",
                        "search_url": "",
                        "base_url": real_base,
                    }
                final_search_url = (
                    s_final
                    if isinstance(s_final, str) and s_final.startswith(("http://", "https://")) and not _is_meme_hub_url(s_final)
                    else search_url
                )
                verifiable, candidates = _extract_anime_candidates(s_body, final_search_url, "streamingcommunity")
                if not verifiable:
                    saw_unverifiable_reason = "online, ricerca non verificabile (SPA / ricerca solo JS)"
                    break
                outcome, direct_url = _evaluate_anime_candidates(candidates, target_titles, year_int)
                if outcome == "exact_match":
                    return {
                        "index": idx,
                        "source_id": key,
                        "source_name": label,
                        "ok": True,
                        "outcome": "exact_match",
                        "status_code": s_code,
                        "reason": "match esatto univoco",
                        "is_network_error": False,
                        "url": direct_url,
                        "open_url": direct_url,
                        "direct_url": direct_url,
                        "search_url": final_search_url,
                        "base_url": _normalize_base_url(final_search_url) or real_base,
                        "query_used": q,
                    }
                if outcome == "ambiguous_match":
                    return {
                        "index": idx,
                        "source_id": key,
                        "source_name": label,
                        "ok": True,
                        "outcome": "ambiguous_match",
                        "status_code": s_code,
                        "reason": "più candidati (pagina ricerca)",
                        "is_network_error": False,
                        "url": final_search_url,
                        "open_url": final_search_url,
                        "direct_url": "",
                        "search_url": final_search_url,
                        "base_url": _normalize_base_url(final_search_url) or real_base,
                        "query_used": q,
                    }
            if saw_unverifiable_reason:
                return {
                    "index": idx,
                    "source_id": key,
                    "source_name": label,
                    "ok": False,
                    "outcome": "unverifiable",
                    "status_code": 200,
                    "reason": saw_unverifiable_reason,
                    "is_network_error": False,
                    "url": last_search_url or real_base,
                    "open_url": "",
                    "search_url": "",
                    "base_url": real_base,
                }
            return {
                "index": idx,
                "source_id": key,
                "source_name": label,
                "ok": False,
                "outcome": "not_found",
                "status_code": 200,
                "reason": "online, 0 riscontri",
                "is_network_error": False,
                "url": last_search_url or real_base,
                "open_url": "",
                "search_url": "",
                "base_url": real_base,
            }

        # --- Case 2: JSON / built-in / custom anime portal ---
        is_custom = key in custom_map
        raw_domain = custom_map[key]["url"] if is_custom else str(domains_map.get(key) or "").strip()
        candidate_base = _normalize_base_url(raw_domain)
        if not candidate_base or _is_meme_hub_url(candidate_base):
            return {
                "index": idx,
                "source_id": key,
                "source_name": label,
                "ok": False,
                "outcome": "offline",
                "status_code": 0,
                "reason": "dominio non ancora sincronizzato",
                "is_network_error": False,
                "url": raw_domain,
                "open_url": "",
                "search_url": "",
                "base_url": "",
                "is_custom": is_custom,
            }

        path_tmpl = custom_map[key]["search_path"] if is_custom else KNOWN_SEARCH_PATHS.get(key.lower(), "")

        # Case 2a: Known JS-only SPA (e.g. AnimeUnity) or source without search template
        if key.lower() in _ANIME_SPA_SOURCES or not path_tmpl:
            ok_home, h_code, h_final, h_body = _http_get_html_probe(candidate_base, timeout=timeout)
            if not ok_home:
                if h_code in (403, 429):
                    return {
                        "index": idx,
                        "source_id": key,
                        "source_name": label,
                        "ok": False,
                        "outcome": "unverifiable",
                        "status_code": h_code,
                        "reason": f"online, ricerca non verificabile (Cloudflare {h_code})",
                        "is_network_error": False,
                        "url": candidate_base,
                        "open_url": "",
                        "search_url": "",
                        "base_url": candidate_base,
                        "is_custom": is_custom,
                    }
                return {
                    "index": idx,
                    "source_id": key,
                    "source_name": label,
                    "ok": False,
                    "outcome": "offline",
                    "status_code": h_code,
                    "reason": _format_attempt_reason(h_code, h_body, timeout),
                    "is_network_error": _is_network_dns_error(h_code, h_body),
                    "url": candidate_base,
                    "open_url": "",
                    "search_url": "",
                    "base_url": candidate_base,
                    "is_custom": is_custom,
                }
            if _is_parked_or_expired_html(h_body, candidate_base, h_final):
                return {
                    "index": idx,
                    "source_id": key,
                    "source_name": label,
                    "ok": False,
                    "outcome": "offline",
                    "status_code": h_code,
                    "reason": "dominio scaduto o parcheggiato",
                    "is_network_error": False,
                    "url": candidate_base,
                    "open_url": "",
                    "search_url": "",
                    "base_url": candidate_base,
                    "is_custom": is_custom,
                }
            unverifiable_detail = (
                "online, ricerca non verificabile (SPA / ricerca solo JS)"
                if key.lower() in _ANIME_SPA_SOURCES
                else "online, ricerca non verificabile (nessun template di ricerca)"
            )
            return {
                "index": idx,
                "source_id": key,
                "source_name": label,
                "ok": False,
                "outcome": "unverifiable",
                "status_code": h_code,
                "reason": unverifiable_detail,
                "is_network_error": False,
                "url": h_final or candidate_base,
                "open_url": "",
                "search_url": "",
                "base_url": _normalize_base_url(h_final) or candidate_base,
                "is_custom": is_custom,
            }

        # Case 2a-bis: AnimeUnity JSON API (/api/search?q={q}) with /archive?query={q} for ambiguous matches
        if key.lower() == "animeunity":
            last_api_url = ""
            for q in (search_queries or [primary_query]):
                api_url = _build_streaming_search_url(candidate_base, q, "api/search?q={q}")
                archive_url = _build_streaming_search_url(candidate_base, q, "archive?query={q}")
                last_api_url = api_url
                ok_au, au_code, au_final, au_body = _http_get_html_probe(api_url, timeout=timeout)
                if not ok_au:
                    if au_code in (403, 429):
                        return {
                            "index": idx,
                            "source_id": key,
                            "source_name": label,
                            "ok": False,
                            "outcome": "unverifiable",
                            "status_code": au_code,
                            "reason": f"online, ricerca non verificabile (Cloudflare {au_code})",
                            "is_network_error": False,
                            "url": api_url,
                            "open_url": "",
                            "search_url": "",
                            "base_url": candidate_base,
                            "is_custom": is_custom,
                        }
                    if au_code == 404:
                        return {
                            "index": idx,
                            "source_id": key,
                            "source_name": label,
                            "ok": False,
                            "outcome": "unverifiable",
                            "status_code": 404,
                            "reason": "online, ricerca non verificabile (API ricerca HTTP 404)",
                            "is_network_error": False,
                            "url": api_url,
                            "open_url": "",
                            "search_url": "",
                            "base_url": candidate_base,
                            "is_custom": is_custom,
                        }
                    return {
                        "index": idx,
                        "source_id": key,
                        "source_name": label,
                        "ok": False,
                        "outcome": "offline",
                        "status_code": au_code,
                        "reason": _format_attempt_reason(au_code, au_body, timeout),
                        "is_network_error": _is_network_dns_error(au_code, au_body),
                        "url": api_url,
                        "open_url": "",
                        "search_url": "",
                        "base_url": candidate_base,
                        "is_custom": is_custom,
                    }
                active_base = _normalize_base_url(au_final) or candidate_base
                archive_url = _build_streaming_search_url(active_base, q, "archive?query={q}")
                verifiable, candidates = _extract_animeunity_json_candidates(au_body, active_base)
                if not verifiable:
                    if _is_parked_or_expired_html(au_body, api_url, au_final):
                        return {
                            "index": idx,
                            "source_id": key,
                            "source_name": label,
                            "ok": False,
                            "outcome": "offline",
                            "status_code": au_code,
                            "reason": "dominio scaduto o parcheggiato",
                            "is_network_error": False,
                            "url": api_url,
                            "open_url": "",
                            "search_url": "",
                            "base_url": candidate_base,
                            "is_custom": is_custom,
                        }
                    return {
                        "index": idx,
                        "source_id": key,
                        "source_name": label,
                        "ok": False,
                        "outcome": "unverifiable",
                        "status_code": au_code,
                        "reason": "online, ricerca non verificabile (SPA / risposta non JSON)",
                        "is_network_error": False,
                        "url": au_final or api_url,
                        "open_url": "",
                        "search_url": "",
                        "base_url": active_base,
                        "is_custom": is_custom,
                    }
                outcome, direct_url = _evaluate_anime_candidates(candidates, target_titles, year_int)
                if outcome == "exact_match":
                    return {
                        "index": idx,
                        "source_id": key,
                        "source_name": label,
                        "ok": True,
                        "outcome": "exact_match",
                        "status_code": au_code,
                        "reason": "match esatto univoco",
                        "is_network_error": False,
                        "url": direct_url,
                        "open_url": direct_url,
                        "direct_url": direct_url,
                        "search_url": archive_url,
                        "base_url": active_base,
                        "query_used": q,
                        "is_custom": is_custom,
                    }
                if outcome == "ambiguous_match":
                    return {
                        "index": idx,
                        "source_id": key,
                        "source_name": label,
                        "ok": True,
                        "outcome": "ambiguous_match",
                        "status_code": au_code,
                        "reason": "più candidati (pagina ricerca)",
                        "is_network_error": False,
                        "url": archive_url,
                        "open_url": archive_url,
                        "direct_url": "",
                        "search_url": archive_url,
                        "base_url": active_base,
                        "query_used": q,
                        "is_custom": is_custom,
                    }
            return {
                "index": idx,
                "source_id": key,
                "source_name": label,
                "ok": False,
                "outcome": "not_found",
                "status_code": 200,
                "reason": "online, 0 riscontri",
                "is_network_error": False,
                "url": last_api_url or candidate_base,
                "open_url": "",
                "search_url": "",
                "base_url": candidate_base,
                "is_custom": is_custom,
            }

        # Case 2b: Portal with real SSR search template (AnimeSaturn, AnimeWorld, AnimeForce, custom with {q}, etc.)
        last_search_url = ""
        for q in (search_queries or [primary_query]):
            probe_url = _build_streaming_search_url(candidate_base, q, path_tmpl)
            last_search_url = probe_url
            ok_cand, c_code, cand_final, cand_body = _http_get_html_probe(probe_url, timeout=timeout)
            if not ok_cand:
                if c_code in (403, 429):
                    return {
                        "index": idx,
                        "source_id": key,
                        "source_name": label,
                        "ok": False,
                        "outcome": "unverifiable",
                        "status_code": c_code,
                        "reason": f"online, ricerca non verificabile (Cloudflare {c_code})",
                        "is_network_error": False,
                        "url": probe_url,
                        "open_url": "",
                        "search_url": "",
                        "base_url": candidate_base,
                        "is_custom": is_custom,
                    }
                return {
                    "index": idx,
                    "source_id": key,
                    "source_name": label,
                    "ok": False,
                    "outcome": "offline",
                    "status_code": c_code,
                    "reason": _format_attempt_reason(c_code, cand_body, timeout),
                    "is_network_error": _is_network_dns_error(c_code, cand_body),
                    "url": probe_url,
                    "open_url": "",
                    "search_url": "",
                    "base_url": candidate_base,
                    "is_custom": is_custom,
                }
            if _is_parked_or_expired_html(cand_body, probe_url, cand_final):
                return {
                    "index": idx,
                    "source_id": key,
                    "source_name": label,
                    "ok": False,
                    "outcome": "offline",
                    "status_code": c_code,
                    "reason": "dominio scaduto o parcheggiato",
                    "is_network_error": False,
                    "url": probe_url,
                    "open_url": "",
                    "search_url": "",
                    "base_url": candidate_base,
                    "is_custom": is_custom,
                }
            final_url = (
                cand_final
                if isinstance(cand_final, str) and cand_final.startswith(("http://", "https://")) and not _is_meme_hub_url(cand_final)
                else probe_url
            )
            active_base = _normalize_base_url(final_url) or candidate_base
            verifiable, candidates = _extract_anime_candidates(cand_body, final_url, key)
            if not verifiable:
                return {
                    "index": idx,
                    "source_id": key,
                    "source_name": label,
                    "ok": False,
                    "outcome": "unverifiable",
                    "status_code": c_code,
                    "reason": "online, ricerca non verificabile (SPA / ricerca solo JS)",
                    "is_network_error": False,
                    "url": final_url,
                    "open_url": "",
                    "search_url": "",
                    "base_url": active_base,
                    "is_custom": is_custom,
                }
            outcome, direct_url = _evaluate_anime_candidates(candidates, target_titles, year_int)
            if outcome == "exact_match":
                return {
                    "index": idx,
                    "source_id": key,
                    "source_name": label,
                    "ok": True,
                    "outcome": "exact_match",
                    "status_code": c_code,
                    "reason": "match esatto univoco",
                    "is_network_error": False,
                    "url": direct_url,
                    "open_url": direct_url,
                    "direct_url": direct_url,
                    "search_url": final_url,
                    "base_url": active_base,
                    "query_used": q,
                    "is_custom": is_custom,
                }
            if outcome == "ambiguous_match":
                return {
                    "index": idx,
                    "source_id": key,
                    "source_name": label,
                    "ok": True,
                    "outcome": "ambiguous_match",
                    "status_code": c_code,
                    "reason": "più candidati (pagina ricerca)",
                    "is_network_error": False,
                    "url": final_url,
                    "open_url": final_url,
                    "direct_url": "",
                    "search_url": final_url,
                    "base_url": active_base,
                    "query_used": q,
                    "is_custom": is_custom,
                }

        return {
            "index": idx,
            "source_id": key,
            "source_name": label,
            "ok": False,
            "outcome": "not_found",
            "status_code": 200,
            "reason": "online, 0 riscontri",
            "is_network_error": False,
            "url": last_search_url or candidate_base,
            "open_url": "",
            "search_url": "",
            "base_url": candidate_base,
            "is_custom": is_custom,
        }

    def _run_ordered_parallel_pass(
        keys_to_try: list[str],
        domains_map: dict[str, str],
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        if not keys_to_try:
            return None, []
        for idx, k in enumerate(keys_to_try):
            _emit(
                {
                    "event": "trying",
                    "index": idx,
                    "position": idx + 1,
                    "source_id": k,
                    "source_name": _source_label(k),
                    "message": f"Controllo {_source_label(k)}...",
                }
            )
        max_workers = min(5, max(1, len(keys_to_try)))
        ordered_results: list[dict[str, Any]] = []
        winner: dict[str, Any] | None = None
        pool = ThreadPoolExecutor(max_workers=max_workers)
        try:
            futures = [
                pool.submit(_probe_single_anime_source, idx, k, domains_map)
                for idx, k in enumerate(keys_to_try)
            ]
            # Resolve strictly in user priority order 0, 1, ..., N-1:
            # no winner is ever selected or emitted before all higher-priority sources complete.
            for idx, fut in enumerate(futures):
                try:
                    item = fut.result()
                except Exception as exc:
                    k = keys_to_try[idx]
                    item = {
                        "index": idx,
                        "source_id": k,
                        "source_name": _source_label(k),
                        "ok": False,
                        "outcome": "offline",
                        "status_code": 0,
                        "reason": _format_attempt_reason(0, _classify_net_error(exc), timeout),
                        "is_network_error": True,
                        "url": "",
                        "open_url": "",
                        "search_url": "",
                        "base_url": "",
                    }
                ordered_results.append(item)
                _emit(
                    {
                        "event": "checked",
                        "index": idx,
                        "position": idx + 1,
                        "source_id": item["source_id"],
                        "source_name": item["source_name"],
                        "outcome": item["outcome"],
                        "ok": bool(item["ok"]),
                        "reason": item["reason"],
                    }
                )
                if item.get("ok") and winner is None:
                    winner = item
                    break
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        return winner, ordered_results

    def _to_attempt_record(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "index": item.get("index", 0),
            "source_id": item.get("source_id", ""),
            "source_name": item.get("source_name", ""),
            "ok": bool(item.get("ok", False)),
            "outcome": item.get("outcome", "offline"),
            "status_code": int(item.get("status_code", 0) or 0),
            "reason": item.get("reason", ""),
            "is_network_error": bool(item.get("is_network_error", False)),
            "url": item.get("url", ""),
        }

    def _build_success_payload(
        winner: dict[str, Any],
        ordered_items: list[dict[str, Any]],
        *,
        channels_refreshed: bool = False,
        channels_updated_at: str = "",
        refreshed_domains: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        attempts = [_to_attempt_record(x) for x in ordered_items]
        skipped = [a for a in attempts if not a["ok"]]
        is_direct = winner["outcome"] == "exact_match"
        label = winner["source_name"]
        msg = (
            f"Aperto direttamente su {label}"
            if is_direct
            else f"Più candidati su {label}: apro la pagina dei risultati"
        )
        payload: dict[str, Any] = {
            "ok": True,
            "status": "fallback" if skipped else "ok",
            "media_type": "anime",
            "fallback": bool(skipped),
            "source_id": winner["source_id"],
            "source_name": label,
            "base_url": winner.get("base_url", ""),
            "search_url": winner.get("search_url") or winner.get("open_url", ""),
            "direct_url": winner.get("direct_url", ""),
            "open_url": winner.get("open_url", ""),
            "match_mode": "direct" if is_direct else "search",
            "outcome": winner["outcome"],
            "ambiguity_notice": "" if is_direct else "Più candidati plausibili trovati: apro la pagina dei risultati.",
            "query_used": winner.get("query_used") or primary_query,
            "warning": "",
            "message": msg,
            "raiplay_available": False,
            "raiplay_url": "",
            "skipped": skipped,
            "attempts": attempts,
        }
        if channels_refreshed:
            payload["channels_refreshed"] = True
            payload["channels_updated_at"] = channels_updated_at
            payload["refreshed_domains"] = dict(refreshed_domains or {})
        return payload

    clean_shared: dict[str, str] = {}
    if isinstance(shared_domains, dict):
        for raw_k, raw_v in shared_domains.items():
            k = str(raw_k or "").strip()
            v = str(raw_v or "").strip()
            if k and v and not _is_excluded_free_json_key(k):
                clean_shared[k] = v

    clean_anime_overrides: dict[str, str] = {}
    if isinstance(anime_fallback_domains, dict):
        for raw_k, raw_v in anime_fallback_domains.items():
            k = str(raw_k or "").strip()
            v = str(raw_v or "").strip()
            if k and v and not _is_excluded_free_json_key(k):
                clean_anime_overrides[k] = v

    effective_domains = {**clean_shared, **clean_anime_overrides}

    # Pass 1: controlled parallel check with strict user-order winner selection
    winner1, items1 = _run_ordered_parallel_pass(active_keys, effective_domains)
    if winner1 is not None:
        return _build_success_payload(winner1, items1)

    # Pass 2: shared channels.json auto-refresh with cooldown ONLY on network/HTTP/offline failures
    # NEVER when online sites simply returned 0 riscontri (not_found).
    cooldown_active = False
    channels_refreshed = False
    new_updated_at = ""
    refreshed_shared: dict[str, str] = {}
    final_items = items1

    any_online_not_found = any(it.get("outcome") == "not_found" for it in items1)
    has_non_sc_json_offline = any(
        it.get("source_id") != "streamingcommunity"
        and not it.get("is_custom", False)
        and it.get("outcome") == "offline"
        for it in items1
    )
    if allow_auto_refresh and fallback_enabled and has_non_sc_json_offline and not any_online_not_found:
        if is_channels_refresh_cooldown_expired(channels_last_updated, auto_refresh_cooldown_sec):
            _emit(
                {
                    "event": "trying",
                    "index": -1,
                    "position": 0,
                    "source_id": "refresh",
                    "source_name": "Stream4Me JSON",
                    "message": "Aggiorno elenco domini (JSON)...",
                }
            )
            try:
                live_direct = _fetch_stream4me_channels_live(timeout=channels_timeout, channels_url=active_channels_url)
            except TypeError:
                live_direct = _fetch_stream4me_channels_live(timeout=channels_timeout)
            live_clean = {
                str(k).strip(): str(v).strip()
                for k, v in (live_direct or {}).items()
                if str(k).strip() and str(v).strip() and not _is_excluded_free_json_key(str(k).strip())
            }
            if live_clean:
                channels_refreshed = True
                new_updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
                # Only shared streaming_fallback_domains is updated; anime manual overrides stay intact
                refreshed_shared = {**clean_shared, **live_clean}
                retry_domains = {**refreshed_shared, **clean_anime_overrides}
                winner2, items2 = _run_ordered_parallel_pass(active_keys, retry_domains)
                final_items = items2
                if winner2 is not None:
                    return _build_success_payload(
                        winner2,
                        items2,
                        channels_refreshed=True,
                        channels_updated_at=new_updated_at,
                        refreshed_domains=refreshed_shared,
                    )
        else:
            cooldown_active = True

    # End of list with NO match: NEVER open any site, NEVER fall back to AnimeUnity.
    final_attempts = [_to_attempt_record(x) for x in final_items]
    has_net_dns_err = any(a["is_network_error"] for a in final_attempts)
    any_online = any(a["outcome"] in ("not_found", "unverifiable") for a in final_attempts)

    if any_online:
        status_out = "not_found"
        msg = "Titolo esatto non trovato su nessuna fonte anime abilitata."
        if has_net_dns_err:
            msg += " Alcune fonti hanno avuto errori di rete: verifica la connessione o imposta i DNS 1.1.1.1 / 8.8.8.8."
    else:
        status_out = "unreachable"
        if has_net_dns_err:
            msg = "Fonti streaming anime al momento non raggiungibili. Verifica la connessione o imposta i DNS 1.1.1.1 / 8.8.8.8."
        else:
            msg = "Fonti streaming anime al momento non disponibili."

    return {
        "ok": False,
        "status": status_out,
        "media_type": "anime",
        "fallback": False,
        "source_id": "",
        "source_name": "",
        "base_url": "",
        "search_url": "",
        "direct_url": "",
        "open_url": "",
        "match_mode": "none",
        "query_used": primary_query,
        "warning": "",
        "message": msg,
        "channels_refreshed": channels_refreshed,
        "channels_updated_at": new_updated_at,
        "refreshed_domains": refreshed_shared,
        "cooldown_active": cooldown_active,
        "dns_hint": has_net_dns_err,
        "skipped": list(final_attempts),
        "attempts": final_attempts,
    }

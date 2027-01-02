"""Desktop entry point and local HTTP API bridge for dizionario_2011."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import shutil
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from app import __version__
from app.config import (
    APP_CHANNEL,
    APP_DISPLAY_NAME,
    DEFAULT_SETTINGS,
    IS_BETA,
    configure_ssl_environment,
    get_resource_root,
    get_user_data_dir,
    load_settings,
    save_settings,
)
from app.db import (
    ensure_local_db,
    get_film_by_id,
    mark_film_verified,
    search_films,
    update_film,
)
from app.exporter import generate_export_bytes
from app.favorites import (
    get_favorites_counts,
    load_favorites,
    toggle_favorite,
)
from app.imdb_datasets import (
    IMDB_ATTRIBUTION,
    ImdbSyncCancelledError,
    enrich_films_with_imdb,
    filter_and_sort_by_imdb,
    get_imdb_status,
    search_imdb_titles,
    sync_imdb_datasets,
)
from app.omdb import get_omdb_quota_status, search_omdb
from app.source_registry import serialize_registry_for_ui
from app.streaming import (
    check_enabled_services_for_title,
    check_paid_provider_availability,
    check_streaming_source,
    fetch_stream4me_domains_report,
    find_film_on_streaming,
    normalize_streaming_sources,
    open_raiplay_for_title,
    resolve_live_streaming_search,
    upsert_streaming_source,
)
from app.tmdb import (
    discover_latest_tmdb_movies,
    fetch_tmdb_movie_summaries_batch,
    fetch_tmdb_tv_summaries_batch,
    get_tmdb_genres,
    get_tmdb_movie_detail,
    get_tmdb_recommendations,
    is_tv_like,
    normalize_media_type,
    get_tmdb_recommendations_for_discover,
    get_tmdb_tv_detail,
    get_tmdb_watch_providers_catalog,
    get_tmdb_wikidata_id,
    search_tmdb,
    search_tmdb_for_discover,
    suggest_tmdb_titles,
)
from app.tv_sources import list_tv_sources, normalize_tv_record, search_tv_sources
from app.unified_search import (
    get_same_creator_works,
    is_network_online,
    run_web_search_cached,
    search_all_sources,
    search_wikipedia_entries,
)
from app.updater import (
    UpdateCancelledError,
    cancel_update_download,
    check_for_updates,
    cleanup_legacy_installations,
    download_and_verify_update,
    get_update_progress,
    launch_installer_and_exit,
    uninstall_app,
)
from app.wiki import fetch_wikipedia_criticism, verify_film_wikipedia

UI_DIR = Path(__file__).resolve().parent / "ui"


def _get_ui_dir() -> Path:
    if UI_DIR.is_dir():
        return UI_DIR
    return get_resource_root() / "app" / "ui"


def _get_assets_dir() -> Path:
    local_assets = Path(__file__).resolve().parent.parent / "assets"
    if local_assets.is_dir():
        return local_assets
    return get_resource_root() / "assets"


def _check_free_disk_space(min_gb: float = 1.2) -> tuple[bool, float]:
    """Return (has_enough_space, free_gb) for the writable user data directory."""
    try:
        usage = shutil.disk_usage(get_user_data_dir())
        free_gb = round(usage.free / (1024 ** 3), 2)
        return free_gb >= min_gb, free_gb
    except OSError:
        return True, 0.0


class AppContext:
    """Shared runtime state for the local desktop server."""

    def __init__(
        self,
        db_path: Path,
        settings_path: Path | None = None,
        favorites_path: Path | None = None,
    ) -> None:
        self.db_path = db_path
        self.settings_path = settings_path
        self.favorites_path = favorites_path
        self.install_jobs: dict[str, dict[str, Any]] = {}
        self.install_cancel_events: dict[str, threading.Event] = {}
        self.pending_exit_installer: Path | None = None
        self._lock = threading.Lock()

    def set_install_progress(
        self,
        job_id: str,
        message: str,
        percent: int | None = None,
        *,
        done: bool = False,
        ok: bool = True,
        error: str = "",
        cancelled: bool = False,
        summary: dict[str, Any] | None = None,
        up_to_date: bool = False,
    ) -> None:
        with self._lock:
            self.install_jobs[job_id] = {
                "message": message,
                "percent": percent,
                "done": done,
                "ok": ok,
                "error": error,
                "cancelled": cancelled,
                "summary": summary or {},
                "up_to_date": up_to_date,
            }

    def get_install_progress(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            return dict(
                self.install_jobs.get(job_id)
                or {"message": "", "percent": None, "done": False, "ok": True, "error": "", "cancelled": False}
            )

    def register_install_job(self, job_id: str) -> threading.Event:
        ev = threading.Event()
        with self._lock:
            self.install_cancel_events[job_id] = ev
        return ev

    def cancel_install_job(self, job_id: str = "") -> bool:
        with self._lock:
            if job_id:
                ev = self.install_cancel_events.get(job_id)
                if ev is None:
                    return False
                ev.set()
                return True
            events = list(self.install_cancel_events.values())
        for ev in events:
            ev.set()
        return len(events) > 0

    def finish_install_job(self, job_id: str) -> None:
        with self._lock:
            self.install_cancel_events.pop(job_id, None)

    def has_active_install_jobs(self) -> bool:
        with self._lock:
            return len(self.install_cancel_events) > 0


def _run_with_parallel_web(
    primary_fn: Any,
    query: str,
    settings: dict[str, Any],
) -> tuple[Any, list[dict[str, str]], dict[str, Any]]:
    """Run a single-tab primary search concurrently with optional cinema-scoped Web search."""
    from concurrent.futures import ThreadPoolExecutor

    web_enabled = bool(settings.get("allow_ai_web_search")) and bool(str(query or "").strip())
    if not web_enabled:
        return primary_fn(), [], {"active": False, "count": 0}

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_primary = pool.submit(primary_fn)
        f_web = pool.submit(run_web_search_cached, query, settings, timeout=3.8)
        primary_res = f_primary.result()
        web_items, web_st = f_web.result()
    return primary_res, web_items, web_st


def make_handler(ctx: AppContext) -> type[BaseHTTPRequestHandler]:
    """Create a request handler bound to AppContext."""

    class AppHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def _send_bytes(self, body: bytes, content_type: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, payload: Any, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(body, "application/json; charset=utf-8", status)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", 0))
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"

            if path == "/icon.png":
                icon_name = "icon-beta.png" if IS_BETA else "icon.png"
                icon_path = _get_assets_dir() / icon_name
                if not icon_path.is_file():
                    icon_path = _get_assets_dir() / "icon.png"
                if not icon_path.is_file():
                    self._send_json({"error": "Icona non trovata"}, 404)
                    return
                self._send_bytes(icon_path.read_bytes(), "image/png")
                return

            if path in ("/", "/index.html", "/styles.css", "/app.js", "/riso-bg.jpg"):
                filename = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
                file_path = _get_ui_dir() / filename
                if not file_path.is_file():
                    self._send_json({"error": f"File UI non trovato: {filename}"}, 404)
                    return
                mime, _ = mimetypes.guess_type(str(file_path))
                ct = f"{mime}; charset=utf-8" if (mime or "").startswith("text/") else (mime or "application/octet-stream")
                self._send_bytes(file_path.read_bytes(), ct)
                return

            if path == "/api/startup":
                settings = load_settings(ctx.settings_path)
                self._send_json(
                    {
                        "app_version": __version__,
                        "is_beta": IS_BETA,
                        "app_channel": APP_CHANNEL,
                        "app_display_name": APP_DISPLAY_NAME,
                        "settings": settings,
                        "omdb_quota": get_omdb_quota_status(),
                        "imdb_status": get_imdb_status(),
                        "search_sources": serialize_registry_for_ui(settings),
                        "offline": not is_network_online(),
                    }
                )
                return

            if path == "/api/search/sources":
                qs = urllib.parse.parse_qs(parsed.query)
                mtype = (qs.get("media_type") or [""])[0].strip().lower() or None
                settings = load_settings(ctx.settings_path)
                self._send_json({"ok": True, **serialize_registry_for_ui(settings, media_type=mtype)})
                return

            if path == "/api/app-update/check":
                self._send_json(check_for_updates())
                return

            if path == "/api/app-update/progress":
                self._send_json(get_update_progress())
                return

            if path == "/api/settings":
                self._send_json({"settings": load_settings(ctx.settings_path)})
                return

            if path == "/api/favorites":
                favs = load_favorites(ctx.favorites_path)
                self._send_json({"ok": True, "favorites": favs, "counts": get_favorites_counts(favs)})
                return

            if path == "/api/imdb/status":
                self._send_json({"ok": True, **get_imdb_status()})
                return

            if path == "/api/streaming/sources":
                settings = load_settings(ctx.settings_path)
                sources = normalize_streaming_sources(settings.get("streaming_sources"))
                self._send_json({"ok": True, "sources": sources})
                return

            if path == "/api/imdb/search":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                q = flat.get("q", "")
                res = search_imdb_titles(q, filters=flat)
                status = 400 if res.get("missing_dataset") else (500 if res.get("error") else 200)
                self._send_json(res, status)
                return

            if path == "/api/imdb/sync-progress":
                qs = urllib.parse.parse_qs(parsed.query)
                job_id = (qs.get("job_id") or [""])[0]
                self._send_json({"ok": True, **ctx.get_install_progress(job_id)})
                return

            if path == "/api/search":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                q = flat.get("q", "")
                imdb_min_raw = flat.get("imdb_min", "").strip()
                imdb_min = float(imdb_min_raw) if imdb_min_raw else None
                imdb_sort = flat.get("imdb_sort", "").strip()
                settings = load_settings(ctx.settings_path)
                try:
                    groups, web_items, web_st = _run_with_parallel_web(
                        lambda: search_films(ctx.db_path, flat),
                        q,
                        settings,
                    )
                    for g in groups:
                        g_items = enrich_films_with_imdb(g.get("items") or [])
                        if imdb_min is not None or imdb_sort:
                            g_items = filter_and_sort_by_imdb(g_items, imdb_min=imdb_min, sort_by=imdb_sort)
                        g["items"] = g_items
                        if imdb_min is not None:
                            g["total_count"] = len(g_items)
                    self._send_json({"groups": groups, "web_results": web_items, "web_status": web_st, "offline": not is_network_online()})
                except Exception as exc:
                    self._send_json({"groups": [], "error": str(exc)}, 500)
                return

            if path == "/api/tv/sources":
                self._send_json({"ok": True, "sources": list_tv_sources()})
                return

            if path == "/api/tmdb/novita":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                mtype = normalize_media_type(flat.get("media_type"))
                settings = load_settings(ctx.settings_path)
                res = discover_latest_tmdb_movies(settings.get("tmdb_api_key", ""), filters=flat)
                if res.get("items"):
                    if is_tv_like(mtype):
                        res["items"] = [normalize_tv_record(it, source="tmdb", media_type=mtype) for it in res["items"]]
                    res["items"] = enrich_films_with_imdb(res["items"])
                status = 400 if res.get("missing_key") else (502 if res.get("error") else 200)
                self._send_json(res, status)
                return

            if path == "/api/tmdb/search":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                q = flat.get("q", "")
                mtype = normalize_media_type(flat.get("media_type"))
                imdb_min_raw = flat.get("imdb_min", "").strip()
                imdb_min = float(imdb_min_raw) if imdb_min_raw else None
                settings = load_settings(ctx.settings_path)
                fn = (
                    (lambda: search_tv_sources(q, settings.get("tmdb_api_key", ""), filters=flat))
                    if is_tv_like(mtype)
                    else (lambda: search_tmdb(q, settings.get("tmdb_api_key", ""), filters=flat))
                )
                res, web_items, web_st = _run_with_parallel_web(fn, q, settings)
                for g in (res.get("groups") or []):
                    g_items = enrich_films_with_imdb(g.get("items") or [])
                    if imdb_min is not None:
                        g_items = filter_and_sort_by_imdb(g_items, imdb_min=imdb_min)
                        g["total_count"] = len(g_items)
                    g["items"] = g_items
                res["web_results"] = web_items
                res["web_status"] = web_st
                status = 400 if res.get("missing_key") else (502 if res.get("error") else 200)
                self._send_json(res, status)
                return

            if path == "/api/omdb/search":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                q = flat.get("q", "")
                imdb_min_raw = flat.get("imdb_min", "").strip()
                imdb_min = float(imdb_min_raw) if imdb_min_raw else None
                settings = load_settings(ctx.settings_path)
                res, web_items, web_st = _run_with_parallel_web(
                    lambda: search_omdb(q, settings.get("omdb_api_key", ""), filters=flat),
                    q,
                    settings,
                )
                for g in (res.get("groups") or []):
                    g_items = enrich_films_with_imdb(g.get("items") or [])
                    if imdb_min is not None:
                        g_items = filter_and_sort_by_imdb(g_items, imdb_min=imdb_min)
                        g["total_count"] = len(g_items)
                    g["items"] = g_items
                res["web_results"] = web_items
                res["web_status"] = web_st
                status = 400 if res.get("missing_key") else (502 if res.get("error") else 200)
                self._send_json(res, status)
                return

            if path == "/api/wiki/search":
                qs = urllib.parse.parse_qs(parsed.query)
                q = (qs.get("q") or [""])[0]
                settings = load_settings(ctx.settings_path)
                res, web_items, web_st = _run_with_parallel_web(
                    lambda: search_wikipedia_entries(q, limit=12),
                    q,
                    settings,
                )
                res["web_results"] = web_items
                res["web_status"] = web_st
                self._send_json(res, 200)
                return

            if path == "/api/wiki/criticism":
                qs = urllib.parse.parse_qs(parsed.query)
                title = (qs.get("title") or [""])[0]
                orig_title = (qs.get("orig_title") or [""])[0]
                year = (qs.get("year") or [""])[0]
                mtype = normalize_media_type((qs.get("media_type") or ["movie"])[0], default="movie")
                wiki_url = (qs.get("wiki_url") or [""])[0]
                wikidata_id = (qs.get("wikidata_id") or [""])[0]
                tmdb_id = (qs.get("tmdb_id") or [""])[0]
                settings = load_settings(ctx.settings_path)
                res = fetch_wikipedia_criticism(
                    title,
                    orig_title=orig_title,
                    year=year,
                    media_type=mtype,
                    wiki_url=wiki_url,
                    wikidata_id=wikidata_id,
                    tmdb_id=tmdb_id,
                    tmdb_api_key=settings.get("tmdb_api_key", ""),
                    resolve_tmdb_wikidata_fn=get_tmdb_wikidata_id,
                )
                self._send_json(res, 200)
                return

            if path == "/api/unified-search":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                q = flat.get("q", "")
                mtype = normalize_media_type(flat.get("media_type") or "movie", default="movie")
                imdb_min_raw = flat.get("imdb_min", "").strip()
                imdb_min = float(imdb_min_raw) if imdb_min_raw else None
                imdb_sort = flat.get("imdb_sort", "").strip()
                settings = load_settings(ctx.settings_path)
                try:
                    res = search_all_sources(ctx.db_path, q, flat, settings, media_type=mtype)
                    items = enrich_films_with_imdb(res.get("items") or [])
                    if imdb_min is not None or imdb_sort:
                        items = filter_and_sort_by_imdb(items, imdb_min=imdb_min, sort_by=imdb_sort)
                    res["items"] = items
                    self._send_json(res, 200)
                except Exception as exc:
                    self._send_json({"items": [], "sources_status": {}, "error": str(exc)}, 500)
                return

            if path == "/api/tmdb/watch-providers-catalog":
                qs = urllib.parse.parse_qs(parsed.query)
                force_refresh = (qs.get("refresh") or [""])[0] == "1"
                settings = load_settings(ctx.settings_path)
                res = get_tmdb_watch_providers_catalog(
                    settings.get("tmdb_api_key", ""),
                    region="IT",
                    force_refresh=force_refresh,
                )
                status = 400 if res.get("missing_key") else (502 if not res.get("ok") else 200)
                self._send_json(res, status)
                return

            if path == "/api/tmdb/genres":
                qs = urllib.parse.parse_qs(parsed.query)
                mtype = (qs.get("media_type") or ["movie"])[0]
                settings = load_settings(ctx.settings_path)
                try:
                    genres = get_tmdb_genres(settings.get("tmdb_api_key", ""), media_type=mtype)
                    self._send_json({"ok": True, "genres": genres})
                except Exception as exc:
                    self._send_json({"ok": False, "genres": [], "error": str(exc)}, 502)
                return

            if path == "/api/tmdb/tv":
                qs = urllib.parse.parse_qs(parsed.query)
                raw_id = (qs.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"ok": False, "error": "ID serie TV TMDB non valido."}, 400)
                    return
                settings = load_settings(ctx.settings_path)
                try:
                    show = get_tmdb_tv_detail(int(raw_id), settings.get("tmdb_api_key", ""))
                    self._send_json({"ok": True, "film": show})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 502)
                return

            if path == "/api/tmdb/suggest":
                qs = urllib.parse.parse_qs(parsed.query)
                q = (qs.get("q") or [""])[0]
                mtype = normalize_media_type((qs.get("media_type") or ["movie"])[0])
                include_people = str((qs.get("include_people") or [""])[0]).strip().lower() in ("1", "true", "yes")
                raw_limit = (qs.get("limit") or ["5" if include_people else "8"])[0]
                try:
                    limit_val = max(1, min(int(raw_limit), 15))
                except ValueError:
                    limit_val = 5 if include_people else 8
                settings = load_settings(ctx.settings_path)
                res = suggest_tmdb_titles(
                    q,
                    settings.get("tmdb_api_key", ""),
                    media_type=mtype,
                    limit=limit_val,
                    include_people=include_people,
                )
                status = 400 if res.get("missing_key") else (502 if res.get("error") else 200)
                self._send_json(res, status)
                return

            if path == "/api/tmdb/discover-search":
                qs = urllib.parse.parse_qs(parsed.query)
                q = (qs.get("q") or [""])[0]
                mtype = normalize_media_type((qs.get("media_type") or ["movie"])[0])
                raw_pid = (qs.get("person_id") or [""])[0].strip()
                pid_val = int(raw_pid) if raw_pid.isdigit() else None
                raw_limit = (qs.get("limit") or ["30"])[0]
                try:
                    limit_val = max(1, min(int(raw_limit), 50))
                except ValueError:
                    limit_val = 30
                settings = load_settings(ctx.settings_path)
                res = search_tmdb_for_discover(
                    q,
                    settings.get("tmdb_api_key", ""),
                    media_type=mtype,
                    person_id=pid_val,
                    limit=limit_val,
                )
                if res.get("items"):
                    if is_tv_like(mtype):
                        res["items"] = [normalize_tv_record(it, source="tmdb", media_type=mtype) for it in res["items"]]
                    res["items"] = enrich_films_with_imdb(res["items"])
                status = 400 if res.get("missing_key") else (502 if res.get("error") else 200)
                self._send_json(res, status)
                return

            if path == "/api/tmdb/recommendations":
                qs = urllib.parse.parse_qs(parsed.query)
                raw_id = (qs.get("id") or [""])[0]
                mtype = normalize_media_type((qs.get("media_type") or ["movie"])[0])
                mode = str((qs.get("mode") or [""])[0]).strip().lower()
                if not raw_id.isdigit():
                    self._send_json({"ok": False, "items": [], "error": "ID TMDB non valido."}, 400)
                    return
                settings = load_settings(ctx.settings_path)
                try:
                    if mode == "discover":
                        raw_limit = (qs.get("limit") or ["20"])[0]
                        try:
                            limit_val = max(1, min(int(raw_limit), 40))
                        except ValueError:
                            limit_val = 20
                        res = get_tmdb_recommendations_for_discover(
                            int(raw_id),
                            settings.get("tmdb_api_key", ""),
                            media_type=mtype,
                            limit=limit_val,
                        )
                        if res.get("items"):
                            if is_tv_like(mtype):
                                res["items"] = [normalize_tv_record(it, source="tmdb", media_type=mtype) for it in res["items"]]
                            res["items"] = enrich_films_with_imdb(res["items"])
                        status = 400 if res.get("missing_key") else (502 if res.get("error") else 200)
                        self._send_json(res, status)
                        return
                    items = get_tmdb_recommendations(
                        int(raw_id),
                        settings.get("tmdb_api_key", ""),
                        media_type=mtype,
                        limit=6,
                    )
                    self._send_json({"ok": True, "items": items, "media_type": mtype})
                except Exception as exc:
                    self._send_json({"ok": False, "items": [], "error": str(exc)}, 502)
                return

            if path == "/api/tmdb/movie":
                qs = urllib.parse.parse_qs(parsed.query)
                raw_id = (qs.get("id") or [""])[0]
                check_local = str((qs.get("check_local") or [""])[0]).strip().lower() in ("1", "true", "yes")
                if not raw_id.isdigit():
                    self._send_json({"ok": False, "error": "ID film TMDB non valido."}, 400)
                    return
                settings = load_settings(ctx.settings_path)
                try:
                    film = get_tmdb_movie_detail(int(raw_id), settings.get("tmdb_api_key", ""))
                    if check_local and film:
                        q_title = str(film.get("titolo_it") or film.get("titolo_orig") or "").strip()
                        if q_title:
                            try:
                                loc_params: dict[str, Any] = {
                                    "q": q_title,
                                    "fields": ["titolo_it", "titolo_orig"],
                                }
                                if film.get("anno"):
                                    loc_params["year_min"] = int(film["anno"]) - 1
                                    loc_params["year_max"] = int(film["anno"]) + 1
                                loc_groups = search_films(ctx.db_path, loc_params, readonly=True)
                                loc_items = [
                                    it for g in (loc_groups or []) for it in (g.get("items") or [])
                                ]
                                norm_it = q_title.lower().strip()
                                norm_orig = str(film.get("titolo_orig") or "").lower().strip()
                                matched = next(
                                    (
                                        it for it in loc_items
                                        if str(it.get("titolo_it") or "").lower().strip() == norm_it
                                        or (norm_orig and str(it.get("titolo_orig") or "").lower().strip() == norm_orig)
                                    ),
                                    None,
                                )
                                if matched:
                                    film["local_film"] = matched
                            except Exception:
                                pass
                    self._send_json({"ok": True, "film": film})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 502)
                return

            if path == "/api/film":
                qs = urllib.parse.parse_qs(parsed.query)
                raw_id = (qs.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"ok": False, "error": "ID film locale non valido."}, 400)
                    return
                try:
                    film = get_film_by_id(ctx.db_path, int(raw_id))
                    if not film:
                        self._send_json({"ok": False, "error": "Film non trovato nel database locale."}, 404)
                        return
                    enriched = enrich_films_with_imdb([film])[0]
                    self._send_json({"ok": True, "film": enriched})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/dictionary/same-creator":
                qs = urllib.parse.parse_qs(parsed.query)
                mtype = normalize_media_type((qs.get("media_type") or ["movie"])[0])
                raw_names = (qs.get("names") or [""])[0]
                raw_pids = (qs.get("person_ids") or [""])[0]
                ex_tmdb = (qs.get("exclude_tmdb_id") or [""])[0].strip()
                ex_local = (qs.get("exclude_local_id") or [""])[0].strip()
                ex_title = (qs.get("exclude_title") or [""])[0].strip()
                ex_year = (qs.get("exclude_year") or [""])[0].strip()

                names_list = [n.strip() for n in raw_names.split("|") if n.strip()]
                pids_list = [int(p) for p in raw_pids.split(",") if p.strip().isdigit()]
                settings = load_settings(ctx.settings_path)
                try:
                    res = get_same_creator_works(
                        ctx.db_path,
                        mtype,
                        settings.get("tmdb_api_key", ""),
                        names=names_list,
                        person_ids=pids_list,
                        exclude_tmdb_id=int(ex_tmdb) if ex_tmdb.isdigit() else None,
                        exclude_local_id=int(ex_local) if ex_local.isdigit() else None,
                        exclude_title=ex_title,
                        exclude_year=int(ex_year) if ex_year.isdigit() else None,
                    )
                    self._send_json(res, 200)
                except Exception as exc:
                    self._send_json({"ok": False, "items": [], "error": str(exc)}, 500)
                return

            self._send_json({"error": "Endpoint non trovato", "path": path}, 404)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"

            try:
                data = self._read_json_body()
            except Exception as exc:
                self._send_json({"ok": False, "error": f"JSON non valido: {exc}"}, 400)
                return

            if path == "/api/export":
                try:
                    fmt = str(data.get("format") or "").strip().lower()
                    mode = str(data.get("mode") or "list").strip().lower()
                    query = str(data.get("query") or "")
                    source = str(data.get("source") or "local").strip().lower()
                    export_all = bool(data.get("export_all", False))
                    filters = data.get("filters") if isinstance(data.get("filters"), dict) else None
                    groups = data.get("groups") if isinstance(data.get("groups"), list) else None
                    film = data.get("film") if isinstance(data.get("film"), dict) else None
                    api_limit_note = ""

                    if mode == "list" and export_all and filters is not None:
                        if source == "tmdb":
                            settings = load_settings(ctx.settings_path)
                            export_mtype = normalize_media_type(filters.get("media_type"))
                            export_filters = {**filters, "show_all": "1", "export_all": "1"}
                            tmdb_res = (
                                search_tv_sources(
                                    query or str(filters.get("q") or ""),
                                    settings.get("tmdb_api_key", ""),
                                    filters=export_filters,
                                )
                                if is_tv_like(export_mtype)
                                else search_tmdb(
                                    query or str(filters.get("q") or ""),
                                    settings.get("tmdb_api_key", ""),
                                    filters=export_filters,
                                )
                            )
                            if tmdb_res.get("groups"):
                                groups = tmdb_res["groups"]
                            api_limit_note = str(tmdb_res.get("api_limit_note") or "")
                        elif source == "omdb":
                            settings = load_settings(ctx.settings_path)
                            omdb_res = search_omdb(
                                query or str(filters.get("q") or ""),
                                settings.get("omdb_api_key", ""),
                                filters={**filters, "show_all": "1", "export_all": "1"},
                            )
                            if omdb_res.get("groups"):
                                groups = omdb_res["groups"]
                            api_limit_note = str(omdb_res.get("api_limit_note") or "")
                        elif source in ("all", "unified", "wiki"):
                            pass
                        else:
                            full_params = {**filters, "show_all": "1"}
                            if query and not full_params.get("q"):
                                full_params["q"] = query
                            groups = search_films(ctx.db_path, full_params, readonly=True)

                    content, mime, filename = generate_export_bytes(
                        fmt,
                        mode,
                        query=query,
                        groups=groups,
                        film=film,
                        source=source,
                        api_limit_note=api_limit_note,
                    )
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                    return

                try:
                    import webview
                    if getattr(webview, "windows", None):
                        win = webview.windows[0]
                        save_dialog = getattr(getattr(webview, "FileDialog", None), "SAVE", getattr(webview, "SAVE_DIALOG", 30))
                        ext = filename.rsplit(".", 1)[-1].upper()
                        file_types = (f"File {ext} (*.{ext.lower()})",)
                        chosen = win.create_file_dialog(save_dialog, save_filename=filename, file_types=file_types)
                        if not chosen:
                            self._send_json({"ok": False, "cancelled": True})
                            return
                        out_path = Path(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
                        out_path.write_bytes(content)
                        self._send_json({"ok": True, "saved_path": str(out_path)})
                        return
                except ImportError:
                    pass
                except Exception:
                    pass

                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(content)
                return

            if path == "/api/app-update/cancel":
                cancel_update_download()
                self._send_json({"ok": True, "cancelled": True})
                return

            if path == "/api/app-update/install":
                try:
                    installer_path = download_and_verify_update(
                        str(data.get("download_url") or ""),
                        str(data.get("sha256") or ""),
                    )
                    relaunch = bool(data.get("relaunch", True))
                    self._send_json({"ok": True, "installing": True, "relaunch": relaunch})
                    threading.Timer(0.3, launch_installer_and_exit, args=(installer_path,), kwargs={"relaunch": relaunch}).start()
                except UpdateCancelledError as exc:
                    self._send_json({"ok": False, "cancelled": True, "error": str(exc)})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/app-update/stage-on-exit":
                try:
                    installer_path = download_and_verify_update(
                        str(data.get("download_url") or ""),
                        str(data.get("sha256") or ""),
                    )
                    ctx.pending_exit_installer = installer_path
                    self._send_json({"ok": True, "staged": True})
                except UpdateCancelledError as exc:
                    self._send_json({"ok": False, "cancelled": True, "error": str(exc)})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/app/uninstall":
                keep_db = bool(data.get("keep_db", False))
                res = uninstall_app(keep_db=keep_db)
                self._send_json(res)
                if res.get("exit_app"):
                    threading.Timer(0.4, lambda: os._exit(0)).start()
                return

            if path == "/api/tmdb/tv-summaries":
                raw_ids = data.get("ids")
                if not isinstance(raw_ids, list):
                    self._send_json({"ok": False, "error": "Parametro ids non valido.", "summaries": {}}, 400)
                    return
                settings = load_settings(ctx.settings_path)
                res = fetch_tmdb_tv_summaries_batch(raw_ids, settings.get("tmdb_api_key", ""))
                status = 400 if res.get("missing_key") else (502 if res.get("error") else 200)
                self._send_json(res, status)
                return

            if path == "/api/tmdb/movie-summaries":
                raw_ids = data.get("ids")
                if not isinstance(raw_ids, list):
                    self._send_json({"ok": False, "error": "Parametro ids non valido.", "summaries": {}}, 400)
                    return
                settings = load_settings(ctx.settings_path)
                res = fetch_tmdb_movie_summaries_batch(raw_ids, settings.get("tmdb_api_key", ""))
                status = 400 if res.get("missing_key") else (502 if res.get("error") else 200)
                self._send_json(res, status)
                return

            if path == "/api/settings":
                merged = json.loads(json.dumps(DEFAULT_SETTINGS))
                if isinstance(data, dict):
                    merged.update(data)
                saved = save_settings(merged, ctx.settings_path)
                self._send_json({"ok": True, "settings": saved})
                return

            if path == "/api/favorites/toggle":
                try:
                    res = toggle_favorite(
                        data.get("media_type"),
                        data.get("tmdb_id"),
                        data.get("item") if isinstance(data.get("item"), dict) else None,
                        favorites_path=ctx.favorites_path,
                    )
                    self._send_json(res, 200)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 400)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/update":
                try:
                    updated = update_film(ctx.db_path, data, mark_edited=True)
                    self._send_json({"ok": True, "film": updated})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 500)
                return

            if path == "/api/verify-wiki":
                film_id = data.get("id")
                film = get_film_by_id(ctx.db_path, int(film_id)) if film_id else data
                if not film:
                    self._send_json({"ok": False, "error": "Film non trovato."}, 404)
                    return
                res = verify_film_wikipedia(film)
                if res.get("ok") and res.get("found") and not res.get("diffs") and film_id:
                    updated = mark_film_verified(ctx.db_path, int(film_id), res["source"])
                    res["film"] = updated
                self._send_json(res)
                return

            if path == "/api/mark-verified":
                film_id = data.get("id")
                fonte = str(data.get("fonte") or "Wikipedia IT")
                if not film_id:
                    self._send_json({"ok": False, "error": "ID film mancante."}, 400)
                    return
                updated = mark_film_verified(ctx.db_path, int(film_id), fonte)
                self._send_json({"ok": True, "film": updated})
                return

            if path == "/api/streaming/sources":
                settings = load_settings(ctx.settings_path)
                ok, new_sources, err = upsert_streaming_source(settings.get("streaming_sources"), data)
                if not ok:
                    self._send_json({"ok": False, "error": err}, 400)
                    return
                settings["streaming_sources"] = new_sources
                save_settings(settings, ctx.settings_path)
                self._send_json({"ok": True, "sources": new_sources})
                return

            if path == "/api/streaming/find":
                settings = load_settings(ctx.settings_path)
                res = find_film_on_streaming(
                    str(data.get("title_it") or ""),
                    title_orig=str(data.get("title_orig") or ""),
                    year=data.get("year"),
                    sources=settings.get("streaming_sources"),
                    force_refresh=bool(data.get("force_refresh", False)),
                )
                self._send_json(res)
                return

            if path == "/api/streaming/refresh-json":
                settings = load_settings(ctx.settings_path)
                req_url = str(data.get("channels_url") or settings.get("streaming_channels_url") or "").strip()
                report = fetch_stream4me_domains_report(req_url, timeout=5.0)
                if report.get("ok"):
                    settings["streaming_channels_url"] = report.get("channels_url") or req_url
                    settings["streaming_fallback_domains"] = dict(report.get("domains") or {})
                    if report.get("updated_at"):
                        settings["streaming_channels_last_updated"] = str(report["updated_at"])
                    save_settings(settings, ctx.settings_path)
                    report["settings"] = settings
                status = 200 if report.get("ok") else 502
                self._send_json(report, status)
                return

            if path == "/api/streaming/check-services-batch":
                settings = load_settings(ctx.settings_path)
                paid_subs = settings.get("streaming_paid_subscriptions") if isinstance(settings.get("streaming_paid_subscriptions"), dict) else {}
                free_off = settings.get("streaming_free_official") if isinstance(settings.get("streaming_free_official"), dict) else {}
                extra_it = settings.get("streaming_tmdb_it_providers") if isinstance(settings.get("streaming_tmdb_it_providers"), list) else []
                foreign_provs = settings.get("streaming_foreign_providers") if isinstance(settings.get("streaming_foreign_providers"), list) else []
                res = check_enabled_services_for_title(
                    str(data.get("title_it") or ""),
                    title_orig=str(data.get("title_orig") or ""),
                    year=data.get("year"),
                    media_type=str(data.get("media_type") or "movie"),
                    tmdb_id=data.get("tmdb_id"),
                    raiplay_enabled=bool(settings.get("streaming_raiplay_enabled", True)),
                    paid_subscriptions=paid_subs,
                    free_official_enabled=free_off,
                    extra_it_providers=extra_it,
                    foreign_providers=foreign_provs,
                    youtube_api_key=str(settings.get("youtube_api_key") or ""),
                    youtube_enabled=bool(settings.get("streaming_youtube_enabled", False)),
                    archive_enabled=bool(settings.get("streaming_archive_enabled", True)),
                    arte_enabled=bool(settings.get("streaming_arte_enabled", False)),
                    include_all_supported=False,
                    include_all_tmdb_providers=True,
                    api_key=str(settings.get("tmdb_api_key") or ""),
                )
                self._send_json(res)
                return

            if path == "/api/streaming/open-raiplay":
                res = open_raiplay_for_title(
                    str(data.get("title_it") or ""),
                    title_orig=str(data.get("title_orig") or ""),
                )
                target_url = res.get("open_url") or res.get("search_url") or ""
                if target_url and bool(data.get("open_browser", True)):
                    try:
                        res["opened_in_browser"] = bool(webbrowser.open(target_url, new=2))
                    except Exception:
                        res["opened_in_browser"] = False
                self._send_json(res)
                return

            if path == "/api/streaming/check-provider":
                settings = load_settings(ctx.settings_path)
                res = check_paid_provider_availability(
                    str(data.get("service_key") or ""),
                    str(data.get("title_it") or ""),
                    title_orig=str(data.get("title_orig") or ""),
                    year=data.get("year"),
                    media_type=str(data.get("media_type") or "movie"),
                    tmdb_id=data.get("tmdb_id"),
                    api_key=str(settings.get("tmdb_api_key") or ""),
                )
                target_url = res.get("open_url") or res.get("search_url") or ""
                if res.get("ok") and res.get("available") and target_url and bool(data.get("open_browser", True)):
                    try:
                        res["opened_in_browser"] = bool(webbrowser.open(target_url, new=2))
                    except Exception:
                        res["opened_in_browser"] = False
                self._send_json(res)
                return

            if path == "/api/streaming/open":
                settings = load_settings(ctx.settings_path)
                hub_url = str(settings.get("streaming_hub_url") or "").strip() or None
                channels_url = str(settings.get("streaming_channels_url") or "").strip() or None
                channels_last_updated = str(settings.get("streaming_channels_last_updated") or "").strip()
                fallback_enabled = bool(settings.get("streaming_fallback_enabled", True))
                fallback_domains = settings.get("streaming_fallback_domains") if isinstance(settings.get("streaming_fallback_domains"), dict) else {}
                domain_order = settings.get("streaming_domain_order") if isinstance(settings.get("streaming_domain_order"), list) else []
                enabled_domains = settings.get("streaming_enabled_domains") if isinstance(settings.get("streaming_enabled_domains"), dict) else {}
                anime_fallback_domains = settings.get("streaming_anime_fallback_domains") if isinstance(settings.get("streaming_anime_fallback_domains"), dict) else {}
                anime_domain_order = settings.get("streaming_anime_domain_order") if isinstance(settings.get("streaming_anime_domain_order"), list) else []
                anime_enabled_domains = settings.get("streaming_anime_enabled_domains") if isinstance(settings.get("streaming_anime_enabled_domains"), dict) else {}
                anime_custom_sources = settings.get("streaming_anime_custom_sources") if isinstance(settings.get("streaming_anime_custom_sources"), list) else []
                raiplay_enabled = bool(settings.get("streaming_raiplay_enabled", True))
                tmdb_api_key = str(settings.get("tmdb_api_key") or "").strip()
                tmdb_id = data.get("tmdb_id")
                media_type = str(data.get("media_type") or "movie")
                want_stream = bool(data.get("stream", False))

                def _persist_auto_refresh(result: dict[str, Any]) -> None:
                    if not result.get("channels_refreshed"):
                        return
                    refreshed = result.pop("refreshed_domains", None)
                    updated_at = str(result.get("channels_updated_at") or "").strip()
                    if isinstance(refreshed, dict) and refreshed:
                        # Update only shared streaming_fallback_domains; never overwrite streaming_anime_fallback_domains
                        settings["streaming_fallback_domains"] = refreshed
                    if updated_at:
                        settings["streaming_channels_last_updated"] = updated_at
                    save_settings(settings, ctx.settings_path)

                if want_stream:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Accel-Buffering", "no")
                    self.end_headers()

                    def _emit_ndjson(ev: dict[str, Any]) -> None:
                        try:
                            line = (json.dumps(ev, ensure_ascii=False) + "\n").encode("utf-8")
                            self.wfile.write(line)
                            self.wfile.flush()
                        except OSError:
                            pass

                    res = resolve_live_streaming_search(
                        str(data.get("title_it") or ""),
                        title_orig=str(data.get("title_orig") or ""),
                        year=data.get("year"),
                        duration_min=data.get("duration_min"),
                        hub_url=hub_url,
                        channels_url=channels_url,
                        channels_last_updated=channels_last_updated,
                        fallback_enabled=fallback_enabled,
                        fallback_domains=fallback_domains,
                        domain_order=domain_order,
                        enabled_domains=enabled_domains,
                        anime_fallback_domains=anime_fallback_domains,
                        anime_domain_order=anime_domain_order,
                        anime_enabled_domains=anime_enabled_domains,
                        anime_custom_sources=anime_custom_sources,
                        raiplay_enabled=raiplay_enabled,
                        tmdb_api_key=tmdb_api_key,
                        tmdb_id=tmdb_id,
                        media_type=media_type,
                        progress_cb=_emit_ndjson,
                    )
                    _persist_auto_refresh(res)
                    target_open_url = res.get("open_url") or res.get("search_url")
                    if res.get("ok") and target_open_url:
                        try:
                            opened = bool(webbrowser.open(target_open_url, new=2))
                        except Exception:
                            opened = False
                        res["opened_in_browser"] = opened
                    _emit_ndjson({"event": "done", "result": res})
                    return

                res = resolve_live_streaming_search(
                    str(data.get("title_it") or ""),
                    title_orig=str(data.get("title_orig") or ""),
                    year=data.get("year"),
                    duration_min=data.get("duration_min"),
                    hub_url=hub_url,
                    channels_url=channels_url,
                    channels_last_updated=channels_last_updated,
                    fallback_enabled=fallback_enabled,
                    fallback_domains=fallback_domains,
                    domain_order=domain_order,
                    enabled_domains=enabled_domains,
                    anime_fallback_domains=anime_fallback_domains,
                    anime_domain_order=anime_domain_order,
                    anime_enabled_domains=anime_enabled_domains,
                    anime_custom_sources=anime_custom_sources,
                    raiplay_enabled=raiplay_enabled,
                    tmdb_api_key=tmdb_api_key,
                    tmdb_id=tmdb_id,
                    media_type=media_type,
                )
                _persist_auto_refresh(res)
                target_open_url = res.get("open_url") or res.get("search_url")
                if res.get("ok") and target_open_url:
                    try:
                        opened = bool(webbrowser.open(target_open_url, new=2))
                    except Exception:
                        opened = False
                    res["opened_in_browser"] = opened
                self._send_json(res)
                return

            if path == "/api/streaming/verify":
                settings = load_settings(ctx.settings_path)
                sources = normalize_streaming_sources(settings.get("streaming_sources"))
                target_id = str(data.get("id") or "").strip()
                results: list[dict[str, Any]] = []
                updated_sources: list[dict[str, Any]] = []
                for s in sources:
                    if not target_id or s.get("id") == target_id:
                        checked = check_streaming_source(s)
                        results.append(checked)
                        updated_sources.append({k: checked[k] for k in ("id", "name", "url", "is_hub", "is_default", "enabled", "last_status", "last_checked", "last_resolved_url")})
                    else:
                        updated_sources.append(s)
                settings["streaming_sources"] = updated_sources
                save_settings(settings, ctx.settings_path)
                self._send_json({"ok": True, "sources": updated_sources, "results": results})
                return

            if path == "/api/imdb/sync/cancel":
                job_id = str(data.get("job_id") or "").strip()
                cancelled = ctx.cancel_install_job(job_id)
                self._send_json({"ok": True, "cancelled": cancelled})
                return

            if path == "/api/imdb/sync":
                job_id = str(data.get("job_id") or "").strip() or "imdb-sync"
                has_space, free_gb = _check_free_disk_space(1.2)
                if not has_space:
                    self._send_json(
                        {"ok": False, "error": f"Spazio su disco insufficiente: disponibili {free_gb} GB (richiesti almeno 1.2 GB)."},
                        400,
                    )
                    return
                cancel_ev = ctx.register_install_job(job_id)
                ctx.set_install_progress(job_id, "Avvio download IMDb Datasets...", 0)

                def _run_imdb_sync() -> None:
                    try:
                        res = sync_imdb_datasets(
                            progress_cb=lambda msg, pct: ctx.set_install_progress(job_id, msg, pct),
                            cancel_event=cancel_ev,
                        )
                        if res.get("up_to_date"):
                            msg = str(res.get("message") or "Database IMDb già aggiornato alla versione più recente")
                            ctx.set_install_progress(
                                job_id,
                                msg,
                                100,
                                done=True,
                                ok=True,
                                summary=res.get("last_summary") if isinstance(res.get("last_summary"), dict) else {},
                                up_to_date=True,
                            )
                        else:
                            try:
                                cur_settings = load_settings(ctx.settings_path)
                                cur_settings["imdb_last_updated"] = str(res.get("last_updated") or "")
                                cur_settings["imdb_stale_dismissed_until"] = ""
                                save_settings(cur_settings, ctx.settings_path)
                            except Exception:
                                pass
                            ins = int(res.get("inserted") or 0)
                            upd = int(res.get("updated") or 0)
                            unc = int(res.get("unchanged") or 0)
                            msg = (
                                f"IMDb aggiornato: {ins:,} nuovi, {upd:,} aggiornati, "
                                f"{unc:,} invariati (saltati)."
                            ).replace(",", ".")
                            ctx.set_install_progress(
                                job_id,
                                msg,
                                100,
                                done=True,
                                ok=True,
                                summary={"inserted": ins, "updated": upd, "unchanged": unc, "up_to_date": False},
                                up_to_date=False,
                            )
                    except ImdbSyncCancelledError as exc:
                        ctx.set_install_progress(job_id, str(exc), None, done=True, ok=False, error=str(exc), cancelled=True)
                    except Exception as exc:
                        ctx.set_install_progress(job_id, str(exc), None, done=True, ok=False, error=str(exc))
                    finally:
                        ctx.finish_install_job(job_id)

                threading.Thread(target=_run_imdb_sync, daemon=True).start()
                self._send_json({"ok": True, "started": True, "job_id": job_id, "attribution": IMDB_ATTRIBUTION})
                return

            self._send_json({"error": "Endpoint non trovato", "path": path}, 404)

    return AppHandler


def start_server(port: int = 0) -> tuple[ThreadingHTTPServer, int]:
    """Initialize local DB (copy-once) and start the local HTTP server."""
    db_path = ensure_local_db()
    ctx = AppContext(db_path=db_path)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(ctx))
    server.app_ctx = ctx  # type: ignore[attr-defined]
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, actual_port


def main() -> None:
    configure_ssl_environment()
    parser = argparse.ArgumentParser(description=f"{APP_DISPLAY_NAME} desktop app")
    parser.add_argument("--headless", action="store_true", help="Avvia solo server locale senza finestra")
    parser.add_argument("--port", type=int, default=0, help="Porta locale")
    args = parser.parse_args()

    if not IS_BETA:
        threading.Thread(target=cleanup_legacy_installations, daemon=True).start()
    server, port = start_server(port=args.port)
    url = f"http://127.0.0.1:{port}"

    if args.headless:
        print(f"{APP_DISPLAY_NAME} attivo su {url}")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            server.shutdown()
        return

    import webview

    win = webview.create_window(
        APP_DISPLAY_NAME,
        url,
        width=1160,
        height=820,
        min_size=(860, 620),
        maximized=True,
        text_select=True,
    )
    ctx_ref = getattr(server, "app_ctx", None)
    watch_started = False

    def _on_closing() -> bool:
        nonlocal watch_started
        if ctx_ref and ctx_ref.has_active_install_jobs():
            try:
                win.evaluate_js("window.showDownloadCloseWarning && window.showDownloadCloseWarning()")
            except Exception:
                pass
            if not watch_started:
                watch_started = True

                def _watch_done() -> None:
                    while ctx_ref.has_active_install_jobs():
                        time.sleep(1.0)
                    try:
                        win.evaluate_js("window.showDownloadFinishedNotice && window.showDownloadFinishedNotice()")
                    except Exception:
                        pass

                threading.Thread(target=_watch_done, daemon=True).start()
            return False
        return True

    win.events.closing += _on_closing
    webview.start()
    server.shutdown()
    pending_installer = getattr(ctx_ref, "pending_exit_installer", None) if ctx_ref else None
    if pending_installer is not None:
        launch_installer_and_exit(pending_installer, relaunch=False)


if __name__ == "__main__":
    main()

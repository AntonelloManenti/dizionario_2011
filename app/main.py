"""Desktop entry point and local HTTP API bridge for dizionario_2011."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from app import __version__
from app.ai.discovery import (
    discover_cloud_models,
    discover_local_environment,
    discover_local_models,
    find_new_local_models,
)
from app.ai.hardware import analyze_hardware, detect_hardware
from app.ai.prompts import (
    build_chat_system_prompt,
    build_orchestrator_prompts,
    build_query_reformulation_prompts,
    build_sql_answer_prompts,
    build_text_operation_plan_prompts,
    build_text_to_sql_prompts,
    build_verify_prompt,
    parse_and_sanitize_ai_proposals,
    parse_orchestrator_response,
    sanitize_ai_answer_text,
)
from app.ai.providers import call_with_fallback, resolve_role_provider_id
from app.ai.standalone import (
    DownloadCancelledError,
    check_free_disk_space,
    download_gguf_model,
    list_running_ollama_models,
    load_ollama_model,
    pull_ollama_model,
    remove_ollama_model,
    remove_standalone_gguf_model,
    unload_all_ollama_models,
    unload_ollama_model,
)
from app.config import configure_ssl_environment, get_resource_root, load_settings, save_settings
from app.tmdb import gather_tmdb_context_for_ai, get_tmdb_genres, get_tmdb_movie_detail, search_tmdb
from app.omdb import search_omdb
from app.exporter import generate_export_bytes
from app.db import (
    ensure_local_db,
    execute_readonly_sql,
    get_film_by_id,
    get_schema_for_text_to_sql,
    mark_film_verified,
    retrieve_ai_rag_context,
    search_films,
    update_film,
)
from app.updater import (
    check_for_updates,
    download_and_verify_update,
    get_update_progress,
    launch_installer_and_exit,
    uninstall_app,
)
from app.wiki import gather_online_sources_for_ai, search_web_for_ai, verify_film_wikipedia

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


class AppContext:
    """Shared runtime state for the local desktop server."""

    def __init__(self, db_path: Path, settings_path: Path | None = None) -> None:
        self.db_path = db_path
        self.settings_path = settings_path
        self.active_ai_requests: dict[str, threading.Event] = {}
        self.ai_progress: dict[str, str] = {}
        self.install_jobs: dict[str, dict[str, Any]] = {}
        self.install_cancel_events: dict[str, threading.Event] = {}
        self.pending_chat_extractions: dict[str, dict[str, Any]] = {}
        self.pending_exit_installer: Path | None = None
        self.ai_lock = threading.Lock()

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
    ) -> None:
        with self.ai_lock:
            self.install_jobs[job_id] = {
                "message": message,
                "percent": percent,
                "done": done,
                "ok": ok,
                "error": error,
                "cancelled": cancelled,
            }

    def get_install_progress(self, job_id: str) -> dict[str, Any]:
        with self.ai_lock:
            return dict(
                self.install_jobs.get(job_id)
                or {"message": "", "percent": None, "done": False, "ok": True, "error": "", "cancelled": False}
            )

    def register_install_job(self, job_id: str) -> threading.Event:
        ev = threading.Event()
        with self.ai_lock:
            self.install_cancel_events[job_id] = ev
        return ev

    def cancel_install_job(self, job_id: str = "") -> bool:
        with self.ai_lock:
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
        with self.ai_lock:
            self.install_cancel_events.pop(job_id, None)

    def has_active_install_jobs(self) -> bool:
        with self.ai_lock:
            return len(self.install_cancel_events) > 0

    def set_chat_progress(self, request_id: str, step: str) -> None:
        with self.ai_lock:
            self.ai_progress[request_id] = step

    def get_chat_progress(self, request_id: str) -> str:
        with self.ai_lock:
            return self.ai_progress.get(request_id, "")

    def register_ai_request(self, request_id: str) -> threading.Event:
        ev = threading.Event()
        with self.ai_lock:
            self.active_ai_requests[request_id] = ev
            self.ai_progress[request_id] = "Avvio elaborazione..."
        return ev

    def cancel_ai_request(self, request_id: str) -> bool:
        with self.ai_lock:
            ev = self.active_ai_requests.get(request_id)
        if ev is None:
            return False
        ev.set()
        return True

    def finish_ai_request(self, request_id: str) -> None:
        with self.ai_lock:
            self.active_ai_requests.pop(request_id, None)
            self.ai_progress.pop(request_id, None)


def _compute_numeric_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute exact min/max/diff/sum/avg in Python for numeric columns when requested."""
    if not rows or len(rows) < 2:
        return {}
    metrics: dict[str, Any] = {}
    for col in ("durata_min", "stelle", "anno"):
        vals = [float(r[col]) for r in rows if isinstance(r.get(col), (int, float))]
        if len(vals) >= 2:
            mn, mx = min(vals), max(vals)
            metrics[col] = {
                "min": int(mn) if mn.is_integer() else round(mn, 2),
                "max": int(mx) if mx.is_integer() else round(mx, 2),
                "differenza": int(mx - mn) if (mx - mn).is_integer() else round(mx - mn, 2),
                "somma": int(sum(vals)) if sum(vals).is_integer() else round(sum(vals), 2),
                "media": round(sum(vals) / len(vals), 2),
            }
    return metrics


def _try_deterministic_superlative_query(db_path: Path, question_text: str) -> dict[str, Any] | None:
    """Handle word-length and title-length superlative queries deterministically without hallucination."""
    q = str(question_text or "").strip()
    if not q:
        return None
    if re.search(r"\bparol[ae]\s+pi[uù]\s+(lung|cort)", q, re.IGNORECASE):
        longest = bool(re.search(r"lung", q, re.IGNORECASE))
        import sqlite3

        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute(
                "SELECT id, titolo_it, anno, regista, recensione FROM films WHERE recensione IS NOT NULL AND recensione != ''"
            )
            best: dict[str, Any] | None = None
            best_len = -1 if longest else 10**9
            for row in cur:
                rev = str(row["recensione"] or "")
                words = re.findall(r"[A-Za-zÀ-ÿ]+", rev)
                for w in words:
                    if not longest and len(w) < 2:
                        continue
                    if (longest and len(w) > best_len) or (not longest and len(w) < best_len):
                        best_len = len(w)
                        best = {
                            "id": row["id"],
                            "titolo_it": row["titolo_it"],
                            "anno": row["anno"],
                            "regista": row["regista"],
                            "parola_trovata": w,
                            "lunghezza_parola_caratteri": len(w),
                            "estratto_recensione": rev[:300],
                        }
            if best:
                return {
                    "sql": "-- analisi lessicale deterministica su films.recensione",
                    "rows": [best],
                    "row_count": 1,
                }
        finally:
            conn.close()

    if re.search(r"\btitol[oi]\s+pi[uù]\s+(lung|cort)", q, re.IGNORECASE):
        order = "DESC" if re.search(r"lung", q, re.IGNORECASE) else "ASC"
        sql = (
            "SELECT id, titolo_it, titolo_orig, anno, regista, "
            "LENGTH(titolo_it) AS lunghezza_titolo_caratteri "
            "FROM films WHERE titolo_it IS NOT NULL AND TRIM(titolo_it) != '' "
            f"ORDER BY LENGTH(titolo_it) {order} LIMIT 5"
        )
        return execute_readonly_sql(db_path, sql, max_chars=6000, review_chars=300)
    return None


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
            path = parsed.path

            if path == "/icon.png":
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
                env = discover_local_environment(settings=settings)
                discovered = env["models"]
                new_models = find_new_local_models(discovered, settings) if settings.get("wizard_completed") else []
                hw_info = analyze_hardware()
                self._send_json(
                    {
                        "app_version": __version__,
                        "wizard_completed": bool(settings.get("wizard_completed")),
                        "settings": settings,
                        "discovered_local_models": discovered,
                        "new_local_models": new_models,
                        "local_engines_status": env["engines"],
                        "running_ollama_models": list_running_ollama_models(),
                        "hardware": hw_info,
                    }
                )
                return

            if path == "/api/ai/hardware":
                self._send_json(analyze_hardware())
                return

            if path == "/api/system/ram":
                hw = detect_hardware()
                total_gb = float(hw.get("total_ram_gb") or 0.0)
                avail_gb = float(hw.get("available_ram_gb") or 0.0)
                used_gb = round(max(0.0, total_gb - avail_gb), 2)
                used_pct = round((used_gb / total_gb) * 100.0, 1) if total_gb > 0 else 0.0
                self._send_json(
                    {
                        "total_ram_gb": total_gb,
                        "available_ram_gb": avail_gb,
                        "used_ram_gb": used_gb,
                        "used_ram_percent": used_pct,
                        "running_ollama_models": list_running_ollama_models(),
                    }
                )
                return

            if path == "/api/app-update/check":
                self._send_json(check_for_updates())
                return

            if path == "/api/app-update/progress":
                self._send_json(get_update_progress())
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
                            tmdb_res = search_tmdb(
                                query or str(filters.get("q") or ""),
                                settings.get("tmdb_api_key", ""),
                                filters={**filters, "show_all": "1", "export_all": "1"},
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

            if path == "/api/ai/local-model/load":
                endpoint = str(data.get("endpoint") or "http://127.0.0.1:11434").strip()
                raw_models = data.get("models")
                models_list: list[str] = []
                if isinstance(raw_models, list):
                    models_list = [str(m).strip() for m in raw_models if str(m).strip()]
                elif data.get("model"):
                    models_list = [str(data.get("model")).strip()]
                loaded: list[str] = []
                errors: list[str] = []
                for m_tag in models_list:
                    r = load_ollama_model(m_tag, base_url=endpoint)
                    if r.get("ok"):
                        loaded.append(m_tag)
                    else:
                        errors.append(f"{m_tag}: {r.get('error', 'errore')}")
                hw = detect_hardware()
                total_gb = float(hw.get("total_ram_gb") or 0.0)
                avail_gb = float(hw.get("available_ram_gb") or 0.0)
                used_gb = round(max(0.0, total_gb - avail_gb), 2)
                used_pct = round((used_gb / total_gb) * 100.0, 1) if total_gb > 0 else 0.0
                self._send_json(
                    {
                        "ok": len(errors) == 0,
                        "loaded": loaded,
                        "errors": errors,
                        "running_ollama_models": list_running_ollama_models(base_url=endpoint),
                        "ram": {
                            "total_ram_gb": total_gb,
                            "available_ram_gb": avail_gb,
                            "used_ram_gb": used_gb,
                            "used_ram_percent": used_pct,
                        },
                    },
                    200 if len(errors) == 0 else 502,
                )
                return

            if path == "/api/ai/local-model/unload":
                model_name = str(data.get("model") or "").strip()
                endpoint = str(data.get("endpoint") or "http://127.0.0.1:11434").strip()
                if model_name:
                    res = unload_ollama_model(model_name, base_url=endpoint)
                else:
                    res = unload_all_ollama_models(base_url=endpoint)
                res["running_ollama_models"] = list_running_ollama_models(base_url=endpoint)
                res["hardware"] = analyze_hardware()
                self._send_json(res)
                return

            if path == "/api/ai/discover-cloud":
                preset = str(data.get("preset") or "gemini")
                api_key = str(data.get("api_key") or "")
                res = discover_cloud_models(preset, api_key)
                self._send_json(res, 200 if res.get("ok") else 400)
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

            if path == "/api/ai/cancel":
                req_id = str(data.get("request_id") or "")
                cancelled = ctx.cancel_ai_request(req_id) if req_id else False
                self._send_json({"ok": True, "cancelled": cancelled})
                return

            if path == "/api/ai/chat-progress":
                qs = urllib.parse.parse_qs(parsed.query)
                req_id = (qs.get("request_id") or [""])[0]
                self._send_json({"step": ctx.get_chat_progress(req_id)})
                return

            if path == "/api/ai/local-model/progress":
                qs = urllib.parse.parse_qs(parsed.query)
                job_id = (qs.get("job_id") or [""])[0]
                self._send_json({"ok": True, **ctx.get_install_progress(job_id)})
                return

            if path == "/api/settings":
                self._send_json({"settings": load_settings(ctx.settings_path)})
                return

            if path == "/api/ai/discover":
                settings = load_settings(ctx.settings_path)
                env = discover_local_environment(settings=settings)
                discovered = env["models"]
                new_models = find_new_local_models(discovered, settings)
                self._send_json(
                    {
                        "discovered": discovered,
                        "new_models": new_models,
                        "engines": env["engines"],
                        "running_ollama_models": list_running_ollama_models(),
                        "hardware": analyze_hardware(),
                    }
                )
                return

            if path == "/api/search":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                try:
                    groups = search_films(ctx.db_path, flat)
                    self._send_json({"groups": groups})
                except Exception as exc:
                    self._send_json({"groups": [], "error": str(exc)}, 500)
                return

            if path == "/api/tmdb/search":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                q = flat.get("q", "")
                settings = load_settings(ctx.settings_path)
                res = search_tmdb(q, settings.get("tmdb_api_key", ""), filters=flat)
                status = 400 if res.get("missing_key") else (502 if res.get("error") else 200)
                self._send_json(res, status)
                return

            if path == "/api/omdb/search":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                q = flat.get("q", "")
                settings = load_settings(ctx.settings_path)
                res = search_omdb(q, settings.get("omdb_api_key", ""), filters=flat)
                status = 400 if res.get("missing_key") else (502 if res.get("error") else 200)
                self._send_json(res, status)
                return

            if path == "/api/tmdb/genres":
                settings = load_settings(ctx.settings_path)
                try:
                    genres = get_tmdb_genres(settings.get("tmdb_api_key", ""))
                    self._send_json({"ok": True, "genres": genres})
                except Exception as exc:
                    self._send_json({"ok": False, "genres": [], "error": str(exc)}, 502)
                return

            if path == "/api/tmdb/movie":
                qs = urllib.parse.parse_qs(parsed.query)
                raw_id = (qs.get("id") or [""])[0]
                if not raw_id.isdigit():
                    self._send_json({"ok": False, "error": "ID film TMDB non valido."}, 400)
                    return
                settings = load_settings(ctx.settings_path)
                try:
                    film = get_tmdb_movie_detail(int(raw_id), settings.get("tmdb_api_key", ""))
                    self._send_json({"ok": True, "film": film})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, 502)
                return

            self._send_json({"error": "Endpoint non trovato"}, 404)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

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
                            tmdb_res = search_tmdb(
                                query or str(filters.get("q") or ""),
                                settings.get("tmdb_api_key", ""),
                                filters={**filters, "show_all": "1", "export_all": "1"},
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

            if path == "/api/ai/local-model/load":
                endpoint = str(data.get("endpoint") or "http://127.0.0.1:11434").strip()
                raw_models = data.get("models")
                models_list: list[str] = []
                if isinstance(raw_models, list):
                    models_list = [str(m).strip() for m in raw_models if str(m).strip()]
                elif data.get("model"):
                    models_list = [str(data.get("model")).strip()]
                loaded: list[str] = []
                errors: list[str] = []
                for m_tag in models_list:
                    r = load_ollama_model(m_tag, base_url=endpoint)
                    if r.get("ok"):
                        loaded.append(m_tag)
                    else:
                        errors.append(f"{m_tag}: {r.get('error', 'errore')}")
                hw = detect_hardware()
                total_gb = float(hw.get("total_ram_gb") or 0.0)
                avail_gb = float(hw.get("available_ram_gb") or 0.0)
                used_gb = round(max(0.0, total_gb - avail_gb), 2)
                used_pct = round((used_gb / total_gb) * 100.0, 1) if total_gb > 0 else 0.0
                self._send_json(
                    {
                        "ok": len(errors) == 0,
                        "loaded": loaded,
                        "errors": errors,
                        "running_ollama_models": list_running_ollama_models(base_url=endpoint),
                        "ram": {
                            "total_ram_gb": total_gb,
                            "available_ram_gb": avail_gb,
                            "used_ram_gb": used_gb,
                            "used_ram_percent": used_pct,
                        },
                    },
                    200 if len(errors) == 0 else 502,
                )
                return

            if path == "/api/ai/local-model/unload":
                model_name = str(data.get("model") or "").strip()
                endpoint = str(data.get("endpoint") or "http://127.0.0.1:11434").strip()
                if model_name:
                    res = unload_ollama_model(model_name, base_url=endpoint)
                else:
                    res = unload_all_ollama_models(base_url=endpoint)
                res["running_ollama_models"] = list_running_ollama_models(base_url=endpoint)
                res["hardware"] = analyze_hardware()
                self._send_json(res)
                return

            if path == "/api/ai/discover-cloud":
                preset = str(data.get("preset") or "gemini")
                api_key = str(data.get("api_key") or "")
                res = discover_cloud_models(preset, api_key)
                self._send_json(res, 200 if res.get("ok") else 400)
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

            if path == "/api/ai/cancel":
                req_id = str(data.get("request_id") or "")
                cancelled = ctx.cancel_ai_request(req_id) if req_id else False
                self._send_json({"ok": True, "cancelled": cancelled})
                return

            if path == "/api/ai/chat-progress":
                qs = urllib.parse.parse_qs(parsed.query)
                req_id = (qs.get("request_id") or [""])[0]
                self._send_json({"step": ctx.get_chat_progress(req_id)})
                return

            if path == "/api/ai/local-model/progress":
                qs = urllib.parse.parse_qs(parsed.query)
                job_id = (qs.get("job_id") or [""])[0]
                self._send_json({"ok": True, **ctx.get_install_progress(job_id)})
                return

            if path == "/api/settings":
                saved = save_settings(data, ctx.settings_path)
                self._send_json({"ok": True, "settings": saved})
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

            if path == "/api/ai/local-model/install/cancel":
                job_id = str(data.get("job_id") or "").strip()
                cancelled = ctx.cancel_install_job(job_id)
                self._send_json({"ok": True, "cancelled": cancelled})
                return

            if path == "/api/ai/local-model/install":
                mode = str(data.get("mode") or "ollama").lower()
                model_tag = str(data.get("model") or "").strip()
                endpoint = str(data.get("endpoint") or "http://127.0.0.1:11434").strip()
                job_id = str(data.get("job_id") or "").strip()
                min_gb = float(data.get("min_size_gb") or 1.0)
                has_space, free_gb = check_free_disk_space(min_gb)
                if not has_space:
                    self._send_json(
                        {"ok": False, "error": f"Spazio su disco insufficiente: disponibili {free_gb} GB (richiesti almeno {min_gb:.1f} GB)."},
                        400,
                    )
                    return
                if mode == "ollama":
                    if not model_tag:
                        self._send_json({"ok": False, "error": "Tag modello Ollama mancante."}, 400)
                        return
                    if job_id:
                        cancel_ev = ctx.register_install_job(job_id)
                        ctx.set_install_progress(job_id, f"Connessione a Ollama per {model_tag}...", None)

                        def _run_ollama_pull() -> None:
                            try:
                                res = pull_ollama_model(
                                    model_tag,
                                    base_url=endpoint,
                                    progress_cb=lambda msg, pct: ctx.set_install_progress(job_id, msg, pct),
                                    cancel_event=cancel_ev,
                                )
                                if res.get("ok"):
                                    ctx.set_install_progress(job_id, f"{model_tag} installato!", 100, done=True, ok=True)
                                elif res.get("cancelled"):
                                    msg = res.get("error") or "Download interrotto dall'utente."
                                    ctx.set_install_progress(job_id, msg, None, done=True, ok=False, error=msg, cancelled=True)
                                else:
                                    err = res.get("error") or "Errore download Ollama"
                                    ctx.set_install_progress(job_id, err, None, done=True, ok=False, error=err)
                            finally:
                                ctx.finish_install_job(job_id)

                        threading.Thread(target=_run_ollama_pull, daemon=True).start()
                        self._send_json({"ok": True, "started": True, "job_id": job_id})
                        return
                    res = pull_ollama_model(model_tag, base_url=endpoint)
                    self._send_json(res, 200 if res.get("ok") else 502)
                    return
                if mode == "llama_cpp":
                    gguf_url = str(data.get("gguf_url") or "").strip()
                    filename = str(data.get("filename") or "").strip()
                    if not gguf_url or not filename:
                        self._send_json({"ok": False, "error": "URL GGUF o nome file mancante."}, 400)
                        return
                    if job_id:
                        cancel_ev = ctx.register_install_job(job_id)
                        ctx.set_install_progress(job_id, f"Avvio download {filename}...", 0)

                        def _run_gguf_download() -> None:
                            try:
                                saved_path = download_gguf_model(
                                    gguf_url,
                                    filename,
                                    progress_cb=lambda msg, pct: ctx.set_install_progress(job_id, msg, pct),
                                    cancel_event=cancel_ev,
                                )
                                ctx.set_install_progress(job_id, f"{saved_path.name} scaricato!", 100, done=True, ok=True)
                            except DownloadCancelledError as exc:
                                ctx.set_install_progress(job_id, str(exc), None, done=True, ok=False, error=str(exc), cancelled=True)
                            except Exception as exc:
                                ctx.set_install_progress(job_id, str(exc), None, done=True, ok=False, error=str(exc))
                            finally:
                                ctx.finish_install_job(job_id)

                        threading.Thread(target=_run_gguf_download, daemon=True).start()
                        self._send_json({"ok": True, "started": True, "job_id": job_id})
                        return
                    try:
                        saved_path = download_gguf_model(gguf_url, filename)
                        self._send_json({"ok": True, "path": str(saved_path), "filename": saved_path.name})
                    except Exception as exc:
                        self._send_json({"ok": False, "error": str(exc)}, 500)
                    return
                self._send_json({"ok": False, "error": f"Modalità installazione non supportata: {mode}"}, 400)
                return

            if path == "/api/ai/local-model/remove":
                engine = str(data.get("engine") or "").lower()
                model_name = str(data.get("model") or "").strip()
                endpoint = str(data.get("endpoint") or "http://127.0.0.1:11434").strip()
                if engine == "ollama":
                    res = remove_ollama_model(model_name, base_url=endpoint)
                    self._send_json(res, 200 if res.get("ok") else 502)
                    return
                if engine == "llama_cpp":
                    removed = remove_standalone_gguf_model(model_name)
                    self._send_json({"ok": removed, "model": model_name})
                    return
                self._send_json({"ok": True, "note": "Modello rimosso dalla configurazione."})
                return

            if path == "/api/ai/chat-reformulate":
                settings = load_settings(ctx.settings_path)
                question = str(data.get("question") or "").strip()
                film_id = data.get("film_id")
                text_provider_id = resolve_role_provider_id(
                    settings, "text", data.get("text_provider_id") or data.get("provider_id")
                )
                req_id = str(data.get("request_id") or f"ref-{threading.get_ident()}")
                cancel_ev = ctx.register_ai_request(req_id)
                try:
                    if not question:
                        self._send_json({"ok": False, "error": "Domanda vuota."}, 400)
                        return
                    hw_info = analyze_hardware()
                    constraints = hw_info["recommendation"]["constraints"]
                    ctx_len = int(settings.get("context_length") or constraints.get("context_length") or 0)
                    current_film = get_film_by_id(ctx.db_path, int(film_id)) if film_id else None
                    allow_web_search = bool(data.get("chat_web_search")) if "chat_web_search" in data else bool(settings.get("allow_ai_web_search", False))
                    req_sources = data.get("chat_sources")
                    if isinstance(req_sources, list):
                        active_sources = []
                        if "mereghetti" in req_sources:
                            active_sources.append("Mereghetti 2011")
                        if "tmdb" in req_sources and str(settings.get("tmdb_api_key") or "").strip():
                            active_sources.append("TMDB")
                        if "omdb" in req_sources and str(settings.get("omdb_api_key") or "").strip():
                            active_sources.append("OMDb")
                        if not active_sources:
                            active_sources = ["Mereghetti 2011"]
                    else:
                        active_sources = ["Mereghetti 2011"]
                        if str(settings.get("tmdb_api_key") or "").strip():
                            active_sources.append("TMDB")
                        if str(settings.get("omdb_api_key") or "").strip():
                            active_sources.append("OMDb")
                    orch_sys, orch_usr = build_orchestrator_prompts(
                        question,
                        active_sources,
                        current_film=current_film,
                        web_search_enabled=allow_web_search,
                    )
                    ctx.set_chat_progress(req_id, "Fase 1: Analisi richiesta (Orchestratore)...")
                    res = call_with_fallback(
                        settings,
                        text_provider_id,
                        [{"role": "user", "content": orch_usr}],
                        system_prompt=orch_sys,
                        cancel_event=cancel_ev,
                        role="text",
                        context_length=ctx_len,
                    )
                    if res.get("cancelled"):
                        self._send_json(res)
                        return
                    parsed = (
                        parse_orchestrator_response(
                            res.get("text", ""), question, web_search_enabled=allow_web_search
                        )
                        if res.get("ok")
                        else {
                            "stato": "ok",
                            "sorgenti": ["mereghetti"],
                            "istruzioni_sql": question,
                            "richiede_calcolo": False,
                            "cerca_web_se_manca": allow_web_search,
                        }
                    )
                    self._send_json({"ok": True, **parsed})
                finally:
                    ctx.finish_ai_request(req_id)
                return

            if path == "/api/ai/chat-extract":
                settings = load_settings(ctx.settings_path)
                explicit_pid = data.get("provider_id")
                sql_provider_id = resolve_role_provider_id(
                    settings, "sql", data.get("sql_provider_id") or explicit_pid
                )
                text_provider_id = resolve_role_provider_id(
                    settings, "text", data.get("text_provider_id") or explicit_pid
                )
                messages = data.get("messages") or []
                film_id = data.get("film_id")
                active_source = str(data.get("search_source") or "local")
                tmdb_film = data.get("tmdb_film") if isinstance(data.get("tmdb_film"), dict) else None
                req_id = str(data.get("request_id") or f"ext-{threading.get_ident()}")
                cancel_ev = ctx.register_ai_request(req_id)
                try:
                    chosen_sql_prov = next(
                        (p for p in settings.get("providers", []) if p.get("id") == sql_provider_id),
                        None,
                    )
                    chosen_text_prov = next(
                        (p for p in settings.get("providers", []) if p.get("id") == text_provider_id),
                        None,
                    )
                    is_local = (chosen_text_prov or chosen_sql_prov or {}).get("kind") == "local"
                    hw_info = analyze_hardware()
                    constraints = hw_info["recommendation"]["constraints"]
                    compact_schema = bool(constraints.get("compact_schema", False))
                    ctx_len = int(settings.get("context_length") or constraints.get("context_length") or 0)
                    ctx_limit = 10 if is_local else 20
                    rev_chars = 400 if is_local else 650
                    max_sql_chars = 6000 if is_local else 16000

                    current_film = get_film_by_id(ctx.db_path, int(film_id)) if film_id else None
                    last_user_msg = str(data.get("confirmed_question") or "").strip()
                    if not last_user_msg:
                        for m in reversed(messages):
                            if m.get("role") == "user":
                                last_user_msg = str(m.get("content") or "")
                                break

                    schema_text = get_schema_for_text_to_sql(ctx.db_path, compact=compact_schema)
                    sql_res: dict[str, Any] | None = None
                    executed_sql = ""
                    failed_sql = ""
                    sql_err = ""
                    used_sql_model = (chosen_sql_prov or {}).get("model", "")
                    used_sql_provider = (chosen_sql_prov or {}).get("name", "")

                    for _attempt_idx in range(2):
                        if cancel_ev.is_set():
                            self._send_json({"ok": False, "cancelled": True, "error": "Richiesta interrotta dall'utente."})
                            return
                        ctx.set_chat_progress(req_id, "Ricerca dei dati nel catalogo con Modello SQL...")
                        sql_sys, sql_usr = build_text_to_sql_prompts(
                            last_user_msg,
                            schema_text,
                            current_film=current_film,
                            failed_sql=failed_sql,
                            error_feedback=sql_err,
                        )
                        gen_res = call_with_fallback(
                            settings,
                            sql_provider_id,
                            [{"role": "user", "content": sql_usr}],
                            system_prompt=sql_sys,
                            cancel_event=cancel_ev,
                            role="sql",
                            context_length=ctx_len,
                        )
                        if gen_res.get("cancelled"):
                            self._send_json(gen_res)
                            return
                        if not gen_res.get("ok"):
                            break
                        used_sql_model = gen_res.get("used_model") or used_sql_model
                        used_sql_provider = gen_res.get("used_provider_name") or used_sql_provider
                        candidate_sql = gen_res.get("text", "")
                        try:
                            ctx.set_chat_progress(req_id, "Estrazione dati da mereghetti_full.db...")
                            sql_res = execute_readonly_sql(
                                ctx.db_path, candidate_sql, max_chars=max_sql_chars, review_chars=rev_chars
                            )
                            executed_sql = sql_res["sql"]
                            break
                        except Exception as exc:
                            failed_sql = candidate_sql
                            sql_err = str(exc)
                            sql_res = None

                    if cancel_ev.is_set():
                        self._send_json({"ok": False, "cancelled": True, "error": "Richiesta interrotta dall'utente."})
                        return

                    asks_rev_len = bool(
                        re.search(r"\brecension[ei]\s+pi[uù]\s+(?:lung|cort)", last_user_msg, re.IGNORECASE)
                    )
                    bad_len_sql = asks_rev_len and ("length(recensione)" not in executed_sql.lower())
                    use_fallback_rag = use_mereghetti and (sql_res is None or sql_res.get("row_count", 0) == 0 or bad_len_sql)
                    if not use_mereghetti and sql_res is None:
                        sql_res = {"sql": "", "rows": [], "row_count": 0}
                    rag_ctx: dict[str, Any] | None = None
                    if use_fallback_rag:
                        ctx.set_chat_progress(req_id, "Ricerca schede pertinenti nel catalogo...")
                        rag_ctx = retrieve_ai_rag_context(
                            ctx.db_path, last_user_msg, limit=ctx_limit, review_chars=rev_chars
                        )
                        if sql_res is not None and rag_ctx["total_cards"] == 0:
                            use_fallback_rag = False

                    if not use_mereghetti:
                        if use_tmdb and settings.get("tmdb_api_key", "").strip():
                            ctx.set_chat_progress(req_id, "Ricerca su TMDB...")
                        tmdb_ctx = (
                            gather_tmdb_context_for_ai(
                                orig_q,
                                settings.get("tmdb_api_key", ""),
                                tmdb_film=tmdb_film,
                                active_source="tmdb",
                                local_found_count=0,
                            )
                            if use_tmdb
                            else {"items": []}
                        )
                        if use_tmdb and not (tmdb_ctx.get("items") or []) and not tmdb_ctx.get("note"):
                            tmdb_ctx["note"] = (
                                "TMDB interrogato ma ha restituito 0 risultati (l'API TMDB cerca per titolo/persona/genere, non supporta statistiche globali su tutto il catalogo)."
                            )
                        cerca_web_se_manca = bool(data.get("cerca_web_se_manca", False))
                        eff_web = allow_web_search
                        web_results: list[dict[str, str]] = []
                        prov_engine = (chosen_text_prov or {}).get("engine", "")
                        prov_ep = (chosen_text_prov or {}).get("endpoint", "")
                        has_native_web = prov_engine == "gemini" or (prov_engine == "openai_compat" and "api.openai.com" in prov_ep)
                        if eff_web and not has_native_web:
                            ctx.set_chat_progress(req_id, "Ricerca sul Web in corso...")
                            web_results = search_web_for_ai(orig_q)
                        ctx.set_chat_progress(req_id, f"Fase 3: Sintesi finale con {model_label}{web_note}...")
                        sys_prompt = build_chat_system_prompt(
                            [],
                            current_film,
                            rag_context=None,
                            tmdb_context=tmdb_ctx,
                            web_search_enabled=eff_web,
                            web_results=web_results,
                        )
                        sys_prompt += (
                            "\n- NOTA: Questo dato non è presente o non è stato estratto da mereghetti_full.db. "
                            "Se la relativa API esterna non è stata interrogata o non ha restituito il dato, "
                            "dichiara chiaramente che non è presente in mereghetti_full.db (e se fornisci una stima, specifica 'Stima da conoscenza generale del modello')."
                        )
                        result = call_with_fallback(
                            settings,
                            text_provider_id,
                            messages,
                            system_prompt=sys_prompt,
                            cancel_event=cancel_ev,
                            enable_web_search=eff_web,
                            role="text",
                            context_length=ctx_len,
                        )
                        if result.get("text"):
                            result["text"] = sanitize_ai_answer_text(result["text"])
                        if web_results and not result.get("web_sources"):
                            result["web_sources"] = [{"title": w["title"], "url": w["url"]} for w in web_results]
                        result["sql_mode"] = "external_only"
                        result["executed_sql"] = ""
                        result["used_sql_model"] = ""
                        result["db_context_count"] = 0
                        has_ext_data = bool((tmdb_ctx.get("items") or []) or web_results)
                        active_ext = [s for s in (["TMDB"] if (use_tmdb and (tmdb_ctx.get("items") or [])) else []) + (["Web"] if web_results else [])]
                        result["db_context_summary"] = (
                            ("Sorgenti: " + ", ".join(active_ext))
                            if has_ext_data
                            else "Risposta generale del modello (nessun dato estratto da mereghetti_full.db)"
                        )
                        result["tmdb_context_count"] = len(tmdb_ctx.get("items") or [])
                        self._send_json(result)
                        return

                    if not use_fallback_rag and sql_res is not None:
                        extracted_rows = sql_res.get("rows", [])
                        extracted_count = int(sql_res.get("row_count", 0))
                        total_cards = extracted_count + (1 if current_film else 0)
                        sql_mode = "text_to_sql"
                    else:
                        rag_ctx = rag_ctx or {"cards": [], "compact_list": [], "total_cards": 0, "summary": ""}
                        extracted_rows = rag_ctx["cards"]
                        matched_ids = {m.get("id") for m in extracted_rows} | {c.get("id") for c in rag_ctx.get("compact_list", [])}
                        base_count = rag_ctx.get("total_cards", len(extracted_rows))
                        total_cards = base_count + (1 if current_film and current_film.get("id") not in matched_ids else 0)
                        extracted_count = total_cards
                        sql_mode = "fallback_rag"

                    if settings.get("tmdb_api_key", "").strip() or active_source == "tmdb":
                        ctx.set_chat_progress(req_id, "Controllo dati su TMDB...")
                    tmdb_ctx = gather_tmdb_context_for_ai(
                        last_user_msg,
                        settings.get("tmdb_api_key", ""),
                        tmdb_film=tmdb_film,
                        active_source=active_source,
                        local_found_count=total_cards,
                    )

                    ctx.set_chat_progress(req_id, "Preparazione piano di analisi sui risultati estratti...")
                    plan_sys, plan_usr = build_text_operation_plan_prompts(
                        last_user_msg, extracted_count, extracted_rows
                    )
                    plan_res = call_with_fallback(
                        settings,
                        text_provider_id,
                        [{"role": "user", "content": plan_usr}],
                        system_prompt=plan_sys,
                        cancel_event=cancel_ev,
                        role="text",
                        context_length=ctx_len,
                    )
                    if plan_res.get("cancelled"):
                        self._send_json(plan_res)
                        return

                    text_plan = (
                        plan_res.get("text", "").strip()
                        if plan_res.get("ok") and plan_res.get("text")
                        else f"Elaboro e presento i {extracted_count} risultati estratti dal catalogo in base alla tua richiesta."
                    )
                    extract_id = f"ext-{int(time.time() * 1000)}-{threading.get_ident()}"
                    with ctx.ai_lock:
                        ctx.pending_chat_extractions[extract_id] = {
                            "sql_mode": sql_mode,
                            "executed_sql": executed_sql,
                            "sql_res": sql_res,
                            "rag_ctx": rag_ctx,
                            "tmdb_ctx": tmdb_ctx,
                            "used_sql_model": used_sql_model,
                            "used_sql_provider": used_sql_provider,
                            "last_user_msg": last_user_msg,
                            "total_cards": total_cards,
                            "use_fallback_rag": use_fallback_rag,
                            "current_film": current_film,
                        }
                    self._send_json(
                        {
                            "ok": True,
                            "extract_id": extract_id,
                            "row_count": extracted_count,
                            "sql_mode": sql_mode,
                            "executed_sql": executed_sql,
                            "used_sql_model": used_sql_model,
                            "text_plan": text_plan,
                        }
                    )
                finally:
                    ctx.finish_ai_request(req_id)
                return

            if path == "/api/ai/chat":
                settings = load_settings(ctx.settings_path)
                explicit_pid = data.get("provider_id")
                sql_provider_id = resolve_role_provider_id(
                    settings, "sql", data.get("sql_provider_id") or explicit_pid
                )
                text_provider_id = resolve_role_provider_id(
                    settings, "text", data.get("text_provider_id") or explicit_pid
                )
                messages = data.get("messages") or []
                film_id = data.get("film_id")
                active_source = str(data.get("search_source") or "local")
                tmdb_film = data.get("tmdb_film") if isinstance(data.get("tmdb_film"), dict) else None
                allow_web_search = bool(data.get("chat_web_search")) if "chat_web_search" in data else bool(settings.get("allow_ai_web_search", False))
                req_sources = data.get("chat_sources")
                orch_sources = data.get("sorgenti")
                orig_q_raw = str(data.get("original_question") or "").strip()
                asks_external_platform = bool(
                    re.search(
                        r"\b(quanti\s+film\s+ha\s+(?:tmdb|omdb|imdb)|cos[' ]?[eè]\s+(?:tmdb|omdb))\b",
                        orig_q_raw,
                        re.IGNORECASE,
                    )
                )
                use_mereghetti = ("mereghetti" in req_sources) if isinstance(req_sources, list) else True
                if isinstance(orch_sources, list) and orch_sources and "mereghetti" not in orch_sources:
                    use_mereghetti = False
                if asks_external_platform:
                    use_mereghetti = False
                use_tmdb = ("tmdb" in req_sources) if isinstance(req_sources, list) else (bool(settings.get("tmdb_api_key", "").strip()) or active_source == "tmdb")
                req_id = str(data.get("request_id") or f"chat-{threading.get_ident()}")
                cancel_ev = ctx.register_ai_request(req_id)
                try:
                    chosen_sql_prov = next(
                        (p for p in settings.get("providers", []) if p.get("id") == sql_provider_id),
                        None,
                    )
                    chosen_text_prov = next(
                        (p for p in settings.get("providers", []) if p.get("id") == text_provider_id),
                        None,
                    )
                    is_local = (chosen_text_prov or chosen_sql_prov or {}).get("kind") == "local"
                    hw_info = analyze_hardware()
                    constraints = hw_info["recommendation"]["constraints"]
                    compact_schema = bool(constraints.get("compact_schema", False))
                    ctx_len = int(settings.get("context_length") or constraints.get("context_length") or 0)
                    ctx_limit = 10 if is_local else 20
                    rev_chars = 400 if is_local else 650
                    max_sql_chars = 6000 if is_local else 16000

                    current_film = get_film_by_id(ctx.db_path, int(film_id)) if film_id else None
                    last_user_msg = str(data.get("confirmed_question") or "").strip()
                    if not last_user_msg:
                        for m in reversed(messages):
                            if m.get("role") == "user":
                                last_user_msg = str(m.get("content") or "")
                                break

                    confirmed_text_op = str(data.get("confirmed_text_operation") or "").strip()
                    extract_id = str(data.get("extract_id") or "").strip()
                    cached_ext = None
                    if extract_id:
                        with ctx.ai_lock:
                            cached_ext = ctx.pending_chat_extractions.pop(extract_id, None)

                    if cached_ext is not None:
                        model_label = (chosen_text_prov or {}).get("model") or (chosen_text_prov or {}).get("name") or "AI"
                        web_note = " + ricerca Web" if allow_web_search else ""
                        ctx.set_chat_progress(req_id, f"Analisi del testo con {model_label}{web_note}...")
                        eff_question = (
                            f"{cached_ext['last_user_msg']}\n\nOperazione confermata sui risultati: {confirmed_text_op}"
                            if confirmed_text_op
                            else cached_ext["last_user_msg"]
                        )
                        if not cached_ext["use_fallback_rag"] and cached_ext["sql_res"] is not None:
                            ans_sys, ans_usr = build_sql_answer_prompts(
                                eff_question,
                                cached_ext["executed_sql"],
                                cached_ext["sql_res"],
                                current_film=cached_ext["current_film"],
                                tmdb_context=cached_ext["tmdb_ctx"],
                                web_search_enabled=allow_web_search,
                            )
                            ans_messages = list(messages[:-1]) + [{"role": "user", "content": ans_usr}]
                            result = call_with_fallback(
                                settings,
                                text_provider_id,
                                ans_messages,
                                system_prompt=ans_sys,
                                cancel_event=cancel_ev,
                                enable_web_search=allow_web_search,
                                role="text",
                                context_length=ctx_len,
                            )
                            result["sql_mode"] = "text_to_sql"
                            result["executed_sql"] = cached_ext["executed_sql"]
                            result["used_sql_model"] = cached_ext["used_sql_model"]
                            result["used_sql_provider"] = cached_ext["used_sql_provider"]
                            result["db_context_count"] = cached_ext["sql_res"]["row_count"]
                            result["db_context_summary"] = f"Text-to-SQL: {cached_ext['sql_res']['row_count']} righe estratte"
                            result["tmdb_context_count"] = len((cached_ext["tmdb_ctx"] or {}).get("items") or [])
                            self._send_json(result)
                            return

                        rag_ctx = cached_ext["rag_ctx"] or {"cards": [], "summary": ""}
                        sys_prompt = build_chat_system_prompt(
                            rag_ctx["cards"],
                            cached_ext["current_film"],
                            rag_context=rag_ctx,
                            tmdb_context=cached_ext["tmdb_ctx"],
                            web_search_enabled=allow_web_search,
                        )
                        ans_messages = list(messages[:-1]) + [{"role": "user", "content": eff_question}]
                        result = call_with_fallback(
                            settings,
                            text_provider_id,
                            ans_messages,
                            system_prompt=sys_prompt,
                            cancel_event=cancel_ev,
                            enable_web_search=allow_web_search,
                            role="text",
                            context_length=ctx_len,
                        )
                        result["sql_mode"] = "fallback_rag"
                        result["executed_sql"] = ""
                        result["db_context_count"] = cached_ext["total_cards"]
                        result["db_context_summary"] = rag_ctx.get("summary", "")
                        result["tmdb_context_count"] = len((cached_ext["tmdb_ctx"] or {}).get("items") or [])
                        self._send_json(result)
                        return

                    # Step 1: Text-to-SQL (read-only) with max 1 retry, then deterministic fallback
                    schema_text = get_schema_for_text_to_sql(ctx.db_path, compact=compact_schema)
                    sql_res: dict[str, Any] | None = None
                    executed_sql = ""
                    failed_sql = ""
                    sql_err = ""
                    used_sql_model = (chosen_sql_prov or {}).get("model", "")
                    used_sql_provider = (chosen_sql_prov or {}).get("name", "")

                    orig_q = str(data.get("original_question") or "").strip() or last_user_msg
                    det_res = (
                        _try_deterministic_superlative_query(ctx.db_path, orig_q)
                        or _try_deterministic_superlative_query(ctx.db_path, last_user_msg)
                    ) if use_mereghetti else None
                    if det_res is not None:
                        sql_res = det_res
                        executed_sql = det_res["sql"]
                        used_sql_model = "python-deterministico"

                    for attempt_idx in range(2 if (use_mereghetti and sql_res is None) else 0):
                        if cancel_ev.is_set():
                            self._send_json({"ok": False, "cancelled": True, "error": "Richiesta interrotta dall'utente."})
                            return
                        ctx.set_chat_progress(req_id, "Generazione query SQL con Modello SQL...")
                        sql_sys, sql_usr = build_text_to_sql_prompts(
                            last_user_msg,
                            schema_text,
                            current_film=current_film,
                            failed_sql=failed_sql,
                            error_feedback=sql_err,
                        )
                        gen_res = call_with_fallback(
                            settings,
                            sql_provider_id,
                            [{"role": "user", "content": sql_usr}],
                            system_prompt=sql_sys,
                            cancel_event=cancel_ev,
                            role="sql",
                            context_length=ctx_len,
                        )
                        if gen_res.get("cancelled"):
                            self._send_json(gen_res)
                            return
                        if not gen_res.get("ok"):
                            break
                        used_sql_model = gen_res.get("used_model") or used_sql_model
                        used_sql_provider = gen_res.get("used_provider_name") or used_sql_provider
                        candidate_sql = gen_res.get("text", "")
                        try:
                            ctx.set_chat_progress(req_id, "Esecuzione ricerca su mereghetti_full.db...")
                            sql_res = execute_readonly_sql(
                                ctx.db_path, candidate_sql, max_chars=max_sql_chars, review_chars=rev_chars
                            )
                            executed_sql = sql_res["sql"]
                            break
                        except Exception as exc:
                            failed_sql = candidate_sql
                            sql_err = str(exc)
                            sql_res = None

                    if cancel_ev.is_set():
                        self._send_json({"ok": False, "cancelled": True, "error": "Richiesta interrotta dall'utente."})
                        return

                    # Use deterministic Python/FTS5 pipeline as fallback if Text-to-SQL failed, returned 0 rows,
                    # or missed LENGTH(recensione) on a review-length question
                    asks_rev_len = bool(
                        re.search(r"\brecension[ei]\s+pi[uù]\s+(?:lung|cort)", last_user_msg, re.IGNORECASE)
                    )
                    bad_len_sql = asks_rev_len and ("length(recensione)" not in executed_sql.lower())
                    use_fallback_rag = use_mereghetti and (sql_res is None or sql_res.get("row_count", 0) == 0 or bad_len_sql)
                    if not use_mereghetti and sql_res is None:
                        sql_res = {"sql": "", "rows": [], "row_count": 0}
                    if use_fallback_rag:
                        ctx.set_chat_progress(req_id, "Ricerca schede pertinenti nel database locale...")
                        rag_ctx = retrieve_ai_rag_context(
                            ctx.db_path, last_user_msg, limit=ctx_limit, review_chars=rev_chars
                        )
                        if sql_res is not None and rag_ctx["total_cards"] == 0:
                            # Both found 0 rows; keep valid Text-to-SQL result
                            use_fallback_rag = False

                    model_label = (chosen_text_prov or {}).get("model") or (chosen_text_prov or {}).get("name") or "AI"
                    web_note = " + ricerca Web" if allow_web_search else ""

                    if not use_mereghetti:
                        if use_tmdb and settings.get("tmdb_api_key", "").strip():
                            ctx.set_chat_progress(req_id, "Ricerca su TMDB...")
                        tmdb_ctx = (
                            gather_tmdb_context_for_ai(
                                orig_q,
                                settings.get("tmdb_api_key", ""),
                                tmdb_film=tmdb_film,
                                active_source="tmdb",
                                local_found_count=0,
                            )
                            if use_tmdb
                            else {"items": []}
                        )
                        if use_tmdb and not (tmdb_ctx.get("items") or []) and not tmdb_ctx.get("note"):
                            tmdb_ctx["note"] = (
                                "TMDB interrogato ma ha restituito 0 risultati (l'API TMDB cerca per titolo/persona/genere, non supporta statistiche globali su tutto il catalogo)."
                            )
                        cerca_web_se_manca = bool(data.get("cerca_web_se_manca", False))
                        eff_web = allow_web_search
                        web_results: list[dict[str, str]] = []
                        prov_engine = (chosen_text_prov or {}).get("engine", "")
                        prov_ep = (chosen_text_prov or {}).get("endpoint", "")
                        has_native_web = prov_engine == "gemini" or (prov_engine == "openai_compat" and "api.openai.com" in prov_ep)
                        if eff_web and not has_native_web:
                            ctx.set_chat_progress(req_id, "Ricerca sul Web in corso...")
                            web_results = search_web_for_ai(orig_q)
                        ctx.set_chat_progress(req_id, f"Fase 3: Sintesi finale con {model_label}{web_note}...")
                        sys_prompt = build_chat_system_prompt(
                            [],
                            current_film,
                            rag_context=None,
                            tmdb_context=tmdb_ctx,
                            web_search_enabled=eff_web,
                            web_results=web_results,
                        )
                        sys_prompt += (
                            "\n- NOTA: Questo dato non è presente o non è stato estratto da mereghetti_full.db. "
                            "Se la relativa API esterna non è stata interrogata o non ha restituito il dato, "
                            "dichiara chiaramente che non è presente in mereghetti_full.db (e se fornisci una stima, specifica 'Stima da conoscenza generale del modello')."
                        )
                        result = call_with_fallback(
                            settings,
                            text_provider_id,
                            messages,
                            system_prompt=sys_prompt,
                            cancel_event=cancel_ev,
                            enable_web_search=eff_web,
                            role="text",
                            context_length=ctx_len,
                        )
                        if result.get("text"):
                            result["text"] = sanitize_ai_answer_text(result["text"])
                        if web_results and not result.get("web_sources"):
                            result["web_sources"] = [{"title": w["title"], "url": w["url"]} for w in web_results]
                        result["sql_mode"] = "external_only"
                        result["executed_sql"] = ""
                        result["used_sql_model"] = ""
                        result["db_context_count"] = 0
                        has_ext_data = bool((tmdb_ctx.get("items") or []) or web_results)
                        active_ext = [s for s in (["TMDB"] if (use_tmdb and (tmdb_ctx.get("items") or [])) else []) + (["Web"] if web_results else [])]
                        result["db_context_summary"] = (
                            ("Sorgenti: " + ", ".join(active_ext))
                            if has_ext_data
                            else "Risposta generale del modello (nessun dato estratto da mereghetti_full.db)"
                        )
                        result["tmdb_context_count"] = len(tmdb_ctx.get("items") or [])
                        self._send_json(result)
                        return

                    if not use_fallback_rag and sql_res is not None:
                        if use_tmdb and settings.get("tmdb_api_key", "").strip():
                            ctx.set_chat_progress(req_id, "Controllo dati su TMDB...")
                        tmdb_ctx = (
                            gather_tmdb_context_for_ai(
                                last_user_msg,
                                settings.get("tmdb_api_key", ""),
                                tmdb_film=tmdb_film,
                                active_source="tmdb" if use_tmdb else active_source,
                                local_found_count=sql_res.get("row_count", 0) + (1 if current_film else 0),
                            )
                            if use_tmdb
                            else {"items": []}
                        )
                        orig_q = str(data.get("original_question") or "").strip() or last_user_msg
                        richiede_calcolo = bool(data.get("richiede_calcolo", False))
                        cerca_web_se_manca = bool(data.get("cerca_web_se_manca", False))
                        computed_metrics = _compute_numeric_metrics(sql_res.get("rows", [])) if richiede_calcolo else {}
                        eff_web = allow_web_search
                        web_results_sql: list[dict[str, str]] = []
                        prov_engine = (chosen_text_prov or {}).get("engine", "")
                        prov_ep = (chosen_text_prov or {}).get("endpoint", "")
                        has_native_web = prov_engine == "gemini" or (prov_engine == "openai_compat" and "api.openai.com" in prov_ep)
                        if eff_web and not has_native_web:
                            ctx.set_chat_progress(req_id, "Ricerca sul Web in corso...")
                            web_results_sql = search_web_for_ai(orig_q)
                        ctx.set_chat_progress(req_id, f"Fase 3: Sintesi finale con {model_label}{web_note}...")
                        ans_sys, ans_usr = build_sql_answer_prompts(
                            orig_q,
                            executed_sql,
                            sql_res,
                            current_film=current_film,
                            tmdb_context=tmdb_ctx,
                            web_search_enabled=eff_web,
                            computed_metrics=computed_metrics,
                            cerca_web_se_manca=cerca_web_se_manca,
                            web_results=web_results_sql,
                        )
                        ans_messages = list(messages[:-1]) + [{"role": "user", "content": ans_usr}]
                        result = call_with_fallback(
                            settings,
                            text_provider_id,
                            ans_messages,
                            system_prompt=ans_sys,
                            cancel_event=cancel_ev,
                            enable_web_search=eff_web,
                            role="text",
                            context_length=ctx_len,
                        )
                        if result.get("text"):
                            result["text"] = sanitize_ai_answer_text(result["text"])
                        if web_results_sql and not result.get("web_sources"):
                            result["web_sources"] = [{"title": w["title"], "url": w["url"]} for w in web_results_sql]
                        result["sql_mode"] = "text_to_sql"
                        result["executed_sql"] = executed_sql
                        result["used_sql_model"] = used_sql_model
                        result["used_sql_provider"] = used_sql_provider
                        result["db_context_count"] = sql_res["row_count"]
                        result["db_context_summary"] = (
                            f"Text-to-SQL: {sql_res['row_count']} righe estratte"
                            if sql_res["row_count"] > 0
                            else "Risposta generale del modello (nessun dato estratto da mereghetti_full.db)"
                        )
                        result["tmdb_context_count"] = len(tmdb_ctx.get("items") or [])
                        self._send_json(result)
                        return

                    # Deterministic RAG fallback
                    db_matches = rag_ctx["cards"]
                    matched_ids = {m.get("id") for m in db_matches} | {c.get("id") for c in rag_ctx.get("compact_list", [])}
                    base_count = rag_ctx.get("total_cards", len(db_matches))
                    total_cards = base_count + (1 if current_film and current_film.get("id") not in matched_ids else 0)
                    if settings.get("tmdb_api_key", "").strip() or active_source == "tmdb":
                        ctx.set_chat_progress(req_id, "Controllo dati su TMDB...")
                    tmdb_ctx = gather_tmdb_context_for_ai(
                        last_user_msg,
                        settings.get("tmdb_api_key", ""),
                        tmdb_film=tmdb_film,
                        active_source=active_source,
                        local_found_count=total_cards,
                    )
                    ctx.set_chat_progress(req_id, f"Fase 3: Sintesi finale con {model_label}{web_note}...")
                    sys_prompt = build_chat_system_prompt(
                        db_matches,
                        current_film,
                        rag_context=rag_ctx,
                        tmdb_context=tmdb_ctx,
                        web_search_enabled=allow_web_search,
                    )
                    result = call_with_fallback(
                        settings,
                        text_provider_id,
                        messages,
                        system_prompt=sys_prompt,
                        cancel_event=cancel_ev,
                        enable_web_search=allow_web_search,
                        role="text",
                        context_length=ctx_len,
                    )
                    if result.get("text"):
                        result["text"] = sanitize_ai_answer_text(result["text"])
                    result["sql_mode"] = "fallback_rag"
                    result["executed_sql"] = ""
                    result["db_context_count"] = total_cards
                    result["db_context_summary"] = (
                        rag_ctx.get("summary", "")
                        if total_cards > 0
                        else "Risposta generale del modello (nessun dato estratto da mereghetti_full.db)"
                    )
                    result["tmdb_context_count"] = len(tmdb_ctx.get("items") or [])
                    self._send_json(result)
                finally:
                    ctx.finish_ai_request(req_id)
                return

            if path == "/api/ai/verify-sources":
                settings = load_settings(ctx.settings_path)
                film = data.get("film") or {}
                res = gather_online_sources_for_ai(
                    film,
                    omdb_key=settings.get("omdb_api_key", ""),
                    tmdb_key=settings.get("tmdb_api_key", ""),
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/ai/verify-propose":
                settings = load_settings(ctx.settings_path)
                provider_id = data.get("provider_id")
                film = data.get("film") or {}
                collected = data.get("collected") or {}
                check_ocr = bool(data.get("check_ocr_typos", False))
                req_id = str(data.get("request_id") or f"verify-{threading.get_ident()}")
                cancel_ev = ctx.register_ai_request(req_id)
                try:
                    sys_prompt, user_prompt = build_verify_prompt(film, collected, check_ocr_typos=check_ocr)
                    ai_res = call_with_fallback(
                        settings,
                        provider_id,
                        [{"role": "user", "content": user_prompt}],
                        system_prompt=sys_prompt,
                        cancel_event=cancel_ev,
                    )
                    if not ai_res.get("ok"):
                        self._send_json(ai_res)
                        return
                    parsed = parse_and_sanitize_ai_proposals(ai_res["text"], film, check_ocr_typos=check_ocr)
                    self._send_json({**ai_res, **parsed})
                finally:
                    ctx.finish_ai_request(req_id)
                return

            self._send_json({"error": "Endpoint non trovato"}, 404)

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
    parser = argparse.ArgumentParser(description="dizionario_2011 desktop app")
    parser.add_argument("--headless", action="store_true", help="Avvia solo server locale senza finestra")
    parser.add_argument("--port", type=int, default=0, help="Porta locale")
    args = parser.parse_args()

    server, port = start_server(port=args.port)
    url = f"http://127.0.0.1:{port}"

    if args.headless:
        print(f"dizionario_2011 attivo su {url}")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            server.shutdown()
        return

    import webview

    win = webview.create_window(
        "Il Mestolo 2011",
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

"""Desktop entry point and local HTTP API bridge for dizionario_2011."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from app import __version__
from app.ai.discovery import discover_local_models, find_new_local_models
from app.ai.prompts import (
    build_chat_system_prompt,
    build_verify_prompt,
    parse_and_sanitize_ai_proposals,
)
from app.ai.providers import call_with_fallback
from app.config import configure_ssl_environment, get_resource_root, load_settings, save_settings
from app.db import (
    ensure_local_db,
    get_film_by_id,
    mark_film_verified,
    retrieve_ai_rag_context,
    search_films,
    update_film,
)
from app.updater import (
    check_for_updates,
    download_and_verify_update,
    launch_installer_and_exit,
    uninstall_app,
)
from app.wiki import gather_online_sources_for_ai, verify_film_wikipedia

UI_DIR = Path(__file__).resolve().parent / "ui"


def _get_ui_dir() -> Path:
    if UI_DIR.is_dir():
        return UI_DIR
    return get_resource_root() / "app" / "ui"


class AppContext:
    """Shared runtime state for the local desktop server."""

    def __init__(self, db_path: Path, settings_path: Path | None = None) -> None:
        self.db_path = db_path
        self.settings_path = settings_path
        self.active_ai_requests: dict[str, threading.Event] = {}
        self.ai_lock = threading.Lock()

    def register_ai_request(self, request_id: str) -> threading.Event:
        ev = threading.Event()
        with self.ai_lock:
            self.active_ai_requests[request_id] = ev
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

            if path in ("/", "/index.html", "/styles.css", "/app.js"):
                filename = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
                file_path = _get_ui_dir() / filename
                if not file_path.is_file():
                    self._send_json({"error": f"File UI non trovato: {filename}"}, 404)
                    return
                mime, _ = mimetypes.guess_type(str(file_path))
                self._send_bytes(file_path.read_bytes(), f"{mime or 'text/plain'}; charset=utf-8")
                return

            if path == "/api/startup":
                settings = load_settings(ctx.settings_path)
                discovered = discover_local_models()
                new_models = find_new_local_models(discovered, settings) if settings.get("wizard_completed") else []
                self._send_json(
                    {
                        "app_version": __version__,
                        "wizard_completed": bool(settings.get("wizard_completed")),
                        "settings": settings,
                        "discovered_local_models": discovered,
                        "new_local_models": new_models,
                    }
                )
                return

            if path == "/api/app-update/check":
                self._send_json(check_for_updates())
                return

            if path == "/api/app-update/install":
                try:
                    installer_path = download_and_verify_update(
                        str(data.get("download_url") or ""),
                        str(data.get("sha256") or ""),
                    )
                    self._send_json({"ok": True, "installing": True})
                    threading.Timer(0.3, launch_installer_and_exit, args=(installer_path,)).start()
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

            if path == "/api/settings":
                self._send_json({"settings": load_settings(ctx.settings_path)})
                return

            if path == "/api/ai/discover":
                settings = load_settings(ctx.settings_path)
                discovered = discover_local_models()
                new_models = find_new_local_models(discovered, settings)
                self._send_json({"discovered": discovered, "new_models": new_models})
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

            self._send_json({"error": "Endpoint non trovato"}, 404)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            try:
                data = self._read_json_body()
            except Exception as exc:
                self._send_json({"ok": False, "error": f"JSON non valido: {exc}"}, 400)
                return

            if path == "/api/app-update/install":
                try:
                    installer_path = download_and_verify_update(
                        str(data.get("download_url") or ""),
                        str(data.get("sha256") or ""),
                    )
                    self._send_json({"ok": True, "installing": True})
                    threading.Timer(0.3, launch_installer_and_exit, args=(installer_path,)).start()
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

            if path == "/api/ai/chat":
                settings = load_settings(ctx.settings_path)
                provider_id = data.get("provider_id")
                messages = data.get("messages") or []
                film_id = data.get("film_id")
                req_id = str(data.get("request_id") or f"chat-{threading.get_ident()}")
                cancel_ev = ctx.register_ai_request(req_id)
                try:
                    chosen_prov = next(
                        (p for p in settings.get("providers", []) if p.get("id") == provider_id),
                        None,
                    )
                    is_local = (chosen_prov or {}).get("kind") == "local"
                    ctx_limit = 10 if is_local else 20
                    rev_chars = 450 if is_local else 650

                    current_film = get_film_by_id(ctx.db_path, int(film_id)) if film_id else None
                    last_user_msg = ""
                    for m in reversed(messages):
                        if m.get("role") == "user":
                            last_user_msg = str(m.get("content") or "")
                            break
                    rag_ctx = retrieve_ai_rag_context(
                        ctx.db_path, last_user_msg, limit=ctx_limit, review_chars=rev_chars
                    )
                    db_matches = rag_ctx["cards"]
                    sys_prompt = build_chat_system_prompt(db_matches, current_film, rag_context=rag_ctx)
                    result = call_with_fallback(
                        settings, provider_id, messages, system_prompt=sys_prompt, cancel_event=cancel_ev
                    )
                    matched_ids = {m.get("id") for m in db_matches}
                    total_cards = len(db_matches) + (1 if current_film and current_film.get("id") not in matched_ids else 0)
                    result["db_context_count"] = total_cards
                    result["db_context_summary"] = rag_ctx.get("summary", "")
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

    webview.create_window("Mereghetti 2011", url, width=1160, height=820, min_size=(860, 620))
    webview.start()
    server.shutdown()


if __name__ == "__main__":
    main()

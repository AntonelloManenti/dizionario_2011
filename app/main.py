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
    find_engine_binary,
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
    sanitize_rewritten_question,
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
from app.config import DEFAULT_SETTINGS, configure_ssl_environment, get_resource_root, load_settings, save_settings
from app.tmdb import gather_tmdb_context_for_ai, get_tmdb_genres, get_tmdb_movie_detail, search_tmdb
from app.omdb import get_omdb_quota_status, is_omdb_rate_limited, search_omdb
from app.unified_search import (
    classify_match,
    is_network_online,
    run_web_search_cached,
    search_all_sources,
    search_wikipedia_entries,
    suggest_typo_corrections,
)
from app.exporter import generate_export_bytes
from app.imdb_datasets import (
    IMDB_ATTRIBUTION,
    ImdbSyncCancelledError,
    enrich_films_with_imdb,
    filter_and_sort_by_imdb,
    get_imdb_status,
    search_imdb_titles,
    sync_imdb_datasets,
)
from app.streaming import (
    check_streaming_source,
    find_film_on_streaming,
    normalize_streaming_sources,
    upsert_streaming_source,
)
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
    cleanup_legacy_installations,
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


def _collect_allowlisted_external_context(
    query: str,
    settings: dict[str, Any],
    *,
    use_wiki: bool,
    use_tmdb: bool,
    use_omdb: bool,
    use_web: bool,
    has_native_web: bool,
    is_local: bool,
    tmdb_film: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically gather context only from explicitly allow-listed external sources."""
    from concurrent.futures import ThreadPoolExecutor

    q = str(query or "").strip()
    wiki_limit = 750 if is_local else 1000
    block_limit = 650 if is_local else 1400
    max_items = 2 if is_local else 3

    wiki_items: list[dict[str, Any]] = []
    tmdb_items: list[dict[str, Any]] = []
    omdb_items: list[dict[str, Any]] = []
    web_results: list[dict[str, str]] = []
    errors: dict[str, str] = {}

    def _run_wiki() -> None:
        if not use_wiki or not q:
            return
        res = search_wikipedia_entries(q, limit=max_items)
        if res.get("error"):
            errors["wikipedia"] = str(res["error"])
        wiki_items.extend(res.get("items") or [])

    def _run_tmdb() -> None:
        if not use_tmdb:
            return
        if tmdb_film:
            tmdb_items.append(tmdb_film)
            return
        if not q:
            return
        res = search_tmdb(q, str(settings.get("tmdb_api_key") or "").strip())
        if res.get("error"):
            errors["tmdb"] = str(res["error"])
            return
        for g in (res.get("groups") or []):
            for it in (g.get("items") or []):
                tmdb_items.append(it)
                if len(tmdb_items) >= max_items:
                    return

    def _run_omdb() -> None:
        if not use_omdb or not q:
            return
        res = search_omdb(q, str(settings.get("omdb_api_key") or "").strip())
        if res.get("error"):
            errors["omdb"] = str(res["error"])
            return
        for g in (res.get("groups") or []):
            for it in (g.get("items") or []):
                omdb_items.append(it)
                if len(omdb_items) >= max_items:
                    return

    def _run_web() -> None:
        if not use_web or has_native_web or not q:
            return
        try:
            web_results.extend(search_web_for_ai(q, max_results=3))
        except Exception as exc:
            errors["web"] = str(exc)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [
            pool.submit(_run_wiki),
            pool.submit(_run_tmdb),
            pool.submit(_run_omdb),
            pool.submit(_run_web),
        ]
        for fut in futs:
            fut.result()

    blocks: list[str] = []
    if use_wiki:
        if wiki_items:
            parts = []
            for it in wiki_items[:max_items]:
                title = str(it.get("titolo_it") or "")
                extract = str(it.get("extract") or "")[:wiki_limit]
                parts.append(f"- {title}: {extract}")
            blocks.append("[Wikipedia]\n" + "\n".join(parts)[:wiki_limit + 120])
        else:
            blocks.append("[Wikipedia]\nNessun risultato trovato su Wikipedia.")

    if use_tmdb:
        if tmdb_items:
            parts = []
            for it in tmdb_items[:max_items]:
                t_str = f"{it.get('titolo_it', '')} ({it.get('anno') or 'n.d.'})"
                if it.get("regista"):
                    t_str += f" — Regia: {it['regista']}"
                if it.get("tmdb_vote") is not None:
                    t_str += f" — Voto TMDB: {it['tmdb_vote']}/10"
                ov = str(it.get("recensione") or "")[:240 if is_local else 400]
                if ov:
                    t_str += f" — Sinossi: {ov}"
                parts.append("- " + t_str)
            blocks.append("[TMDB]\n" + "\n".join(parts)[:block_limit])
        else:
            blocks.append("[TMDB]\nNessun risultato trovato su TMDB.")

    if use_omdb:
        if omdb_items:
            parts = []
            for it in omdb_items[:max_items]:
                o_str = f"{it.get('titolo_it', '')} ({it.get('anno') or 'n.d.'})"
                if it.get("regista"):
                    o_str += f" — Regia: {it['regista']}"
                scores = []
                if it.get("imdb_rating"):
                    scores.append(f"IMDb {it['imdb_rating']}/10")
                if it.get("rotten_tomatoes"):
                    scores.append(f"RT {it['rotten_tomatoes']}")
                if it.get("metacritic"):
                    scores.append(f"Metacritic {it['metacritic']}")
                if scores:
                    o_str += f" — Valutazioni: {', '.join(scores)}"
                plot = str(it.get("recensione") or "")[:200 if is_local else 350]
                if plot:
                    o_str += f" — Sinossi: {plot}"
                parts.append("- " + o_str)
            blocks.append("[OMDb]\n" + "\n".join(parts)[:block_limit])
        else:
            blocks.append("[OMDb]\nNessun risultato trovato su OMDb.")

    if use_web and not has_native_web:
        if web_results:
            parts = [f"- {w.get('title', '')}: {str(w.get('snippet') or '')[:180]}" for w in web_results[:3]]
            blocks.append("[Web]\n" + "\n".join(parts)[:block_limit])
        else:
            blocks.append("[Web]\nNessun risultato Web trovato.")

    return {
        "wiki_items": wiki_items,
        "tmdb_items": tmdb_items,
        "omdb_items": omdb_items,
        "web_results": web_results,
        "errors": errors,
        "labeled_text": "\n\n".join(blocks),
    }


def _check_dubious_local_match(
    local_rows: list[dict[str, Any]],
    ext_ctx: dict[str, Any],
) -> bool:
    """Return True if any external match against the first local DB record is dubious."""
    if not local_rows:
        return False
    local_ref = local_rows[0]
    if not isinstance(local_ref, dict) or not local_ref.get("titolo_it"):
        return False
    for it in (ext_ctx.get("tmdb_items") or []) + (ext_ctx.get("omdb_items") or []) + (ext_ctx.get("wiki_items") or []):
        st, _ = classify_match(local_ref, it)
        if st == "dubious":
            return True
    return False


def _format_film_context_block(film_ctx: dict[str, Any], *, is_local: bool) -> str:
    """Format a compact, token-budgeted single-card context block for contextual AI chat."""
    max_rev = 420 if is_local else 900
    max_total = 2400 if is_local else 6000
    lines: list[str] = []
    title = str(film_ctx.get("titolo_it") or "(Senza titolo)").strip()
    orig = str(film_ctx.get("titolo_orig") or "").strip()
    anno = str(film_ctx.get("anno") or "").strip()
    head = f"Titolo: {title}" + (f" ({orig})" if orig and orig.lower() != title.lower() else "") + (f" [{anno}]" if anno else "")
    lines.append(head)
    if film_ctx.get("regista"):
        lines.append(f"Regia: {film_ctx['regista']}")
    if film_ctx.get("cast"):
        lines.append(f"Cast: {str(film_ctx['cast'])[:240]}")
    meta_bits = []
    if film_ctx.get("paese"):
        meta_bits.append(f"Paese: {film_ctx['paese']}")
    if film_ctx.get("durata_min"):
        meta_bits.append(f"Durata: {film_ctx['durata_min']}'")
    if film_ctx.get("colore"):
        meta_bits.append(f"Colore: {film_ctx['colore']}")
    if meta_bits:
        lines.append(" | ".join(meta_bits))
    if film_ctx.get("dubious_alert"):
        lines.append(f"AVVISO MATCH DUBBIO: {film_ctx['dubious_alert']}")
    disc = film_ctx.get("discrepancies")
    if isinstance(disc, dict) and disc:
        d_parts = []
        for k, entries in disc.items():
            vals = " / ".join(f"{e.get('value', '')} [{e.get('label', e.get('source', ''))}]" for e in (entries or []))
            if vals:
                d_parts.append(f"{k}: {vals}")
        if d_parts:
            lines.append("Discrepanze: " + " ; ".join(d_parts))
    ratings = film_ctx.get("ratings")
    if isinstance(ratings, list) and ratings:
        r_str = " | ".join(f"[{r.get('label', r.get('source', ''))}] {r.get('display', '')}" for r in ratings if r.get("display"))
        if r_str:
            lines.append(f"Voti: {r_str}")
    elif film_ctx.get("stelle") not in (None, ""):
        lines.append(f"Voto Mereghetti: {film_ctx['stelle']}/4")
    elif film_ctx.get("tmdb_vote") not in (None, ""):
        lines.append(f"Voto esterno: {film_ctx['tmdb_vote']}/10")
    reviews = film_ctx.get("reviews")
    if isinstance(reviews, list) and reviews:
        for rev in reviews:
            lbl = str(rev.get("badge") or rev.get("label") or rev.get("source") or "").strip()
            txt = str(rev.get("text") or "").strip()[:max_rev]
            if txt:
                lines.append(f"[{lbl}] {txt}")
    else:
        txt = str(film_ctx.get("recensione") or film_ctx.get("extract") or "").strip()[:max_rev]
        if txt:
            src_lbl = str(film_ctx.get("source") or "scheda").capitalize()
            lines.append(f"[{src_lbl}] {txt}")
    return "\n".join(lines)[:max_total]


_IT_STOPWORDS = {
    "primo", "prima", "ultimo", "ultima", "film", "fatto", "fatti", "quale", "quali",
    "bello", "bella", "miglior", "migliore", "quanti", "quante", "anni", "distanza",
    "tra", "con", "del", "della", "dei", "degli", "delle", "sul", "sulla", "per",
    "che", "come", "dove", "quando", "sono", "stato", "stata", "regista", "attore",
    "attrice", "parlami", "dimmi", "trova", "cerca", "recensione", "voto", "voti",
    "storia", "trama", "lista", "tutti", "tutte", "uno", "una", "due", "tre", "piu",
    "meno", "anno", "durata", "paese", "colore", "meglio", "peggio", "suo", "sua",
    "loro", "questo", "questa", "quello", "quella", "filmografia", "laltro", "altro",
}


def _filter_relevant_web_results(web_items: list[dict[str, Any]], question: str) -> list[dict[str, Any]]:
    """Keep only web results that share meaningful query keywords/years (drops e.g. unrelated biographies)."""
    if not web_items:
        return []
    q_low = str(question or "").lower()
    years = re.findall(r"\b(?:19|20)\d{2}\b", q_low)
    noise = {"film", "migliori", "miglior", "elenca", "primi", "quali", "cinema", "paese", "produzione", "ordinati", "valutazione", "decrescente"}
    keywords = [w for w in re.findall(r"[a-zà-ÿ]{4,}", q_low) if w not in _IT_STOPWORDS and w not in noise]
    kept: list[dict[str, Any]] = []
    for w in web_items:
        blob = f"{w.get('title') or ''} {w.get('snippet') or ''}".lower()
        year_ok = (not years) or any(y in blob for y in years)
        kw_ok = (not keywords) or any(k[:4] in blob for k in keywords)
        if year_ok and kw_ok:
            kept.append(w)
    return kept


def _has_relevant_external_hits(ext_ctx: dict[str, Any], question: str) -> bool:
    """Return True if at least one external source returned a hit relevant to the query."""
    if ext_ctx.get("tmdb_items") or ext_ctx.get("omdb_items") or ext_ctx.get("wiki_items"):
        return True
    return bool(_filter_relevant_web_results(ext_ctx.get("web_results") or [], question))


def _find_question_disambiguation(db_path: Path, question: str) -> tuple[str, list[str]] | None:
    """Fast deterministic typo check on entity/title bigrams inside a chat question."""
    words = [w for w in re.findall(r"[A-Za-zÀ-ÿ0-9']+", question or "") if len(w) >= 3]
    # Check bigrams first (e.g. "clint estwood" -> "Clint Eastwood")
    candidates: list[str] = []
    for i in range(len(words) - 1):
        w1, w2 = words[i].lower(), words[i + 1].lower()
        if w1 in _IT_STOPWORDS and w2 in _IT_STOPWORDS:
            continue
        if w1 in _IT_STOPWORDS or w2 in _IT_STOPWORDS:
            continue
        candidates.append(f"{words[i]} {words[i + 1]}")
    # Also check single long non-stopword tokens
    for w in words:
        if w.lower() not in _IT_STOPWORDS and len(w) >= 5:
            candidates.append(w)

    for cand in candidates:
        sug = suggest_typo_corrections(db_path, cand, max_suggestions=3, min_ratio=0.78)
        if sug:
            return cand, sug
    return None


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


def _compute_ai_availability(
    settings: dict[str, Any],
    discovered_local_models: list[dict[str, Any]] | None = None,
    *,
    online: bool | None = None,
) -> dict[str, Any]:
    """Return combined offline + AI availability state for startup and chat guards."""
    is_online = is_network_online() if online is None else bool(online)
    providers = settings.get("providers") or []
    has_local = any(p.get("kind") == "local" and p.get("enabled", True) for p in providers) or bool(discovered_local_models)
    has_cloud = any(p.get("kind") != "local" and p.get("enabled", True) and str(p.get("api_key") or "").strip() for p in providers)
    if not is_online and not has_local:
        return {
            "offline": True,
            "ai_available": False,
            "ai_unavailable_reason": "offline_no_local_models",
            "has_local_models": False,
        }
    return {
        "offline": not is_online,
        "ai_available": bool(has_local or (is_online and has_cloud)),
        "ai_unavailable_reason": "" if (has_local or (is_online and has_cloud)) else "no_providers",
        "has_local_models": has_local,
    }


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
                ai_avail = _compute_ai_availability(settings, discovered)
                self._send_json(
                    {
                        "app_version": __version__,
                        "wizard_completed": bool(settings.get("wizard_completed")),
                        "settings": settings,
                        "omdb_quota": get_omdb_quota_status(),
                        "imdb_status": get_imdb_status(),
                        **ai_avail,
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

            if path == "/api/tmdb/search":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                q = flat.get("q", "")
                settings = load_settings(ctx.settings_path)
                res, web_items, web_st = _run_with_parallel_web(
                    lambda: search_tmdb(q, settings.get("tmdb_api_key", ""), filters=flat),
                    q,
                    settings,
                )
                for g in (res.get("groups") or []):
                    g["items"] = enrich_films_with_imdb(g.get("items") or [])
                res["web_results"] = web_items
                res["web_status"] = web_st
                status = 400 if res.get("missing_key") else (502 if res.get("error") else 200)
                self._send_json(res, status)
                return

            if path == "/api/omdb/search":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                q = flat.get("q", "")
                settings = load_settings(ctx.settings_path)
                res, web_items, web_st = _run_with_parallel_web(
                    lambda: search_omdb(q, settings.get("omdb_api_key", ""), filters=flat),
                    q,
                    settings,
                )
                for g in (res.get("groups") or []):
                    g["items"] = enrich_films_with_imdb(g.get("items") or [])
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

            if path == "/api/unified-search":
                qs = urllib.parse.parse_qs(parsed.query)
                flat = {k: v[0] for k, v in qs.items() if v}
                q = flat.get("q", "")
                imdb_min_raw = flat.get("imdb_min", "").strip()
                imdb_min = float(imdb_min_raw) if imdb_min_raw else None
                imdb_sort = flat.get("imdb_sort", "").strip()
                settings = load_settings(ctx.settings_path)
                try:
                    res = search_all_sources(ctx.db_path, q, flat, settings)
                    items = enrich_films_with_imdb(res.get("items") or [])
                    if imdb_min is not None or imdb_sort:
                        items = filter_and_sort_by_imdb(items, imdb_min=imdb_min, sort_by=imdb_sort)
                    res["items"] = items
                    self._send_json(res, 200)
                except Exception as exc:
                    self._send_json({"items": [], "sources_status": {}, "error": str(exc)}, 500)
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
                merged = json.loads(json.dumps(DEFAULT_SETTINGS))
                if isinstance(data, dict):
                    merged.update(data)
                saved = save_settings(merged, ctx.settings_path)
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
                has_space, free_gb = check_free_disk_space(1.2)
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
                        try:
                            cur_settings = load_settings(ctx.settings_path)
                            cur_settings["imdb_last_updated"] = str(res.get("last_updated") or "")
                            cur_settings["imdb_stale_dismissed_until"] = ""
                            save_settings(cur_settings, ctx.settings_path)
                        except Exception:
                            pass
                        msg = f"IMDb Datasets aggiornato: {int(res.get('count') or 0):,} film indicizzati.".replace(",", ".")
                        ctx.set_install_progress(job_id, msg, 100, done=True, ok=True)
                    except ImdbSyncCancelledError as exc:
                        ctx.set_install_progress(job_id, str(exc), None, done=True, ok=False, error=str(exc), cancelled=True)
                    except Exception as exc:
                        ctx.set_install_progress(job_id, str(exc), None, done=True, ok=False, error=str(exc))
                    finally:
                        ctx.finish_install_job(job_id)

                threading.Thread(target=_run_imdb_sync, daemon=True).start()
                self._send_json({"ok": True, "started": True, "job_id": job_id, "attribution": IMDB_ATTRIBUTION})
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
                if mode == "lmstudio":
                    import subprocess
                    import sys as _sys

                    if not model_tag:
                        self._send_json({"ok": False, "error": "Identificativo modello LM Studio mancante."}, 400)
                        return
                    lms_bin = find_engine_binary("lmstudio")
                    if not lms_bin:
                        self._send_json(
                            {"ok": False, "error": "CLI 'lms' di LM Studio non trovata. Installa/abilita la CLI di LM Studio oppure usa Ollama."},
                            400,
                        )
                        return
                    creationflags = subprocess.CREATE_NO_WINDOW if _sys.platform == "win32" else 0
                    if job_id:
                        cancel_ev = ctx.register_install_job(job_id)
                        ctx.set_install_progress(job_id, f"Avvio download LM Studio ({model_tag})...", None)

                        def _run_lmstudio_get() -> None:
                            proc = None
                            try:
                                proc = subprocess.Popen(
                                    [lms_bin, "get", model_tag],
                                    stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT,
                                    text=True,
                                    errors="replace",
                                    creationflags=creationflags,
                                )
                                last_line = ""
                                while proc.poll() is None:
                                    if cancel_ev.is_set():
                                        proc.terminate()
                                        try:
                                            proc.wait(timeout=3.0)
                                        except subprocess.TimeoutExpired:
                                            proc.kill()
                                        msg = "Download LM Studio interrotto dall'utente."
                                        ctx.set_install_progress(job_id, msg, None, done=True, ok=False, error=msg, cancelled=True)
                                        return
                                    if proc.stdout:
                                        line = proc.stdout.readline().strip()
                                        if line:
                                            last_line = line
                                            ctx.set_install_progress(job_id, f"{model_tag}: {line[:120]}", None)
                                rest = proc.stdout.read().strip() if proc.stdout else ""
                                if rest:
                                    last_line = rest.splitlines()[-1].strip()
                                if proc.returncode == 0:
                                    ctx.set_install_progress(job_id, f"{model_tag} installato in LM Studio!", 100, done=True, ok=True)
                                else:
                                    err = last_line[:240] or f"Errore lms get (codice {proc.returncode})"
                                    ctx.set_install_progress(job_id, err, None, done=True, ok=False, error=err)
                            except Exception as exc:
                                ctx.set_install_progress(job_id, str(exc), None, done=True, ok=False, error=str(exc))
                            finally:
                                ctx.finish_install_job(job_id)

                        threading.Thread(target=_run_lmstudio_get, daemon=True).start()
                        self._send_json({"ok": True, "started": True, "job_id": job_id})
                        return
                    try:
                        proc = subprocess.run(
                            [lms_bin, "get", model_tag],
                            capture_output=True,
                            text=True,
                            timeout=600,
                            creationflags=creationflags,
                        )
                        if proc.returncode == 0:
                            self._send_json({"ok": True, "model": model_tag})
                        else:
                            err = (proc.stderr or proc.stdout or f"Errore lms get ({proc.returncode})").strip()[:240]
                            self._send_json({"ok": False, "error": err}, 502)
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
                    ai_avail = _compute_ai_availability(settings)
                    if not ai_avail["ai_available"] and ai_avail["ai_unavailable_reason"] == "offline_no_local_models":
                        self._send_json({
                            "ok": False,
                            "offline": True,
                            "ai_available": False,
                            "ai_unavailable_reason": "offline_no_local_models",
                            "error": "AI momentaneamente non disponibile: nessuna connessione internet per le API cloud e nessun modello locale (es. Ollama) rilevato.",
                        })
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
                    ctx.set_chat_progress(req_id, "Riscrittura domanda in corso...")
                    res = call_with_fallback(
                        settings,
                        text_provider_id,
                        [{"role": "user", "content": orch_usr}],
                        system_prompt=orch_sys,
                        cancel_event=cancel_ev,
                        role="text",
                        context_length=ctx_len,
                        progress_cb=lambda msg: ctx.set_chat_progress(req_id, msg),
                        keep_alive=0,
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
                    if (
                        parsed.get("stato") == "chiarimento"
                        and len(question.split()) >= 3
                        and not re.match(r"^\s*(?:ciao|salve|buongiorno|buonasera|ehi|hey|aiuto)\b", question, re.IGNORECASE)
                    ):
                        parsed = {
                            "stato": "ok",
                            "sorgenti": [s.lower() for s in active_sources] or ["mereghetti"],
                            "istruzioni_sql": question,
                            "richiede_calcolo": bool(re.search(r"\b(quant[oi]|differenz|distanz|media|pi[uù]|meno)\b", question, re.IGNORECASE)),
                            "cerca_web_se_manca": allow_web_search,
                        }
                    if parsed.get("stato") == "ok":
                        safe_q = sanitize_rewritten_question(parsed.get("istruzioni_sql") or "", question)
                        parsed["istruzioni_sql"] = safe_q
                        parsed["domanda_riscritta"] = safe_q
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
                            progress_cb=lambda msg: ctx.set_chat_progress(req_id, msg),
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
                            progress_cb=lambda msg: ctx.set_chat_progress(req_id, msg),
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
                web_setting_enabled = bool(settings.get("allow_ai_web_search", False))
                allow_web_search = (
                    bool(data.get("chat_web_search")) and web_setting_enabled
                    if "chat_web_search" in data
                    else web_setting_enabled
                )
                req_sources = data.get("chat_sources")
                orig_q_raw = str(data.get("original_question") or "").strip()

                # Strict allow-list: query ONLY sources explicitly checked by the user (and skip external if offline)
                online_now = is_network_online()
                ai_avail = _compute_ai_availability(settings, online=online_now)
                if not online_now and not ai_avail["has_local_models"]:
                    self._send_json({
                        "ok": False,
                        "offline": True,
                        "ai_available": False,
                        "ai_unavailable_reason": "offline_no_local_models",
                        "error": "AI momentaneamente non disponibile: nessuna connessione internet per le API cloud e nessun modello locale (es. Ollama) rilevato.",
                    })
                    return
                if not online_now:
                    allow_web_search = False
                if isinstance(req_sources, list):
                    use_mereghetti = "mereghetti" in req_sources
                    use_wiki = ("wikipedia" in req_sources) and online_now
                    use_tmdb = ("tmdb" in req_sources) and online_now and bool(settings.get("tmdb_api_key", "").strip())
                    use_omdb = ("omdb" in req_sources) and online_now and bool(settings.get("omdb_api_key", "").strip()) and not is_omdb_rate_limited()
                else:
                    use_mereghetti = True
                    use_wiki = False
                    use_tmdb = online_now and (bool(settings.get("tmdb_api_key", "").strip()) or active_source == "tmdb")
                    use_omdb = False

                queried_sources: list[str] = []
                if use_mereghetti:
                    queried_sources.append("Mereghetti 2011")
                if use_wiki:
                    queried_sources.append("Wikipedia")
                if use_tmdb:
                    queried_sources.append("TMDB")
                if use_omdb:
                    queried_sources.append("OMDb")
                if allow_web_search:
                    queried_sources.append("Ricerca Web")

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
                    prov_engine = (chosen_text_prov or {}).get("engine", "")
                    prov_ep = (chosen_text_prov or {}).get("endpoint", "")
                    has_native_web = prov_engine == "gemini" or (prov_engine == "openai_compat" and "api.openai.com" in prov_ep)
                    hw_info = analyze_hardware()
                    constraints = hw_info["recommendation"]["constraints"]
                    compact_schema = bool(constraints.get("compact_schema", False))
                    ctx_len = int(settings.get("context_length") or constraints.get("context_length") or 0)
                    ctx_limit = 8 if is_local else 20
                    rev_chars = 380 if is_local else 650
                    max_sql_chars = 4500 if is_local else 16000

                    current_film = get_film_by_id(ctx.db_path, int(film_id)) if (use_mereghetti and film_id) else None
                    film_context = data.get("film_context") if isinstance(data.get("film_context"), dict) else None
                    if film_context is not None and not data.get("extract_id"):
                        card_title = str(film_context.get("titolo_it") or "Scheda film").strip()
                        model_label = (chosen_text_prov or {}).get("model") or (chosen_text_prov or {}).get("name") or "AI"
                        ctx.set_chat_progress(req_id, f"Analisi della scheda «{card_title}» con {model_label}...")
                        card_block = _format_film_context_block(film_context, is_local=is_local)
                        sys_prompt = (
                            "Sei l'assistente del dizionario cinematografico Mestolo 2011.\n"
                            "L'utente sta facendo una domanda sulla SEGUENTE scheda film specifica.\n"
                            "Rispondi sempre ai quesiti dell'utente in italiano usando i dati forniti; "
                            "non rispondere mai con un'altra domanda o ripetendo la richiesta. "
                            "Cita tra parentesi quadre la fonte di ogni informazione ([Mereghetti], [Wikipedia], [TMDB], [OMDb], [Web]).\n\n"
                            f"[SCHEDA FILM ATTIVA]\n{card_block}"
                        )
                        result = call_with_fallback(
                            settings,
                            text_provider_id,
                            messages,
                            system_prompt=sys_prompt,
                            cancel_event=cancel_ev,
                            enable_web_search=False,
                            role="text",
                            context_length=ctx_len,
                            progress_cb=lambda msg: ctx.set_chat_progress(req_id, msg),
                        )
                        if result.get("text"):
                            result["text"] = sanitize_ai_answer_text(result["text"])
                        card_sources = [f"Scheda: {card_title}"]
                        for lbl in (film_context.get("source_labels") or []):
                            if lbl and lbl not in card_sources:
                                card_sources.append(str(lbl))
                        result["sql_mode"] = "film_context"
                        result["executed_sql"] = ""
                        result["used_sql_model"] = ""
                        result["db_context_count"] = 1
                        result["tmdb_context_count"] = 0
                        result["queried_sources"] = card_sources
                        result["db_context_summary"] = f"Fonti interrogate: {' · '.join(card_sources)}"
                        self._send_json(result)
                        return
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

                    sql_model_name = str((chosen_sql_prov or {}).get("model") or "").strip().lower()
                    text_model_name = str((chosen_text_prov or {}).get("model") or "").strip().lower()
                    unload_sql_after = bool(sql_model_name and sql_model_name != text_model_name)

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
                            progress_cb=lambda msg: ctx.set_chat_progress(req_id, msg),
                            keep_alive=0 if unload_sql_after else None,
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
                        if any((use_wiki, use_tmdb, use_omdb, allow_web_search)):
                            ctx.set_chat_progress(req_id, "Interrogazione sorgenti selezionate...")
                        ext_ctx = _collect_allowlisted_external_context(
                            orig_q,
                            settings,
                            use_wiki=use_wiki,
                            use_tmdb=use_tmdb,
                            use_omdb=use_omdb,
                            use_web=allow_web_search,
                            has_native_web=has_native_web,
                            is_local=is_local,
                            tmdb_film=tmdb_film,
                        )
                        has_any_ext_hit = bool(
                            ext_ctx["wiki_items"] or ext_ctx["tmdb_items"] or ext_ctx["omdb_items"] or ext_ctx["web_results"]
                        )
                        # If no external source returned any relevant results, reply deterministically without invoking the LLM
                        if not has_any_ext_hit and not (allow_web_search and has_native_web):
                            empty_msg = (
                                f"Non trovato in {queried_sources[0]}."
                                if len(queried_sources) == 1
                                else "Nessun film trovato nelle fonti interrogate per questa richiesta."
                            )
                            self._send_json({
                                "ok": True,
                                "text": empty_msg,
                                "used_provider_name": "Ricerca diretta",
                                "used_model": "",
                                "used_fallback": False,
                                "sql_mode": "external_only",
                                "executed_sql": "",
                                "used_sql_model": "",
                                "db_context_count": 0,
                                "tmdb_context_count": 0,
                                "queried_sources": queried_sources,
                                "db_context_summary": f"Fonti interrogate: {' · '.join(queried_sources)}",
                            })
                            return

                        tmdb_ctx = {"items": ext_ctx["tmdb_items"]}
                        web_results = ext_ctx["web_results"]
                        ctx.set_chat_progress(req_id, f"Fase 3: Sintesi finale con {model_label}{web_note}...")
                        sys_prompt = build_chat_system_prompt(
                            [],
                            None,
                            rag_context=None,
                            tmdb_context=tmdb_ctx,
                            web_search_enabled=allow_web_search,
                            web_results=web_results,
                        )
                        if ext_ctx["labeled_text"]:
                            sys_prompt += (
                                "\n\nCONTESTO DALLE SORGENTI SELEZIONATE:\n"
                                + ext_ctx["labeled_text"]
                                + "\n\nREGOLA FONTI: Usa SOLO i dati delle sorgenti sopra indicate e cita esplicitamente la provenienza di ogni informazione "
                                "([Wikipedia], [TMDB], [OMDb], [Web]). NON inventare dati e NON citare Mereghetti 2011 perché non è stato interrogato."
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
                            progress_cb=lambda msg: ctx.set_chat_progress(req_id, msg),
                        )
                        if result.get("text"):
                            result["text"] = sanitize_ai_answer_text(result["text"])
                        if web_results and not result.get("web_sources"):
                            result["web_sources"] = [{"title": w["title"], "url": w["url"]} for w in web_results]
                        result["sql_mode"] = "external_only"
                        result["executed_sql"] = ""
                        result["used_sql_model"] = ""
                        result["db_context_count"] = 0
                        result["queried_sources"] = queried_sources
                        result["db_context_summary"] = (
                            f"Fonti interrogate: {' · '.join(queried_sources)}"
                            if queried_sources
                            else "Nessuna sorgente interrogata"
                        )
                        result["tmdb_context_count"] = len(ext_ctx["tmdb_items"])
                        self._send_json(result)
                        return

                    if not use_fallback_rag and sql_res is not None:
                        orig_q = str(data.get("original_question") or "").strip() or last_user_msg
                        richiede_calcolo = bool(data.get("richiede_calcolo", False))
                        cerca_web_se_manca = bool(data.get("cerca_web_se_manca", False))
                        computed_metrics = _compute_numeric_metrics(sql_res.get("rows", [])) if richiede_calcolo else {}
                        if any((use_wiki, use_tmdb, use_omdb, allow_web_search)):
                            ctx.set_chat_progress(req_id, "Interrogazione sorgenti selezionate...")
                        ext_ctx = _collect_allowlisted_external_context(
                            orig_q,
                            settings,
                            use_wiki=use_wiki,
                            use_tmdb=use_tmdb,
                            use_omdb=use_omdb,
                            use_web=allow_web_search,
                            has_native_web=has_native_web,
                            is_local=is_local,
                            tmdb_film=tmdb_film,
                        )
                        tmdb_ctx = {"items": ext_ctx["tmdb_items"]}
                        web_results_sql = _filter_relevant_web_results(ext_ctx["web_results"], f"{orig_q} {last_user_msg}")
                        has_relevant_ext = _has_relevant_external_hits(ext_ctx, orig_q) or _has_relevant_external_hits(ext_ctx, last_user_msg)
                        if sql_res.get("row_count", 0) == 0 and not has_relevant_ext and not (allow_web_search and has_native_web):
                            self._send_json({
                                "ok": True,
                                "text": "Nessun film trovato nelle fonti interrogate per questa richiesta.",
                                "used_provider_name": "Ricerca diretta",
                                "used_model": "",
                                "used_fallback": False,
                                "sql_mode": "text_to_sql",
                                "executed_sql": executed_sql,
                                "used_sql_model": used_sql_model,
                                "used_sql_provider": used_sql_provider,
                                "db_context_count": 0,
                                "tmdb_context_count": 0,
                                "queried_sources": queried_sources,
                                "db_context_summary": f"Fonti interrogate: {' · '.join(queried_sources)}",
                            })
                            return
                        is_dubious = _check_dubious_local_match(sql_res.get("rows", []), ext_ctx)
                        ctx.set_chat_progress(req_id, f"Fase 3: Sintesi finale con {model_label}{web_note}...")
                        ans_sys, ans_usr = build_sql_answer_prompts(
                            orig_q,
                            executed_sql,
                            sql_res,
                            current_film=current_film,
                            tmdb_context=tmdb_ctx,
                            web_search_enabled=allow_web_search,
                            computed_metrics=computed_metrics,
                            cerca_web_se_manca=cerca_web_se_manca,
                            web_results=web_results_sql,
                        )
                        if ext_ctx["labeled_text"]:
                            ans_sys += (
                                "\n\nBLOCCHI DI CONTESTO AGGIUNTIVI (etichettati):\n"
                                + ext_ctx["labeled_text"]
                                + "\n\nREGOLA FONTI: Cita sempre la provenienza di ogni informazione "
                                "([Mereghetti], [Wikipedia], [TMDB], [OMDb], [Web])."
                            )
                        if is_dubious:
                            ans_sys += (
                                "\n\nAVVISO MATCH DUBBIO: la corrispondenza con mereghetti_full.db sembra incerta "
                                "(titolo simile o anno/regista diverso). Avvisa brevemente l'utente che la recensione e "
                                "la valutazione Mereghetti potrebbero riferirsi a un altro film."
                            )
                        if len(queried_sources) == 1 and sql_res.get("row_count", 0) == 0:
                            ans_sys += "\n\nNon trovato in Mereghetti 2011: rispondi chiaramente «Non trovato in Mereghetti 2011.» senza inventare."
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
                        if result.get("text"):
                            result["text"] = sanitize_ai_answer_text(result["text"])
                        if web_results_sql and not result.get("web_sources"):
                            result["web_sources"] = [{"title": w["title"], "url": w["url"]} for w in web_results_sql]
                        result["sql_mode"] = "text_to_sql"
                        result["executed_sql"] = executed_sql
                        result["used_sql_model"] = used_sql_model
                        result["used_sql_provider"] = used_sql_provider
                        result["db_context_count"] = sql_res["row_count"]
                        result["queried_sources"] = queried_sources
                        result["db_context_summary"] = f"Fonti interrogate: {' · '.join(queried_sources)}"
                        result["tmdb_context_count"] = len(ext_ctx["tmdb_items"])
                        self._send_json(result)
                        return

                    # Deterministic RAG fallback
                    db_matches = rag_ctx["cards"]
                    matched_ids = {m.get("id") for m in db_matches} | {c.get("id") for c in rag_ctx.get("compact_list", [])}
                    base_count = rag_ctx.get("total_cards", len(db_matches))
                    total_cards = base_count + (1 if current_film and current_film.get("id") not in matched_ids else 0)
                    if any((use_wiki, use_tmdb, use_omdb, allow_web_search)):
                        ctx.set_chat_progress(req_id, "Interrogazione sorgenti selezionate...")
                    ext_ctx = _collect_allowlisted_external_context(
                        orig_q,
                        settings,
                        use_wiki=use_wiki,
                        use_tmdb=use_tmdb,
                        use_omdb=use_omdb,
                        use_web=allow_web_search,
                        has_native_web=has_native_web,
                        is_local=is_local,
                        tmdb_film=tmdb_film,
                    )
                    tmdb_ctx = {"items": ext_ctx["tmdb_items"]}
                    web_results_rag = ext_ctx["web_results"]
                    has_relevant_ext = _has_relevant_external_hits(ext_ctx, orig_q) or _has_relevant_external_hits(ext_ctx, last_user_msg)
                    if total_cards == 0 and not has_relevant_ext and not (allow_web_search and has_native_web):
                        self._send_json({
                            "ok": True,
                            "text": "Nessun film trovato nelle fonti interrogate per questa richiesta.",
                            "used_provider_name": "Ricerca diretta",
                            "used_model": "",
                            "used_fallback": False,
                            "sql_mode": "fallback_rag",
                            "executed_sql": executed_sql,
                            "used_sql_model": used_sql_model,
                            "used_sql_provider": used_sql_provider,
                            "db_context_count": 0,
                            "tmdb_context_count": 0,
                            "queried_sources": queried_sources,
                            "db_context_summary": f"Fonti interrogate: {' · '.join(queried_sources)}",
                        })
                        return
                    is_dubious = _check_dubious_local_match(db_matches, ext_ctx)
                    ctx.set_chat_progress(req_id, f"Fase 3: Sintesi finale con {model_label}{web_note}...")
                    sys_prompt = build_chat_system_prompt(
                        db_matches,
                        current_film,
                        rag_context=rag_ctx,
                        tmdb_context=tmdb_ctx,
                        web_search_enabled=allow_web_search,
                        web_results=web_results_rag,
                    )
                    if ext_ctx["labeled_text"]:
                        sys_prompt += (
                            "\n\nBLOCCHI DI CONTESTO AGGIUNTIVI (etichettati):\n"
                            + ext_ctx["labeled_text"]
                            + "\n\nREGOLA FONTI: Cita sempre la provenienza di ogni informazione "
                            "([Mereghetti], [Wikipedia], [TMDB], [OMDb], [Web])."
                        )
                    if is_dubious:
                        sys_prompt += (
                            "\n\nAVVISO MATCH DUBBIO: la corrispondenza con mereghetti_full.db sembra incerta "
                            "(titolo simile o anno/regista diverso). Avvisa brevemente l'utente che la recensione e "
                            "la valutazione Mereghetti potrebbero riferirsi a un altro film."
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
                    if web_results_rag and not result.get("web_sources"):
                        result["web_sources"] = [{"title": w["title"], "url": w["url"]} for w in web_results_rag]
                    result["sql_mode"] = "fallback_rag"
                    result["executed_sql"] = executed_sql
                    result["used_sql_model"] = used_sql_model
                    result["used_sql_provider"] = used_sql_provider
                    result["db_context_count"] = total_cards
                    result["queried_sources"] = queried_sources
                    result["db_context_summary"] = f"Fonti interrogate: {' · '.join(queried_sources)}"
                    result["tmdb_context_count"] = len(ext_ctx["tmdb_items"])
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
    parser = argparse.ArgumentParser(description="Mestolo 2011 desktop app")
    parser.add_argument("--headless", action="store_true", help="Avvia solo server locale senza finestra")
    parser.add_argument("--port", type=int, default=0, help="Porta locale")
    args = parser.parse_args()

    threading.Thread(target=cleanup_legacy_installations, daemon=True).start()
    server, port = start_server(port=args.port)
    url = f"http://127.0.0.1:{port}"

    if args.headless:
        print(f"Mestolo 2011 attivo su {url}")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            server.shutdown()
        return

    import webview

    win = webview.create_window(
        "Mestolo 2011",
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

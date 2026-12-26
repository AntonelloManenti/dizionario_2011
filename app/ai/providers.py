"""Multi-provider AI caller (cloud & local) with configurable fallback chain."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.ai.standalone import call_llama_cpp
from app.config import get_ssl_context


class ProviderError(RuntimeError):
    """Raised when a single AI provider call fails."""


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float = 45.0) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "Accept": "application/json", **headers}
    req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise ProviderError(f"HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ProviderError(f"Connessione fallita: {exc}") from exc


def _extract_gemini_web_sources(candidate: dict[str, Any]) -> list[dict[str, str]]:
    meta = candidate.get("groundingMetadata") or {}
    chunks = meta.get("groundingChunks") or []
    sources: list[dict[str, str]] = []
    seen: set[str] = set()
    for ch in chunks:
        web = ch.get("web") or {}
        url = (web.get("uri") or "").strip()
        if url and url not in seen:
            seen.add(url)
            sources.append({"title": (web.get("title") or url).strip(), "url": url})
    return sources


def _call_openai_responses_web(
    base: str, api_key: str, model: str, messages: list[dict[str, str]], system_prompt: str
) -> dict[str, Any]:
    url = f"{base}/responses" if base.endswith("/v1") else f"{base}/v1/responses"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    inp = [{"role": m["role"], "content": m["content"]} for m in messages]
    payload: dict[str, Any] = {
        "model": model,
        "tools": [{"type": "web_search"}],
        "input": inp,
    }
    if system_prompt:
        payload["instructions"] = system_prompt
    data = _post_json(url, payload, headers=headers)
    text = (data.get("output_text") or "").strip()
    sources: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in data.get("output") or []:
        if item.get("type") != "message":
            continue
        for c in item.get("content") or []:
            if c.get("type") == "output_text":
                if not text and c.get("text"):
                    text = str(c["text"]).strip()
                for ann in c.get("annotations") or []:
                    if ann.get("type") == "url_citation":
                        u = (ann.get("url") or "").strip()
                        if u and u not in seen:
                            seen.add(u)
                            sources.append({"title": (ann.get("title") or u).strip(), "url": u})
    if not text:
        raise ProviderError("Risposta vuota da OpenAI Responses.")
    return {"text": text, "web_sources": sources}


def call_single_provider_meta(
    provider: dict[str, Any],
    messages: list[dict[str, str]],
    system_prompt: str = "",
    *,
    enable_web_search: bool = False,
    keep_alive: int | str | None = None,
) -> dict[str, Any]:
    """Invoke a single configured AI provider and return text + optional web_sources."""
    engine = (provider.get("engine") or "openai_compat").lower()
    endpoint = (provider.get("endpoint") or "").rstrip("/")
    api_key = (provider.get("api_key") or "").strip()
    model = (provider.get("model") or "").strip()

    if not model:
        raise ProviderError("Modello non specificato.")

    if engine == "ollama":
        base = endpoint or "http://127.0.0.1:11434"
        msgs = ([{"role": "system", "content": system_prompt}] if system_prompt else []) + messages
        payload_ollama: dict[str, Any] = {"model": model, "messages": msgs, "stream": False}
        ctx_len = int(provider.get("context_length") or 0)
        if ctx_len > 0:
            payload_ollama["options"] = {"num_ctx": ctx_len}
        payload_ollama["keep_alive"] = 0 if keep_alive is None else keep_alive
        data = _post_json(
            f"{base}/api/chat",
            payload_ollama,
            headers={},
            timeout=90.0,
        )
        content = data.get("message", {}).get("content", "")
        if not content:
            raise ProviderError("Risposta vuota da Ollama.")
        return {"text": content, "web_sources": []}

    if engine == "llama_cpp":
        ctx_len = int(provider.get("context_length") or 2048)
        try:
            content = call_llama_cpp(
                endpoint or model,
                messages,
                system_prompt=system_prompt,
                context_length=ctx_len,
            )
        except Exception as exc:
            raise ProviderError(str(exc)) from exc
        return {"text": content, "web_sources": []}

    if engine == "gemini":
        base = endpoint or "https://generativelanguage.googleapis.com"
        if not api_key:
            raise ProviderError("API key Gemini mancante.")
        contents = []
        for m in messages:
            role = "model" if m["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": m["content"]}]})
        payload: dict[str, Any] = {"contents": contents}
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        if enable_web_search:
            payload["tools"] = [{"google_search": {}}]
        url = f"{base}/v1beta/models/{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(api_key)}"
        data = _post_json(url, payload, headers={})
        candidates = data.get("candidates", [])
        if not candidates:
            raise ProviderError("Nessuna risposta da Gemini.")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            raise ProviderError("Risposta vuota da Gemini.")
        web_sources = _extract_gemini_web_sources(candidates[0]) if enable_web_search else []
        return {"text": text, "web_sources": web_sources}

    if engine == "anthropic":
        base = endpoint or "https://api.anthropic.com"
        if not api_key:
            raise ProviderError("API key Anthropic mancante.")
        payload = {
            "model": model,
            "max_tokens": 2048,
            "messages": messages,
        }
        if system_prompt:
            payload["system"] = system_prompt
        data = _post_json(
            f"{base}/v1/messages",
            payload,
            headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
        )
        parts = data.get("content", [])
        text = "".join(p.get("text", "") for p in parts if p.get("type") == "text").strip()
        if not text:
            raise ProviderError("Risposta vuota da Anthropic.")
        return {"text": text, "web_sources": []}

    # Default: OpenAI-compatible (OpenAI, Groq, LM Studio, local vLLM, etc.)
    base = endpoint or "https://api.openai.com"
    if enable_web_search and "api.openai.com" in base and api_key:
        try:
            return _call_openai_responses_web(base, api_key, model, messages, system_prompt)
        except ProviderError:
            pass

    if base.endswith("/v1"):
        url = f"{base}/chat/completions"
    else:
        url = f"{base}/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    msgs = ([{"role": "system", "content": system_prompt}] if system_prompt else []) + messages
    data = _post_json(url, {"model": model, "messages": msgs}, headers=headers)
    choices = data.get("choices", [])
    if not choices:
        raise ProviderError("Nessuna risposta dal provider OpenAI-compatibile.")
    text = choices[0].get("message", {}).get("content", "").strip()
    if not text:
        raise ProviderError("Risposta vuota dal provider.")
    return {"text": text, "web_sources": []}


def call_single_provider(
    provider: dict[str, Any],
    messages: list[dict[str, str]],
    system_prompt: str = "",
) -> str:
    """Invoke a single configured AI provider (lazy-started only on demand)."""
    return call_single_provider_meta(provider, messages, system_prompt)["text"]


def is_provider_enabled_for_role(provider: dict[str, Any], role: str | None = None) -> bool:
    """Check whether a provider is enabled for the requested role ('sql' or 'text')."""
    if role == "sql" and "enabled_sql" in provider:
        return bool(provider.get("enabled_sql"))
    if role == "text" and "enabled_text" in provider:
        return bool(provider.get("enabled_text"))
    return bool(provider.get("enabled", True))


def resolve_role_provider_id(
    settings: dict[str, Any],
    role: str,
    explicit_id: str | None = None,
) -> str | None:
    """Resolve the active provider ID for a specific role ('sql' or 'text')."""
    enabled = [p for p in settings.get("providers", []) if is_provider_enabled_for_role(p, role)]
    if not enabled:
        return None
    enabled_ids = {p["id"] for p in enabled}

    if explicit_id and explicit_id in enabled_ids:
        return explicit_id

    role_key = "sql_provider_id" if role == "sql" else "text_provider_id"
    configured = str(settings.get(role_key) or "").strip()
    if configured and configured in enabled_ids:
        return configured

    for p in enabled:
        p_role = (p.get("role") or "both").lower()
        if p_role in (role, "both"):
            return p["id"]
    return enabled[0]["id"]


def _is_http_reachable(url: str, timeout: float = 0.8) -> bool:
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()):
            return True
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def ensure_local_engine_ready(provider: dict[str, Any], progress_cb: Any = None) -> tuple[bool, str]:
    """Pre-flight check & auto-start for supported local AI engines (Ollama / LM Studio)."""
    if (provider.get("kind") or "").lower() != "local":
        return True, ""

    engine = (provider.get("engine") or "openai_compat").lower()
    endpoint = (provider.get("endpoint") or "").rstrip("/")
    model = (provider.get("model") or "").strip()
    name = str(provider.get("name") or engine)
    pid = str(provider.get("id") or "").lower()
    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

    if engine == "ollama":
        base = endpoint or "http://127.0.0.1:11434"
        probe = f"{base}/api/tags"
        if progress_cb is not None:
            progress_cb("Verifica motore Ollama...")
        if _is_http_reachable(probe):
            return True, ""
        ollama_bin = None
        try:
            from app.ai.discovery import find_engine_binary

            ollama_bin = find_engine_binary("ollama")
        except Exception:
            ollama_bin = shutil.which("ollama")
        if not ollama_bin:
            return False, f"CLI 'ollama' non trovata e server non in ascolto su {base}."
        if progress_cb is not None:
            progress_cb("Avvio del server Ollama in background...")
        try:
            subprocess.Popen(
                [ollama_bin, "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
        except OSError as exc:
            return False, f"Impossibile avviare Ollama: {exc}"
        for _ in range(16):
            time.sleep(0.5)
            if _is_http_reachable(probe):
                if progress_cb is not None:
                    progress_cb("Ollama: In ascolto")
                return True, ""
        return False, f"Timeout avvio Ollama: non risponde su {base}."

    if engine == "openai_compat":
        base = endpoint or "http://127.0.0.1:1234"
        probe = f"{base}/v1/models"
        if progress_cb is not None:
            progress_cb(f"Verifica motore {name}...")
        if _is_http_reachable(probe):
            return True, ""
        is_lmstudio = ("1234" in base) or ("lm studio" in name.lower()) or ("lmstudio" in pid)
        if is_lmstudio:
            lms_bin = None
            lm_installed = False
            try:
                from app.ai.discovery import detect_engine_installation

                lm_info = detect_engine_installation("lmstudio")
                lms_bin = lm_info.get("bin_path") or None
                lm_installed = bool(lm_info.get("installed"))
            except Exception:
                lms_bin = shutil.which("lms")
            if not lms_bin:
                if lm_installed:
                    return (
                        False,
                        f"LM Studio è installato ma spento: apri LM Studio e avvia il server locale sulla porta 1234 (CLI 'lms' non trovata).",
                    )
                return False, f"LM Studio non rilevato e server non in ascolto su {base}."
            if progress_cb is not None:
                progress_cb("Avvio di LM Studio e caricamento del modello in corso...")
            try:
                subprocess.run(
                    [lms_bin, "server", "start"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                    creationflags=creationflags,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                return False, f"Impossibile avviare LM Studio: {exc}"
            ready = False
            for _ in range(16):
                time.sleep(0.5)
                if _is_http_reachable(probe):
                    ready = True
                    break
            if not ready:
                return False, f"Timeout avvio LM Studio: non risponde su {base}."
            if model:
                if progress_cb is not None:
                    progress_cb(f"Caricamento modello {model} in LM Studio...")
                try:
                    subprocess.run(
                        [lms_bin, "load", model],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=30,
                        creationflags=creationflags,
                    )
                except (OSError, subprocess.SubprocessError) as exc:
                    return False, f"Errore caricamento modello {model} in LM Studio: {exc}"
            return True, ""
        return False, f"{name} spento o non in ascolto su {base}."

    return True, ""


def call_with_fallback(
    settings: dict[str, Any],
    primary_provider_id: str | None,
    messages: list[dict[str, str]],
    system_prompt: str = "",
    caller: Any = call_single_provider,
    cancel_event: threading.Event | None = None,
    enable_web_search: bool = False,
    *,
    role: str | None = None,
    context_length: int | None = None,
    progress_cb: Any = None,
    keep_alive: int | str | None = None,
) -> dict[str, Any]:
    """Call primary provider and automatically fall back along configured fallback_order."""
    enabled = {p["id"]: p for p in settings.get("providers", []) if is_provider_enabled_for_role(p, role)}
    if not enabled:
        return {"ok": False, "error": "Nessun provider AI abilitato.", "attempts": []}

    effective_primary = (
        resolve_role_provider_id(settings, role, primary_provider_id)
        if role
        else primary_provider_id
    )

    ordered_ids: list[str] = []
    if effective_primary and effective_primary in enabled:
        ordered_ids.append(effective_primary)

    for pid in settings.get("fallback_order", []):
        if pid in enabled and pid not in ordered_ids:
            if role:
                p_role = (enabled[pid].get("role") or "both").lower()
                if p_role not in (role, "both"):
                    continue
            ordered_ids.append(pid)

    for pid in enabled:
        if pid not in ordered_ids:
            ordered_ids.append(pid)

    attempts: list[dict[str, str]] = []
    first_name = enabled[ordered_ids[0]].get("name", ordered_ids[0])
    ctx_override = int(context_length or settings.get("context_length") or 0)

    for idx, pid in enumerate(ordered_ids):
        if cancel_event is not None and cancel_event.is_set():
            return {"ok": False, "cancelled": True, "error": "Richiesta interrotta dall'utente.", "attempts": attempts}
        prov = dict(enabled[pid])
        if ctx_override > 0 and not prov.get("context_length"):
            prov["context_length"] = ctx_override
        try:
            if caller is call_single_provider and prov.get("kind") == "local":
                ok_ready, ready_err = ensure_local_engine_ready(prov, progress_cb=progress_cb)
                if not ok_ready:
                    raise ProviderError(ready_err)
                if prov.get("engine") == "ollama":
                    try:
                        from app.ai.discovery import list_running_ollama_models
                        from app.ai.standalone import unload_ollama_model

                        base_url = (prov.get("endpoint") or "http://127.0.0.1:11434").rstrip("/")
                        target_model = str(prov.get("model") or "").strip()
                        for rm in list_running_ollama_models(base_url=base_url):
                            rm_name = str(rm.get("name") or "").strip()
                            if rm_name and rm_name != target_model:
                                unload_ollama_model(rm_name, base_url=base_url)
                    except Exception:
                        pass
            web_sources: list[dict[str, str]] = []
            if (enable_web_search or prov.get("engine") == "ollama") and caller is call_single_provider:
                meta_res = call_single_provider_meta(
                    prov,
                    messages,
                    system_prompt,
                    enable_web_search=enable_web_search,
                    keep_alive=(0 if keep_alive is None else keep_alive) if prov.get("engine") == "ollama" else None,
                )
                reply = meta_res["text"]
                web_sources = meta_res.get("web_sources") or []
            else:
                reply = caller(prov, messages, system_prompt)
            if cancel_event is not None and cancel_event.is_set():
                return {"ok": False, "cancelled": True, "error": "Richiesta interrotta dall'utente.", "attempts": attempts}
            attempts.append({"provider_id": pid, "name": prov.get("name", pid), "status": "ok"})
            return {
                "ok": True,
                "text": reply,
                "web_sources": web_sources,
                "web_search_enabled": enable_web_search,
                "used_provider_id": pid,
                "used_provider_name": prov.get("name", pid),
                "used_model": prov.get("model", ""),
                "used_fallback": idx > 0,
                "fallback_from": first_name if idx > 0 else "",
                "attempts": attempts,
            }
        except Exception as exc:
            if cancel_event is not None and cancel_event.is_set():
                return {"ok": False, "cancelled": True, "error": "Richiesta interrotta dall'utente.", "attempts": attempts}
            sys.stderr.write(f"[AI fallback] {prov.get('name', pid)} ({prov.get('model', '')}) fallito: {exc}\n")
            attempts.append({"provider_id": pid, "name": prov.get("name", pid), "status": f"errore: {exc}"})

    detail = "; ".join(f"{a['name']}: {a['status']}" for a in attempts)
    return {
        "ok": False,
        "error": detail or "Tutti i provider nella catena di fallback hanno fallito.",
        "attempts": attempts,
    }

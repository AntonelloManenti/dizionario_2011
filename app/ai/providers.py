"""Multi-provider AI caller (cloud & local) with configurable fallback chain."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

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


def call_single_provider(
    provider: dict[str, Any],
    messages: list[dict[str, str]],
    system_prompt: str = "",
) -> str:
    """Invoke a single configured AI provider (lazy-started only on demand)."""
    engine = (provider.get("engine") or "openai_compat").lower()
    endpoint = (provider.get("endpoint") or "").rstrip("/")
    api_key = (provider.get("api_key") or "").strip()
    model = (provider.get("model") or "").strip()

    if not model:
        raise ProviderError("Modello non specificato.")

    if engine == "ollama":
        base = endpoint or "http://127.0.0.1:11434"
        msgs = ([{"role": "system", "content": system_prompt}] if system_prompt else []) + messages
        data = _post_json(
            f"{base}/api/chat",
            {"model": model, "messages": msgs, "stream": False},
            headers={},
            timeout=90.0,
        )
        content = data.get("message", {}).get("content", "")
        if not content:
            raise ProviderError("Risposta vuota da Ollama.")
        return content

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
        url = f"{base}/v1beta/models/{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(api_key)}"
        data = _post_json(url, payload, headers={})
        candidates = data.get("candidates", [])
        if not candidates:
            raise ProviderError("Nessuna risposta da Gemini.")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            raise ProviderError("Risposta vuota da Gemini.")
        return text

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
        return text

    # Default: OpenAI-compatible (OpenAI, Groq, LM Studio, local vLLM, etc.)
    base = endpoint or "https://api.openai.com"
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
    return text


def call_with_fallback(
    settings: dict[str, Any],
    primary_provider_id: str | None,
    messages: list[dict[str, str]],
    system_prompt: str = "",
    caller: Any = call_single_provider,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Call primary provider and automatically fall back along configured fallback_order."""
    enabled = {p["id"]: p for p in settings.get("providers", []) if p.get("enabled", True)}
    if not enabled:
        return {"ok": False, "error": "Nessun provider AI abilitato.", "attempts": []}

    ordered_ids: list[str] = []
    if primary_provider_id and primary_provider_id in enabled:
        ordered_ids.append(primary_provider_id)

    for pid in settings.get("fallback_order", []):
        if pid in enabled and pid not in ordered_ids:
            ordered_ids.append(pid)

    for pid in enabled:
        if pid not in ordered_ids:
            ordered_ids.append(pid)

    attempts: list[dict[str, str]] = []
    first_name = enabled[ordered_ids[0]].get("name", ordered_ids[0])

    for idx, pid in enumerate(ordered_ids):
        if cancel_event is not None and cancel_event.is_set():
            return {"ok": False, "cancelled": True, "error": "Richiesta interrotta dall'utente.", "attempts": attempts}
        prov = enabled[pid]
        try:
            reply = caller(prov, messages, system_prompt)
            if cancel_event is not None and cancel_event.is_set():
                return {"ok": False, "cancelled": True, "error": "Richiesta interrotta dall'utente.", "attempts": attempts}
            attempts.append({"provider_id": pid, "name": prov.get("name", pid), "status": "ok"})
            return {
                "ok": True,
                "text": reply,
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
            attempts.append({"provider_id": pid, "name": prov.get("name", pid), "status": f"errore: {exc}"})

    return {
        "ok": False,
        "error": "Tutti i provider nella catena di fallback hanno fallito.",
        "attempts": attempts,
    }

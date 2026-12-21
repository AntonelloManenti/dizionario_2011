"""Lightweight local AI model discovery (never loads models into memory)."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.config import get_ssl_context

DEFAULT_LOCAL_ENDPOINTS = [
    {"engine": "ollama", "label": "Ollama", "url": "http://127.0.0.1:11434"},
    {"engine": "openai_compat", "label": "LM Studio / Local OpenAI", "url": "http://127.0.0.1:1234"},
]


def _fetch_json(url: str, timeout: float = 1.5) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
        return json.loads(resp.read().decode("utf-8"))


def discover_local_models(endpoints: list[dict[str, str]] | None = None) -> list[dict[str, Any]]:
    """Query local AI runtimes for available models without loading them into RAM."""
    targets = endpoints or DEFAULT_LOCAL_ENDPOINTS
    discovered: list[dict[str, Any]] = []

    for target in targets:
        engine = target["engine"]
        base_url = target["url"].rstrip("/")
        try:
            if engine == "ollama":
                data = _fetch_json(f"{base_url}/api/tags")
                for item in data.get("models", []):
                    name = item.get("name") or item.get("model")
                    if name:
                        discovered.append(
                            {
                                "id": f"local:ollama:{name}",
                                "name": f"Ollama ({name})",
                                "kind": "local",
                                "engine": "ollama",
                                "endpoint": base_url,
                                "model": name,
                                "size_bytes": item.get("size", 0),
                            }
                        )
            elif engine == "openai_compat":
                data = _fetch_json(f"{base_url}/v1/models")
                for item in data.get("data", []):
                    mid = item.get("id")
                    if mid:
                        discovered.append(
                            {
                                "id": f"local:openai_compat:{mid}",
                                "name": f"{target.get('label', 'Local')} ({mid})",
                                "kind": "local",
                                "engine": "openai_compat",
                                "endpoint": base_url,
                                "model": mid,
                                "size_bytes": 0,
                            }
                        )
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            continue

    return discovered


def find_new_local_models(
    discovered: list[dict[str, Any]],
    settings: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return local models not yet present in saved providers or ignored list."""
    known_ids = {p.get("id") for p in settings.get("providers", [])}
    ignored_ids = set(settings.get("ignored_local_models", []))
    return [m for m in discovered if m["id"] not in known_ids and m["id"] not in ignored_ids]


_CLOUD_FALLBACK_DEFAULTS: dict[str, dict[str, Any]] = {
    "gemini": {
        "name": "Gemini (Google)",
        "engine": "gemini",
        "endpoint": "https://generativelanguage.googleapis.com",
        "models": ["gemini-4-hydrogen", "gemini-3.8-flash"],
    },
    "openai": {
        "name": "ChatGPT (OpenAI)",
        "engine": "openai_compat",
        "endpoint": "https://api.openai.com",
        "models": ["gpt-4.1", "gpt-4o-mini"],
    },
    "anthropic": {
        "name": "Claude (Anthropic)",
        "engine": "anthropic",
        "endpoint": "https://api.anthropic.com",
        "models": ["claude-sonnet-4-20250514", "claude-3-5-haiku-latest"],
    },
}


def _score_gemini_model(mid: str) -> tuple[int, int, int, str]:
    low = mid.lower()
    # Extract major.minor version if present
    m = re.search(r"gemini-(\d+)(?:\.(\d+))?", low)
    maj = int(m.group(1)) if m else 0
    min_v = int(m.group(2)) if (m and m.group(2)) else 0
    tier = 0
    if "hydrogen" in low:
        tier = 50
    elif "pro" in low:
        tier = 40
    elif "flash-lite" in low:
        tier = 20
    elif "flash" in low:
        tier = 30
    if "preview" in low or "exp" in low:
        tier -= 3
    return (maj, min_v, tier, low)


def _score_openai_model(mid: str) -> tuple[int, int, int, str]:
    low = mid.lower()
    m = re.search(r"gpt-(\d+)(?:\.(\d+))?", low)
    maj = int(m.group(1)) if m else 0
    min_v = int(m.group(2)) if (m and m.group(2)) else 0
    tier = 10
    if "mini" in low or "nano" in low:
        tier = 5
    elif low.startswith(("o3", "o4")):
        maj = 4
        min_v = 5
        tier = 12
    return (maj, min_v, tier, low)


def _score_anthropic_model(mid: str) -> tuple[int, int, str]:
    low = mid.lower()
    tier = 10
    if "opus" in low:
        tier = 30
    elif "sonnet" in low:
        tier = 25
    elif "haiku" in low:
        tier = 15
    m = re.search(r"(\d{8})", low)
    date_num = int(m.group(1)) if m else 0
    return (tier, date_num, low)


def discover_cloud_models(preset: str, api_key: str) -> dict[str, Any]:
    """Query the cloud provider's /models endpoint to discover valid models for the given API key."""
    key = (api_key or "").strip()
    p_key = preset if preset in _CLOUD_FALLBACK_DEFAULTS else "gemini"
    cfg = _CLOUD_FALLBACK_DEFAULTS[p_key]
    if not key:
        return {"ok": False, "error": "API Key mancante.", "models": []}

    try:
        if p_key == "gemini":
            url = f"{cfg['endpoint']}/v1beta/models?key={urllib.parse.quote(key)}&pageSize=100"
            req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
            with urllib.request.urlopen(req, timeout=8.0, context=get_ssl_context()) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            valid: list[str] = []
            for item in data.get("models") or []:
                methods = item.get("supportedGenerationMethods") or []
                if "generateContent" not in methods:
                    continue
                raw_name = str(item.get("name") or "")
                mid = raw_name.removeprefix("models/")
                low = mid.lower()
                if not mid.startswith("gemini-"):
                    continue
                if any(bad in low for bad in ("embedding", "imagen", "veo", "tts", "robotics", "computer-use", "image", "audio", "live")):
                    continue
                valid.append(mid)
            valid.sort(key=_score_gemini_model, reverse=True)
            # Ensure hydrogen/pro/flash diversity at top if available
            models = valid or list(cfg["models"])
            return {"ok": True, "preset": p_key, "engine": cfg["engine"], "endpoint": cfg["endpoint"], "name": cfg["name"], "models": models}

        if p_key == "openai":
            url = f"{cfg['endpoint']}/v1/models"
            req = urllib.request.Request(
                url,
                headers={"Accept": "application/json", "Authorization": f"Bearer {key}"},
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=8.0, context=get_ssl_context()) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            valid = []
            for item in data.get("data") or []:
                mid = str(item.get("id") or "")
                low = mid.lower()
                if not (low.startswith("gpt-") or low.startswith("o3") or low.startswith("o4")):
                    continue
                if any(bad in low for bad in ("realtime", "audio", "transcribe", "tts", "image", "dall-e", "embedding", "moderation", "search-preview")):
                    continue
                valid.append(mid)
            valid.sort(key=_score_openai_model, reverse=True)
            models = valid or list(cfg["models"])
            return {"ok": True, "preset": p_key, "engine": cfg["engine"], "endpoint": cfg["endpoint"], "name": cfg["name"], "models": models}

        # Anthropic
        url = f"{cfg['endpoint']}/v1/models"
        req = urllib.request.Request(
            url,
            headers={"Accept": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=8.0, context=get_ssl_context()) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        valid = [str(item.get("id") or "") for item in (data.get("data") or []) if item.get("id")]
        valid.sort(key=_score_anthropic_model, reverse=True)
        models = valid or list(cfg["models"])
        return {"ok": True, "preset": p_key, "engine": cfg["engine"], "endpoint": cfg["endpoint"], "name": cfg["name"], "models": models}
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 401, 403):
            return {"ok": False, "error": f"API Key non valida o non autorizzata (HTTP {exc.code}).", "models": []}
        return {"ok": True, "fallback_used": True, "preset": p_key, "engine": cfg["engine"], "endpoint": cfg["endpoint"], "name": cfg["name"], "models": list(cfg["models"])}
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return {"ok": True, "fallback_used": True, "preset": p_key, "engine": cfg["engine"], "endpoint": cfg["endpoint"], "name": cfg["name"], "models": list(cfg["models"])}

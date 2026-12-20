"""Lightweight local AI model discovery (never loads models into memory)."""

from __future__ import annotations

import json
import urllib.error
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

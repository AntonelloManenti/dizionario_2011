"""Lightweight local AI model discovery (never loads models into memory)."""

from __future__ import annotations

import json
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.ai.standalone import find_llama_cpp_binary, list_running_ollama_models, list_standalone_gguf_models
from app.config import get_ssl_context

LOCAL_ENGINE_SPECS: list[dict[str, Any]] = [
    {
        "id": "ollama",
        "engine": "ollama",
        "label": "Ollama",
        "url": "http://127.0.0.1:11434",
        "bin_names": ("ollama",),
        "can_pull": True,
        "can_autostart": True,
        "ram_status_endpoint": "/api/ps",
        "priority": 1,
    },
    {
        "id": "lmstudio",
        "engine": "openai_compat",
        "label": "LM Studio",
        "url": "http://127.0.0.1:1234",
        "bin_names": ("lms",),
        "can_pull": False,
        "can_autostart": True,
        "ram_status_endpoint": "",
        "priority": 2,
    },
    {
        "id": "colibri",
        "engine": "openai_compat",
        "label": "Colibri",
        "url": "http://127.0.0.1:8000",
        "bin_names": ("colibri",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "priority": 3,
    },
    {
        "id": "vllm",
        "engine": "openai_compat",
        "label": "vLLM",
        "url": "http://127.0.0.1:8000",
        "bin_names": ("vllm",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "priority": 3,
    },
    {
        "id": "jan",
        "engine": "openai_compat",
        "label": "Jan",
        "url": "http://127.0.0.1:1337",
        "bin_names": ("jan",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "priority": 3,
    },
    {
        "id": "koboldcpp",
        "engine": "openai_compat",
        "label": "KoboldCpp",
        "url": "http://127.0.0.1:5001",
        "bin_names": ("koboldcpp",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "priority": 3,
    },
    {
        "id": "oobabooga",
        "engine": "openai_compat",
        "label": "Text Gen WebUI",
        "url": "http://127.0.0.1:5000",
        "bin_names": (),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "priority": 3,
    },
    {
        "id": "localai",
        "engine": "openai_compat",
        "label": "LocalAI",
        "url": "http://127.0.0.1:8080",
        "bin_names": ("local-ai", "localai"),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "priority": 3,
    },
    {
        "id": "gpt4all",
        "engine": "openai_compat",
        "label": "GPT4All",
        "url": "http://127.0.0.1:4891",
        "bin_names": ("gpt4all",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "priority": 3,
    },
    {
        "id": "llamacpp_server",
        "engine": "openai_compat",
        "label": "llama.cpp server",
        "url": "http://127.0.0.1:8080",
        "bin_names": ("llama-server",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "priority": 3,
    },
]

DEFAULT_LOCAL_ENDPOINTS = [
    {"id": s["id"], "engine": s["engine"], "label": s["label"], "url": s["url"]}
    for s in LOCAL_ENGINE_SPECS
]


def _is_binary_installed(bin_names: tuple[str, ...] | list[str]) -> bool:
    for name in bin_names:
        if name and shutil.which(name):
            return True
    return False


def _infer_model_role(model_name: str) -> str:
    low = (model_name or "").lower()
    if any(k in low for k in ("coder", "sqlcoder", "codellama", "deepseek-coder", "starcoder")):
        return "sql"
    return "both"


def _fetch_json(url: str, timeout: float = 0.6) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _build_local_targets(
    endpoints: list[dict[str, Any]] | None = None,
    settings: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if endpoints is not None:
        return list(endpoints)
    targets = [dict(s) for s in LOCAL_ENGINE_SPECS]
    colibri_url = ((settings or {}).get("local_engines") or {}).get("colibri_url", "").strip()
    if colibri_url:
        for t in targets:
            if t["id"] == "colibri":
                t["url"] = colibri_url
                break
    known_urls = {t["url"].rstrip("/") for t in targets}
    for p in (settings or {}).get("providers", []):
        if p.get("kind") != "local":
            continue
        ep = str(p.get("endpoint") or "").strip().rstrip("/")
        if p.get("engine") == "openai_compat" and ep.startswith(("http://", "https://")) and ep not in known_urls:
            known_urls.add(ep)
            targets.append(
                {
                    "id": f"custom:{ep}",
                    "engine": "openai_compat",
                    "label": p.get("name") or f"Custom ({ep})",
                    "url": ep,
                    "bin_names": (),
                    "can_pull": False,
                    "can_autostart": False,
                    "ram_status_endpoint": "",
                    "priority": 3,
                }
            )
    return targets


def _probe_openai_compat_models(tid: str, base_url: str, timeout: float = 0.6) -> tuple[bool, list[str]]:
    """Probe /v1/models (and /api/v1/model fallback for KoboldCpp)."""
    try:
        data = _fetch_json(f"{base_url}/v1/models", timeout=timeout)
        ids = [str(item.get("id")) for item in (data.get("data") or []) if item.get("id")]
        return True, ids
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        pass
    if tid == "koboldcpp":
        try:
            data = _fetch_json(f"{base_url}/api/v1/model", timeout=timeout)
            res = str(data.get("result") or "").strip()
            return True, ([res] if res and res.lower() != "inactive" else [])
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            pass
    return False, []


def discover_local_environment(
    endpoints: list[dict[str, Any]] | None = None,
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Query local AI runtimes (Ollama, LM Studio, Colibri, vLLM, Jan, KoboldCpp, oobabooga, LocalAI, GPT4All, llama.cpp) without loading models."""
    targets = _build_local_targets(endpoints, settings)
    discovered: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_url_models: set[tuple[str, str]] = set()
    engines_status: list[dict[str, Any]] = []
    probe_cache: dict[str, tuple[bool, list[str]]] = {}
    running_ollama_names: set[str] = set()

    for target in targets:
        engine = target["engine"]
        base_url = target["url"].rstrip("/")
        label = target.get("label", engine)
        tid = target.get("id", engine)
        bin_names = target.get("bin_names", ())
        installed = _is_binary_installed(bin_names)
        reachable = False
        count_for_engine = 0
        running_models_for_engine: list[str] = []
        ram_supported = bool(target.get("ram_status_endpoint"))

        try:
            if engine == "ollama":
                data = _fetch_json(f"{base_url}/api/tags", timeout=0.8)
                reachable = True
                installed = True
                try:
                    running_list = list_running_ollama_models(base_url=base_url)
                    running_models_for_engine = [str(m.get("name") or "") for m in running_list if m.get("name")]
                    running_ollama_names = {n.lower() for n in running_models_for_engine}
                except Exception:
                    running_models_for_engine = []
                for item in data.get("models", []):
                    name = item.get("name") or item.get("model")
                    if not name:
                        continue
                    mid = f"local:ollama:{name}"
                    if mid in seen_ids:
                        continue
                    seen_ids.add(mid)
                    count_for_engine += 1
                    discovered.append(
                        {
                            "id": mid,
                            "name": f"Ollama ({name})",
                            "kind": "local",
                            "engine": "ollama",
                            "endpoint": base_url,
                            "model": name,
                            "role": _infer_model_role(name),
                            "size_bytes": item.get("size", 0),
                            "in_ram": name.lower() in running_ollama_names,
                        }
                    )
            elif engine == "openai_compat":
                cache_key = f"{base_url}|{tid == 'koboldcpp'}"
                if cache_key in probe_cache:
                    reachable, model_ids = probe_cache[cache_key]
                else:
                    reachable, model_ids = _probe_openai_compat_models(tid, base_url, timeout=0.6)
                    probe_cache[cache_key] = (reachable, model_ids)
                if reachable:
                    installed = True
                    for raw_id in model_ids:
                        if (base_url, raw_id) in seen_url_models:
                            continue
                        prefix = tid if tid in ("colibri", "lmstudio", "vllm", "jan", "koboldcpp", "oobabooga", "localai", "gpt4all", "llamacpp_server") else "openai_compat"
                        mid = f"local:{prefix}:{raw_id}"
                        if mid in seen_ids:
                            continue
                        seen_ids.add(mid)
                        seen_url_models.add((base_url, raw_id))
                        count_for_engine += 1
                        discovered.append(
                            {
                                "id": mid,
                                "name": f"{label} ({raw_id})",
                                "kind": "local",
                                "engine": "openai_compat",
                                "endpoint": base_url,
                                "model": raw_id,
                                "role": _infer_model_role(raw_id),
                                "size_bytes": 0,
                                "in_ram": None,
                            }
                        )
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            reachable = False

        state = "listening" if reachable else ("stopped" if installed else "missing")
        engines_status.append(
            {
                "id": tid,
                "label": label,
                "engine": engine,
                "url": base_url,
                "reachable": reachable,
                "installed": installed,
                "state": state,
                "model_count": count_for_engine,
                "can_pull": bool(target.get("can_pull", False)),
                "can_autostart": bool(target.get("can_autostart", False)),
                "ram_status_endpoint": str(target.get("ram_status_endpoint", "")),
                "ram_supported": ram_supported,
                "running_models": running_models_for_engine,
                "priority": int(target.get("priority", 3)),
            }
        )

    # Also include standalone GGUF models on disk
    llama_bin = find_llama_cpp_binary()
    standalone_models = list_standalone_gguf_models()
    for sm in standalone_models:
        if sm["id"] not in seen_ids:
            seen_ids.add(sm["id"])
            sm["role"] = _infer_model_role(sm["model"])
            sm["in_ram"] = False
            discovered.append(sm)
    has_llama_bin = bool(llama_bin)
    engines_status.append(
        {
            "id": "llama_cpp",
            "label": "Standalone llama.cpp (GGUF)",
            "engine": "llama_cpp",
            "url": llama_bin or "",
            "reachable": has_llama_bin,
            "installed": has_llama_bin or bool(standalone_models),
            "state": "listening" if has_llama_bin else ("stopped" if standalone_models else "missing"),
            "model_count": len(standalone_models),
            "can_pull": False,
            "can_autostart": False,
            "ram_status_endpoint": "",
            "ram_supported": False,
            "running_models": [],
            "priority": 3,
        }
    )

    return {"models": discovered, "engines": engines_status}


def discover_local_models(
    endpoints: list[dict[str, str]] | None = None,
    settings: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Query local AI runtimes for available models without loading them into RAM."""
    return discover_local_environment(endpoints=endpoints, settings=settings)["models"]


def find_new_local_models(
    discovered: list[dict[str, Any]],
    settings: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return local models not yet present in saved providers or ignored list."""
    known_ids = {p.get("id") for p in settings.get("providers", [])}
    known_pairs = {
        (p.get("engine"), (p.get("endpoint") or "").rstrip("/"), p.get("model"))
        for p in settings.get("providers", [])
        if p.get("kind") == "local"
    }
    ignored_ids = set(settings.get("ignored_local_models", []))
    out: list[dict[str, Any]] = []
    for m in discovered:
        pair = (m.get("engine"), (m.get("endpoint") or "").rstrip("/"), m.get("model"))
        if m["id"] not in known_ids and m["id"] not in ignored_ids and pair not in known_pairs:
            out.append(m)
    return out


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

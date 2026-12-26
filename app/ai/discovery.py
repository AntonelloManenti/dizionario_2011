"""Lightweight local AI model discovery (never loads models into memory)."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from app.ai.standalone import find_llama_cpp_binary, list_running_ollama_models, list_standalone_gguf_models
from app.config import get_ssl_context

LOCAL_ENGINE_SPECS: list[dict[str, Any]] = [
    {
        "id": "ollama",
        "engine": "ollama",
        "label": "Ollama",
        "category": "runtime",
        "url": "http://127.0.0.1:11434",
        "bin_names": ("ollama",),
        "can_pull": True,
        "can_autostart": True,
        "ram_status_endpoint": "/api/ps",
        "download_url": "https://ollama.com/download",
        "min_ram_gb": 5.5,
        "requires_gpu": False,
        "priority": 1,
    },
    {
        "id": "lmstudio",
        "engine": "openai_compat",
        "label": "LM Studio",
        "category": "runtime",
        "url": "http://127.0.0.1:1234",
        "bin_names": ("lms",),
        "can_pull": False,
        "can_autostart": True,
        "ram_status_endpoint": "",
        "download_url": "https://lmstudio.ai",
        "min_ram_gb": 5.5,
        "requires_gpu": False,
        "priority": 2,
    },
    {
        "id": "colibri",
        "engine": "openai_compat",
        "label": "Colibri",
        "category": "runtime",
        "url": "http://127.0.0.1:8000",
        "bin_names": ("colibri",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "download_url": "https://github.com/JustVugg/colibri",
        "min_ram_gb": 16.0,
        "requires_gpu": True,
        "priority": 3,
    },
    {
        "id": "vllm",
        "engine": "openai_compat",
        "label": "vLLM",
        "category": "runtime",
        "url": "http://127.0.0.1:8000",
        "bin_names": ("vllm",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "download_url": "https://docs.vllm.ai/en/latest/getting_started/installation.html",
        "min_ram_gb": 16.0,
        "requires_gpu": True,
        "priority": 3,
    },
    {
        "id": "jan",
        "engine": "openai_compat",
        "label": "Jan",
        "category": "app_harness",
        "url": "http://127.0.0.1:1337",
        "bin_names": ("jan",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "download_url": "https://jan.ai",
        "min_ram_gb": 5.5,
        "requires_gpu": False,
        "priority": 3,
    },
    {
        "id": "koboldcpp",
        "engine": "openai_compat",
        "label": "KoboldCpp",
        "category": "runtime",
        "url": "http://127.0.0.1:5001",
        "bin_names": ("koboldcpp",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "download_url": "https://github.com/LostRuins/koboldcpp/releases",
        "min_ram_gb": 5.5,
        "requires_gpu": False,
        "priority": 3,
    },
    {
        "id": "oobabooga",
        "engine": "openai_compat",
        "label": "Text Gen WebUI",
        "category": "app_harness",
        "url": "http://127.0.0.1:5000",
        "bin_names": (),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "download_url": "https://github.com/oobabooga/text-generation-webui",
        "min_ram_gb": 12.0,
        "requires_gpu": False,
        "priority": 3,
    },
    {
        "id": "localai",
        "engine": "openai_compat",
        "label": "LocalAI",
        "category": "app_harness",
        "url": "http://127.0.0.1:8080",
        "bin_names": ("local-ai", "localai"),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "download_url": "https://localai.io",
        "min_ram_gb": 8.0,
        "requires_gpu": False,
        "priority": 3,
    },
    {
        "id": "gpt4all",
        "engine": "openai_compat",
        "label": "GPT4All",
        "category": "app_harness",
        "url": "http://127.0.0.1:4891",
        "bin_names": ("gpt4all",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "download_url": "https://gpt4all.io",
        "min_ram_gb": 5.5,
        "requires_gpu": False,
        "priority": 3,
    },
    {
        "id": "llamacpp_server",
        "engine": "openai_compat",
        "label": "llama.cpp server",
        "category": "runtime",
        "url": "http://127.0.0.1:8080",
        "bin_names": ("llama-server",),
        "can_pull": False,
        "can_autostart": False,
        "ram_status_endpoint": "",
        "download_url": "https://github.com/ggerganov/llama.cpp/releases",
        "min_ram_gb": 5.5,
        "requires_gpu": False,
        "priority": 3,
    },
]

DEFAULT_LOCAL_ENDPOINTS = [
    {"id": s["id"], "engine": s["engine"], "label": s["label"], "url": s["url"]}
    for s in LOCAL_ENGINE_SPECS
]


def evaluate_engine_compatibility(spec: dict[str, Any], hw: dict[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate whether a local runtime/harness is recommended, heavy, or not recommended on this hardware."""
    total_ram = float((hw or {}).get("total_ram_gb") or 0.0)
    gpu_name = str((hw or {}).get("gpu_name") or "").lower()
    unified = bool((hw or {}).get("unified_memory"))
    has_gpu = unified or (bool(gpu_name) and "cpu-only" not in gpu_name)
    min_ram = float(spec.get("min_ram_gb") or 5.5)
    requires_gpu = bool(spec.get("requires_gpu", False))

    if total_ram <= 0:
        return {"hw_compatible": True, "hw_status": "recommended", "hw_reason": ""}

    if requires_gpu and (not has_gpu or total_ram < min_ram):
        reason = f"Richiede GPU o >= {min_ram:.0f} GB RAM (rilevati {total_ram:.0f} GB" + (", CPU-only)" if not has_gpu else ")")
        return {"hw_compatible": False, "hw_status": "not_recommended", "hw_reason": reason}

    if total_ram < min_ram:
        reason = f"Consiglia >= {min_ram:.0f} GB RAM (rilevati {total_ram:.0f} GB — possibile lentezza)"
        return {"hw_compatible": True, "hw_status": "heavy", "hw_reason": reason}

    return {"hw_compatible": True, "hw_status": "recommended", "hw_reason": ""}


def _get_engine_candidate_paths(engine_id: str) -> tuple[list[Path], list[Path], list[Path]]:
    """Return (bin_candidates, app_candidates, models_dir_candidates) for macOS and Windows."""
    home = Path.home()
    local_appdata = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
    bin_paths: list[Path] = []
    app_paths: list[Path] = []
    model_dirs: list[Path] = []

    if engine_id == "ollama":
        if sys.platform == "darwin":
            bin_paths = [
                Path("/opt/homebrew/bin/ollama"),
                Path("/usr/local/bin/ollama"),
                Path("/Applications/Ollama.app/Contents/Resources/ollama"),
                home / "Applications" / "Ollama.app" / "Contents" / "Resources" / "ollama",
            ]
            app_paths = [
                Path("/Applications/Ollama.app"),
                home / "Applications" / "Ollama.app",
            ]
        elif sys.platform == "win32":
            bin_paths = [
                local_appdata / "Programs" / "Ollama" / "ollama.exe",
            ]
            app_paths = [
                local_appdata / "Programs" / "Ollama" / "ollama app.exe",
                local_appdata / "Programs" / "Ollama",
            ]
    elif engine_id == "lmstudio":
        if sys.platform == "darwin":
            bin_paths = [
                home / ".lmstudio" / "bin" / "lms",
                Path("/opt/homebrew/bin/lms"),
                Path("/usr/local/bin/lms"),
            ]
            app_paths = [
                Path("/Applications/LM Studio.app"),
                home / "Applications" / "LM Studio.app",
            ]
        elif sys.platform == "win32":
            bin_paths = [
                home / ".lmstudio" / "bin" / "lms.exe",
                home / ".lmstudio" / "bin" / "lms",
            ]
            app_paths = [
                local_appdata / "Programs" / "LM Studio" / "LM Studio.exe",
                local_appdata / "Programs" / "LM Studio",
            ]
        model_dirs = [
            home / ".lmstudio" / "models",
            home / ".cache" / "lm-studio" / "models",
        ]

    return bin_paths, app_paths, model_dirs


def find_engine_binary(engine_id: str, bin_names: tuple[str, ...] | list[str] = ()) -> str | None:
    """Locate an AI engine CLI binary via PATH or standard macOS/Windows install paths."""
    names = tuple(bin_names) or (
        ("ollama",) if engine_id == "ollama" else (("lms",) if engine_id == "lmstudio" else ())
    )
    for name in names:
        if name:
            found = shutil.which(name)
            if found:
                return found
    bin_paths, _, _ = _get_engine_candidate_paths(engine_id)
    for candidate in bin_paths:
        try:
            if candidate.is_file():
                return str(candidate)
        except OSError:
            continue
    return None


def detect_engine_installation(engine_id: str, bin_names: tuple[str, ...] | list[str] = ()) -> dict[str, Any]:
    """Check whether a local AI engine is installed via PATH, absolute binary path, .app bundle, or model dirs."""
    bin_path = find_engine_binary(engine_id, bin_names)
    _, app_paths, model_dirs = _get_engine_candidate_paths(engine_id)
    app_path = ""
    for p in app_paths:
        try:
            if p.exists():
                app_path = str(p)
                break
        except OSError:
            continue
    existing_model_dirs: list[str] = []
    for d in model_dirs:
        try:
            if d.is_dir():
                existing_model_dirs.append(str(d))
        except OSError:
            continue
    installed = bool(bin_path or app_path or existing_model_dirs)
    return {
        "installed": installed,
        "bin_path": bin_path or "",
        "app_path": app_path,
        "model_dirs": existing_model_dirs,
    }


def _scan_lmstudio_disk_models(base_url: str, model_dirs: list[str]) -> list[dict[str, Any]]:
    """Lightweight scan of LM Studio GGUF files on disk when the server is stopped."""
    out: list[dict[str, Any]] = []
    seen_models: set[str] = set()
    for raw_dir in model_dirs:
        root = Path(raw_dir)
        try:
            for f in sorted(root.rglob("*.gguf")):
                if not f.is_file():
                    continue
                model_name = f.stem
                if model_name.lower() in seen_models:
                    continue
                seen_models.add(model_name.lower())
                try:
                    size_bytes = f.stat().st_size
                except OSError:
                    size_bytes = 0
                out.append(
                    {
                        "id": f"local:lmstudio:{model_name}",
                        "category": "model",
                        "name": f"LM Studio ({model_name})",
                        "kind": "local",
                        "engine": "openai_compat",
                        "endpoint": base_url,
                        "model": model_name,
                        "role": _infer_model_role(model_name),
                        "size_bytes": size_bytes,
                        "in_ram": False,
                    }
                )
        except OSError:
            continue
    return out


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


def _probe_lmstudio_ram_models(base_url: str, timeout: float = 0.6) -> tuple[bool, set[str], list[str]]:
    """Query LM Studio native /api/v0/models endpoint to detect models loaded in RAM."""
    try:
        data = _fetch_json(f"{base_url}/api/v0/models", timeout=timeout)
        items = data.get("data")
        if not isinstance(items, list):
            return False, set(), []
        loaded_list: list[str] = []
        loaded_lower: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("id") or "").strip()
            if not mid:
                continue
            if str(item.get("state") or "").strip().lower() == "loaded":
                loaded_list.append(mid)
                loaded_lower.add(mid.lower())
        return True, loaded_lower, loaded_list
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, AttributeError):
        return False, set(), []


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


def _has_python_module(*module_names: str) -> bool:
    for name in module_names:
        try:
            if name and importlib.util.find_spec(name) is not None:
                return True
        except (ImportError, ValueError):
            continue
    return False


def _detect_tesseract_binary() -> str:
    found = shutil.which("tesseract")
    if found:
        return found
    candidates: list[Path] = []
    if sys.platform == "darwin":
        candidates = [Path("/opt/homebrew/bin/tesseract"), Path("/usr/local/bin/tesseract")]
    elif sys.platform == "win32":
        pf = Path(os.environ.get("ProgramFiles") or (Path.home() / "Programs"))
        candidates = [pf / "Tesseract-OCR" / "tesseract.exe"]
    for p in candidates:
        try:
            if p.is_file():
                return str(p)
        except OSError:
            continue
    return ""


def _build_extra_category_entries(
    settings: dict[str, Any] | None,
    hw_data: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Build lightweight status entries for tool_extractor, rag_mcp, and cloud categories."""
    out: list[dict[str, Any]] = []

    def _add(
        eid: str,
        label: str,
        category: str,
        installed: bool,
        reachable: bool,
        download_url: str,
        min_ram_gb: float = 0.0,
        requires_gpu: bool = False,
        url: str = "",
        model_count: int = 0,
    ) -> None:
        compat = evaluate_engine_compatibility({"min_ram_gb": min_ram_gb, "requires_gpu": requires_gpu}, hw_data)
        state = "listening" if reachable else ("stopped" if installed else "missing")
        out.append(
            {
                "id": eid,
                "label": label,
                "category": category,
                "engine": category,
                "url": url,
                "reachable": reachable,
                "installed": installed,
                "bin_path": url if installed else "",
                "app_path": "",
                "state": state,
                "model_count": model_count,
                "can_pull": False,
                "can_autostart": False,
                "ram_status_endpoint": "",
                "ram_supported": False,
                "running_models": [],
                "download_url": download_url,
                "hw_compatible": compat["hw_compatible"],
                "hw_status": compat["hw_status"],
                "hw_reason": compat["hw_reason"],
                "priority": 4,
            }
        )

    # 4. tool_extractor
    tess_bin = _detect_tesseract_binary()
    _add("tesseract", "Tesseract OCR", "tool_extractor", bool(tess_bin), bool(tess_bin), "https://github.com/tesseract-ocr/tesseract", 2.0, url=tess_bin)
    has_rapidocr = _has_python_module("rapidocr_onnxruntime")
    _add("rapidocr", "RapidOCR (ONNX)", "tool_extractor", has_rapidocr, has_rapidocr, "https://pypi.org/project/rapidocr-onnxruntime/", 4.0)
    has_docling = _has_python_module("docling")
    _add("docling", "Docling", "tool_extractor", has_docling, has_docling, "https://github.com/DS4SD/docling", 8.0)
    has_ddgs = _has_python_module("ddgs", "duckduckgo_search")
    _add("ddgs", "DuckDuckGo Search (ddgs)", "tool_extractor", has_ddgs, has_ddgs, "https://pypi.org/project/ddgs/", 1.0)
    _add("wikipedia_api", "Wikipedia API", "tool_extractor", True, True, "https://www.mediawiki.org/wiki/API:Main_page", 0.0)
    has_trafilatura = _has_python_module("trafilatura")
    _add("trafilatura", "trafilatura", "tool_extractor", has_trafilatura, has_trafilatura, "https://pypi.org/project/trafilatura/", 2.0)

    # 5. rag_mcp
    _add("sqlite_fts5", "SQLite FTS5", "rag_mcp", True, True, "https://www.sqlite.org/fts5.html", 0.0)
    has_mcp = _has_python_module("mcp") or bool(shutil.which("coli"))
    _add("mcp_connector", "Connettori MCP", "rag_mcp", has_mcp, has_mcp, "https://modelcontextprotocol.io", 2.0)

    # 6. cloud
    providers = (settings or {}).get("providers") or []
    cloud_specs = [
        ("cloud:gemini", "Gemini (Google)", "https://aistudio.google.com/apikey", lambda p: p.get("engine") == "gemini"),
        (
            "cloud:openai",
            "OpenAI (ChatGPT)",
            "https://platform.openai.com/api-keys",
            lambda p: (p.get("engine") in ("openai", "openai_compat")) and ("openai" in str(p.get("endpoint") or p.get("name") or p.get("id") or "").lower()),
        ),
        ("cloud:anthropic", "Claude (Anthropic)", "https://console.anthropic.com/", lambda p: p.get("engine") == "anthropic"),
    ]
    for cid, clabel, curl, matcher in cloud_specs:
        matches = [p for p in providers if p.get("kind") != "local" and str(p.get("api_key") or "").strip() and matcher(p)]
        configured = len(matches) > 0
        _add(cid, clabel, "cloud", configured, configured, curl, 0.0, model_count=len(matches))

    return out


def discover_local_environment(
    endpoints: list[dict[str, Any]] | None = None,
    settings: dict[str, Any] | None = None,
    hardware: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Query local AI runtimes (Ollama, LM Studio, Colibri, vLLM, Jan, KoboldCpp, oobabooga, LocalAI, GPT4All, llama.cpp) without loading models."""
    hw_data = hardware
    if hw_data is None:
        try:
            from app.ai.hardware import detect_hardware

            hw_data = detect_hardware()
        except Exception:
            hw_data = {}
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
        install_info = detect_engine_installation(tid, bin_names)
        installed = bool(install_info["installed"])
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
                            "category": "model",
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
                    lm_ram_ok = False
                    lm_loaded_lower: set[str] = set()
                    if tid == "lmstudio":
                        lm_ram_ok, lm_loaded_lower, lm_loaded_list = _probe_lmstudio_ram_models(base_url, timeout=0.6)
                        if lm_ram_ok:
                            ram_supported = True
                            running_models_for_engine = lm_loaded_list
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
                                "category": "model",
                                "name": f"{label} ({raw_id})",
                                "kind": "local",
                                "engine": "openai_compat",
                                "endpoint": base_url,
                                "model": raw_id,
                                "role": _infer_model_role(raw_id),
                                "size_bytes": 0,
                                "in_ram": (raw_id.lower() in lm_loaded_lower) if lm_ram_ok else None,
                            }
                        )
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            reachable = False

        if not reachable and tid == "lmstudio" and install_info.get("model_dirs"):
            for dm in _scan_lmstudio_disk_models(base_url, install_info["model_dirs"]):
                if dm["id"] in seen_ids:
                    continue
                seen_ids.add(dm["id"])
                count_for_engine += 1
                discovered.append(dm)

        state = "listening" if reachable else ("stopped" if installed else "missing")
        compat = evaluate_engine_compatibility(target, hw_data)
        engines_status.append(
            {
                "id": tid,
                "label": label,
                "category": str(target.get("category") or "runtime"),
                "engine": engine,
                "url": base_url,
                "reachable": reachable,
                "installed": installed,
                "bin_path": install_info.get("bin_path", ""),
                "app_path": install_info.get("app_path", ""),
                "state": state,
                "model_count": count_for_engine,
                "can_pull": bool(target.get("can_pull", False)) or (tid == "lmstudio" and bool(install_info.get("bin_path"))),
                "can_autostart": bool(target.get("can_autostart", False)),
                "ram_status_endpoint": str(target.get("ram_status_endpoint", "")),
                "ram_supported": ram_supported,
                "running_models": running_models_for_engine,
                "download_url": str(target.get("download_url", "")),
                "hw_compatible": compat["hw_compatible"],
                "hw_status": compat["hw_status"],
                "hw_reason": compat["hw_reason"],
                "priority": int(target.get("priority", 3)),
            }
        )

    # Also include standalone GGUF models on disk
    llama_bin = find_llama_cpp_binary()
    standalone_models = list_standalone_gguf_models()
    for sm in standalone_models:
        if sm["id"] not in seen_ids:
            seen_ids.add(sm["id"])
            sm["category"] = "model"
            sm["role"] = _infer_model_role(sm["model"])
            sm["in_ram"] = False
            discovered.append(sm)
    has_llama_bin = bool(llama_bin)
    llama_spec = {"min_ram_gb": 5.5, "requires_gpu": False}
    llama_compat = evaluate_engine_compatibility(llama_spec, hw_data)
    engines_status.append(
        {
            "id": "llama_cpp",
            "label": "Standalone llama.cpp (GGUF)",
            "category": "runtime",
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
            "download_url": "https://github.com/ggerganov/llama.cpp/releases",
            "hw_compatible": llama_compat["hw_compatible"],
            "hw_status": llama_compat["hw_status"],
            "hw_reason": llama_compat["hw_reason"],
            "priority": 3,
        }
    )

    engines_status.extend(_build_extra_category_entries(settings, hw_data))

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

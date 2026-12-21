"""Cross-platform hardware analysis, system gate, and local AI model recommendations."""

from __future__ import annotations

import ctypes
import os
import platform
import re
import shutil
import subprocess
from typing import Any

MIN_TOTAL_RAM_GB = 5.5
MIN_CPU_CORES = 2

# Catalog of supported local models with approximate quantized sizes
MODEL_CATALOG: list[dict[str, Any]] = [
    {
        "id": "qwen2.5-coder:14b",
        "label": "Qwen2.5-Coder-14B-Instruct",
        "role": "sql",
        "size_gb": 9.0,
        "quant": "4-bit / Q4_K_M",
        "ollama_tag": "qwen2.5-coder:14b",
        "lmstudio_id": "Qwen/Qwen2.5-Coder-14B-Instruct-GGUF (Q4_K_M / MLX)",
        "gguf_repo": "Qwen/Qwen2.5-Coder-14B-Instruct-GGUF",
        "gguf_file": "qwen2.5-coder-14b-instruct-q4_k_m.gguf",
        "note": "Ottimale per Apple Silicon 16+ GB RAM unificata.",
    },
    {
        "id": "qwen2.5-coder:7b",
        "label": "Qwen2.5-Coder-7B",
        "role": "sql",
        "size_gb": 4.7,
        "quant": "Q4_K_M",
        "ollama_tag": "qwen2.5-coder:7b",
        "lmstudio_id": "Qwen/Qwen2.5-Coder-7B-Instruct-GGUF (Q4_K_M)",
        "gguf_repo": "Qwen/Qwen2.5-Coder-7B-Instruct-GGUF",
        "gguf_file": "qwen2.5-coder-7b-instruct-q4_k_m.gguf",
        "note": "Alternativa leggera per Mac Apple Silicon.",
    },
    {
        "id": "qwen2.5-coder:3b",
        "label": "Qwen2.5-Coder-3B-Instruct",
        "role": "sql",
        "size_gb": 2.0,
        "quant": "Q4_K_M",
        "ollama_tag": "qwen2.5-coder:3b",
        "lmstudio_id": "Qwen/Qwen2.5-Coder-3B-Instruct-GGUF (Q4_K_M)",
        "gguf_repo": "Qwen/Qwen2.5-Coder-3B-Instruct-GGUF",
        "gguf_file": "qwen2.5-coder-3b-instruct-q4_k_m.gguf",
        "note": "Principale SQL per PC Windows 8 GB RAM CPU-only (< 4 GB).",
    },
    {
        "id": "qwen2.5-coder:1.5b",
        "label": "Qwen2.5-Coder-1.5B-Instruct",
        "role": "sql",
        "size_gb": 1.0,
        "quant": "Q4_K_M (~1 GB) / Q8_0 (~1.6 GB)",
        "ollama_tag": "qwen2.5-coder:1.5b",
        "lmstudio_id": "Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF (Q4_K_M)",
        "gguf_repo": "Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF",
        "gguf_file": "qwen2.5-coder-1.5b-instruct-q4_k_m.gguf",
        "note": "Alternativa veloce per PC CPU-only con poca RAM libera.",
    },
    {
        "id": "sqlcoder:7b",
        "label": "SQLCoder 7B",
        "role": "sql",
        "size_gb": 4.5,
        "quant": "Q4_K_M",
        "ollama_tag": "sqlcoder:7b",
        "lmstudio_id": "defog/sqlcoder-7b-2 (GGUF Q4_K_M)",
        "gguf_repo": "defog/sqlcoder-7b-2",
        "gguf_file": "sqlcoder-7b-q4_k_m.gguf",
        "note": "Specializzato per query SQL complesse / inglese.",
    },
    {
        "id": "sqlcoder:15b",
        "label": "SQLCoder 15B",
        "role": "sql",
        "size_gb": 9.2,
        "quant": "Q4_K_M",
        "ollama_tag": "sqlcoder:15b",
        "lmstudio_id": "defog/sqlcoder-15b (GGUF Q4_K_M)",
        "gguf_repo": "",
        "gguf_file": "",
        "note": "Query SQL complesse (richiede >= 16 GB RAM).",
    },
    {
        "id": "sqlcoder:34b",
        "label": "SQLCoder 34B",
        "role": "sql",
        "size_gb": 20.0,
        "quant": "Q4_K_M",
        "ollama_tag": "sqlcoder:34b",
        "lmstudio_id": "defog/sqlcoder-34b-alpha (GGUF Q4_K_M)",
        "gguf_repo": "",
        "gguf_file": "",
        "note": "Query SQL avanzate (richiede >= 32 GB RAM).",
    },
    {
        "id": "llama3.1:8b",
        "label": "Llama 3.1 (8B)",
        "role": "text",
        "size_gb": 4.9,
        "quant": "Q4_K_M",
        "ollama_tag": "llama3.1:8b",
        "lmstudio_id": "lmstudio-community/Meta-Llama-3.1-8B-Instruct-GGUF (Q4_K_M)",
        "gguf_repo": "bartowski/Meta-Llama-3.1-8B-Instruct-GGUF",
        "gguf_file": "Meta-Llama-3.1-8B-Instruct-Q4_K_M.gguf",
        "note": "Ottimo per analisi del testo, sintesi e riformulazione.",
    },
    {
        "id": "gemma2:9b",
        "label": "Gemma 2 (9B)",
        "role": "text",
        "size_gb": 5.4,
        "quant": "Q4_K_M",
        "ollama_tag": "gemma2:9b",
        "lmstudio_id": "bartowski/gemma-2-9b-it-GGUF (Q4_K_M)",
        "gguf_repo": "bartowski/gemma-2-9b-it-GGUF",
        "gguf_file": "gemma-2-9b-it-Q4_K_M.gguf",
        "note": "Eccellente qualità in italiano per analisi del testo.",
    },
    {
        "id": "llama3.2:3b",
        "label": "Llama 3.2 (3B)",
        "role": "text",
        "size_gb": 2.0,
        "quant": "Q4_K_M",
        "ollama_tag": "llama3.2:3b",
        "lmstudio_id": "bartowski/Llama-3.2-3B-Instruct-GGUF (Q4_K_M)",
        "gguf_repo": "bartowski/Llama-3.2-3B-Instruct-GGUF",
        "gguf_file": "Llama-3.2-3B-Instruct-Q4_K_M.gguf",
        "note": "Compatto per analisi del testo su PC Windows 8 GB CPU-only.",
    },
    {
        "id": "gemma2:2b",
        "label": "Gemma 2 (2B)",
        "role": "text",
        "size_gb": 1.6,
        "quant": "Q4_K_M",
        "ollama_tag": "gemma2:2b",
        "lmstudio_id": "bartowski/gemma-2-2b-it-GGUF (Q4_K_M)",
        "gguf_repo": "bartowski/gemma-2-2b-it-GGUF",
        "gguf_file": "gemma-2-2b-it-Q4_K_M.gguf",
        "note": "Leggero e veloce per analisi del testo su CPU 8 GB.",
    },
]

_CATALOG_BY_ID = {m["id"]: m for m in MODEL_CATALOG}


def _get_windows_ram_gb() -> tuple[float, float]:
    class _MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    stat = _MemoryStatusEx()
    stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
        gib = 1024 ** 3
        return round(stat.ullTotalPhys / gib, 2), round(stat.ullAvailPhys / gib, 2)
    return 0.0, 0.0


def _get_macos_ram_gb() -> tuple[float, float]:
    total_gb = 0.0
    avail_gb = 0.0
    try:
        out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=1.5).strip()
        total_gb = round(int(out) / (1024 ** 3), 2)
    except Exception:
        pass
    try:
        vm = subprocess.check_output(["vm_stat"], text=True, timeout=1.5)
        page_size = 4096
        m_ps = re.search(r"page size of (\d+) bytes", vm)
        if m_ps:
            page_size = int(m_ps.group(1))
        free_pages = 0
        for key in ("Pages free", "Pages inactive", "Pages speculative"):
            m = re.search(rf"{key}:\s+(\d+)", vm)
            if m:
                free_pages += int(m.group(1))
        if free_pages:
            avail_gb = round((free_pages * page_size) / (1024 ** 3), 2)
    except Exception:
        pass
    return total_gb, avail_gb


def _get_linux_ram_gb() -> tuple[float, float]:
    total_gb = 0.0
    avail_gb = 0.0
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            content = fh.read()
        m_tot = re.search(r"MemTotal:\s+(\d+)\s+kB", content)
        m_av = re.search(r"MemAvailable:\s+(\d+)\s+kB", content)
        if m_tot:
            total_gb = round(int(m_tot.group(1)) / (1024 ** 2), 2)
        if m_av:
            avail_gb = round(int(m_av.group(1)) / (1024 ** 2), 2)
    except OSError:
        pass
    return total_gb, avail_gb


def _detect_gpu(system_name: str, arch: str) -> tuple[str, bool]:
    if system_name == "Darwin" and arch in ("arm64", "aarch64"):
        return "Apple Silicon GPU (Memoria unificata)", True
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                text=True,
                timeout=1.5,
            ).strip()
            if out:
                return f"NVIDIA {out.splitlines()[0].strip()}", False
        except Exception:
            pass
    return "CPU-only (nessuna GPU dedicata rilevata)", False


def detect_hardware() -> dict[str, Any]:
    """Detect OS, architecture, RAM (total/available), CPU, and GPU/unified memory."""
    system_name = platform.system()
    arch = platform.machine().lower()
    is_apple_silicon = system_name == "Darwin" and arch in ("arm64", "aarch64")
    is_windows = system_name == "Windows"
    cpu_cores = os.cpu_count() or 1
    cpu_name = platform.processor() or arch

    if is_apple_silicon:
        try:
            brand = subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=1.5
            ).strip()
            if brand:
                cpu_name = brand
        except Exception:
            pass

    if is_windows:
        total_ram_gb, available_ram_gb = _get_windows_ram_gb()
    elif system_name == "Darwin":
        total_ram_gb, available_ram_gb = _get_macos_ram_gb()
    else:
        total_ram_gb, available_ram_gb = _get_linux_ram_gb()

    gpu_name, unified_memory = _detect_gpu(system_name, arch)

    return {
        "os": system_name,
        "os_release": platform.release(),
        "arch": arch,
        "is_apple_silicon": is_apple_silicon,
        "is_windows": is_windows,
        "cpu_cores": cpu_cores,
        "cpu_name": cpu_name,
        "gpu_name": gpu_name,
        "unified_memory": unified_memory,
        "total_ram_gb": total_ram_gb,
        "available_ram_gb": available_ram_gb,
    }


def evaluate_hardware_gate(hw: dict[str, Any]) -> dict[str, Any]:
    """Apply minimum hardware threshold for running local AI models."""
    total_ram = float(hw.get("total_ram_gb") or 0.0)
    avail_ram = float(hw.get("available_ram_gb") or 0.0)
    cores = int(hw.get("cpu_cores") or 0)

    if total_ram > 0 and total_ram < MIN_TOTAL_RAM_GB:
        return {
            "passed": False,
            "reason": (
                f"Hardware insufficiente per l'AI locale: rilevati {total_ram:.1f} GB di RAM totale "
                f"(minimo richiesto {MIN_TOTAL_RAM_GB:.1f} GB). Usa un provider Cloud oppure la ricerca deterministica."
            ),
        }
    if cores < MIN_CPU_CORES:
        return {
            "passed": False,
            "reason": (
                f"Hardware insufficiente per l'AI locale: rilevato {cores} core CPU "
                f"(minimo richiesto {MIN_CPU_CORES} core). Usa un provider Cloud."
            ),
        }
    warning = ""
    if 0 < avail_ram < 1.5:
        warning = (
            f"RAM disponibile molto bassa ({avail_ram:.1f} GB): chiudi altre applicazioni "
            "prima di avviare modelli locali o scegli un modello da 1.5B."
        )
    return {"passed": True, "reason": "", "warning": warning}


def get_recommended_profile(hw: dict[str, Any], gate: dict[str, Any]) -> dict[str, Any]:
    """Return recommended SQL + Text Analysis models and runtime constraints for this hardware."""
    if not gate.get("passed"):
        return {
            "profile_key": "insufficient",
            "profile_label": "Hardware non idoneo per AI locale",
            "sql_primary": None,
            "sql_alternative": None,
            "text_primary": None,
            "text_alternative": None,
            "constraints": {
                "max_model_size_gb": 0.0,
                "context_length": 2048,
                "compact_schema": True,
                "max_schema_tables": 3,
            },
            "alternatives": [],
        }

    total_ram = float(hw.get("total_ram_gb") or 0.0)
    is_apple = bool(hw.get("is_apple_silicon"))

    if is_apple and total_ram >= 14.0:
        profile_key = "apple_silicon_16gb"
        profile_label = f"Apple Silicon ({total_ram:.0f} GB RAM unificata)"
        sql_primary = _CATALOG_BY_ID["qwen2.5-coder:14b"]
        sql_alt = _CATALOG_BY_ID["qwen2.5-coder:7b"]
        text_primary = _CATALOG_BY_ID["llama3.1:8b"]
        text_alt = _CATALOG_BY_ID["gemma2:9b"]
        constraints = {
            "max_model_size_gb": 12.0,
            "context_length": 8192,
            "compact_schema": False,
            "max_schema_tables": 3,
        }
    elif is_apple:
        profile_key = "apple_silicon_8gb"
        profile_label = f"Apple Silicon ({total_ram:.0f} GB RAM unificata)"
        sql_primary = _CATALOG_BY_ID["qwen2.5-coder:7b"]
        sql_alt = _CATALOG_BY_ID["qwen2.5-coder:3b"]
        text_primary = _CATALOG_BY_ID["llama3.1:8b"]
        text_alt = _CATALOG_BY_ID["llama3.2:3b"]
        constraints = {
            "max_model_size_gb": 5.5,
            "context_length": 4096,
            "compact_schema": False,
            "max_schema_tables": 3,
        }
    else:
        profile_key = "windows_cpu_8gb"
        profile_label = (
            f"Windows ({total_ram:.0f} GB RAM, CPU-only)"
            if hw.get("is_windows")
            else f"Desktop ({total_ram:.0f} GB RAM, CPU-only)"
        )
        sql_primary = _CATALOG_BY_ID["qwen2.5-coder:3b"]
        sql_alt = _CATALOG_BY_ID["qwen2.5-coder:1.5b"]
        text_primary = _CATALOG_BY_ID["llama3.2:3b"]
        text_alt = _CATALOG_BY_ID["gemma2:2b"]
        constraints = {
            "max_model_size_gb": 4.0,
            "context_length": 2048,
            "compact_schema": True,
            "max_schema_tables": 3,
        }

    max_gb = constraints["max_model_size_gb"]

    def _with_fit(item: dict[str, Any] | None) -> dict[str, Any] | None:
        if item is None:
            return None
        return {**item, "fits_hardware": item["size_gb"] <= max_gb}

    alternatives = [_with_fit(item) for item in MODEL_CATALOG]

    return {
        "profile_key": profile_key,
        "profile_label": profile_label,
        "sql_primary": _with_fit(sql_primary),
        "sql_alternative": _with_fit(sql_alt),
        "text_primary": _with_fit(text_primary),
        "text_alternative": _with_fit(text_alt),
        "constraints": constraints,
        "alternatives": alternatives,
    }


def analyze_hardware() -> dict[str, Any]:
    """Run full hardware detection, gate check, and recommendation profile."""
    hw = detect_hardware()
    gate = evaluate_hardware_gate(hw)
    rec = get_recommended_profile(hw, gate)
    return {
        "hardware": hw,
        "gate": gate,
        "recommendation": rec,
    }

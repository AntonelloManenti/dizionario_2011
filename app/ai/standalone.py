"""Standalone llama.cpp (GGUF) and local engine model management helpers (lazy-start only)."""

from __future__ import annotations

import json
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from app.config import get_ssl_context, get_user_data_dir


def get_models_dir() -> Path:
    """Return the local directory where standalone GGUF models are stored."""
    path = get_user_data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def find_llama_cpp_binary() -> str | None:
    """Locate llama-cli or llama-server binary if installed in PATH or user data dir."""
    for name in ("llama-cli", "llama-cli.exe", "llama-server", "llama-server.exe", "main", "main.exe"):
        found = shutil.which(name)
        if found:
            return found
        local_bin = get_user_data_dir() / "bin" / name
        if local_bin.is_file():
            return str(local_bin)
    return None


def list_standalone_gguf_models() -> list[dict[str, Any]]:
    """List GGUF files stored in the standalone models directory."""
    models_dir = get_models_dir()
    out: list[dict[str, Any]] = []
    for f in sorted(models_dir.glob("*.gguf")):
        out.append(
            {
                "id": f"local:llama_cpp:{f.name}",
                "name": f"Standalone GGUF ({f.name})",
                "kind": "local",
                "engine": "llama_cpp",
                "endpoint": str(f),
                "model": f.name,
                "size_bytes": f.stat().st_size,
            }
        )
    return out


def download_gguf_model(url: str, filename: str, *, timeout: float = 300.0) -> Path:
    """Download a GGUF model file into the local standalone models directory."""
    safe_name = Path(filename).name
    if not safe_name.endswith(".gguf"):
        raise ValueError("Il file deve avere estensione .gguf")
    target = get_models_dir() / safe_name
    tmp_target = target.with_suffix(".gguf.part")
    req = urllib.request.Request(url, headers={"User-Agent": "dizionario_2011/1.0"})
    with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp, open(tmp_target, "wb") as out:
        shutil.copyfileobj(resp, out, length=1024 * 1024)
    tmp_target.replace(target)
    return target


def remove_standalone_gguf_model(filename: str) -> bool:
    """Delete a standalone GGUF model file from disk."""
    safe_name = Path(filename).name
    target = get_models_dir() / safe_name
    if target.is_file():
        target.unlink()
        return True
    return False


def call_llama_cpp(
    model_path_or_name: str,
    messages: list[dict[str, str]],
    system_prompt: str = "",
    *,
    context_length: int = 2048,
    timeout: float = 120.0,
) -> str:
    """Invoke standalone llama-cli on demand (lazy-start subprocess, exits after reply)."""
    binary = find_llama_cpp_binary()
    if not binary:
        raise RuntimeError(
            "Binario llama.cpp (llama-cli) non trovato. Installa llama.cpp o usa Ollama / LM Studio."
        )
    candidate = Path(model_path_or_name)
    if not candidate.is_file():
        candidate = get_models_dir() / candidate.name
    if not candidate.is_file():
        raise RuntimeError(f"File GGUF non trovato: {candidate}")

    prompt_parts: list[str] = []
    if system_prompt:
        prompt_parts.append(f"<|system|>\n{system_prompt}\n")
    for m in messages:
        role = m.get("role", "user")
        prompt_parts.append(f"<|{role}|>\n{m.get('content', '')}\n")
    prompt_parts.append("<|assistant|>\n")
    full_prompt = "".join(prompt_parts)

    cmd = [
        binary,
        "-m",
        str(candidate),
        "-c",
        str(max(512, int(context_length))),
        "-n",
        "1024",
        "--temp",
        "0.2",
        "-p",
        full_prompt,
        "--no-display-prompt",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:300]
        raise RuntimeError(f"Errore llama.cpp ({proc.returncode}): {err}")
    reply = (proc.stdout or "").strip()
    if not reply:
        raise RuntimeError("Risposta vuota da llama.cpp.")
    return reply


def pull_ollama_model(model_tag: str, base_url: str = "http://127.0.0.1:11434") -> dict[str, Any]:
    """Trigger Ollama model download via /api/pull (non-streaming)."""
    url = f"{base_url.rstrip('/')}/api/pull"
    body = json.dumps({"name": model_tag, "stream": False}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=600.0, context=get_ssl_context()) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return {"ok": True, "model": model_tag, "status": data.get("status", "success")}
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "error": f"Download Ollama fallito per {model_tag}: {exc}"}


def remove_ollama_model(model_tag: str, base_url: str = "http://127.0.0.1:11434") -> dict[str, Any]:
    """Uninstall an Ollama model via /api/delete."""
    url = f"{base_url.rstrip('/')}/api/delete"
    body = json.dumps({"name": model_tag}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="DELETE",
    )
    try:
        with urllib.request.urlopen(req, timeout=15.0, context=get_ssl_context()) as resp:
            raw = resp.read().decode("utf-8")
        return {"ok": True, "model": model_tag, "detail": raw}
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        return {"ok": False, "error": f"Rimozione Ollama fallita per {model_tag}: {exc}"}

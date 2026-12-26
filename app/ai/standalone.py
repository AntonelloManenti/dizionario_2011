"""Standalone llama.cpp (GGUF) and local engine model management helpers (lazy-start only)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from app.config import get_ssl_context, get_user_data_dir


class DownloadCancelledError(Exception):
    """Raised when a model download is cancelled by the user."""


def check_free_disk_space(required_gb: float = 1.0, target_dir: Path | None = None) -> tuple[bool, float]:
    """Return (has_enough_space, free_gb) for the target directory."""
    check_path = target_dir or get_models_dir()
    check_path.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(str(check_path))
    free_gb = round(usage.free / (1024 ** 3), 2)
    return (free_gb >= max(0.1, float(required_gb)), free_gb)


def get_models_dir() -> Path:
    """Return the local directory where standalone GGUF models are stored."""
    path = get_user_data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def find_llama_cpp_binary() -> str | None:
    """Locate llama-cli or llama-server binary if installed in PATH, user data dir, or macOS Homebrew dirs."""
    extra_dirs: list[Path] = [get_user_data_dir() / "bin"]
    if sys.platform == "darwin":
        extra_dirs.extend([Path("/opt/homebrew/bin"), Path("/usr/local/bin")])
    for name in ("llama-cli", "llama-cli.exe", "llama-server", "llama-server.exe", "main", "main.exe"):
        found = shutil.which(name)
        if found:
            return found
        for base_dir in extra_dirs:
            local_bin = base_dir / name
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


def download_gguf_model(
    url: str,
    filename: str,
    *,
    timeout: float = 300.0,
    progress_cb: Any = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Download a GGUF model file into the local standalone models directory."""
    safe_name = Path(filename).name
    if not safe_name.endswith(".gguf"):
        raise ValueError("Il file deve avere estensione .gguf")
    if cancel_event is not None and cancel_event.is_set():
        raise DownloadCancelledError("Download interrotto dall'utente.")
    target = get_models_dir() / safe_name
    tmp_target = target.with_suffix(".gguf.part")
    req = urllib.request.Request(url, headers={"User-Agent": "dizionario_2011/1.0"})
    cancelled = False
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp, open(tmp_target, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    raise DownloadCancelledError("Download interrotto dall'utente.")
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if progress_cb is not None:
                    pct = int((downloaded / total) * 100) if total > 0 else None
                    mb_done = downloaded / (1024 * 1024)
                    mb_tot = total / (1024 * 1024) if total > 0 else 0
                    msg = (
                        f"Download {safe_name}: {pct}% ({mb_done:.0f} / {mb_tot:.0f} MB)"
                        if total > 0
                        else f"Download {safe_name}: {mb_done:.0f} MB"
                    )
                    progress_cb(msg, pct)
        tmp_target.replace(target)
        return target
    except Exception:
        if tmp_target.exists():
            try:
                tmp_target.unlink()
            except OSError:
                pass
        raise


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
    cancel_event: threading.Event | None = None,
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
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + float(timeout)
    while proc.poll() is None:
        if cancel_event is not None and cancel_event.is_set():
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
            raise DownloadCancelledError("Elaborazione llama.cpp interrotta dall'utente.")
        if time.monotonic() > deadline:
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
            raise TimeoutError(f"Timeout llama.cpp dopo {timeout}s.")
        time.sleep(0.2)
    stdout_txt, stderr_txt = proc.communicate()
    if proc.returncode != 0:
        err = (stderr_txt or stdout_txt or "").strip()[:300]
        raise RuntimeError(f"Errore llama.cpp ({proc.returncode}): {err}")
    reply = (stdout_txt or "").strip()
    if not reply:
        raise RuntimeError("Risposta vuota da llama.cpp.")
    return reply


def pull_ollama_model(
    model_tag: str,
    base_url: str = "http://127.0.0.1:11434",
    *,
    progress_cb: Any = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Trigger Ollama model download via /api/pull with streaming progress."""
    if cancel_event is not None and cancel_event.is_set():
        return {"ok": False, "cancelled": True, "error": "Download interrotto dall'utente."}
    url = f"{base_url.rstrip('/')}/api/pull"
    body = json.dumps({"name": model_tag, "stream": True}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        last_status = "success"
        with urllib.request.urlopen(req, timeout=30.0, context=get_ssl_context()) as resp:
            for raw_line in resp:
                if cancel_event is not None and cancel_event.is_set():
                    resp.close()
                    try:
                        remove_ollama_model(model_tag, base_url=base_url)
                    except Exception:
                        pass
                    return {"ok": False, "cancelled": True, "error": "Download interrotto dall'utente."}
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("error"):
                    return {"ok": False, "error": f"Ollama: {ev['error']}"}
                st = str(ev.get("status") or "").strip()
                if st:
                    last_status = st
                total = int(ev.get("total") or 0)
                completed = int(ev.get("completed") or 0)
                if progress_cb is not None:
                    if total > 0:
                        pct = min(100, int((completed / total) * 100))
                        mb_done = completed / (1024 * 1024)
                        mb_tot = total / (1024 * 1024)
                        progress_cb(f"{model_tag}: {st} — {pct}% ({mb_done:.0f} / {mb_tot:.0f} MB)", pct)
                    elif st:
                        progress_cb(f"{model_tag}: {st}...", None)
        return {"ok": True, "model": model_tag, "status": last_status}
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


def list_running_ollama_models(base_url: str = "http://127.0.0.1:11434") -> list[dict[str, Any]]:
    """Return models currently loaded in RAM/VRAM by Ollama via GET /api/ps."""
    url = f"{base_url.rstrip('/')}/api/ps"
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=1.5, context=get_ssl_context()) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        out: list[dict[str, Any]] = []
        for m in data.get("models") or []:
            name = str(m.get("name") or m.get("model") or "").strip()
            if not name:
                continue
            size_bytes = int(m.get("size") or 0)
            out.append({
                "name": name,
                "size_gb": round(size_bytes / (1024 ** 3), 2) if size_bytes > 0 else 0.0,
            })
        return out
    except Exception:
        return []


def unload_ollama_model(model_tag: str, base_url: str = "http://127.0.0.1:11434") -> dict[str, Any]:
    """Immediately unload an Ollama model from RAM/VRAM using keep_alive=0."""
    url = f"{base_url.rstrip('/')}/api/generate"
    body = json.dumps({"model": model_tag, "keep_alive": 0}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10.0, context=get_ssl_context()) as resp:
            resp.read()
        return {"ok": True, "model": model_tag}
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        return {"ok": False, "model": model_tag, "error": str(exc)}


def load_ollama_model(
    model_tag: str,
    base_url: str = "http://127.0.0.1:11434",
    keep_alive: str = "10m",
) -> dict[str, Any]:
    """Preload an Ollama model into RAM/VRAM on demand without generating text."""
    url = f"{base_url.rstrip('/')}/api/generate"
    body = json.dumps({"model": model_tag, "keep_alive": keep_alive, "stream": False}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120.0, context=get_ssl_context()) as resp:
            resp.read()
        return {"ok": True, "model": model_tag}
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        return {"ok": False, "model": model_tag, "error": str(exc)}


def unload_all_ollama_models(base_url: str = "http://127.0.0.1:11434") -> dict[str, Any]:
    """Unload all currently running Ollama models from RAM/VRAM."""
    running = list_running_ollama_models(base_url=base_url)
    unloaded: list[str] = []
    errors: list[str] = []
    for m in running:
        res = unload_ollama_model(m["name"], base_url=base_url)
        if res.get("ok"):
            unloaded.append(m["name"])
        else:
            errors.append(f"{m['name']}: {res.get('error', 'errore')}")
    return {"ok": len(errors) == 0, "unloaded": unloaded, "errors": errors}

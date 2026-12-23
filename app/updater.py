"""Auto-updater client for GitHub Releases (latest.json) with DB preservation."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from app import __version__
from app.config import get_ssl_context, get_ssl_diagnostics, get_user_data_dir, get_user_db_path

DEFAULT_REPO = os.environ.get("DIZIONARIO_GITHUB_REPO", "AntonelloManenti/dizionario_2011")


def parse_version(ver: str) -> tuple[tuple[int, ...], str]:
    """Parse semver string like '0.2.0' or 'v0.2.0-beta.1' into comparable tuple."""
    clean = ver.strip().lstrip("vV")
    if "-" in clean:
        core, pre = clean.split("-", 1)
    else:
        core, pre = clean, ""
    nums = tuple(int(p) for p in core.split(".") if p.isdigit())
    return nums, pre


def is_newer_version(remote_ver: str, current_ver: str = __version__) -> bool:
    """Return True if remote_ver is strictly newer than current_ver."""
    r_nums, r_pre = parse_version(remote_ver)
    c_nums, c_pre = parse_version(current_ver)
    if r_nums != c_nums:
        return r_nums > c_nums
    # Stable (no pre-release) is newer than pre-release of same core version
    if c_pre and not r_pre:
        return True
    if not c_pre and r_pre:
        return False
    return r_pre > c_pre


def get_platform_key() -> str:
    """Return the manifest platform key for Windows x64 or macOS arm64."""
    if sys.platform == "win32":
        return "windows-x86_64"
    if sys.platform == "darwin":
        return "macos-aarch64"
    return f"{sys.platform}-unknown"


def get_manifest_url(repo: str = DEFAULT_REPO) -> str:
    """Return the latest.json URL on GitHub Releases."""
    override = os.environ.get("DIZIONARIO_UPDATE_URL")
    if override:
        return override
    if "<owner>" in repo:
        return ""
    return f"https://github.com/{repo}/releases/latest/download/latest.json"


def check_for_updates(
    repo: str = DEFAULT_REPO,
    current_version: str = __version__,
    timeout: float = 6.0,
) -> dict[str, Any]:
    """Fetch latest.json from GitHub Releases and compare against current_version."""
    url = get_manifest_url(repo)
    if not url:
        return {
            "ok": False,
            "update_available": False,
            "current_version": current_version,
            "message": "Repository GitHub non configurata per gli aggiornamenti.",
        }

    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": f"dizionario_2011/{current_version}", "Accept": "application/json"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
            manifest = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "update_available": False,
            "current_version": current_version,
            "ssl_info": get_ssl_diagnostics(),
            "message": f"Impossibile verificare aggiornamenti: {exc}",
        }

    remote_ver = str(manifest.get("version") or "").strip()
    if not remote_ver:
        return {
            "ok": False,
            "update_available": False,
            "current_version": current_version,
            "message": "Manifest latest.json non valido.",
        }

    plat_key = get_platform_key()
    plat_info = (manifest.get("platforms") or {}).get(plat_key) or {}
    if not is_newer_version(remote_ver, current_version):
        return {
            "ok": True,
            "update_available": False,
            "current_version": current_version,
            "latest_version": remote_ver,
            "message": "L'app è già aggiornata all'ultima versione.",
        }

    return {
        "ok": True,
        "update_available": True,
        "current_version": current_version,
        "latest_version": remote_ver,
        "notes": manifest.get("notes", ""),
        "download_url": plat_info.get("url", ""),
        "sha256": plat_info.get("sha256", ""),
        "platform": plat_key,
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


_progress_lock = threading.Lock()
_update_progress: dict[str, Any] = {
    "active": False,
    "phase": "idle",
    "percent": 0,
    "downloaded_bytes": 0,
    "total_bytes": 0,
    "message": "",
    "error": "",
}


def get_update_progress() -> dict[str, Any]:
    """Return a snapshot of the current update download/verification progress."""
    with _progress_lock:
        return dict(_update_progress)


def _set_update_progress(**kwargs: Any) -> None:
    with _progress_lock:
        _update_progress.update(kwargs)


def download_and_verify_update(download_url: str, expected_sha256: str = "") -> Path:
    """Download the installer/dmg to a temp directory and verify SHA-256 if provided."""
    if not download_url:
        raise ValueError("URL di download mancante nel manifest.")

    _set_update_progress(
        active=True,
        phase="downloading",
        percent=0,
        downloaded_bytes=0,
        total_bytes=0,
        message="Connessione al server di aggiornamento...",
        error="",
    )

    filename = download_url.rsplit("/", 1)[-1] or "dizionario_2011_update"
    dest = Path(tempfile.gettempdir()) / filename
    req = urllib.request.Request(download_url, headers={"User-Agent": f"dizionario_2011/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=120.0, context=get_ssl_context()) as resp, dest.open("wb") as out:
            ctype = str(resp.headers.get("Content-Type") or "").lower() if hasattr(resp, "headers") and resp.headers else ""
            if "text/html" in ctype:
                raise ValueError(f"Download non valido: il server ha restituito una pagina HTML ({ctype}).")
            raw_len = str(resp.headers.get("Content-Length") or "").strip() if hasattr(resp, "headers") and resp.headers else ""
            total_bytes = int(raw_len) if raw_len.isdigit() else 0
            downloaded = 0
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if total_bytes > 0:
                    pct = min(99, int(downloaded * 100 / total_bytes))
                    mb_done = downloaded / (1024 * 1024)
                    mb_tot = total_bytes / (1024 * 1024)
                    msg = f"Download in corso... {pct}% ({mb_done:.1f} / {mb_tot:.1f} MB)"
                else:
                    pct = 0
                    mb_done = downloaded / (1024 * 1024)
                    msg = f"Download in corso... ({mb_done:.1f} MB scaricati)"
                _set_update_progress(
                    active=True,
                    phase="downloading",
                    percent=pct,
                    downloaded_bytes=downloaded,
                    total_bytes=total_bytes,
                    message=msg,
                )

        file_size = dest.stat().st_size if dest.is_file() else 0
        if file_size == 0:
            dest.unlink(missing_ok=True)
            raise ValueError("Download fallito: file scaricato vuoto (0 byte).")

        with dest.open("rb") as head_f:
            head = head_f.read(64).lstrip().lower()
        if head.startswith(b"<!doctype") or head.startswith(b"<html"):
            dest.unlink(missing_ok=True)
            raise ValueError(f"Download non valido: ricevuto contenuto HTML invece del pacchetto ({file_size} byte).")

        _set_update_progress(
            active=True,
            phase="verifying",
            percent=99,
            downloaded_bytes=file_size,
            total_bytes=total_bytes or file_size,
            message="Verifica integrità SHA-256 in corso... 99%",
        )
        expected = expected_sha256.strip().lower()
        if expected:
            actual = _sha256_file(dest).strip().lower()
            if actual != expected:
                dest.unlink(missing_ok=True)
                raise ValueError(
                    f"Checksum SHA-256 non valido (atteso: {expected}, ottenuto: {actual}, dimensione: {file_size} byte)."
                )

        _set_update_progress(
            active=False,
            phase="installing",
            percent=100,
            downloaded_bytes=file_size,
            total_bytes=total_bytes or file_size,
            message="Download completato (100%). Avvio installazione...",
        )
        return dest
    except Exception as exc:
        _set_update_progress(
            active=False,
            phase="error",
            error=str(exc),
            message=f"Errore: {exc}",
        )
        raise


def launch_installer_and_exit(installer_path: Path, *, relaunch: bool = True) -> None:
    """Launch platform installer to replace ONLY app binaries (never user data/DB) and exit."""
    if sys.platform == "win32":
        # Inno Setup silent upgrade: updates {app} binaries, leaves %LOCALAPPDATA%\dizionario_2011\mereghetti_full.db untouched
        cmd = [str(installer_path), "/SILENT", "/CLOSEAPPLICATIONS", "/desktopicon=0", f"/relaunch={'1' if relaunch else '0'}"]
        subprocess.Popen(
            cmd,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
            close_fds=True,
        )
        os._exit(0)
    elif sys.platform == "darwin":
        # Mount .dmg, replace .app bundle in /Applications, unmount and optionally relaunch
        mount_point = Path(tempfile.mkdtemp(prefix="dizionario_dmg_"))
        subprocess.run(["hdiutil", "attach", str(installer_path), "-mountpoint", str(mount_point), "-nobrowse", "-quiet"], check=True)
        src_app = mount_point / "Il Mestolo 2011.app"
        dst_app = Path("/Applications/Il Mestolo 2011.app")
        lsregister = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
        relaunch_cmd = f" && open -a '{dst_app}'" if relaunch else ""
        script = (
            f"sleep 1 && rm -rf '{dst_app}' && cp -R '{src_app}' '{dst_app}' "
            f"&& touch '{dst_app}' "
            f"&& ('{lsregister}' -f '{dst_app}' >/dev/null 2>&1 || true) "
            f"&& hdiutil detach '{mount_point}' -quiet{relaunch_cmd}"
        )
        subprocess.Popen(["/bin/sh", "-c", script], start_new_session=True)
        os._exit(0)
    else:
        raise OSError("Auto-aggiornamento supportato solo su Windows x64 e macOS arm64.")


def cleanup_user_data(*, keep_db: bool, data_dir: Path | None = None, db_path: Path | None = None) -> None:
    """Remove local settings/cache, preserving mereghetti_full.db when keep_db=True."""
    target_dir = data_dir or get_user_data_dir()
    target_db = db_path or get_user_db_path()
    if not target_dir.exists():
        return
    if not keep_db:
        shutil.rmtree(target_dir, ignore_errors=True)
        return
    for item in target_dir.iterdir():
        if item.resolve() == target_db.resolve():
            continue
        if item.is_dir():
            shutil.rmtree(item, ignore_errors=True)
        else:
            item.unlink(missing_ok=True)


def uninstall_app(*, keep_db: bool = False) -> dict[str, Any]:
    """Trigger OS uninstaller (Windows) or Trash move (macOS), respecting keep_db."""
    cleanup_user_data(keep_db=keep_db)

    if sys.platform == "win32":
        candidates = [
            Path(sys.executable).resolve().parent / "unins000.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Il Mestolo 2011" / "unins000.exe",
        ]
        uninstaller = next((p for p in candidates if p.is_file()), None)
        if uninstaller:
            subprocess.Popen(
                [str(uninstaller)],
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
            )
            return {"ok": True, "exit_app": True, "message": "Programma di disinstallazione avviato."}
        return {
            "ok": True,
            "exit_app": False,
            "message": "Dati locali rimossi. Se l'app è in esecuzione da sorgente, chiudi la finestra.",
        }

    if sys.platform == "darwin":
        app_bundle = Path("/Applications/Il Mestolo 2011.app")
        if app_bundle.exists():
            subprocess.Popen(
                [
                    "osascript",
                    "-e",
                    'tell application "Finder" to delete POSIX file "/Applications/Il Mestolo 2011.app"',
                ],
                start_new_session=True,
            )
            return {"ok": True, "exit_app": True, "message": "Il Mestolo 2011.app spostato nel Cestino."}
        return {
            "ok": True,
            "exit_app": True,
            "message": "Trascina Il Mestolo 2011.app dalla cartella Applicazioni nel Cestino per completare.",
        }

    return {"ok": True, "exit_app": False, "message": "Pulizia completata."}

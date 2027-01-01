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
from app.config import (
    IS_BETA,
    get_ssl_context,
    get_ssl_diagnostics,
    get_user_data_dir,
    get_user_db_path,
)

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


def get_manifest_url(repo: str = DEFAULT_REPO, *, is_beta: bool | None = None) -> str:
    """Return the latest.json (stable) or latest-beta.json (beta) URL on GitHub Releases."""
    beta_mode = IS_BETA if is_beta is None else is_beta
    override = os.environ.get("DIZIONARIO_UPDATE_URL")
    if override:
        return override
    if "<owner>" in repo:
        return ""
    if beta_mode:
        return f"https://api.github.com/repos/{repo}/releases?per_page=15"
    return f"https://github.com/{repo}/releases/latest/download/latest.json"


def _fetch_beta_manifest(releases_api_url: str, current_version: str, timeout: float) -> dict[str, Any]:
    """Fetch latest-beta.json from the most recent GitHub pre-release."""
    req = urllib.request.Request(
        releases_api_url,
        headers={
            "User-Agent": f"Mestolo2011Beta/{current_version}",
            "Accept": "application/vnd.github+json",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
        releases = json.loads(resp.read().decode("utf-8"))
    if not isinstance(releases, list):
        return {}
    for rel in releases:
        if not isinstance(rel, dict) or not rel.get("prerelease") or rel.get("draft"):
            continue
        assets = rel.get("assets") or []
        for asset in assets:
            if isinstance(asset, dict) and asset.get("name") == "latest-beta.json":
                dl_url = str(asset.get("browser_download_url") or "").strip()
                if not dl_url:
                    continue
                m_req = urllib.request.Request(
                    dl_url,
                    headers={"User-Agent": f"Mestolo2011Beta/{current_version}", "Accept": "application/json"},
                    method="GET",
                )
                with urllib.request.urlopen(m_req, timeout=timeout, context=get_ssl_context()) as m_resp:
                    manifest = json.loads(m_resp.read().decode("utf-8"))
                    return manifest if isinstance(manifest, dict) else {}
    return {}


def check_for_updates(
    repo: str = DEFAULT_REPO,
    current_version: str = __version__,
    timeout: float = 6.0,
    *,
    is_beta: bool | None = None,
) -> dict[str, Any]:
    """Fetch update manifest from GitHub Releases and compare against current_version."""
    beta_mode = ("-beta" in current_version.lower()) if is_beta is None else is_beta
    url = get_manifest_url(repo, is_beta=beta_mode)
    if not url:
        return {
            "ok": False,
            "update_available": False,
            "current_version": current_version,
            "channel": "beta" if beta_mode else "stable",
            "message": "Repository GitHub non configurata per gli aggiornamenti.",
        }

    try:
        if beta_mode and "api.github.com/repos/" in url and "/releases" in url:
            manifest = _fetch_beta_manifest(url, current_version, timeout)
            if not manifest:
                return {
                    "ok": True,
                    "update_available": False,
                    "current_version": current_version,
                    "channel": "beta",
                    "message": "Nessuna release beta disponibile al momento.",
                }
        else:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": f"Mestolo2011/{current_version}", "Accept": "application/json"},
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=timeout, context=get_ssl_context()) as resp:
                manifest = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "update_available": False,
            "current_version": current_version,
            "channel": "beta" if beta_mode else "stable",
            "ssl_info": get_ssl_diagnostics(),
            "message": f"Impossibile verificare aggiornamenti: {exc}",
        }

    remote_ver = str(manifest.get("version") or "").strip()
    if not remote_ver:
        return {
            "ok": False,
            "update_available": False,
            "current_version": current_version,
            "channel": "beta" if beta_mode else "stable",
            "message": "Manifest di aggiornamento non valido.",
        }

    plat_key = get_platform_key()
    plat_info = (manifest.get("platforms") or {}).get(plat_key) or {}
    if not is_newer_version(remote_ver, current_version):
        return {
            "ok": True,
            "update_available": False,
            "current_version": current_version,
            "latest_version": remote_ver,
            "channel": "beta" if beta_mode else "stable",
            "message": "L'app è già aggiornata all'ultima versione" + (" beta." if beta_mode else "."),
        }

    return {
        "ok": True,
        "update_available": True,
        "current_version": current_version,
        "latest_version": remote_ver,
        "channel": "beta" if beta_mode else "stable",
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
_update_cancel_event = threading.Event()


class UpdateCancelledError(RuntimeError):
    """Raised when the user cancels an in-progress update download."""


def cancel_update_download() -> None:
    """Signal the active update download loop to abort and clean up."""
    _update_cancel_event.set()
    _set_update_progress(
        active=False,
        phase="cancelling",
        message="Annullamento aggiornamento in corso...",
    )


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

    _update_cancel_event.clear()
    _set_update_progress(
        active=True,
        phase="downloading",
        percent=0,
        downloaded_bytes=0,
        total_bytes=0,
        message="Connessione al server di aggiornamento...",
        error="",
    )

    filename = download_url.rsplit("/", 1)[-1] or "mestolo_2011_update"
    dest = Path(tempfile.gettempdir()) / filename
    req = urllib.request.Request(download_url, headers={"User-Agent": f"Mestolo2011/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=120.0, context=get_ssl_context()) as resp, dest.open("wb") as out:
            ctype = str(resp.headers.get("Content-Type") or "").lower() if hasattr(resp, "headers") and resp.headers else ""
            if "text/html" in ctype:
                raise ValueError(f"Download non valido: il server ha restituito una pagina HTML ({ctype}).")
            raw_len = str(resp.headers.get("Content-Length") or "").strip() if hasattr(resp, "headers") and resp.headers else ""
            total_bytes = int(raw_len) if raw_len.isdigit() else 0
            downloaded = 0
            while True:
                if _update_cancel_event.is_set():
                    out.close()
                    dest.unlink(missing_ok=True)
                    _set_update_progress(
                        active=False,
                        phase="cancelled",
                        percent=0,
                        downloaded_bytes=0,
                        total_bytes=0,
                        message="Aggiornamento annullato.",
                        error="",
                    )
                    raise UpdateCancelledError("Download annullato dall'utente.")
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

        if _update_cancel_event.is_set():
            dest.unlink(missing_ok=True)
            _set_update_progress(
                active=False,
                phase="cancelled",
                percent=0,
                downloaded_bytes=0,
                total_bytes=0,
                message="Aggiornamento annullato.",
                error="",
            )
            raise UpdateCancelledError("Download annullato dall'utente.")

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
        # Mount .dmg, replace .app bundle in /Applications, clean legacy bundles, unmount and optionally relaunch
        mount_point = Path(tempfile.mkdtemp(prefix="dizionario_dmg_"))
        subprocess.run(["hdiutil", "attach", str(installer_path), "-mountpoint", str(mount_point), "-nobrowse", "-quiet"], check=True)
        src_app = mount_point / "Mestolo 2011.app"
        dst_app = Path("/Applications/Mestolo 2011.app")
        legacy_apps = [
            Path("/Applications/Il Mestolo 2011.app"),
            Path("/Applications/Mereghetti 2011.app"),
            Path.home() / "Applications" / "Il Mestolo 2011.app",
            Path.home() / "Applications" / "Mereghetti 2011.app",
        ]
        lsregister = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
        legacy_cleanup_cmds = " ; ".join(
            f"( '{lsregister}' -u '{lp}' >/dev/null 2>&1 || true; rm -rf '{lp}' >/dev/null 2>&1 || true )"
            for lp in legacy_apps
        )
        relaunch_cmd = f" && open -n -a '{dst_app}'" if relaunch else ""
        script = (
            f"sleep 2 "
            f"&& (pkill -f 'Il Mestolo 2011.app' >/dev/null 2>&1 || true) "
            f"&& (pkill -f 'Mereghetti 2011.app' >/dev/null 2>&1 || true) "
            f"&& rm -rf '{dst_app}' "
            f"&& cp -R '{src_app}' '{dst_app}' "
            f"&& touch '{dst_app}' "
            f"&& (xattr -cr '{dst_app}' >/dev/null 2>&1 || true) "
            f"&& ( {legacy_cleanup_cmds} ) "
            f"&& ('{lsregister}' -f '{dst_app}' >/dev/null 2>&1 || true) "
            f"&& (hdiutil detach '{mount_point}' -quiet || hdiutil detach '{mount_point}' -force -quiet || true) "
            f"&& (rmdir '{mount_point}' >/dev/null 2>&1 || true)"
            f"{relaunch_cmd}"
        )
        subprocess.Popen(["/bin/sh", "-c", script], start_new_session=True)
        os._exit(0)
    else:
        raise OSError("Auto-aggiornamento supportato solo su Windows x64 e macOS arm64.")


_LEGACY_NAMES = ("Il Mestolo 2011", "Il mestolo 2011", "Mereghetti 2011", "dizionario_2011")


def _safe_remove_path(target: Path, removed: list[str], errors: list[str]) -> None:
    try:
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists() or target.is_symlink():
            target.unlink()
        else:
            return
        removed.append(str(target))
    except OSError as exc:
        msg = f"Impossibile rimuovere {target}: {exc}"
        errors.append(msg)
        sys.stderr.write(f"[legacy cleanup] {msg}\n")


def cleanup_legacy_installations(
    *,
    platform_name: str | None = None,
    new_app_exists: bool | None = None,
    app_dirs: list[Path] | None = None,
    shortcut_dirs: list[Path] | None = None,
    user_data_dir: Path | None = None,
    clean_registry: bool = True,
) -> dict[str, Any]:
    """Safely & idempotently remove legacy 'Il Mestolo 2011' app binaries/shortcuts without touching user DB/data."""
    plat = platform_name if platform_name is not None else sys.platform
    protected_dir = (user_data_dir or get_user_data_dir()).resolve()
    removed: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []

    def _is_protected(p: Path) -> bool:
        try:
            rp = p.resolve()
            return rp == protected_dir or protected_dir in rp.parents
        except OSError:
            return False

    if plat == "win32":
        home = Path.home()
        local_appdata = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        prog_files = Path(os.environ.get("ProgramFiles") or (home / "Programs"))
        appdata = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))

        base_app_dirs = app_dirs if app_dirs is not None else [prog_files, local_appdata / "Programs"]
        if new_app_exists is None:
            has_new = any((d / "Mestolo 2011").exists() for d in base_app_dirs)
        else:
            has_new = bool(new_app_exists)

        if not has_new:
            return {"ok": True, "removed": [], "skipped": ["new_app_not_installed"], "errors": []}

        # Remove legacy shortcuts (.lnk) on Desktop and Start Menu (user + all-users)
        program_data = Path(os.environ.get("ProgramData") or r"C:\ProgramData")
        public_dir = Path(os.environ.get("PUBLIC") or r"C:\Users\Public")
        base_shortcuts = shortcut_dirs if shortcut_dirs is not None else [
            home / "Desktop",
            public_dir / "Desktop",
            appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            program_data / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        ]
        for sdir in base_shortcuts:
            if not sdir.is_dir():
                continue
            for name in _LEGACY_NAMES:
                lnk = sdir / f"{name}.lnk"
                if lnk.exists() and not _is_protected(lnk):
                    _safe_remove_path(lnk, removed, errors)
                sub = sdir / name
                if sub.is_dir() and not _is_protected(sub):
                    _safe_remove_path(sub, removed, errors)

        # Remove legacy install folders (never user data dir!)
        for adir in base_app_dirs:
            for name in ("Il Mestolo 2011", "Mereghetti 2011"):
                old_dir = adir / name
                if old_dir.is_dir() and not _is_protected(old_dir):
                    _safe_remove_path(old_dir, removed, errors)

        # Best-effort remove legacy Inno Setup Uninstall registry key
        if clean_registry and sys.platform == "win32":
            try:
                import winreg

                for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                    for key_name in (
                        r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Il Mestolo 2011_is1",
                        r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Mereghetti 2011_is1",
                    ):
                        try:
                            winreg.DeleteKey(hive, key_name)
                            removed.append(f"registry:{key_name}")
                        except FileNotFoundError:
                            pass
                        except OSError as exc:
                            errors.append(f"Registro {key_name}: {exc}")
            except ImportError:
                pass

        return {"ok": len(errors) == 0, "removed": removed, "skipped": skipped, "errors": errors}

    if plat == "darwin":
        home = Path.home()
        base_app_dirs = app_dirs if app_dirs is not None else [Path("/Applications"), home / "Applications"]
        if new_app_exists is None:
            has_new = any((d / "Mestolo 2011.app").exists() for d in base_app_dirs)
        else:
            has_new = bool(new_app_exists)

        if not has_new:
            return {"ok": True, "removed": [], "skipped": ["new_app_not_installed"], "errors": []}

        lsregister = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
        is_live_darwin = sys.platform == "darwin" and app_dirs is None

        if is_live_darwin:
            for proc_pattern in ("Il Mestolo 2011.app", "Mereghetti 2011.app"):
                subprocess.run(["pkill", "-f", proc_pattern], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        for adir in base_app_dirs:
            for name in ("Il Mestolo 2011.app", "Mereghetti 2011.app"):
                old_app = adir / name
                if old_app.exists() and not _is_protected(old_app):
                    if is_live_darwin and Path(lsregister).is_file():
                        subprocess.run([lsregister, "-u", str(old_app)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    _safe_remove_path(old_app, removed, errors)
                    if is_live_darwin and old_app.exists():
                        # Fallback for root-owned legacy bundles in /Applications
                        safe_path = str(old_app).replace('"', '\\"')
                        subprocess.run(
                            [
                                "osascript",
                                "-e",
                                f'do shell script "rm -rf \\"{safe_path}\\"" with administrator privileges',
                            ],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                        if not old_app.exists():
                            removed.append(str(old_app))

        base_shortcuts = shortcut_dirs if shortcut_dirs is not None else [home / "Desktop"]
        for sdir in base_shortcuts:
            if not sdir.is_dir():
                continue
            for name in _LEGACY_NAMES:
                for candidate in (sdir / f"{name}.command", sdir / f"{name}.app", sdir / name):
                    if (candidate.exists() or candidate.is_symlink()) and not _is_protected(candidate):
                        _safe_remove_path(candidate, removed, errors)

        if is_live_darwin and removed and Path(lsregister).is_file():
            for adir in base_app_dirs:
                new_app = adir / "Mestolo 2011.app"
                if new_app.exists():
                    subprocess.run([lsregister, "-f", str(new_app)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        return {"ok": len(errors) == 0, "removed": removed, "skipped": skipped, "errors": errors}

    return {"ok": True, "removed": [], "skipped": ["unsupported_platform"], "errors": []}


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
        if IS_BETA:
            candidates = [
                Path(sys.executable).resolve().parent / "unins000.exe",
                Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Mestolo 2011 Beta" / "unins000.exe",
            ]
        else:
            candidates = [
                Path(sys.executable).resolve().parent / "unins000.exe",
                Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Mestolo 2011" / "unins000.exe",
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
        app_bundle = Path("/Applications/Mestolo 2011.app")
        if app_bundle.exists():
            subprocess.Popen(
                [
                    "osascript",
                    "-e",
                    'tell application "Finder" to delete POSIX file "/Applications/Mestolo 2011.app"',
                ],
                start_new_session=True,
            )
            return {"ok": True, "exit_app": True, "message": "Mestolo 2011.app spostato nel Cestino."}
        return {
            "ok": True,
            "exit_app": True,
            "message": "Trascina Mestolo 2011.app dalla cartella Applicazioni nel Cestino per completare.",
        }

    return {"ok": True, "exit_app": False, "message": "Pulizia completata."}

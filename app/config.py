"""Configuration, OS paths, and persistent AI/app settings for dizionario_2011."""

from __future__ import annotations

import json
import os
import ssl
import sys
from pathlib import Path
from typing import Any

APP_NAME = "dizionario_2011"
DB_FILENAME = "mereghetti_full.db"


def get_resource_root() -> Path:
    """Return the root directory containing bundled read-only assets."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def get_bundled_db_path() -> Path:
    """Return the path to the initial bundled database."""
    return get_resource_root() / "data" / "db" / DB_FILENAME


def get_user_data_dir() -> Path:
    """Return the writable per-user application data directory."""
    override = os.environ.get("DIZIONARIO_DATA_DIR")
    if override:
        path = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        path = base / APP_NAME
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_user_db_path() -> Path:
    """Return the writable user database path."""
    override = os.environ.get("DIZIONARIO_DB_PATH")
    if override:
        return Path(override)
    return get_user_data_dir() / DB_FILENAME


def get_settings_path() -> Path:
    """Return the path to the persistent JSON settings file."""
    return get_user_data_dir() / "settings.json"


DEFAULT_SETTINGS: dict[str, Any] = {
    "wizard_completed": False,
    "providers": [],  # list of {id, name, kind: 'local'|'cloud', engine, endpoint, api_key, model, enabled}
    "ignored_local_models": [],  # list of model identifiers ignored by user
    "fallback_order": [],  # ordered list of provider ids
    "tmdb_api_key": "",
    "omdb_api_key": "",
}


def load_settings(settings_path: Path | None = None) -> dict[str, Any]:
    """Load persistent settings from disk, returning defaults if missing."""
    path = settings_path or get_settings_path()
    if not path.is_file():
        return json.loads(json.dumps(DEFAULT_SETTINGS))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return json.loads(json.dumps(DEFAULT_SETTINGS))

    merged = json.loads(json.dumps(DEFAULT_SETTINGS))
    if isinstance(data, dict):
        merged.update(data)
    return merged


def get_ssl_context() -> ssl.SSLContext:
    """Build an SSLContext using certifi's CA bundle when available (fixes macOS bundle SSL)."""
    try:
        import certifi

        cafile = certifi.where()
        if cafile and os.path.isfile(cafile):
            return ssl.create_default_context(cafile=cafile)
    except ImportError:
        pass
    return ssl.create_default_context()


def save_settings(settings: dict[str, Any], settings_path: Path | None = None) -> dict[str, Any]:
    """Persist settings to disk as UTF-8 JSON."""
    path = settings_path or get_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    return settings

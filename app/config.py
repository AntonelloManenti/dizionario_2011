"""Configuration, OS paths, and persistent app settings for dizionario_2011."""

from __future__ import annotations

import json
import os
import ssl
import sys
from pathlib import Path
from typing import Any

from app import __version__

IS_BETA = "-beta" in __version__.lower()
APP_CHANNEL = "beta" if IS_BETA else "stable"
APP_DISPLAY_NAME = "Mestolo 2011 Beta" if IS_BETA else "Mestolo 2011"
APP_NAME = "dizionario_2011_beta" if IS_BETA else "dizionario_2011"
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
    "tmdb_api_key": "",
    "omdb_api_key": "",
    "youtube_api_key": "",
    "allow_ai_web_search": False,
    "imdb_last_updated": "",
    "imdb_stale_dismissed_until": "",
    "streaming_hub_url": "https://www.streaming-community.meme/",
    "streaming_channels_url": "https://raw.githubusercontent.com/Stream4me/addon/master/channels.json",
    "streaming_channels_last_updated": "",
    "streaming_fallback_enabled": True,
    "streaming_raiplay_enabled": True,
    "streaming_archive_enabled": True,
    "streaming_arte_enabled": False,
    "streaming_youtube_enabled": False,
    "streaming_free_official": {
        "raiplay": True,
        "mediaset_infinity": False,
        "pluto_tv": False,
        "rakuten_tv": False,
        "chili": False,
        "plex": False,
    },
    "streaming_fallback_domains": {},
    "streaming_domain_order": [
        "streamingcommunity",
        "cineblog001",
        "ilgeniodellostreaming_cam",
        "altadefinizione01",
    ],
    "streaming_enabled_domains": {
        "streamingcommunity": True,
        "cineblog001": True,
        "ilgeniodellostreaming_cam": True,
        "altadefinizione01": True,
    },
    "streaming_anime_fallback_domains": {},
    "streaming_anime_domain_order": [
        "streamingcommunity",
        "animeunity",
        "animesaturn",
        "animeforce",
        "animeworld",
    ],
    "streaming_anime_enabled_domains": {
        "streamingcommunity": True,
        "animeunity": True,
        "animesaturn": True,
        "animeforce": True,
        "animeworld": True,
    },
    "streaming_anime_custom_sources": [],
    "streaming_paid_subscriptions": {
        "netflix": True,
        "prime_video": True,
        "disney_plus": True,
        "now_sky": True,
        "apple_tv_plus": True,
        "paramount_plus": False,
        "crunchyroll": False,
        "mubi": False,
        "infinity_plus": False,
    },
    "streaming_tmdb_it_providers": [],
    "streaming_foreign_providers": [],
    "streaming_sources": [
        {
            "id": "streamingcommunity",
            "name": "StreamingCommunity",
            "url": "https://www.streaming-community.meme/",
            "is_hub": True,
            "is_default": True,
            "enabled": True,
            "last_status": "untested",
            "last_checked": "",
            "last_resolved_url": "",
        }
    ],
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
        for k, v in data.items():
            if k in ("streaming_paid_subscriptions", "streaming_free_official") and isinstance(v, dict) and isinstance(merged.get(k), dict):
                merged[k].update(v)
            else:
                merged[k] = v
    return merged


def resolve_ca_bundle() -> tuple[str | None, str]:
    """Locate a valid CA certificate bundle across dev, PyInstaller bundle, and macOS system paths."""
    certifi_err = ""
    try:
        import certifi

        cafile = certifi.where()
        if cafile and os.path.isfile(cafile) and os.access(cafile, os.R_OK):
            return cafile, f"certifi.where() ({cafile})"
        certifi_err = f"certifi.where() mancante: {cafile}"
    except ImportError as exc:
        certifi_err = f"certifi non importabile: {exc}"

    candidates: list[tuple[str, Path]] = []
    if hasattr(sys, "_MEIPASS"):
        meipass = Path(sys._MEIPASS)
        candidates.append(("sys._MEIPASS/certifi/cacert.pem", meipass / "certifi" / "cacert.pem"))
    exe_dir = Path(sys.executable).resolve().parent
    candidates.append(("exe/_internal/certifi/cacert.pem", exe_dir / "_internal" / "certifi" / "cacert.pem"))
    candidates.append(("macOS Frameworks/certifi/cacert.pem", exe_dir.parent / "Frameworks" / "certifi" / "cacert.pem"))
    candidates.append(("macOS /etc/ssl/cert.pem", Path("/etc/ssl/cert.pem")))

    for label, path in candidates:
        if path.is_file() and os.access(path, os.R_OK):
            return str(path), f"{label} ({path})"

    return None, certifi_err or "nessun bundle CA trovato"


def get_ssl_diagnostics() -> dict[str, Any]:
    """Return diagnostic details about the resolved CA bundle."""
    ca_path, source = resolve_ca_bundle()
    return {
        "ca_path": ca_path or "",
        "source": source,
        "meipass": getattr(sys, "_MEIPASS", ""),
        "system_cert_exists": os.path.isfile("/etc/ssl/cert.pem"),
    }


def configure_ssl_environment() -> str | None:
    """Set SSL_CERT_FILE at process startup when a valid CA bundle is found."""
    ca_path, _ = resolve_ca_bundle()
    if ca_path:
        os.environ.setdefault("SSL_CERT_FILE", ca_path)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", ca_path)
    return ca_path


def get_ssl_context() -> ssl.SSLContext:
    """Build an SSLContext using certifi or macOS system CA bundle."""
    ca_path, _ = resolve_ca_bundle()
    if ca_path:
        return ssl.create_default_context(cafile=ca_path)
    return ssl.create_default_context()


def save_settings(settings: dict[str, Any], settings_path: Path | None = None) -> dict[str, Any]:
    """Persist settings to disk as UTF-8 JSON."""
    path = settings_path or get_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    return settings

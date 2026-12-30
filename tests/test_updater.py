"""Unit tests for auto-updater version comparison, SHA-256 check, and DB safety."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.config import get_ssl_diagnostics, resolve_ca_bundle

from app.updater import (
    check_for_updates,
    cleanup_user_data,
    download_and_verify_update,
    is_newer_version,
)


class _FakeResp:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    def read(self, n: int = -1) -> bytes:
        if n == -1:
            out = self._data[self._pos :]
            self._pos = len(self._data)
            return out
        out = self._data[self._pos : self._pos + n]
        self._pos += len(out)
        return out

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestUpdater(unittest.TestCase):
    def test_version_comparison(self) -> None:
        self.assertTrue(is_newer_version("0.2.0", "0.1.0"))
        self.assertTrue(is_newer_version("v1.0.0", "0.9.9"))
        self.assertTrue(is_newer_version("0.2.0", "0.2.0-beta.1"))
        self.assertFalse(is_newer_version("0.1.0", "0.1.0"))
        self.assertFalse(is_newer_version("0.1.0-beta.2", "0.1.0"))

    def test_check_for_updates_parses_manifest(self) -> None:
        manifest = {
            "version": "0.2.0",
            "notes": "Fix vari",
            "platforms": {
                "windows-x86_64": {"url": "https://example.com/setup.exe", "sha256": "abc"},
                "macos-aarch64": {"url": "https://example.com/app.dmg", "sha256": "def"},
            },
        }
        raw = json.dumps(manifest).encode("utf-8")
        with patch("urllib.request.urlopen", return_value=_FakeResp(raw)):
            res = check_for_updates(repo="user/dizionario_2011", current_version="0.1.0")
        self.assertTrue(res["ok"])
        self.assertTrue(res["update_available"])
        self.assertEqual(res["latest_version"], "0.2.0")
        self.assertTrue(res["download_url"].startswith("https://example.com/"))

    def test_check_for_updates_beta_channel_reads_prerelease_manifest(self) -> None:
        releases_payload = [
            {
                "prerelease": False,
                "draft": False,
                "assets": [
                    {"name": "latest.json", "browser_download_url": "https://example.com/latest.json"},
                ],
            },
            {
                "prerelease": True,
                "draft": False,
                "assets": [
                    {"name": "latest-beta.json", "browser_download_url": "https://example.com/latest-beta.json"},
                ],
            },
        ]
        beta_manifest = {
            "version": "1.0.37-beta.2",
            "channel": "beta",
            "notes": "Beta fix",
            "platforms": {
                "windows-x86_64": {"url": "https://example.com/beta-setup.exe", "sha256": "xyz"},
            },
        }

        def _fake_urlopen(req, timeout=6.0, context=None):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "api.github.com" in url:
                return _FakeResp(json.dumps(releases_payload).encode("utf-8"))
            return _FakeResp(json.dumps(beta_manifest).encode("utf-8"))

        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            res = check_for_updates(repo="user/dizionario_2011", current_version="1.0.37-beta.1", is_beta=True)
        self.assertTrue(res["ok"])
        self.assertTrue(res["update_available"])
        self.assertEqual(res["channel"], "beta")
        self.assertEqual(res["latest_version"], "1.0.37-beta.2")

    def test_download_and_verify_sha256(self) -> None:
        payload = b"binary-installer-content"
        expected = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as tmp, patch("tempfile.gettempdir", return_value=tmp):
            with patch("urllib.request.urlopen", return_value=_FakeResp(payload)):
                p = download_and_verify_update("https://example.com/dizionario_2011.exe", expected)
                self.assertTrue(Path(p).is_file())

            with patch("urllib.request.urlopen", return_value=_FakeResp(payload)):
                with self.assertRaises(ValueError) as ctx:
                    download_and_verify_update("https://example.com/dizionario_2011.exe", "badhash")
                self.assertIn("atteso: badhash", str(ctx.exception))
                self.assertIn("dimensione:", str(ctx.exception))

            with patch("urllib.request.urlopen", return_value=_FakeResp(b"<!DOCTYPE html><html>error</html>")):
                with self.assertRaises(ValueError) as ctx_html:
                    download_and_verify_update("https://example.com/dizionario_2011.dmg", expected)
                self.assertIn("HTML", str(ctx_html.exception))

    def test_cleanup_user_data_respects_keep_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "app_data"
            data_dir.mkdir()
            db_file = data_dir / "mereghetti_full.db"
            cfg_file = data_dir / "settings.json"
            db_file.write_text("db-content", encoding="utf-8")
            cfg_file.write_text("{}", encoding="utf-8")

            cleanup_user_data(keep_db=True, data_dir=data_dir, db_path=db_file)
            self.assertTrue(db_file.is_file())
            self.assertFalse(cfg_file.exists())

            cleanup_user_data(keep_db=False, data_dir=data_dir, db_path=db_file)
            self.assertFalse(data_dir.exists())

    def test_resolve_ca_bundle_falls_back_to_meipass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cacert = Path(tmp) / "certifi" / "cacert.pem"
            cacert.parent.mkdir(parents=True)
            cacert.write_text("dummy-pem", encoding="utf-8")

            with patch.dict(sys.modules, {"certifi": None}), patch.object(sys, "_MEIPASS", tmp, create=True):
                ca_path, source = resolve_ca_bundle()
                diag = get_ssl_diagnostics()
                self.assertEqual(ca_path, str(cacert))
                self.assertIn("_MEIPASS", source)
                self.assertEqual(diag["ca_path"], str(cacert))

    def test_cleanup_legacy_installations_win32_and_darwin_idempotent(self) -> None:
        from app.updater import cleanup_legacy_installations

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "user_data"
            data_dir.mkdir()
            (data_dir / "mereghetti_full.db").write_bytes(b"db")
            (data_dir / "imdb_titles.db").write_bytes(b"imdb")

            # Windows: old install + shortcuts removed when new app exists; user DB preserved
            app_dir = root / "ProgramFiles"
            (app_dir / "Mestolo 2011").mkdir(parents=True)
            (app_dir / "Il Mestolo 2011").mkdir(parents=True)
            desktop = root / "Desktop"
            desktop.mkdir()
            old_lnk = desktop / "Il Mestolo 2011.lnk"
            old_lnk.write_bytes(b"lnk")

            res_win = cleanup_legacy_installations(
                platform_name="win32",
                app_dirs=[app_dir],
                shortcut_dirs=[desktop],
                user_data_dir=data_dir,
                clean_registry=False,
            )
            self.assertTrue(res_win["ok"])
            self.assertFalse((app_dir / "Il Mestolo 2011").exists())
            self.assertFalse(old_lnk.exists())
            self.assertTrue((app_dir / "Mestolo 2011").exists())
            self.assertTrue((data_dir / "mereghetti_full.db").exists())
            self.assertTrue((data_dir / "imdb_titles.db").exists())

            # Idempotent second run
            res_win_2 = cleanup_legacy_installations(
                platform_name="win32",
                app_dirs=[app_dir],
                shortcut_dirs=[desktop],
                user_data_dir=data_dir,
                clean_registry=False,
            )
            self.assertTrue(res_win_2["ok"])
            self.assertEqual(res_win_2["removed"], [])

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "ApplicationSupport"
            data_dir.mkdir()
            (data_dir / "mereghetti_full.db").write_bytes(b"db")
            apps = root / "Applications"
            old_app = apps / "Il Mestolo 2011.app"
            old_app.mkdir(parents=True)
            desktop = root / "Desktop"
            desktop.mkdir()
            old_cmd = desktop / "Il Mestolo 2011.command"
            old_cmd.write_text("#!/bin/sh\n", encoding="utf-8")

            # Must NOT delete old .app if new Mestolo 2011.app is absent
            res_skip = cleanup_legacy_installations(
                platform_name="darwin",
                app_dirs=[apps],
                shortcut_dirs=[desktop],
                user_data_dir=data_dir,
            )
            self.assertTrue(res_skip["ok"])
            self.assertTrue(old_app.exists())
            self.assertIn("new_app_not_installed", res_skip["skipped"])

            # Now create new Mestolo 2011.app -> old .app and .command get removed, DB preserved
            (apps / "Mestolo 2011.app").mkdir(parents=True)
            res_mac = cleanup_legacy_installations(
                platform_name="darwin",
                app_dirs=[apps],
                shortcut_dirs=[desktop],
                user_data_dir=data_dir,
            )
            self.assertTrue(res_mac["ok"])
            self.assertFalse(old_app.exists())
            self.assertFalse(old_cmd.exists())
            self.assertTrue((apps / "Mestolo 2011.app").exists())
            self.assertTrue((data_dir / "mereghetti_full.db").exists())


if __name__ == "__main__":
    unittest.main()

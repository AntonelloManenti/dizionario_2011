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


if __name__ == "__main__":
    unittest.main()

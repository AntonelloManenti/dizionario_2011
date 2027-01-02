"""Contract test ensuring every frontend /api/... endpoint exists in backend main.py."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parent.parent
APP_JS = ROOT / "app" / "ui" / "app.js"
MAIN_PY = ROOT / "app" / "main.py"


def _extract_js_api_routes(js_text: str) -> set[str]:
    routes = set(re.findall(r"""['"`](/api/[a-zA-Z0-9_/\-]+)(?:\?[^'"`]*)?['"`]""", js_text))
    return {r.rstrip("/") for r in routes if r.startswith("/api/")}


def _extract_backend_routes(py_text: str) -> tuple[set[str], set[str]]:
    get_match = re.search(r"def do_GET\(.*?(?=def do_POST\()", py_text, re.DOTALL)
    post_match = re.search(r"def do_POST\(.*?(?=return AppHandler)", py_text, re.DOTALL)
    get_body = get_match.group(0) if get_match else ""
    post_body = post_match.group(0) if post_match else ""
    get_routes = {r.rstrip("/") for r in re.findall(r'path\s*==\s*"(/api/[^"]+)"', get_body)}
    post_routes = {r.rstrip("/") for r in re.findall(r'path\s*==\s*"(/api/[^"]+)"', post_body)}
    return get_routes, post_routes


class TestApiRoutesContract(unittest.TestCase):
    def test_all_frontend_routes_exist_in_backend(self) -> None:
        js_text = APP_JS.read_text(encoding="utf-8")
        py_text = MAIN_PY.read_text(encoding="utf-8")

        js_routes = _extract_js_api_routes(js_text)
        get_routes, post_routes = _extract_backend_routes(py_text)
        all_backend = get_routes | post_routes

        self.assertIn("/api/wiki/search", get_routes)
        self.assertIn("/api/wiki/criticism", get_routes)
        self.assertIn("/api/unified-search", get_routes)
        self.assertIn("/api/search", get_routes)
        self.assertIn("/api/tmdb/search", get_routes)
        self.assertIn("/api/tmdb/suggest", get_routes)
        self.assertIn("/api/tmdb/discover-search", get_routes)
        self.assertIn("/api/dictionary/same-creator", get_routes)
        self.assertIn("/api/film", get_routes)
        self.assertIn("/api/omdb/search", get_routes)

        missing = sorted(js_routes - all_backend)
        self.assertEqual(missing, [], f"Endpoint frontend mancanti nel backend: {missing}")

    def test_api_endpoints_map_present_in_frontend(self) -> None:
        js_text = APP_JS.read_text(encoding="utf-8")
        self.assertIn("const API_ENDPOINTS = Object.freeze(", js_text)

    def test_404_response_includes_requested_path(self) -> None:
        py_text = MAIN_PY.read_text(encoding="utf-8")
        self.assertIn('"path": path', py_text)

    def test_streaming_badge_observer_targets_visible_card_container(self) -> None:
        js_text = APP_JS.read_text(encoding="utf-8")
        self.assertIn("el.closest('.card')", js_text)
        self.assertIn("observePendingStreamingBadges(activeEl)", js_text)

    def test_check_services_batch_route_keeps_tmdb_providers_without_forcing_external_probes(self) -> None:
        py_text = MAIN_PY.read_text(encoding="utf-8")
        self.assertIn("include_all_supported=False,", py_text)
        self.assertIn("include_all_tmdb_providers=True,", py_text)


if __name__ == "__main__":
    unittest.main()

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "builder"))

import live_plugin_tests as live  # noqa: E402


def test_content_url_filter_rejects_roots_and_listings():
    assert not live.looks_like_content_url(
        "https://bdsmx-porn.com/pornstar/", "bdsmx-porn.com/pornstar/")
    assert not live.looks_like_content_url(
        "https://example.com/videos/", "example.com/videos/")
    assert live.looks_like_content_url(
        "https://bdsmx-porn.com/pornstar/danni-jones/",
        "bdsmx-porn.com/pornstar/")
    assert live.looks_like_content_url(
        "https://www.alohatube.com/ktm/view.cgi?gid=1",
        "alohatube.com/ktm/view.cgi")


def test_resolve_timeout_precedence():
    assert live.resolve_timeout(None, None, 120) == 120.0
    assert live.resolve_timeout(None, 150, 120) == 150.0
    assert live.resolve_timeout(90, 150, 120) == 90.0


def test_main_applies_package_and_default_ytdlp_timeouts(
        tmp_path, monkeypatch):
    package_dir = tmp_path / "fake"
    package_dir.mkdir()
    packages = {
        "fake": {
            "id": "fake",
            "parent": None,
            "directory": package_dir,
            "name": "Fake",
            "actions": [],
            "has_ytdlp": True,
            "has_tests": True,
            "requires": [],
        },
    }
    monkeypatch.setattr(live, "discover_packages", lambda: packages)
    monkeypatch.setattr(live, "installed_scrapers", lambda *args: {})
    monkeypatch.setattr(
        live, "resolve_targets",
        lambda *args, **kwargs: {"ytdlp_url": "https://example.test/video"})
    seen = []

    def fake_ytdlp(url, timeout, use_proxy):
        seen.append((url, timeout, use_proxy))
        return {"status": "pass", "seconds": 0.1, "target": url, "error": ""}

    monkeypatch.setattr(live, "ytdlp_test", fake_ytdlp)

    targets = tmp_path / "targets.toml"
    targets.write_text(
        "[defaults]\n"
        "ytdlp_timeout = 150\n"
        "\n"
        "[packages.fake]\n"
        "ytdlp_url = \"https://example.test/video\"\n"
        "ytdlp_timeout = 260\n",
        encoding="utf-8")
    assert live.main([
        "--targets", str(targets), "--output", str(tmp_path / "out-pkg"),
        "--kind", "ytdlp", "--package", "fake",
    ]) == 0
    assert seen[-1][1] == 260.0

    targets.write_text(
        "[defaults]\n"
        "ytdlp_timeout = 150\n"
        "\n"
        "[packages.fake]\n"
        "ytdlp_url = \"https://example.test/video\"\n",
        encoding="utf-8")
    assert live.main([
        "--targets", str(targets), "--output", str(tmp_path / "out-default"),
        "--kind", "ytdlp", "--package", "fake",
    ]) == 0
    assert seen[-1][1] == 150.0


def test_yaml_url_patterns_extracts_per_action_urls(tmp_path):
    if live.yaml is None:
        pytest.skip("PyYAML is not installed")
    path = tmp_path / "site.yml"
    path.write_text(
        "name: Test\n"
        "sceneByURL:\n"
        "  - action: script\n"
        "    url:\n"
        "      - example.com/video/\n"
        "performerByURL:\n"
        "  - action: script\n"
        "    url:\n"
        "      - example.com/model/\n",
        encoding="utf-8")
    patterns = live.yaml_url_patterns(path)
    assert patterns["scene"] == ["example.com/video/"]
    assert patterns["performer"] == ["example.com/model/"]
    assert patterns["group"] == []


def test_yaml_url_patterns_extracts_gallery_urls(tmp_path):
    if live.yaml is None:
        pytest.skip("PyYAML is not installed")
    path = tmp_path / "site.yml"
    path.write_text(
        "name: Test\n"
        "galleryByURL:\n"
        "  - action: script\n"
        "    url:\n"
        "      - example.com/scene/\n",
        encoding="utf-8")
    patterns = live.yaml_url_patterns(path)
    assert patterns["gallery"] == ["example.com/scene/"]
    assert patterns["scene"] == []


def test_coverage_gaps_ignores_child_units_for_ytdlp_and_tests():
    packages = {
        "kvs": {
            "id": "kvs", "parent": None, "actions": [],
            "has_ytdlp": True, "has_tests": True,
        },
        "kvs/porntrex": {
            "id": "kvs/porntrex", "parent": "kvs",
            "actions": ["sceneByURL", "performerByURL", "sceneByName"],
            "has_ytdlp": False, "has_tests": True,
        },
    }
    gaps = live.coverage_gaps(packages)
    assert "kvs/porntrex" not in gaps["missing yt-dlp plugin"]
    assert "kvs/porntrex" not in gaps["missing unit tests"]


def test_coverage_gaps_allows_a_family_to_supply_ytdlp_and_tests():
    packages = {
        "porntrex": {
            "id": "porntrex", "parent": None,
            "actions": ["sceneByURL", "performerByURL", "sceneByName"],
            "has_ytdlp": False, "has_tests": False,
            "requires": ["_xscrape_kvs"],
        },
    }

    gaps = live.coverage_gaps(packages)
    assert "porntrex" not in gaps["missing yt-dlp plugin"]
    assert "porntrex" not in gaps["missing unit tests"]


def test_graphql_bypasses_the_environment_proxy(monkeypatch):
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - http.server API
            length = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(length)
            body = json.dumps({"data": {"ok": True}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # The old implementation used urlopen, which honours the proxy
        # environment; the Stash endpoint must use the bypassing opener.
        def fail(*args, **kwargs):
            raise AssertionError("urlopen used instead of a proxy-free opener")

        monkeypatch.setattr(live.urllib.request, "urlopen", fail)
        url = f"http://127.0.0.1:{server.server_address[1]}/graphql"
        result = live.graphql(url, "{ ok }", {}, 5)
        assert result == {"data": {"ok": True}}
    finally:
        server.shutdown()
        server.server_close()


def test_placeholder_urls_are_rejected():
    assert live.is_placeholder_url("https://www.iafd.com/title.rme/id=")
    assert live.is_placeholder_url("https://www.iafd.com/title.rme/id=abc")
    assert live.is_placeholder_url("https://example.com/video/123")
    assert live.is_placeholder_url("https://site.test/video/?id=")
    assert not live.is_placeholder_url(
        "https://www.iafd.com/title.rme/id="
        "1eda0508-407c-4eaf-bf5b-ca4b5e4941e9")
    assert not live.is_placeholder_url(
        "https://www.iafd.com/title.rme/id=02af54f5-a633-45ad-89c8-a9fb456a7dde")
    assert live.matching_candidates(
        "iafd.com/title.rme/",
        ["https://www.iafd.com/title.rme/id=abc",
         "https://www.iafd.com/title.rme/id=",
         "https://www.iafd.com/title.rme/id=1eda0508-407c-4eaf-bf5b-ca4b5e4941e9"],
    ) == [
        "https://www.iafd.com/title.rme/id=1eda0508-407c-4eaf-bf5b-ca4b5e4941e9"]

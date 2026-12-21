import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "xredwap_scraper.py"
SPEC = importlib.util.spec_from_file_location("xredwap_scraper", SCRAPER)
xr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(xr)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://xredwap.com/xvid/video/.akedvm702f/lesbian_2"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = xr.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == "Lesbian 2"
    assert scene["url"] == SCENE_URL
    assert scene["image"].endswith(".30.jpg")


def test_parse_scene_list():
    scenes = xr.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == "Swathi naidu sexy while shoot latest part-3"
    assert scenes[0]["url"].endswith(
        "/51850815/swathi_naidu_sexy_while_shoot_latest_part-3")
    assert scenes[0]["duration"] == 660
    assert scenes[0]["image"].startswith("https://img-l3.xvideos-cdn.com/")


def test_clean_title():
    assert xr.clean_title(
        "Lesbian 2 - XRedWap.CoM 3gp mp4 hd sex video") == "Lesbian 2"


def test_pick_best():
    items = [{"title": "Lesbian 2 HD"}, {"title": "Lesbian 2"}]
    assert xr.pick_best(items, "Lesbian 2") is items[1]


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(xr, "_proxy_override", None)
    monkeypatch.setenv("XREDWAP_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert xr._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("XREDWAP_PROXY")
    assert xr._proxy() == "http://standard-proxy:3128"


def test_http_text_uses_standard_proxy(monkeypatch):
    monkeypatch.setattr(xr, "_proxy_override", None)
    monkeypatch.delenv("XREDWAP_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    monkeypatch.setattr(xr.shutil, "which", lambda name: "/usr/bin/curl")
    captured = {}

    def fake_curl(url, proxy):
        captured["url"] = url
        captured["proxy"] = proxy
        return "<html></html>"

    monkeypatch.setattr(xr, "_curl_text", fake_curl)
    assert xr.http_text("https://xredwap.com/xvid/video/1/x") == "<html></html>"
    assert captured["proxy"] == "http://standard-proxy:3128"


def test_http_text_honours_no_proxy(monkeypatch):
    monkeypatch.setattr(xr, "_proxy_override", None)
    monkeypatch.delenv("XREDWAP_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    monkeypatch.setattr(xr, "_bypass_proxy", lambda url: True)
    captured = {}

    def fake_urllib(url, proxy):
        captured["proxy"] = proxy
        return "<html></html>"

    monkeypatch.setattr(xr, "_urllib_text", fake_urllib)
    assert xr.http_text("https://xredwap.com/xvid/video/1/x") == "<html></html>"
    assert captured["proxy"] is None


def test_explicit_proxy_overrides_no_proxy(monkeypatch):
    monkeypatch.setattr(xr, "_proxy_override", None)
    monkeypatch.setattr(xr, "_bypass_proxy", lambda url: True)
    monkeypatch.setattr(xr.shutil, "which", lambda name: "/usr/bin/curl")
    captured = {}

    def fake_curl(url, proxy):
        captured["proxy"] = proxy
        return "<html></html>"

    monkeypatch.setattr(xr, "_curl_text", fake_curl)
    assert xr.http_text(
        "https://xredwap.com/xvid/video/1/x",
        proxy="socks5h://user:pass@proxy:1080",
    ) == "<html></html>"
    assert captured["proxy"] == "socks5h://user:pass@proxy:1080"


def test_http_text_uses_flaresolverr_after_cloudflare_403(monkeypatch):
    monkeypatch.setattr(xr, "_proxy", lambda: None)

    def blocked(url, proxy):
        raise xr.ScraperError(f"HTTP 403 for {url}", status=403)

    monkeypatch.setattr(xr, "_urllib_text", blocked)
    monkeypatch.setattr(
        xr, "_flaresolverr_text", lambda url: "<html>solved</html>")

    assert xr.http_text("https://xredwap.com/xvid/video/id/slug") == (
        "<html>solved</html>")


def test_http_text_tries_flaresolverr_on_connection_failure_when_explicit(
        monkeypatch):
    monkeypatch.setattr(xr, "_proxy", lambda: "http://proxy.example:3128")
    monkeypatch.setattr(xr, "_FLARESOLVERR_EXPLICIT", True)

    def failed(url, proxy):
        raise xr.ScraperError("Tunnel connection failed: 503")

    monkeypatch.setattr(xr, "_curl_text", failed)
    monkeypatch.setattr(
        xr, "_flaresolverr_text", lambda url: "<html>solved</html>")

    assert xr.http_text("https://xredwap.com/xvid/video/id/slug") == (
        "<html>solved</html>")


def test_http_text_raises_blocked_error_when_solver_is_unavailable(monkeypatch):
    monkeypatch.setattr(xr, "_proxy", lambda: None)

    def blocked(url, proxy):
        raise xr.ScraperError(f"HTTP 503 for {url}", status=503)

    monkeypatch.setattr(xr, "_urllib_text", blocked)
    monkeypatch.setattr(xr, "_flaresolverr_text", lambda url: None)

    with pytest.raises(xr.BlockedError):
        xr.http_text(SCENE_URL)


def test_stash_blocked_result_is_silent(monkeypatch, capsys):
    import io

    def blocked(action, payload):
        raise xr.BlockedError("challenge did not clear")

    monkeypatch.setattr(xr, "stash_action", blocked)
    monkeypatch.setattr(xr, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr("sys.stdin", io.StringIO('{"title": "anything"}'))

    assert xr.main(["--stash", "sceneByQueryFragment"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "{}"
    assert captured.err == ""

    monkeypatch.setattr("sys.stdin", io.StringIO('{"name": "anything"}'))
    assert xr.main(["--stash", "sceneByName"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "[]"
    assert captured.err == ""


def _capture_solver_payload(monkeypatch, module, proxy):
    captured = {}

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"status": "ok", "solution": {"response": "<html/>"}}'

    class _Opener:
        def open(self, request, timeout=None):
            captured.update(json.loads(request.data.decode("utf-8")))
            return _Response()

    monkeypatch.setattr(module, "FLARESOLVERR_URL", "http://solver:8191/v1")
    monkeypatch.setattr(module, "_proxy", lambda: proxy)
    monkeypatch.setattr(module, "_bypass_proxy", lambda url: False)
    monkeypatch.setattr(
        module.urllib.request, "build_opener", lambda *a, **k: _Opener())
    return captured


def test_flaresolverr_payload_forwards_proxy(monkeypatch):
    captured = _capture_solver_payload(
        monkeypatch, xr, "socks5h://user:p%40ss@proxy.example:1080")

    assert xr._flaresolverr_text("https://xredwap.com/xvid/video/id/slug") == (
        "<html/>")
    assert captured["proxy"] == {
        "url": "socks5://proxy.example:1080",
        "username": "user",
        "password": "p@ss",
    }
    assert captured["session"] == xr.FLARESOLVERR_SESSION


def test_flaresolverr_payload_skips_bypassed_hosts(monkeypatch):
    captured = _capture_solver_payload(
        monkeypatch, xr, "http://proxy.example:3128")
    monkeypatch.setattr(xr, "_bypass_proxy", lambda url: True)

    assert xr._flaresolverr_text("https://xredwap.com/xvid/video/id/slug") == (
        "<html/>")
    assert "proxy" not in captured
    assert captured["session"] == xr.FLARESOLVERR_SESSION

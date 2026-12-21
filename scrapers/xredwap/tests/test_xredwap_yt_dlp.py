import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "xredwap.py"
)
SPEC = importlib.util.spec_from_file_location("xredwap_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://xredwap.com/xvid/video/.akedvm702f/lesbian_2"


def test_valid_url():
    assert re.match(plugin.XRedWapIE._VALID_URL, SCENE_URL)


def test_extract(monkeypatch):
    ie = plugin.XRedWapIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == ".akedvm702f"
    assert info["title"] == "Lesbian 2"
    assert info["age_limit"] == 18
    assert info["thumbnail"].endswith(".30.jpg")
    assert len(info["formats"]) == 2
    assert [fmt["format_id"] for fmt in info["formats"]] == ["3gp", "mp4"]
    for fmt in info["formats"]:
        assert fmt["ext"] == "mp4"
        assert fmt["http_headers"] == {"Referer": SCENE_URL}


def test_flaresolverr_page_forwards_proxy(monkeypatch):
    import json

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

    monkeypatch.setattr(
        plugin.urllib.request, "build_opener", lambda *a, **k: _Opener())

    assert plugin._flaresolverr_page(
        SCENE_URL, "socks5h://user:p%40ss@proxy.example:1080") == "<html/>"
    assert captured["proxy"] == {
        "url": "socks5://proxy.example:1080",
        "username": "user",
        "password": "p@ss",
    }
    assert captured["url"] == SCENE_URL
    assert captured["session"] == plugin.FLARESOLVERR_SESSION


def test_solver_proxy_prefers_yt_dlp_option(monkeypatch):
    ie = plugin.XRedWapIE(YoutubeDL({
        "quiet": True, "no_warnings": True, "proxy": "http://option:3128"}))
    monkeypatch.setenv("XREDWAP_PROXY", "http://env:3128")

    assert ie._solver_proxy() == "http://option:3128"


def test_solver_proxy_falls_back_to_env(monkeypatch):
    ie = plugin.XRedWapIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.delenv("XREDWAP_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://env:3128")

    assert ie._solver_proxy() == "http://env:3128"


def test_flaresolverr_page_byparr_uses_headers_and_get_only(monkeypatch):
    import json

    monkeypatch.setenv("USE_SOLVER", "byparr")
    calls = []

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"status": "ok", "solution": {"response": "<html/>"}}'

    class _Opener:
        def open(self, request, timeout=None):
            calls.append((
                json.loads(request.data.decode("utf-8")),
                {k.lower(): v for k, v in request.headers.items()},
            ))
            return _Response()

    monkeypatch.setattr(
        plugin.urllib.request, "build_opener", lambda *a, **k: _Opener())
    assert plugin._flaresolverr_page(
        SCENE_URL, "socks5h://user:p%40ss@proxy.example:1080") == "<html/>"
    assert len(calls) == 1
    payload, headers = calls[0]
    assert payload["cmd"] == "request.get"
    assert payload["url"] == SCENE_URL
    assert "session" not in payload and "proxy" not in payload
    assert headers["x-proxy-server"] == "socks5://proxy.example:1080"
    assert headers["x-proxy-username"] == "user"
    assert headers["x-proxy-password"] == "p@ss"

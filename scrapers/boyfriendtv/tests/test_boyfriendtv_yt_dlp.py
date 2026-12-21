import importlib.util
import os
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "boyfriendtv.py"
)
SPEC = importlib.util.spec_from_file_location("boyfriendtv_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.bftv.tv/videos/1001247/"
    "stripped-and-fucked-raw-by-a-muscle-cop/"
)
MIRROR_DOMAINS = (
    "boyfriend.tv",
    "boyfriendtv.in",
    "boyfriendtv.com",
    "boyfriendtv3.com",
    "bftv.tv",
    "bftv.gay",
    "boyfriendtv.net",
    "boyfriendtv.org",
    "boyfriendtv.fun",
    "boyfriendtv.im",
    "boyfriendtv.xyz",
    "boyfriendtv.xxx",
    "boyfriendtv.info",
    "boyfriendtv.me",
    "boyfriendtv.ws",
    "boyfriendfans.com",
    "boyfriendstar.com",
    "boyfriendfan.com",
)


def test_valid_url():
    assert re.match(plugin.BoyFriendTVIE._VALID_URL, SCENE_URL)


@pytest.mark.parametrize("domain", MIRROR_DOMAINS)
def test_valid_url_mirror(domain):
    for url in (
        f"https://www.{domain}/videos/814614/white-bull/",
        f"https://{domain}/embed/814614",
    ):
        assert plugin.BoyFriendTVIE.suitable(url), url


def test_flaresolverr_timeout_env_override(monkeypatch):
    monkeypatch.setenv("BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS", "90000")
    assert plugin._timeout_ms(
        "BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS", 120000) == 90000
    monkeypatch.setenv("BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS", "bad")
    assert plugin._timeout_ms(
        "BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS", 120000) == 120000


def test_extract(monkeypatch):
    ie = plugin.BoyFriendTVIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "1001247"
    assert info["title"] == "Stripped and Fucked raw by a Muscle cop"
    assert info["duration"] == 486
    assert info["upload_date"] == "20230804"
    assert info["age_limit"] == 18
    assert info["thumbnail"].endswith(".mp4-full-5.jpg")
    assert "Anal" in info["tags"]
    assert info["cast"] == ["Sean Duran"]

    formats = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert "mp4-480p" in formats or "hls-480p" in formats
    assert any(fmt["protocol"] == "m3u8_native"
               for fmt in info["formats"] if "protocol" in fmt)
    assert all(fmt["http_headers"]["Referer"] == info["webpage_url"]
               for fmt in info["formats"])


def test_sources_player_config():
    page = (
        "<script>var playerConfig = {\n"
        '  sources: {"hlsAuto": "https:\\/\\/cdn.example\\/key=abc\\/'
        'multi=854x480:abc,_TPL_.mp4"},\n'
        "  videoDuration: 10,\n"
        "};</script>"
    )

    sources = plugin._sources(page)

    assert sources == [{
        "src": "https://cdn.example/key=abc/multi=854x480:abc,_TPL_.mp4",
        "desc": "hlsAuto",
        "hls": True,
    }]


def test_age_gate(monkeypatch):
    ie = plugin.BoyFriendTVIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: (
            "<html><body><h1>Age Verification is required</h1></body></html>"))
    monkeypatch.setattr(plugin, "_flaresolverr_page", lambda *a, **k: None)

    with pytest.raises(ExtractorError):
        ie._real_extract(SCENE_URL)


def test_flaresolverr_session_reuses_established_session(monkeypatch):
    calls = []

    def fake_post(payload, timeout):
        calls.append(payload)
        if payload["cmd"] == "sessions.list":
            return {"status": "ok", "sessions": [plugin.FLARESOLVERR_SESSION]}
        if payload["cmd"] == "sessions.create":
            raise AssertionError("should reuse the existing session")
        return {"status": "ok"}

    monkeypatch.setattr(plugin, "_flaresolverr_post", fake_post)
    monkeypatch.setattr(plugin, "FLARESOLVERR_URL", "http://solver/v1")

    assert plugin._flaresolverr_session() == plugin.FLARESOLVERR_SESSION
    assert [call["cmd"] for call in calls] == ["sessions.list"]


def test_flaresolverr_session_creates_when_missing(monkeypatch):
    calls = []

    def fake_post(payload, timeout):
        calls.append(payload["cmd"])
        if payload["cmd"] == "sessions.list":
            return {"status": "ok", "sessions": []}
        return {"status": "ok"}

    monkeypatch.setattr(plugin, "_flaresolverr_post", fake_post)
    monkeypatch.setattr(plugin, "FLARESOLVERR_URL", "http://solver/v1")

    assert plugin._flaresolverr_session() == plugin.FLARESOLVERR_SESSION
    assert calls == ["sessions.list", "sessions.create"]


def test_flaresolverr_session_reuses_peer_created_session(monkeypatch):
    calls = []
    responses = [
        {"status": "ok", "sessions": []},
        {"status": "error", "message": "session already exists"},
        {"status": "ok", "sessions": [plugin.FLARESOLVERR_SESSION]},
    ]

    def fake_post(payload, timeout):
        calls.append(payload["cmd"])
        return responses.pop(0)

    monkeypatch.setattr(plugin, "_flaresolverr_post", fake_post)
    monkeypatch.setattr(plugin, "FLARESOLVERR_URL", "http://solver/v1")

    assert plugin._flaresolverr_session() == plugin.FLARESOLVERR_SESSION
    assert calls == ["sessions.list", "sessions.create", "sessions.list"]


def test_default_ytdlp_session_is_separate_from_stash(monkeypatch):
    if os.environ.get("BOYFRIENDTV_FLARESOLVERR_SESSION"):
        pytest.skip("session name overridden in environment")
    assert plugin.FLARESOLVERR_SESSION == "boyfriendtv-ytdlp"


def test_flaresolverr_page_recreates_after_disconnect(monkeypatch):
    calls = []
    responses = [
        {"status": "ok", "sessions": [plugin.FLARESOLVERR_SESSION]},
        {"status": "error",
         "message": "HTTPConnectionPool: Connection refused"},
        {"status": "ok"},
        {"status": "ok"},
        {"status": "ok", "solution": {"response": "recovered"}},
    ]

    def fake_post(payload, timeout):
        calls.append(payload["cmd"])
        return responses.pop(0)

    monkeypatch.setattr(plugin, "_flaresolverr_post", fake_post)
    monkeypatch.setattr(plugin, "FLARESOLVERR_URL", "http://solver/v1")

    assert plugin._flaresolverr_page(SCENE_URL) == "recovered"
    assert calls == ["sessions.list", "request.get", "sessions.destroy",
                     "sessions.create", "request.get"]


def test_flaresolverr_fallback(monkeypatch):
    ie = plugin.BoyFriendTVIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    seen = {}

    def blocked(*args, **kwargs):
        raise RuntimeError("HTTP Error 403: Forbidden")

    def solved(url, proxy=None):
        seen["url"] = url
        seen["proxy"] = proxy
        return page

    monkeypatch.setattr(ie, "_download_webpage", blocked)
    monkeypatch.setattr(plugin, "_flaresolverr_page", solved)
    monkeypatch.setattr(ie, "_solver_proxy", lambda: "http://proxy:3128")

    info = ie._real_extract(SCENE_URL)

    assert info["title"] == "Stripped and Fucked raw by a Muscle cop"
    assert seen == {"url": SCENE_URL, "proxy": "http://proxy:3128"}


def test_flaresolverr_page_byparr_uses_headers_and_get_only(monkeypatch):
    monkeypatch.setenv("USE_SOLVER", "byparr")
    calls = []

    def fake_post(payload, timeout, headers=None):
        calls.append((payload, headers))
        return {"status": "ok", "solution": {"response": "page"}}

    monkeypatch.setattr(plugin, "_flaresolverr_post", fake_post)
    monkeypatch.setattr(plugin, "FLARESOLVERR_URL", "http://byparr:8191/v1")

    assert plugin._flaresolverr_page(
        SCENE_URL, "http://user:p%40ss@proxy.example:3128") == "page"
    assert len(calls) == 1
    payload, headers = calls[0]
    assert payload["cmd"] == "request.get"
    assert payload["url"] == SCENE_URL
    assert "session" not in payload and "proxy" not in payload
    assert headers == {
        "X-Proxy-Server": "http://proxy.example:3128",
        "X-Proxy-Username": "user",
        "X-Proxy-Password": "p@ss",
    }

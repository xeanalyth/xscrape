import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "hqporner.py"
)
SPEC = importlib.util.spec_from_file_location("hqporner_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
PLAYER_HTML = (FIXTURES / "player.html").read_text(encoding="utf-8")

VIDEO_URL = (
    "https://hqporner.com/hdporn/"
    "128837-entrance_to_her_ass_approved.html"
)
PLAYER_URL = "https://mydaddy.cc/video/6602aa0b985afb40bb/"
CDN = "https://s88.bigcdn.cc/pubs/6b102b3aac00d2.16195920"


@pytest.fixture
def extractor(monkeypatch):
    ie = plugin.HQPornerIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(url)
        if "mydaddy.cc" in url:
            return PLAYER_HTML
        return VIDEO_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)
    return ie, requested


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://www.hqporner.com/hdporn/128837-entrance_to_her_ass_approved.html",
    "https://m.hqporner.com/hdporn/128837-entrance_to_her_ass_approved.html",
    "https://hqporner.com/hdporn/128837-entrance_to_her_ass_approved.html?x=1",
])
def test_suitable_urls(url):
    assert plugin.HQPornerIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://hqporner.com/hdporn/",
    "https://hqporner.com/actress/anissa-kate",
    "https://example.com/hdporn/128837-entrance_to_her_ass_approved.html",
])
def test_unsuitable_urls(url):
    assert not plugin.HQPornerIE.suitable(url)


def test_helpers():
    assert plugin._parse_duration("21m 48s") == 1308
    assert plugin._parse_duration("1h 2m 3s") == 3723
    assert plugin._parse_duration("44:54") == 2694
    assert plugin._parse_duration("") is None
    assert plugin._format_height("720p60") == 720
    assert plugin._format_height("480p") == 480
    assert plugin._format_height("") is None


def test_find_embed_url_skips_ads():
    ie = plugin.HQPornerIE(YoutubeDL({"quiet": True}))
    webpage = '''
        <iframe src="https://a.adtng.com/get/10016931?time=1"></iframe>
        <div id="playerWrapper">
            <iframe src="//mydaddy.cc/video/6602aa0b985afb40bb/"></iframe>
        </div>
    '''
    assert ie._find_embed_url(webpage) == PLAYER_URL


def test_extract(extractor):
    ie, requested = extractor
    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "128837"
    assert info["title"] == "entrance to her ass approved"
    assert info["duration"] == 1308
    assert info["age_limit"] == 18
    assert info["webpage_url"] == VIDEO_URL
    assert info["thumbnail"] == f"{CDN}/main.jpg"
    assert info["cast"] == ["Anissa Kate"]
    assert info["tags"] == [
        "60fps", "anal", "big ass", "big tits", "brunette",
        "cumshot", "hairy",
    ]
    assert "Video duration is 21min 48sec" in info["description"]

    assert [fmt["format_id"] for fmt in info["formats"]] == ["360p", "720p60"]
    assert info["formats"][0]["url"] == f"{CDN}/360.mp4"
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["height"] == 360
    assert info["formats"][1]["height"] == 720
    assert info["formats"][1]["http_headers"]["Referer"] == PLAYER_URL

    assert requested == [VIDEO_URL, PLAYER_URL]


def test_direct_source_fallback(monkeypatch):
    ie = plugin.HQPornerIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    webpage = VIDEO_HTML.replace(
        '<iframe width="560" height="350" '
        'src="//mydaddy.cc/video/6602aa0b985afb40bb/" '
        'frameborder="0" allowfullscreen></iframe>',
        '<video controls poster="https://cdn.example/poster.jpg">'
        '<source src="https://cdn.example/video.mp4" '
        'title="1080p" type="video/mp4"></video>')
    monkeypatch.setattr(ie, "_download_webpage", lambda *args, **kwargs: webpage)

    info = ie._real_extract(VIDEO_URL)

    assert len(info["formats"]) == 1
    assert info["formats"][0]["url"] == "https://cdn.example/video.mp4"
    assert info["formats"][0]["height"] == 1080
    assert info["thumbnail"] == "https://cdn.example/poster.jpg"


def test_no_formats_raises(monkeypatch):
    ie = plugin.HQPornerIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    webpage = re.sub(r"<iframe\b[^>]*>", "", VIDEO_HTML)
    monkeypatch.setattr(ie, "_download_webpage", lambda *args, **kwargs: webpage)

    with pytest.raises(
            plugin.ExtractorError, match="No downloadable video files"):
        ie._real_extract(VIDEO_URL)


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
        VIDEO_URL, "http://user:p%40ss@proxy.example:3128") == "<html/>"
    assert captured["proxy"] == {
        "url": "http://proxy.example:3128",
        "username": "user",
        "password": "p@ss",
    }
    assert captured["session"] == plugin.FLARESOLVERR_SESSION


def test_solver_proxy_prefers_yt_dlp_option(monkeypatch):
    ie = plugin.HQPornerIE(YoutubeDL({
        "quiet": True, "no_warnings": True, "proxy": "http://option:3128"}))
    monkeypatch.setenv("HQPORNER_PROXY", "http://env:3128")

    assert ie._solver_proxy() == "http://option:3128"


def test_solver_proxy_falls_back_to_env(monkeypatch):
    ie = plugin.HQPornerIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.delenv("HQPORNER_PROXY", raising=False)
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
        VIDEO_URL, "http://user:p%40ss@proxy.example:3128") == "<html/>"
    assert len(calls) == 1
    payload, headers = calls[0]
    assert payload["cmd"] == "request.get"
    assert payload["url"] == VIDEO_URL
    assert "session" not in payload and "proxy" not in payload
    assert headers["x-proxy-server"] == "http://proxy.example:3128"
    assert headers["x-proxy-username"] == "user"
    assert headers["x-proxy-password"] == "p@ss"

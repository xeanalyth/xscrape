import importlib.util
import json
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "porndoe.py"
)
SPEC = importlib.util.spec_from_file_location("porndoe_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene_trans.html").read_text(encoding="utf-8")
SERVICE = json.loads((FIXTURES / "service.json").read_text(encoding="utf-8"))
EMBED = json.loads((FIXTURES / "embed.json").read_text(encoding="utf-8"))

VIDEO_URL = "https://porndoe.com/watch/pd0e9i5x1l3x"
EMBED_URL = "https://porndoe.com/embed/pd0e9i5x1l3x"
MEDIA_1080 = SERVICE["payload"]["player"]["sources"]["deo"][0]["link"]


@pytest.fixture
def extractor(monkeypatch):
    ie = plugin.PornDoeIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(("page", url))
        return SCENE_HTML

    def fake_json(url, video_id, *args, **kwargs):
        requested.append(("json", url))
        if "embed.json" in url:
            return EMBED
        return SERVICE

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)
    monkeypatch.setattr(ie, "_download_json", fake_json)
    return ie, requested


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://www.porndoe.com/watch/pd0e9i5x1l3x",
    "https://porndoe.com/watch/pd0e9i5x1l3x/",
    "https://br.porndoe.com/watch/pd0e9i5x1l3x",
    "https://de.porndoe.com/watch/pd0e9i5x1l3x",
    "https://porndoe.com/br/watch/pd0e9i5x1l3x",
    "https://porndoe.com/fr/watch/pd0e9i5x1l3x",
    EMBED_URL,
    "https://porndoe.com/embed/pd0e9i5x1l3x/",
])
def test_suitable_urls(url):
    assert plugin.PornDoeIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://porndoe.com/",
    "https://porndoe.com/pornstars",
    "https://porndoe.com/pornstars-profile/lana-rhoades-1",
    "https://porndoe.com/str/search?keywords=lana",
    "https://porndoe.com/watch/",
    "https://example.com/watch/pd0e9i5x1l3x",
])
def test_unsuitable_urls(url):
    assert not plugin.PornDoeIE.suitable(url)


def test_helpers():
    assert plugin._parse_iso_duration("T1M24S") == 84
    assert plugin._parse_iso_duration("PT1H2M3S") == 3723
    assert plugin._parse_iso_duration("P0DT0H40M21S") == 2421
    assert plugin._parse_iso_duration("") is None
    assert plugin._clean_text("<b>Big Boobs,</b>") == "Big Boobs,"
    assert plugin._split_list(["Big Boobs,", "<span>MILF,</span>"]) == [
        "Big Boobs", "MILF"]


def test_extract(extractor):
    ie, requested = extractor
    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "pd0e9i5x1l3x"
    assert info["display_id"] == "pd0e9i5x1l3x"
    assert info["title"] == (
        "Curvy Trans Beauty Strokes His Cock While Kissing Him Deep")
    assert info["duration"] == 84
    assert info["upload_date"] == "20261201"
    assert info["timestamp"] == 1796147706
    assert info["age_limit"] == 18
    assert info["webpage_url"] == VIDEO_URL
    assert info["thumbnail"] == (
        "https://p.cdnc.porndoe.com/image/movie/crop/0x1080/"
        "2/3/9/2/9/9/7/video_1795657897_15.jpg")
    assert info["view_count"] == 69
    assert info["uploader"] == "Black TGirls"
    assert info["uploader_url"] == (
        "https://porndoe.com/channel-profile/black-tgirls")
    assert info["cast"] == ["Brian Bonds"]

    categories = set(info["categories"])
    assert {"Shemale", "Ebony", "Handjob", "Hardcore", "Blowjob"} <= categories
    tags = set(info["tags"])
    assert {"TGirl", "Trans", "Shemale Hardcore"} <= tags

    assert len(info["formats"]) == 7
    by_id = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert set(by_id) == {
        "hls-720p", "hls-480p", "hls-240p",
        "http-720p", "http-480p", "http-240p", "http-1080p",
    }
    hls = by_id["hls-480p"]
    assert hls["protocol"] == "m3u8_native"
    assert hls["ext"] == "mp4"
    assert hls["height"] == 480
    assert hls["http_headers"]["Referer"] == VIDEO_URL
    direct = by_id["http-1080p"]
    assert direct["protocol"] == "https"
    assert direct["ext"] == "mp4"
    assert direct["height"] == 1080
    assert direct["url"] == MEDIA_1080

    assert requested == [
        ("page", VIDEO_URL),
        ("json", f"https://porndoe.com/service/index.json"),
    ]


def test_locale_path_is_normalised(extractor):
    ie, requested = extractor
    info = ie._real_extract("https://porndoe.com/br/watch/pd0e9i5x1l3x")

    assert info["id"] == "pd0e9i5x1l3x"
    assert requested[0] == (
        "page", "https://br.porndoe.com/watch/pd0e9i5x1l3x")
    assert requested[1] == (
        "json", "https://br.porndoe.com/service/index.json")


def test_embed_input_uses_watch_page(extractor):
    ie, requested = extractor
    info = ie._real_extract(EMBED_URL)

    assert info["id"] == "pd0e9i5x1l3x"
    assert requested[0] == ("page", VIDEO_URL)
    assert info["webpage_url"] == VIDEO_URL


def test_embed_manifest_fallback(monkeypatch):
    ie = plugin.PornDoeIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(url)
        return SCENE_HTML

    def fake_json(url, video_id, *args, **kwargs):
        requested.append(url)
        if "embed.json" in url:
            return EMBED
        return {"payload": {}}

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)
    monkeypatch.setattr(ie, "_download_json", fake_json)

    info = ie._real_extract(VIDEO_URL)

    assert len(info["formats"]) == 1
    assert info["formats"][0]["format_id"] == "http-480p"
    assert info["formats"][0]["height"] == 480
    assert requested[-1] == "https://porndoe.com/service/embed.json"


def test_no_formats_raises(monkeypatch):
    ie = plugin.PornDoeIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *a, **k: SCENE_HTML)
    monkeypatch.setattr(
        ie, "_download_json",
        lambda url, video_id, *a, **k: {"payload": {}})

    with pytest.raises(
            plugin.ExtractorError, match="No downloadable video files"):
        ie._real_extract(VIDEO_URL)


def test_proxy_bypass_uses_direct_request_target(monkeypatch):
    from yt_dlp.networking.common import Request

    ie = plugin.PornDoeIE(YoutubeDL({
        "quiet": True, "no_warnings": True,
        "proxy": "http://proxy.example:3128",
    }))
    target = ie._request_target(VIDEO_URL)
    assert isinstance(target, Request)
    assert target.proxies == {"all": None}

    monkeypatch.setenv("PORNDOE_PROXY", "socks5://proxy.example:1080")
    target = plugin.PornDoeIE(YoutubeDL({
        "quiet": True, "no_warnings": True,
        "proxy": "http://proxy.example:3128",
    }))._request_target(VIDEO_URL)
    assert isinstance(target, Request)
    assert target.proxies == {"all": "socks5://proxy.example:1080"}

    monkeypatch.setenv("PORNDOE_USE_GLOBAL_PROXY", "1")
    monkeypatch.delenv("PORNDOE_PROXY", raising=False)
    target = plugin.PornDoeIE(YoutubeDL({
        "quiet": True, "no_warnings": True,
        "proxy": "http://proxy.example:3128",
    }))._request_target(VIDEO_URL)
    assert target == VIDEO_URL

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
    / "stiefmutter.py"
)
SPEC = importlib.util.spec_from_file_location("stiefmutter_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
HLS_MEDIA = json.loads((FIXTURES / "hls.json").read_text(encoding="utf-8"))
MP4_MEDIA = json.loads((FIXTURES / "mp4.json").read_text(encoding="utf-8"))

VIDEO_URL = "https://en.stiefmutter.com/watch/285441231/"
EMBED_URL = "https://en.stiefmutter.com/embed/285441231/"


@pytest.fixture
def extractor(monkeypatch):
    ie = plugin.StiefmutterIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(("page", url, kwargs))
        return SCENE_HTML

    def fake_json(url, video_id, *args, **kwargs):
        requested.append(("json", url, kwargs))
        if "/media/hls/" in url:
            return HLS_MEDIA
        if "/media/mp4/" in url:
            return MP4_MEDIA
        raise AssertionError(f"unexpected JSON URL: {url}")

    def fake_m3u8(url, video_id, *args, **kwargs):
        return [{
            "url": url,
            "format_id": kwargs.get("m3u8_id", "hls"),
            "ext": "mp4",
            "height": 720,
        }]

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)
    monkeypatch.setattr(ie, "_download_json", fake_json)
    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)
    return ie, requested


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://www.stiefmutter.com/watch/285441231/",
    "https://stiefmutter.com/watch/285441231/",
    "https://en.stiefmutter.com/watch/285441231",
    "https://www.stiefmutter.com/watch/285441231",
    EMBED_URL,
    "https://www.stiefmutter.com/embed/285441231",
    "https://en.stiefmutter.com/watch/285441231/a-slug-that-the-site-404s/",
])
def test_suitable_urls(url):
    assert plugin.StiefmutterIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.stiefmutter.com/",
    "https://www.stiefmutter.com/pornstar/abella-danger/",
    "https://www.stiefmutter.com/channel/touch-my-wife/",
    "https://example.com/watch/285441231/",
    "https://www.stiefmutter.com/watch/not-a-number/",
])
def test_unsuitable_urls(url):
    assert not plugin.StiefmutterIE.suitable(url)


def test_helpers():
    assert plugin._clean_text("<b>Big Tits</b>, HD") == "Big Tits, HD"
    assert plugin._dedupe(["HD", "hd ", "Babe"]) == ["HD", "Babe"]
    assert plugin._attr('<a href="/x" class="y">', "href") == "/x"
    assert plugin.parse_date("2026-09-29T20:32:06+00:00") == "2026-09-29"
    assert plugin.parse_date("Published on November 7, 2026") == "2026-11-07"
    player = plugin.parse_playervars(SCENE_HTML)
    assert player["video_duration"] == "1182"
    assert len(player["mediaDefinitions"]) == 2


def test_extract(extractor):
    ie, requested = extractor
    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "285441231"
    assert info["title"] == (
        "TouchMyWife - Mature Housewives LOVE Black Guys - Compilation")
    assert info["duration"] == 1182
    assert info["upload_date"] == "20260929"
    assert info["age_limit"] == 18
    assert info["webpage_url"] == VIDEO_URL
    assert info["thumbnail"].startswith(
        "https://pix-cdn77.ypncdn.com/")
    assert info["uploader"] == "TouchMyWife"
    assert info["channel"] == "TouchMyWife"
    assert info["channel_url"] == (
        "https://www.stiefmutter.com/channel/touch-my-wife/")
    assert info["cast"] == [
        "Brickzilla", "Jonathan Jordan", "Mandy Rhea", "Syren De Mer"]
    assert info["categories"] == [
        "Amateur", "Big Dick", "Big Tits", "Brunette",
        "Compilation", "HD", "Interracial", "MILF"]
    assert "big boobs" in info["tags"]
    assert "description" not in info

    assert len(info["formats"]) == 8
    by_id = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert set(by_id) == {
        "hls-720", "hls-480", "hls-240", "hls-1080",
        "mp4-1080p", "mp4-720p", "mp4-480p", "mp4-240p",
    }
    assert by_id["mp4-1080p"]["height"] == 1080
    assert by_id["mp4-720p"]["height"] == 720
    assert by_id["mp4-240p"]["height"] == 240
    assert by_id["mp4-1080p"]["http_headers"]["Referer"] == VIDEO_URL

    page_request = requested[0]
    assert page_request[0] == "page"
    assert page_request[1] == VIDEO_URL
    json_urls = [item[1] for item in requested if item[0] == "json"]
    assert len(json_urls) == 2
    assert any("/media/hls/" in url for url in json_urls)
    assert any("/media/mp4/" in url for url in json_urls)


def test_embed_input(extractor):
    ie, requested = extractor
    info = ie._real_extract(EMBED_URL)

    assert info["id"] == "285441231"
    assert requested[0][1] == VIDEO_URL


def test_homepage_raises(monkeypatch):
    ie = plugin.StiefmutterIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: (
            '<html><div id="checkMyAgeWrapper">geo blocked</div></html>'))
    with pytest.raises(
            plugin.ExtractorError, match="geo-blocked"):
        ie._real_extract(VIDEO_URL)


def test_no_playervars_raises(monkeypatch):
    ie = plugin.StiefmutterIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: '<html><div id="watch-container"></div></html>')
    with pytest.raises(
            plugin.ExtractorError, match="playervars"):
        ie._real_extract(VIDEO_URL)


def test_no_formats_raises(monkeypatch):
    ie = plugin.StiefmutterIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = re_sub_playervars_media(SCENE_HTML)
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: page)
    with pytest.raises(
            plugin.ExtractorError, match="No downloadable video"):
        ie._real_extract(VIDEO_URL)


def re_sub_playervars_media(page):
    """Replace the playervars mediaDefinitions array with an empty array."""
    marker = "playervars:"
    start = page.find(marker)
    if start == -1:
        return page
    object_start = page.find("{", start)
    depth = 0
    end = None
    for index in range(object_start, len(page)):
        char = page[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    if end is None:
        return page
    player = json.loads(page[object_start:end])
    player["mediaDefinitions"] = []
    return page[:object_start] + json.dumps(player) + page[end:]

import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "gaybingo.py"
)
SPEC = importlib.util.spec_from_file_location("gaybingo_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://gay.bingo/video/2834755"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")


def test_valid_and_invalid_urls():
    for url in (
        SCENE_URL,
        "https://gay.bingo/video/2834755/",
        "https://de.gay.bingo/video/2834755",
        "https://gay.bingo/embed/2834755",
        "https://gay.bingo/video/2834755?x=1",
    ):
        assert re.match(plugin.GayBingoIE._VALID_URL, url)
    for url in (
        "https://gay.bingo/model/Alex%20Adams",
        "https://gay.bingo/search/teen",
        "https://example.com/video/2834755",
    ):
        assert not re.match(plugin.GayBingoIE._VALID_URL, url)


def test_helpers_read_video_info_and_media():
    info = plugin._video_info(SCENE_HTML)

    assert info["id"] == "2834755"
    assert info["duration"] == 395
    assert plugin._title(SCENE_HTML, info, "2834755") == (
        "Tino bisexual teens, 18 year old first time, erste mal bi")
    assert plugin._duration(info.get("duration")) == 395
    assert plugin._duration("PT00H6M35S") == 395
    assert plugin._upload_date(SCENE_HTML, info) == "20210916"
    assert plugin._thumbnail(SCENE_HTML, info) == (
        "https://nlt05.gay.bingo/3/3/5/"
        "335a9aa5170f4aa8fcb52a4a41751f56/thumbs/480x270/1.jpeg")
    media = plugin._media_urls(SCENE_HTML)
    assert media == [
        "https://nlv09.gay.bingo/stream/720p/index.m3u8?h=token&e=1797906545"
    ]
    tags = plugin._tags(info)
    assert "Teens" in tags or "teens" in tags
    assert "Firstime" in tags or "first time" in tags


def test_real_extract_uses_hls_player():
    ie = plugin.GayBingoIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    calls = []

    def fake_webpage(url, video_id, *args, **kwargs):
        calls.append(("page", url))
        return SCENE_HTML

    def fake_m3u8(manifest, video_id, *args, **kwargs):
        calls.append(("m3u8", manifest, kwargs))
        return [{
            "url": manifest,
            "format_id": "hls-720p",
            "ext": "mp4",
            "height": 720,
        }]

    ie._download_webpage = fake_webpage
    ie._extract_m3u8_formats = fake_m3u8

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "2834755"
    assert info["title"] == (
        "Tino bisexual teens, 18 year old first time, erste mal bi")
    assert info["duration"] == 395
    assert info["upload_date"] == "20210916"
    assert info["age_limit"] == 18
    assert info["webpage_url"] == SCENE_URL
    assert info["thumbnail"] == (
        "https://nlt05.gay.bingo/3/3/5/"
        "335a9aa5170f4aa8fcb52a4a41751f56/thumbs/480x270/1.jpeg")
    assert "Teens" in info["tags"] or "teens" in info["tags"]
    assert info["formats"][0]["url"].startswith(
        "https://nlv09.gay.bingo/stream/720p/index.m3u8")
    assert info["formats"][0]["http_headers"]["Referer"] == SCENE_URL
    assert calls[0] == ("page", SCENE_URL)
    assert calls[1][0] == "m3u8"
    assert calls[1][2]["headers"]["Referer"] == SCENE_URL
    assert calls[1][2]["entry_protocol"] == "m3u8_native"


def test_missing_media_raises():
    ie = plugin.GayBingoIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: (
        "<html><head><title>Scene</title></head><body></body></html>")

    with pytest.raises(ExtractorError, match="No video sources"):
        ie._real_extract(SCENE_URL)

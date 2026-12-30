import importlib.util
import json
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "bdsmvilla.py")
FIXTURES = Path(__file__).parent / "fixtures"
SPEC = importlib.util.spec_from_file_location("bdsmvilla_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

SCENE_URL = (
    "https://bdsmvilla.com/video/24889/"
    "dominating-chanel-preston-with-james-deen-and-isis-love"
)
MP4_URL = (
    "https://bdsmvilla.com/video/72446/james-deen-and-dana-dearmond")


def fixture_text(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def fixture_json(name):
    return json.loads(fixture_text(name))


def test_duration_helper():
    assert plugin._duration(5138.99) == 5139
    assert plugin._duration("1:02:03") == 3723
    assert plugin._duration(None) is None


@pytest.mark.parametrize(
    "url",
    [
        SCENE_URL,
        "https://bdsmvilla.com/video/24889/",
        "https://www.bdsmvilla.com/video/24889/slug",
        "https://bdsmstreak.com/embed/24889?nc=1",
    ],
)
def test_valid_url(url):
    assert re.match(plugin.BdsmvillaIE._VALID_URL, url)


@pytest.mark.parametrize(
    "url",
    [
        "https://bdsmvilla.com/models/chanel-preston",
        "https://bdsmvilla.com/album/60",
        "https://example.com/video/24889/slug",
    ],
)
def test_invalid_url(url):
    assert not re.match(plugin.BdsmvillaIE._VALID_URL, url)


def test_extract_direct_mp4():
    from yt_dlp import YoutubeDL

    ie = plugin.BdsmvillaIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_json = lambda *args, **kwargs: fixture_json("video_mp4.json")
    info = ie._real_extract(MP4_URL)

    assert info["id"] == "72446"
    assert info["title"] == "James Deen and Dana DeArmond"
    assert info["upload_date"] == "20260624"
    assert info["duration"] == 2019
    assert info["age_limit"] == 18
    assert info["webpage_url"] == MP4_URL
    assert info["cast"] == ["James Deen", "Dana DeArmond"]
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["url"] == (
        "https://cdn05.mespeaks.com/storage/videos/2025/11/4/"
        "bdsmvilla-4-E03rjeT7NY.mp4")


def test_extract_embed_player():
    from yt_dlp import YoutubeDL

    ie = plugin.BdsmvillaIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    seen = {}

    def fake_download_webpage(url, video_id, *args, **kwargs):
        seen["url"] = url
        return fixture_text("embed.html")

    ie._download_json = lambda *args, **kwargs: fixture_json("video.json")
    ie._download_webpage = fake_download_webpage
    info = ie._real_extract(SCENE_URL)

    assert seen["url"] == "https://bdsmstreak.com/embed/24889?nc=1"
    assert info["id"] == "24889"
    assert info["title"] == (
        "Dominating Chanel Preston with James Deen and Isis Love")
    assert info["upload_date"] == "20180902"
    assert info["duration"] == 5139
    assert info["thumbnail"] == (
        "https://bdsmvilla.com/vthumbs/24889/default.jpg")
    assert info["cast"] == ["Chanel Preston", "Isis Love", "James Deen"]
    assert "threesome" in info["tags"]
    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["url"] == "https://cdn1.mespeaks.com/24889.mp4"
    assert fmt["ext"] == "mp4"
    assert fmt["http_headers"]["Referer"] == SCENE_URL


def test_extract_embed_fallback_when_api_has_no_embed_url():
    from yt_dlp import YoutubeDL

    video = fixture_json("video.json")
    video["data"]["embed_url"] = None
    ie = plugin.BdsmvillaIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    seen = []

    def fake_download_webpage(url, video_id, *args, **kwargs):
        seen.append(url)
        return fixture_text("embed.html")

    ie._download_json = lambda *args, **kwargs: video
    ie._download_webpage = fake_download_webpage
    info = ie._real_extract(SCENE_URL)

    assert seen == ["https://bdsmstreak.com/embed/24889?nc=1"]
    assert info["formats"][0]["url"] == "https://cdn1.mespeaks.com/24889.mp4"

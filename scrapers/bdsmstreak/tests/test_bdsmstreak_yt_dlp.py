import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "bdsmstreak.py")
FIXTURES = Path(__file__).parent / "fixtures"
SPEC = importlib.util.spec_from_file_location("bdsmstreak_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

SCENE_URL = (
    "https://v3.bdsmstreak.com/video/24889/"
    "dominating-chanel-preston-with-james-deen-and-isis-love"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_valid_urls():
    for url in (
        SCENE_URL,
        "https://v3.bdsmstreak.com/video/24889/",
        "https://bdsmstreak.com/video/24889/slug",
        "https://www.bdsmstreak.com/video/24889/slug",
        "https://v3.bdsmstreak.com/playertw/24889",
    ):
        assert re.match(plugin.BdsmstreakIE._VALID_URL, url), url
    for url in (
        "https://v3.bdsmstreak.com/performer/chanel-preston",
        "https://v3.bdsmstreak.com/search?q=chanel",
        "https://example.com/video/24889/slug",
    ):
        assert not re.match(plugin.BdsmstreakIE._VALID_URL, url), url


def test_extract_scene_from_fixture():
    ydl = __import__("yt_dlp").YoutubeDL({"quiet": True})
    ie = plugin.BdsmstreakIE(ydl)
    ie._download_webpage = lambda *a, **k: fixture("scene.html")
    info = ie._real_extract(SCENE_URL)
    assert info["id"] == "24889"
    assert info["title"] == (
        "Dominating Chanel Preston with James Deen and Isis Love")
    assert info["description"].startswith("Watch Dominating Chanel Preston")
    assert info["thumbnail"] == (
        "https://v3.bdsmstreak.com/media/videos/tmb/24889/1.jpg")
    assert info["upload_date"] == "20261225"
    assert info["duration"] == 5138
    assert info["view_count"] == 224599
    assert info["webpage_url"] == SCENE_URL
    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["url"] == "https://cdn1.mespeaks.com/24889.mp4"
    assert fmt["ext"] == "mp4"
    assert fmt["width"] == 1280
    assert fmt["height"] == 720


def test_extract_embed_resolves_canonical():
    ydl = __import__("yt_dlp").YoutubeDL({"quiet": True})
    ie = plugin.BdsmstreakIE(ydl)
    calls = []

    def fake_download(url, video_id, *args, **kwargs):
        calls.append(url)
        if "/playertw/" in url:
            return (
                '<html><head><link rel="canonical" href="'
                + SCENE_URL + '"></head></html>')
        return fixture("scene.html")

    ie._download_webpage = fake_download
    info = ie._real_extract("https://v3.bdsmstreak.com/playertw/24889")
    assert info["title"] == (
        "Dominating Chanel Preston with James Deen and Isis Love")
    assert info["webpage_url"] == SCENE_URL
    assert calls == [
        "https://v3.bdsmstreak.com/playertw/24889",
        SCENE_URL,
    ]

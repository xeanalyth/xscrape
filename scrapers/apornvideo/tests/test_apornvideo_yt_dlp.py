import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "apornvideo.py"
)
SPEC = importlib.util.spec_from_file_location("apornvideo_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.apornvideo.com/video/"
    "11542c4a/lolly-luv-fingers-her-tight-asshole/"
)
EMBED_URL = "https://www.apornvideo.com/embed/11542c4a/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_valid_urls():
    assert re.match(plugin.APornVideoIE._VALID_URL, SCENE_URL)
    assert re.match(plugin.APornVideoIE._VALID_URL, EMBED_URL)
    assert not re.match(
        plugin.APornVideoIE._VALID_URL,
        "https://www.apornvideo.com/porn/loly33/")


def test_real_extract(monkeypatch):
    ie = plugin.APornVideoIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene.html"))

    def fake_formats(url, video_id, ext, **kwargs):
        assert "master.m3u8" in url
        assert kwargs["headers"]["Referer"].startswith(
            "https://www.apornvideo.com/video/11542c4a/")
        return [{
            "url": url,
            "ext": "mp4",
            "format_id": "hls-1080",
            "height": 1920,
        }]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_formats)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "11542c4a"
    assert info["title"] == "Lolly Luv Shows Off Her Tight Ass"
    assert info["duration"] == 221
    assert info["upload_date"] == "20251219"
    assert info["uploader"] == "Lolly Luv"
    assert info["age_limit"] == 18
    assert info["thumbnail"].endswith("/source-poster-960.jpg")
    assert "Masturbation" in info["tags"]
    assert len(info["formats"]) == 1
    assert info["formats"][0]["url"].endswith("/p1/master.m3u8")
    assert info["formats"][0]["http_headers"]["Referer"] == SCENE_URL

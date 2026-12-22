"""Offline tests for the TheGay yt-dlp extractor."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).resolve().parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "thegay.py"
)
SPEC = importlib.util.spec_from_file_location("thegay_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://thegay.com/videos/590301/"
    "bisexual-orgy-with-victoria-pure-and-nicole-sweet/"
)
VIDEO = json.loads((FIXTURES / "video.json").read_text(encoding="utf-8"))
VIDEO_FILES = json.loads(
    (FIXTURES / "video_files.json").read_text(encoding="utf-8"))


def test_valid_and_invalid_urls():
    for url in (
        SCENE_URL,
        "https://www.thegay.com/videos/590301/",
        "https://thegay.com/embed/590301/",
        "https://thegay.tube/videos/590301/slug/",
        "https://thegay.cc/videos/590301/slug/",
    ):
        assert re.match(plugin.TheGayIE._VALID_URL, url)
    for url in (
        "https://thegay.com/models/kurt-lockwood/",
        "https://example.com/videos/590301/slug/",
        "https://thegay.com/videos/not-an-id/",
    ):
        assert not re.match(plugin.TheGayIE._VALID_URL, url)


def test_decode_video_url_from_fixture():
    decoded = plugin._decode_url(VIDEO_FILES[0]["video_url"])
    assert decoded == (
        "/get_file/1/17d3848959eacf29392909eafd761123b74a5af5c7/"
        "590000/590301/590301.mp4/?d=340&br=122&ti=1797901896"
    )


def test_real_extract_uses_api():
    ie = plugin.TheGayIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return VIDEO
        if "/api/videofile.php" in url:
            return VIDEO_FILES
        raise AssertionError(f"unexpected URL: {url}")

    ie._download_json = fake_download_json
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "590301"
    assert info["display_id"] == (
        "bisexual-orgy-with-victoria-pure-and-nicole-sweet")
    assert info["title"] == (
        "Bisexual orgy with Victoria Pure and Nicole Sweet")
    assert info["upload_date"] == "20191111"
    assert info["duration"] == 340
    assert info["age_limit"] == 18
    assert info["thumbnail"].endswith("/590301/preview.jpg")
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["url"].startswith(
        "https://thegay.com/get_file/")
    assert info["formats"][0]["http_headers"]["Referer"] == SCENE_URL
    assert info["tags"] == [
        "College", "Big Cock", "Blowjob", "Deepthroat", "Group Sex"
    ]
    # The placeholder FULL VIDEO channel is not reported as the uploader.
    assert info["uploader"] == "avillerawguy"


def test_mirror_host_stays_in_format_url():
    ie = plugin.TheGayIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return VIDEO
        if "/api/videofile.php" in url:
            return VIDEO_FILES
        raise AssertionError(f"unexpected URL: {url}")

    ie._download_json = fake_download_json
    info = ie._real_extract(
        "https://thegay.tube/videos/590301/"
        "bisexual-orgy-with-victoria-pure-and-nicole-sweet/")
    assert info["formats"][0]["url"].startswith(
        "https://thegay.tube/get_file/")

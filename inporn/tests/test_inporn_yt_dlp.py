import importlib.util
import json
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "inporn.py"
SPEC = importlib.util.spec_from_file_location("inporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = json.loads((FIXTURES / "video.json").read_text(encoding="utf-8"))
FILES = json.loads((FIXTURES / "videofile.json").read_text(encoding="utf-8"))
ENCODED = FILES[0]["video_url"]

VIDEO_URL = (
    "https://inporn.com/video/1314319/"
    "watch-comely-and-porn-with-abella-dangers-"
    "abella-danger-and-manuel-ferrara/"
)


def test_decode_video_url():
    decoded = plugin._decode_video_url(ENCODED)

    assert decoded is not None
    assert decoded.startswith("/get_file/1/")
    assert "/1314000/1314319/1314319_lq.mp4/" in decoded


def test_decode_video_url_passthrough():
    assert plugin._decode_video_url("https://example.test/x.mp4") == (
        "https://example.test/x.mp4"
    )
    assert plugin._decode_video_url("") is None


def test_helpers():
    assert plugin._parse_duration("8:00") == 480
    assert plugin._parse_duration("1:02:03") == 3723
    assert plugin._upload_date("2023-03-03 11:41:26") == "20230303"


@pytest.mark.parametrize(
    "url",
    [
        (
            "https://inporn.com/video/1314319/"
            "watch-comely-and-porn-with-abella-dangers-"
            "abella-danger-and-manuel-ferrara/"
        ),
        "https://www.inporn.com/video/1314319/",
        "https://inporn.com/videos/1314319/",
        "https://inporn.com/embed/1314319",
    ],
)
def test_valid_url(url):
    assert re.match(plugin.InpornIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.InpornIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return VIDEO
        if "/api/videofile.php" in url:
            return FILES
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "1314319"
    assert info["title"].startswith("Watch Comely And Porn")
    assert info["upload_date"] == "20230303"
    assert info["duration"] == 480
    assert info["age_limit"] == 18
    assert "uploader" not in info
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["format_id"] == "lq"
    assert info["formats"][0]["url"].startswith("https://inporn.com/get_file/")
    assert "Abella Danger" in info["cast"]
    assert "Big Ass" in info["tags"]


def test_extract_uses_channel_studio(monkeypatch):
    video = json.loads(json.dumps(VIDEO))
    video["video"]["channel"] = {"title": "HardX", "dir": "hardx"}
    ie = plugin.InpornIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return video
        return FILES

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["uploader"] == "HardX"
    assert info["uploader_url"] == "https://inporn.com/pornsite/hardx/"

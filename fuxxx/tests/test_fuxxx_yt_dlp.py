import importlib.util
import json
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "fuxxx.py"
SPEC = importlib.util.spec_from_file_location("fuxxx_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = json.loads((FIXTURES / "video.json").read_text(encoding="utf-8"))

VIDEO_URL = "https://fuxxx.com/videos/2130394/what-a-woman-alisa-i/"
ENCODED = (
    "L2dldF9maWxlLz\u0415v\u041cDlhZjFjZWQwODY2\u041cT\u0412kY2ZlZTYw"
    "\u041cm\u041c1OGFj\u041cj\u04152ZWIy\u041cG\u041c1\u041cTk2\u041c"
    "2\u041c4LzIx\u041cz\u0410w\u041cD\u0410v\u041cj\u0415z\u041cD\u041c"
    "5N\u04218y\u041cT\u041cw\u041czk0Lm1wN\u04218,ZD0zNDkmYnI9\u041cT"
    "\u04103JnRpPT\u04153OTYx\u041cjI1NTc~"
)


def test_decode_video_url():
    decoded = plugin._decode_video_url(ENCODED)

    assert decoded is not None
    assert decoded.startswith("/get_file/1/")
    assert "/2130000/2130394/2130394.mp4/" in decoded


def test_decode_video_url_passthrough():
    assert plugin._decode_video_url("https://example.test/x.mp4") == (
        "https://example.test/x.mp4"
    )
    assert plugin._decode_video_url("") is None


def test_helpers():
    assert plugin._parse_duration("5:49") == 349
    assert plugin._upload_date("2026-11-29 18:40:00") == "20261129"


@pytest.mark.parametrize(
    "url",
    [
        "https://fuxxx.com/videos/2130394/what-a-woman-alisa-i/",
        "https://www.fuxxx.com/videos/2130394/",
        "https://fuxxx.com/embed/2130394",
    ],
)
def test_valid_url(url):
    assert re.match(plugin.FuxxxIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.FuxxxIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return VIDEO
        if "/api/videofile.php" in url:
            return [{"format": ".mp4", "video_url": ENCODED, "is_default": 1}]
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "2130394"
    assert info["title"] == "What A Woman - Alisa I"
    assert info["upload_date"] == "20261129"
    assert info["duration"] == 349
    assert info["uploader"] == "FEMJOY"
    assert info["age_limit"] == 18
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["url"].startswith("https://fuxxx.com/get_file/")

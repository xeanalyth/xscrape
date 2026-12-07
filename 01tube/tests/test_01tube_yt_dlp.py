import importlib.util
import json
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "onetube.py"
)
SPEC = importlib.util.spec_from_file_location("onetube_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = json.loads((FIXTURES / "video.json").read_text(encoding="utf-8"))

VIDEO_URL = (
    "https://01tube.com/videos/772911/mila-pie-blonde-babe-in-white-shirt/"
)
ENCODED = (
    "L2dldF9maWxlLz\u0415vYWNkY2U3YTU0\u041czcy\u041c2NmYWYxNTc1YmUy"
    "ZDQ2ZmRlODQ1OT\u041c5ODll\u041c2FjLzc3\u041cj\u0410w\u041c\u0421"
    "83NzI5\u041cT\u0415vNzcyOT\u0415xLm1wN\u04218,ZD00OD\u0410mYnI9"
    "\u041cjQwJnRpPT\u04153OTYx\u041cjI2\u041cz\u0410~"
)


def test_decode_video_url():
    decoded = plugin._decode_video_url(ENCODED)

    assert decoded is not None
    assert decoded.startswith("/get_file/1/")
    assert "/772000/772911/772911.mp4/" in decoded


def test_helpers():
    assert plugin._parse_duration("08:00") == 480
    assert plugin._upload_date("2026-11-29 20:00:00") == "20261129"


@pytest.mark.parametrize(
    "url",
    [
        VIDEO_URL,
        "https://www.01tube.com/videos/772911/",
        "https://01tube.com/embed/772911",
    ],
)
def test_valid_url(url):
    assert re.match(plugin.OneTubeIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.OneTubeIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return VIDEO
        if "/api/videofile.php" in url:
            return [{"format": ".mp4", "video_url": ENCODED, "is_default": 1}]
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "772911"
    assert info["title"] == "Mila Pie - Blonde Babe In White Shirt"
    assert info["upload_date"] == "20261129"
    assert info["duration"] == 480
    assert info["uploader"] == "ClubSweethearts"
    assert info["age_limit"] == 18
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["url"].startswith("https://01tube.com/get_file/")

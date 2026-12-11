import importlib.util
import json
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "teen21.py"
SPEC = importlib.util.spec_from_file_location("teen21_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = json.loads((FIXTURES / "video.json").read_text(encoding="utf-8"))
FILES = json.loads((FIXTURES / "videofile.json").read_text(encoding="utf-8"))
ENCODED = FILES[0]["video_url"]

VIDEO_URL = "https://teen21.com/videos/129156/estefania-pahe-amber-rose-and-amber-black-in-big-tits-black-babe-and-hot-spanish-milf-posed/"


def test_decode_video_url():
    decoded = plugin._decode_video_url(ENCODED)

    assert decoded is not None
    assert decoded.startswith("/get_file/")
    assert "/129156/" in decoded


def test_decode_video_url_passthrough():
    assert plugin._decode_video_url("https://example.test/x.mp4") == (
        "https://example.test/x.mp4"
    )
    assert plugin._decode_video_url("") is None


def test_helpers():
    assert plugin._parse_duration("361") == 361
    assert plugin._parse_duration("1:02:03") == 3723
    assert plugin._upload_date("2025-11-22 12:00:00") == "20251122"


@pytest.mark.parametrize(
    "url",
    [
        "https://teen21.com/videos/129156/estefania-pahe-amber-rose-and-amber-black-in-big-tits-black-babe-and-hot-spanish-milf-posed/",
        "https://www.teen21.com/videos/129156/",
        "https://teen21.com/embed/129156",
        
    ],
)
def test_valid_url(url):
    assert re.match(plugin.Teen21IE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.Teen21IE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return VIDEO
        if "/api/videofile.php" in url:
            return FILES
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "129156"
    assert info["title"] == 'Estefania Pahe, Amber Rose And Amber Black In Big Tits Black Babe And Hot Spanish Milf Posed'
    assert info["upload_date"] == "20251122"
    assert info["duration"] == 361
    assert info["age_limit"] == 18
    assert info["uploader"] == 'PlayBoy.tv'
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["format_id"] == "mp4"
    assert info["formats"][0]["url"].startswith("https://teen21.com/get_file/")
    assert "Katie Kush" in info["cast"]
    assert "Big Ass" in info["tags"]


def test_extract_uses_channel_studio(monkeypatch):
    video = json.loads(json.dumps(VIDEO))
    video["video"]["channel"] = {"title": "HardX", "dir": "hardx"}
    ie = plugin.Teen21IE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return video
        return FILES

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["uploader"] == "HardX"
    assert info["uploader_url"] == "https://teen21.com/channel/hardx/"

import importlib.util
import json
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "keporn.py"
SPEC = importlib.util.spec_from_file_location("keporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = json.loads((FIXTURES / "video.json").read_text(encoding="utf-8"))
FILES = json.loads((FIXTURES / "videofile.json").read_text(encoding="utf-8"))
ENCODED = FILES[0]["video_url"]

VIDEO_URL = "https://keporn.com/videos/191530/i-wont-tell-abella-danger/"


def test_decode_video_url():
    decoded = plugin._decode_video_url(ENCODED)

    assert decoded is not None
    assert decoded.startswith("/get_file/")
    assert "/191530/" in decoded


def test_decode_video_url_passthrough():
    assert plugin._decode_video_url("https://example.test/x.mp4") == (
        "https://example.test/x.mp4"
    )
    assert plugin._decode_video_url("") is None


def test_helpers():
    assert plugin._parse_duration("480") == 480
    assert plugin._parse_duration("1:02:03") == 3723
    assert plugin._upload_date("2025-11-25 12:00:00") == "20251125"


@pytest.mark.parametrize(
    "url",
    [
        "https://keporn.com/videos/191530/i-wont-tell-abella-danger/",
        "https://www.keporn.com/videos/191530/",
        "https://keporn.com/embed/191530",
        "https://f1.keporn.com/videos/191530/i-wont-tell-abella-danger/",
    ],
)
def test_valid_url(url):
    assert re.match(plugin.KepornIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.KepornIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return VIDEO
        if "/api/videofile.php" in url:
            return FILES
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "191530"
    assert info["title"] == 'I Wont Tell - Abella Danger'
    assert info["upload_date"] == "20251125"
    assert info["duration"] == 480
    assert info["age_limit"] == 18
    assert info["uploader"] == 'Abella Danger'
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["format_id"] == "mp4"
    assert info["formats"][0]["url"].startswith("https://keporn.com/get_file/")
    assert "Abella Danger" in info["cast"]
    assert "Brunette" in info["tags"]


def test_extract_uses_channel_studio(monkeypatch):
    video = json.loads(json.dumps(VIDEO))
    video["video"]["channel"] = {"title": "HardX", "dir": "hardx"}
    ie = plugin.KepornIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return video
        return FILES

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["uploader"] == "HardX"
    assert info["uploader_url"] == "https://keporn.com/channel/hardx/"

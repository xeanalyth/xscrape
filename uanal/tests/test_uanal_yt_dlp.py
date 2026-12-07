import importlib.util
import json
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "uanal.py"
SPEC = importlib.util.spec_from_file_location("uanal_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = json.loads((FIXTURES / "video.json").read_text(encoding="utf-8"))
FILES = json.loads((FIXTURES / "videofile.json").read_text(encoding="utf-8"))
ENCODED = FILES[0]["video_url"]

VIDEO_URL = "https://uanal.com/videos/114294/telari-love-anal-toys-at-home-alt-girl-telari-shows-it-all-2-busty-tattooed-milf-masturbating/"


def test_decode_video_url():
    decoded = plugin._decode_video_url(ENCODED)

    assert decoded is not None
    assert decoded.startswith("/get_file/")
    assert "/114294/" in decoded


def test_decode_video_url_passthrough():
    assert plugin._decode_video_url("https://example.test/x.mp4") == (
        "https://example.test/x.mp4"
    )
    assert plugin._decode_video_url("") is None


def test_helpers():
    assert plugin._parse_duration("479") == 479
    assert plugin._parse_duration("1:02:03") == 3723
    assert plugin._upload_date("2025-10-16 12:00:00") == "20251016"


@pytest.mark.parametrize(
    "url",
    [
        "https://uanal.com/videos/114294/telari-love-anal-toys-at-home-alt-girl-telari-shows-it-all-2-busty-tattooed-milf-masturbating/",
        "https://www.uanal.com/videos/114294/",
        "https://uanal.com/embed/114294",
        
    ],
)
def test_valid_url(url):
    assert re.match(plugin.UanalIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.UanalIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return VIDEO
        if "/api/videofile.php" in url:
            return FILES
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "114294"
    assert info["title"] == 'Telari Love - Anal Toys At Home: Alt Girl Telari Shows It All 2 - Busty Tattooed Milf Masturbating'
    assert info["upload_date"] == "20251016"
    assert info["duration"] == 479
    assert info["age_limit"] == 18
    assert info["uploader"] == 'Reality Kings'
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["format_id"] == "mp4"
    assert info["formats"][0]["url"].startswith("https://uanal.com/get_file/")
    assert "Telari Love" in info["cast"]
    assert "Amateur Anal Sex" in info["tags"]


def test_extract_uses_channel_studio(monkeypatch):
    video = json.loads(json.dumps(VIDEO))
    video["video"]["channel"] = {"title": "HardX", "dir": "hardx"}
    ie = plugin.UanalIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return video
        return FILES

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["uploader"] == "HardX"
    assert info["uploader_url"] == "https://uanal.com/channel/hardx/"

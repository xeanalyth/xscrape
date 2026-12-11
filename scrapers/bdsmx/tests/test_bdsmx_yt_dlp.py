import importlib.util
import json
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "bdsmx.py"
SPEC = importlib.util.spec_from_file_location("bdsmx_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = json.loads((FIXTURES / "video.json").read_text(encoding="utf-8"))
FILES = json.loads((FIXTURES / "videofile.json").read_text(encoding="utf-8"))
ENCODED = FILES[0]["video_url"]

VIDEO_URL = "https://bdsmx-porn.com/video/245159/full-length-danni-jones-teases-cock-handjob-edge-cum-oiled-up-post-cum-jerking-danni2427-mature-milf-cougar/"


def test_decode_video_url():
    decoded = plugin._decode_video_url(ENCODED)

    assert decoded is not None
    assert decoded.startswith("/get_file/")
    assert "/245159/" in decoded


def test_decode_video_url_passthrough():
    assert plugin._decode_video_url("https://example.test/x.mp4") == (
        "https://example.test/x.mp4"
    )
    assert plugin._decode_video_url("") is None


def test_helpers():
    assert plugin._parse_duration("479") == 479
    assert plugin._parse_duration("1:02:03") == 3723
    assert plugin._upload_date("2023-02-06 12:00:00") == "20230206"


@pytest.mark.parametrize(
    "url",
    [
        "https://bdsmx-porn.com/video/245159/full-length-danni-jones-teases-cock-handjob-edge-cum-oiled-up-post-cum-jerking-danni2427-mature-milf-cougar/",
        "https://www.bdsmx-porn.com/video/245159/",
        "https://bdsmx-porn.com/embed/245159",
        
    ],
)
def test_valid_url(url):
    assert re.match(plugin.BdsmxIE._VALID_URL, url)


def test_extract(monkeypatch):
    ie = plugin.BdsmxIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return VIDEO
        if "/api/videofile.php" in url:
            return FILES
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "245159"
    assert info["title"] == 'Full Length Danni Jones Teases Cock Handjob Edge Cum Oiled Up Post Cum Jerking - Danni2427 - Mature Milf Cougar'
    assert info["upload_date"] == "20230206"
    assert info["duration"] == 479
    assert info["age_limit"] == 18
    assert "uploader" not in info
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["format_id"] == "sd"
    assert info["formats"][0]["url"].startswith("https://bdsmx-porn.com/get_file/")
    assert "Danni Jones" in info["cast"]
    assert "BBW" in info["tags"]


def test_extract_uses_channel_studio(monkeypatch):
    video = json.loads(json.dumps(VIDEO))
    video["video"]["channel"] = {"title": "HardX", "dir": "hardx"}
    ie = plugin.BdsmxIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return video
        return FILES

    monkeypatch.setattr(ie, "_download_json", fake_download_json)

    info = ie._real_extract(VIDEO_URL)

    assert info["uploader"] == "HardX"
    assert info["uploader_url"] == "https://bdsmx-porn.com/pornsite/hardx/"

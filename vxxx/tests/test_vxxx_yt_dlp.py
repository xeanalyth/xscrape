import importlib.util
import json
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "vxxx.py"
SPEC = importlib.util.spec_from_file_location("vxxx_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO = json.loads((FIXTURES / "video_simple.json").read_text(encoding="utf-8"))
VIDEO_WITH_MODELS = json.loads(
    (FIXTURES / "video.json").read_text(encoding="utf-8")
)
FILES = json.loads((FIXTURES / "video_files.json").read_text(encoding="utf-8"))

VIDEO_URL = "https://vxxx.com/video-528237/"


def test_decode_video_url():
    decoded = plugin._decode_video_url(FILES[0]["video_url"])

    assert decoded is not None
    assert decoded.startswith("/get_file/1/")
    assert "/146000/146609/146609_sd.mp4/" in decoded


def test_decode_video_url_passthrough():
    assert plugin._decode_video_url("https://example.test/x.mp4") == (
        "https://example.test/x.mp4"
    )
    assert plugin._decode_video_url("") is None


def test_helpers():
    assert plugin._parse_duration("7:59") == 479
    assert plugin._upload_date("2022-07-02 06:15:15") == "20220702"


def test_tags_read_categories_and_categories_data():
    video = VIDEO_WITH_MODELS["video"]
    assert plugin._tags(video) == ["Brunette", "HD", "POV", "Tattoo", "Teens (18+)"]

    assert plugin._tags({"categories_data": "blonde|10|Blonde,hd|32|HD"}) == [
        "Blonde",
        "HD",
    ]


@pytest.mark.parametrize(
    "url",
    [
        "https://vxxx.com/video-528237/",
        "https://vxxx.com/videos/528237/hottie-kneels-to-pass-test/",
        "https://www.vxxx.com/videos/528237/",
        "https://vxxx.com/embed/528237",
        "https://vxxx.com/embed-528237/",
    ],
)
def test_valid_url(url):
    assert re.match(plugin.VxxxIE._VALID_URL, url)


def _extract(monkeypatch, video):
    ie = plugin.VxxxIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_download_json(url, video_id, *args, **kwargs):
        if "/api/json/video/" in url:
            return video
        if "/api/videofile.php" in url:
            return FILES
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(ie, "_download_json", fake_download_json)
    return ie._real_extract(f"https://vxxx.com/video-{video['video']['video_id']}/")


def test_extract(monkeypatch):
    info = _extract(monkeypatch, VIDEO)

    assert info["id"] == "528237"
    assert info["title"] == "Hottie kneels to pass test"
    assert info["upload_date"] == "20220702"
    assert info["duration"] == 479
    assert info["uploader"] == "Old n young (18+)"
    assert info["age_limit"] == 18
    assert info["webpage_url"] == "https://vxxx.com/video-528237/"
    assert info["tags"] == ["Deepthroat", "HD", "POV"]
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["url"].startswith("https://vxxx.com/get_file/")


def test_extract_ignores_placeholder_studio(monkeypatch):
    info = _extract(monkeypatch, VIDEO_WITH_MODELS)

    assert info["id"] == "146609"
    assert info["title"] == "A Positive Pregnancy Test"
    assert "uploader" not in info
    assert info["tags"] == ["Brunette", "HD", "POV", "Tattoo", "Teens (18+)"]

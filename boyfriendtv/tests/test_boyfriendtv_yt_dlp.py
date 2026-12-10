import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "boyfriendtv.py"
)
SPEC = importlib.util.spec_from_file_location("boyfriendtv_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.bftv.tv/videos/1001247/"
    "stripped-and-fucked-raw-by-a-muscle-cop/"
)


def test_valid_url():
    assert re.match(plugin.BoyFriendTVIE._VALID_URL, SCENE_URL)


def test_extract(monkeypatch):
    ie = plugin.BoyFriendTVIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda page_url, video_id, *args, **kwargs: page)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "1001247"
    assert info["title"] == "Stripped and Fucked raw by a Muscle cop"
    assert info["duration"] == 486
    assert info["upload_date"] == "20230804"
    assert info["age_limit"] == 18
    assert info["thumbnail"].endswith(".mp4-full-5.jpg")
    assert "Anal" in info["tags"]
    assert info["cast"] == ["Sean Duran"]

    formats = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert "mp4-480p" in formats or "hls-480p" in formats
    assert any(fmt["protocol"] == "m3u8_native"
               for fmt in info["formats"] if "protocol" in fmt)
    assert all(fmt["http_headers"]["Referer"] == info["webpage_url"]
               for fmt in info["formats"])


def test_age_gate(monkeypatch):
    ie = plugin.BoyFriendTVIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: (
            "<html><body><h1>Age Verification is required</h1></body></html>"))

    with pytest.raises(ExtractorError):
        ie._real_extract(SCENE_URL)

import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "ukdevilz.py"
)
SPEC = importlib.util.spec_from_file_location("ukdevilz_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://ukdevilz.com/watch/-192233167_456239022"


def test_valid_urls():
    assert re.match(plugin.UkDevilzIE._VALID_URL, SCENE_URL)
    assert re.match(
        plugin.UkDevilzIE._VALID_URL,
        "https://www.ukdevilz.com/watch/123_456/")


def test_real_extract(monkeypatch):
    ie = plugin.UkDevilzIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: page,
    )
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "-192233167_456239022"
    assert info["title"].startswith("Misconduct legal counsel")
    assert info["webpage_url"] == SCENE_URL
    assert info["age_limit"] == 18
    assert info["duration"] == 2428
    assert info["upload_date"] == "20200223"
    assert info["thumbnail"].startswith(
        "https://img77-pr.pvvstream.pro/preview/")
    assert len(info["formats"]) == 5
    assert [fmt["height"] for fmt in info["formats"]] == [
        720, 480, 360, 240, 144]
    assert info["formats"][0]["url"].startswith(
        "https://cdn77-pr.pvvstream.pro/videos/720/")
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["http_headers"]["Referer"] == SCENE_URL

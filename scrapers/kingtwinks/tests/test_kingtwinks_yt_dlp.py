"""Offline tests for the King Twinks yt-dlp extractor."""

import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).resolve().parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "kingtwinks.py"
)
SPEC = importlib.util.spec_from_file_location("kingtwinks_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.kingtwinks.com/view/"
    "gallery-1741021-busty-blonde-alexa-bold-in-a-lovely-bisexual-3some.html"
)
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")


def test_valid_and_invalid_urls():
    for url in (
        SCENE_URL,
        "https://kingtwinks.com/view/gallery-1741021.html",
        "https://www.kingtwinks.com/view/gallery-1741021-slug.html?x=1",
    ):
        assert re.match(plugin.KingTwinksIE._VALID_URL, url)
    for url in (
        "https://www.kingtwinks.com/pornstar/alexa-bold",
        "https://www.kingtwinks.com/search/blonde",
        "https://example.com/view/gallery-1741021-slug.html",
    ):
        assert not re.match(plugin.KingTwinksIE._VALID_URL, url)


def test_real_extract_uses_video_source():
    ie = plugin.KingTwinksIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: SCENE_HTML
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "1741021"
    assert info["title"] == (
        "busty blonde Alexa bold In A lovely bisexual 3some")
    assert info["age_limit"] == 18
    assert info["webpage_url"] == SCENE_URL
    assert info["thumbnail"] == (
        "https://icdn05.kingtwinks.com/63778/3188861_4.jpg")
    assert len(info["formats"]) == 1
    assert info["formats"][0]["url"].startswith(
        "https://vcdn03.kingtwinks.com/")
    assert info["formats"][0]["url"].endswith(".mp4")
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["http_headers"]["Referer"] == SCENE_URL
    assert "anal" in info["tags"]
    assert info["cast"] == ["Alexa Bold"]


def test_missing_media_raises():
    ie = plugin.KingTwinksIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: (
        "<html><body><h1>Scene</h1></body></html>")
    with pytest.raises(ExtractorError, match="No downloadable video sources"):
        ie._real_extract(SCENE_URL)

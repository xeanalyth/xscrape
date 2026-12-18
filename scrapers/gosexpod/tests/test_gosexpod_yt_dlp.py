import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "gosexpod.py")
SPEC = importlib.util.spec_from_file_location("gosexpod_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.gosexpod.com/videos/"
    "Magical-feet-Emma-Mae-and-her-groovy-foot-rub--22784.html"
)
RECENT_URL = (
    "https://www.gosexpod.com/videos/"
    "Screwing-a-spicy-inked-slut-Emma-Mae--151067.html"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_extractor():
    return plugin.GosexPodIE(YoutubeDL({"quiet": True, "no_warnings": True}))


def test_valid_urls():
    assert re.match(plugin.GosexPodIE._VALID_URL, SCENE_URL)
    assert re.match(plugin.GosexPodIE._VALID_URL, RECENT_URL)
    assert not re.match(
        plugin.GosexPodIE._VALID_URL,
        "https://www.gosexpod.com/search/?q=Magical+feet")
    assert not re.match(
        plugin.GosexPodIE._VALID_URL,
        "https://www.gosexpod.com/pornstars/"
        "indexpornstars.php?pornstar=Emma-Mae")


def test_real_extract(monkeypatch):
    extractor = make_extractor()
    monkeypatch.setattr(
        extractor, "_download_webpage",
        lambda url, video_id, *a, **k: fixture("scene.html"))

    info = extractor._real_extract(SCENE_URL)

    assert info["id"] == "22784"
    assert info["title"] == "Magical feet Emma Mae and her groovy foot rub"
    assert info["duration"] == 199
    assert info["upload_date"] == "20100914"
    assert info["thumbnail"].endswith("/22784.orignew.jpg")
    assert info["age_limit"] == 18
    assert info["uploader"] == "Magical Feet"
    assert info["cast"] == ["Emma Mae"]
    assert "Mohilto fucked her feet" in info["description"]
    assert info["webpage_url"] == SCENE_URL
    assert len(info["formats"]) == 2
    heights = {fmt["height"] for fmt in info["formats"]}
    assert heights == {480, 720}
    for fmt in info["formats"]:
        assert fmt["ext"] == "mp4"
        assert fmt["http_headers"]["Referer"] == SCENE_URL
        assert fmt["url"].startswith("https://ef3c.gosexpod.com/")


def test_extract_categories_and_tags(monkeypatch):
    extractor = make_extractor()
    monkeypatch.setattr(
        extractor, "_download_webpage",
        lambda url, video_id, *a, **k: fixture("scene_recent.html"))

    info = extractor._real_extract(RECENT_URL)

    assert info["id"] == "151067"
    assert info["title"] == "Screwing a spicy inked slut Emma Mae"
    assert info["duration"] == 479
    assert info["upload_date"] == "20170818"
    assert info["uploader"] == "Wicked"
    assert "Hardcore" in info["categories"]
    assert "Big Tits" in info["categories"]
    assert "white" in info["tags"]
    assert "blonde" in info["tags"]
    assert "Emma Mae" not in info["tags"]


def test_missing_videoobject_raises(monkeypatch):
    extractor = make_extractor()
    monkeypatch.setattr(
        extractor, "_download_webpage",
        lambda url, video_id, *a, **k: "<html><body>No metadata</body></html>")

    with pytest.raises(ExtractorError) as excinfo:
        extractor._real_extract(SCENE_URL)
    assert "VideoObject" in str(excinfo.value)

import importlib.util
import json
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "peekvids.py"
)
SPEC = importlib.util.spec_from_file_location("peekvids_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.peekvids.com/v/"
    "xxxteenworld-free-teen-porn-video/JWj945Lg8uA"
)
RICH_SCENE_URL = (
    "https://www.peekvids.com/v/"
    "angela-white-brazzers-gangbang-www-porn/KKb1y7nAZ79"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_extractor():
    return plugin.PeekVidsIE(YoutubeDL({"quiet": True, "no_warnings": True}))


def test_valid_urls():
    assert re.match(plugin.PeekVidsIE._VALID_URL, SCENE_URL)
    assert re.match(plugin.PeekVidsIE._VALID_URL, RICH_SCENE_URL)
    assert re.match(
        plugin.PeekVidsIE._VALID_URL,
        "https://www.peekvids.com/embed?v=JWj945Lg8uA")
    assert not re.match(
        plugin.PeekVidsIE._VALID_URL,
        "https://www.peekvids.com/videos?qry=teen")


def test_real_extract(monkeypatch):
    ie = make_extractor()
    sources = json.loads(fixture("v_alt.json"))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene.html"))
    monkeypatch.setattr(
        ie, "_download_json",
        lambda url, video_id, *args, **kwargs: sources)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "1772722"
    assert info["display_id"] == "JWj945Lg8uA"
    assert info["title"] == "xxxteenworld - free teen porn video 28"
    assert info["duration"] == 497
    assert info["timestamp"] == 1699223198
    assert info["age_limit"] == 18
    assert info["thumbnail"].endswith("/248.jpg")
    urls = {fmt["url"] for fmt in info["formats"]}
    assert any(url.endswith(".mp4") for url in urls)
    assert any(".m3u8" in url for url in urls)


def test_extract_categories_and_tags(monkeypatch):
    ie = make_extractor()
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene_performers.html"))
    monkeypatch.setattr(
        ie, "_download_json",
        lambda url, video_id, *args, **kwargs: json.loads(fixture("v_alt.json")))

    info = ie._real_extract(RICH_SCENE_URL)

    assert "Gangbang" in info["categories"]
    assert "brazzers" in [tag.lower() for tag in info["tags"]]
    assert info["uploader"] == "vejiholoxa"


def test_rate_limit_raises_expected(monkeypatch):
    ie = make_extractor()
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: (
            "<title>Rate Limit Exceeded</title>"))

    with pytest.raises(Exception) as excinfo:
        ie._real_extract(SCENE_URL)

    assert "rate limited" in str(excinfo.value).lower()

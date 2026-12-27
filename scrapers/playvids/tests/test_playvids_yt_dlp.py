import importlib.util
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor"
    / "playvids.py"
)
SPEC = importlib.util.spec_from_file_location("playvids_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.playvids.com/de/RichScene01/rich-scene-title"
EMBED_URL = "https://www.playvids.com/de/embed/RichScene01"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_extractor():
    return plugin.PlayVidsIE(YoutubeDL({"quiet": True, "no_warnings": True}))


def test_valid_and_invalid_urls():
    for url in (
        SCENE_URL,
        "https://playvids.com/RichScene01/rich-scene-title",
        "https://www.playvids.com/es/RichScene01/rich-scene-title",
        "https://www.playvids.com/de/RichScene01/vf/rich-scene-title",
        "https://www.playvids.com/U3pBrYhsjXM/pc/old-scene",
        "https://www.playvids.com/bKmGLe3IwjZ/sv/old-scene",
        "https://www.playvids.com/v/47iUho33toY",
        "https://www.playvids.com/de/v/akGraiAT4SY",
        EMBED_URL,
        "https://www.playvids.com/embed/RichScene01",
    ):
        assert re.match(plugin.PlayVidsIE._VALID_URL, url), url
    for url in (
        "https://www.playvids.com/videos?qry=teen",
        "https://www.playvids.com/de/pornstar/Sample-Performer",
        "https://www.playvids.com/de/Brazzers/free",
        "https://www.playvids.com/de/SEXYhub-com/free",
        "https://www.playvids.com/de/u/sampleuser",
        "https://example.com/de/RichScene01/rich-scene-title",
    ):
        assert not re.match(plugin.PlayVidsIE._VALID_URL, url), url


def test_real_extract(monkeypatch):
    ie = make_extractor()
    sources = json.loads(fixture("v_alt.json"))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene_rich.html"))
    monkeypatch.setattr(
        ie, "_download_json",
        lambda url, video_id, *args, **kwargs: sources)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "1466623"
    assert info["display_id"] == "RichScene01"
    assert info["title"] == "Rich Scene Title"
    assert info["description"] == "Sample scene description."
    assert info["duration"] == 31 * 60 + 54
    assert info["timestamp"] == int(datetime(
        2026, 6, 25, 10, 59, 35, tzinfo=timezone.utc).timestamp())
    assert info["view_count"] == 13884
    assert info["age_limit"] == 18
    assert info["thumbnail"] == (
        "https://cdn-img1.playvids.com/thumbs/672/6721225/1278.jpg")
    assert info["uploader"] == "Brazzers"
    assert info["cast"] == ["Sample Performer", "Second Performer"]
    assert info["categories"] == ["Threesomes"]
    assert info["tags"] == ["Threesomes", "Teen", "hot", "hd porn"]
    assert info["webpage_url"] == SCENE_URL

    formats = {entry["format_id"]: entry for entry in info["formats"]}
    assert set(formats) == {"mp4-360", "mp4-720", "hls"}
    assert formats["mp4-360"]["height"] == 360
    assert formats["mp4-720"]["url"] == "https://cdn.example.test/v/720.mp4"
    assert formats["mp4-720"]["http_headers"]["Referer"] == SCENE_URL
    assert formats["hls"]["url"].startswith("https://cdn.example.test/hls/")


def test_embed_follows_canonical(monkeypatch):
    ie = make_extractor()
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(url)
        if "/embed/" in url:
            return fixture("embed.html")
        return fixture("scene_rich.html")

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)
    monkeypatch.setattr(
        ie, "_download_json",
        lambda url, video_id, *args, **kwargs: json.loads(fixture("v_alt.json")))

    info = ie._real_extract(EMBED_URL)

    assert requested == [
        EMBED_URL,
        "https://www.playvids.com/RichScene01/rich-scene-title",
    ]
    assert info["display_id"] == "RichScene01"
    assert info["title"] == "Rich Scene Title"
    assert info["webpage_url"] == (
        "https://www.playvids.com/RichScene01/rich-scene-title")


def test_missing_media_raises(monkeypatch):
    ie = make_extractor()
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: fixture("embed.html").replace(
            "<source", "<nosource"))
    monkeypatch.setattr(
        ie, "_download_json", lambda *args, **kwargs: None)

    with pytest.raises(ExtractorError, match="No downloadable source found"):
        ie._real_extract(SCENE_URL)


def test_rate_limit_raises_expected(monkeypatch):
    ie = make_extractor()
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: "<title>Rate Limit Exceeded</title>")

    with pytest.raises(ExtractorError) as excinfo:
        ie._real_extract(SCENE_URL)

    assert "rate limited" in str(excinfo.value).lower()

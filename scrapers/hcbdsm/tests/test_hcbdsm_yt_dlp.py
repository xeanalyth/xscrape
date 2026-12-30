import importlib.util
import json
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "hcbdsm.py"
)
SPEC = importlib.util.spec_from_file_location("hcbdsm_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://hcbdsm.com/video/21201/"
    "dominating-chanel-preston-with-james-deen-and-isis-love/"
)
EMBED_URL = "https://hcbdsm.com/embed/21201/"


def fixture_json(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_valid_url():
    assert re.match(plugin.HCBDSMIE._VALID_URL, SCENE_URL)
    assert re.match(plugin.HCBDSMIE._VALID_URL, EMBED_URL)
    assert re.match(
        plugin.HCBDSMIE._VALID_URL,
        "https://www.hcbdsm.com/video/21201")
    assert not re.match(
        plugin.HCBDSMIE._VALID_URL,
        "https://hcbdsm.com/models/isis-love/")
    assert not re.match(
        plugin.HCBDSMIE._VALID_URL,
        "https://hcbdsm.com/search/chanel/")
    assert not re.match(
        plugin.HCBDSMIE._VALID_URL,
        "https://example.com/video/21201/test/")


def test_extract_uses_api_and_returns_single_scene(monkeypatch):
    ie = plugin.HCBDSMIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    calls = []

    def fake_json(url, video_id, *args, **kwargs):
        calls.append((url, video_id))
        return fixture_json("video.json")

    monkeypatch.setattr(ie, "_download_json", fake_json)
    info = ie._real_extract(SCENE_URL)

    assert calls == [
        ("https://hcbdsm.com/api/videos/21201", "21201")]
    assert info["id"] == "21201"
    assert info["title"] == (
        "Dominating Chanel Preston with James Deen and Isis Love")
    assert info["duration"] == 5139
    assert info["upload_date"] == "20251103"
    assert info["age_limit"] == 18
    assert info["webpage_url"] == SCENE_URL
    assert info["thumbnail"] == "https://hcbdsm.com/vthumbs/24889/default.jpg"
    assert info["cast"] == ["Isis Love", "Chanel Preston", "James Deen"]
    assert info["tags"][:2] == ["Maledom", "Threesome"]
    assert info["formats"] == [{
        "url": "https://cdn1.mespeaks.com/24889.mp4",
        "ext": "mp4",
        "format_id": "mp4",
        "http_headers": {"Referer": SCENE_URL},
    }]
    assert "entries" not in info


def test_extract_embed_maps_to_canonical_page(monkeypatch):
    ie = plugin.HCBDSMIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_json",
        lambda url, video_id, *args, **kwargs: fixture_json("video.json"))
    info = ie._real_extract(EMBED_URL)
    assert info["id"] == "21201"
    assert info["webpage_url"] == SCENE_URL


def test_extract_missing_source_raises(monkeypatch):
    ie = plugin.HCBDSMIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_json",
        lambda url, video_id, *args, **kwargs: {
            "data": {"id": 1, "title": "No source"}})
    with pytest.raises(ExtractorError):
        ie._real_extract("https://hcbdsm.com/video/1/no-source/")

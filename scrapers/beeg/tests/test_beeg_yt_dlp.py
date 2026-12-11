import datetime as dt
import importlib.util
import json
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "beeg.py"
)
SPEC = importlib.util.spec_from_file_location("beeg_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://beeg.com/1277207756"


def test_valid_urls():
    for url in (
        SCENE_URL,
        "https://beeg.com/-1277207756",
        "https://www.beeg.com/video/1277207756",
    ):
        assert re.match(plugin.BeegIE._VALID_URL, url)


def test_extract_thumbnail_strips_leading_zero(monkeypatch):
    ie = plugin.BeegIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    facts = json.loads(
        (FIXTURES / "facts.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(ie, "_facts", lambda video_id: facts)
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: "/key=abc/1277207756.mp4.m3u8",
    )
    monkeypatch.setattr(
        ie, "_extract_m3u8_formats",
        lambda *args, **kwargs: [{"url": "https://video.beeg.com/x.m3u8"}],
    )
    info = ie._real_extract("https://beeg.com/-1277207756")
    assert info["thumbnail"] == (
        "https://thumbs.externulls.com/videos/1277207756/101.jpg"
        "?size=1280x720")


def test_extract(monkeypatch):
    ie = plugin.BeegIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    facts = json.loads(
        (FIXTURES / "facts.json").read_text(encoding="utf-8"))
    descriptor = (FIXTURES / "play.txt").read_text(encoding="utf-8").strip()
    captured = {}

    monkeypatch.setattr(ie, "_facts", lambda video_id: facts)
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: descriptor,
    )

    def fake_m3u8(url, video_id, *args, **kwargs):
        captured["url"] = url
        return [{
            "url": "https://video.beeg.com/segment.m3u8",
            "format_id": "hls-720",
            "ext": "mp4",
            "height": 720,
        }]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "1277207756"
    assert info["title"] == "Czech teens licking each other"
    assert info["duration"] == 1114
    assert dt.datetime.fromtimestamp(
        info["timestamp"], dt.timezone.utc).strftime("%Y%m%d") == "20240301"
    assert info["uploader"] == "Sapphic Erotica"
    assert info["thumbnail"] == (
        "https://thumbs.externulls.com/videos/1277207756/101.jpg"
        "?size=1280x720")
    assert info["formats"][0]["height"] == 720
    assert captured["url"].startswith(
        "https://video.beeg.com/key=")
    assert captured["url"].endswith("/1277207756.mp4.m3u8")

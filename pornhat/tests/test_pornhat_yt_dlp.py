import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "pornhat.py"
)
SPEC = importlib.util.spec_from_file_location("pornhat_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")

VIDEO_URL = (
    "https://www.pornhat.com/video/"
    "emily-norman-oils-her-big-ass-until-it-shines-"
    "for-the-whole-bangbros-crew/"
)


@pytest.mark.parametrize(
    "url",
    [
        VIDEO_URL,
        (
            "https://pornhat.com/video/817231/"
            "emily-norman-oils-her-big-ass-until-it-shines-"
            "for-the-whole-bangbros-crew/"
        ),
        "https://www.pornhat.com/video/817231/",
        "https://www.pornhat.com/embed/817231",
    ],
)
def test_valid_url(url):
    assert re.match(plugin.PornHatIE._VALID_URL, url)


def test_invalid_url():
    assert not re.match(
        plugin.PornHatIE._VALID_URL, "https://example.com/video/817231/"
    )


def test_height():
    assert plugin._height("720p") == 720
    assert plugin._height("video_1080p.mp4") == 1080
    assert plugin._height("Auto") is None


def test_source_formats_dedupe_and_height():
    webpage = """
        <source src="https://cdn.example/video_360p.mp4" type="video/mp4"
                label="Auto">
        <source src="https://cdn.example/video_360p.mp4" type="video/mp4"
                label="360p">
        <source src="https://cdn.example/video_720p.mp4" type="video/mp4">
        <source src="https://cdn.example/poster.svg" type="image/svg+xml">
    """

    formats = plugin._source_formats(webpage, "https://www.pornhat.com/video/1/")

    assert [fmt["url"] for fmt in formats] == [
        "https://cdn.example/video_360p.mp4",
        "https://cdn.example/video_720p.mp4",
    ]
    assert [fmt["height"] for fmt in formats] == [360, 720]
    assert [fmt["format_id"] for fmt in formats] == ["360p", "720p"]


def test_extract(monkeypatch):
    ie = plugin.PornHatIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: VIDEO_HTML)
    monkeypatch.setattr(ie, "_extract_m3u8_formats", lambda *a, **k: [])

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "817231"
    assert info["display_id"] == (
        "emily-norman-oils-her-big-ass-until-it-shines-"
        "for-the-whole-bangbros-crew"
    )
    assert info["title"] == (
        "Emily Norman oils her big ass until it shines "
        "for the whole BangBros crew"
    )
    assert info["duration"] == 899
    assert info["upload_date"] == "20261202"
    assert info["uploader"] == "Bang Bros"
    assert info["age_limit"] == 18
    assert info["thumbnail"] == (
        "https://static.pornhat.com/contents/videos_screenshots/"
        "817000/817231/640x360/1.jpg"
    )
    assert info["webpage_url"] == (
        "https://www.pornhat.com/video/817231/"
        "emily-norman-oils-her-big-ass-until-it-shines-"
        "for-the-whole-bangbros-crew/"
    )
    assert info["view_count"] == 2319
    assert info["cast"] == ["Derek Savage", "Emily Norman"]
    assert "bangbros" in info["tags"]

    assert len(info["formats"]) == 3
    assert [fmt["height"] for fmt in info["formats"]] == [360, 480, 720]
    assert [fmt["format_id"] for fmt in info["formats"]] == [
        "360p",
        "480p",
        "720p",
    ]
    assert info["formats"][2]["url"] == (
        "https://www.pornhat.com/get_file/13/"
        "2cb4883b74063316f248d44b85075245/817000/817231/817231_720p.mp4/"
    )
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["http_headers"]["Referer"] == info["webpage_url"]


def test_extract_prefers_hls_master(monkeypatch):
    """PornHat's .mp4/ URLs redirect to an HLS master, not a direct MP4."""
    ie = plugin.PornHatIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: VIDEO_HTML)
    calls = []

    def fake_m3u8(url, video_id, *args, **kwargs):
        calls.append(url)
        return [{
            "url": "https://cdn.example/master/720p.m3u8",
            "format_id": "hls-720p",
            "ext": "mp4",
            "height": 720,
            "protocol": "m3u8_native",
        }]

    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)

    info = ie._real_extract(VIDEO_URL)

    assert len(calls) == 1
    assert calls[0].endswith("_720p.mp4/")
    assert len(info["formats"]) == 1
    assert info["formats"][0]["format_id"] == "hls-720p"
    assert info["formats"][0]["http_headers"]["Referer"] == info["webpage_url"]

import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "porn300.py"
)
SPEC = importlib.util.spec_from_file_location("porn300_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")

VIDEO_URL = "https://www.porn300.com/video/babe-ass-fucked/"


@pytest.mark.parametrize(
    "url",
    [
        VIDEO_URL,
        "https://porn300.com/video/babe-ass-fucked/",
        "https://www.porn300.com/video/babe-ass-fucked/embed/",
    ],
)
def test_valid_url(url):
    assert re.match(plugin.Porn300IE._VALID_URL, url)


def test_invalid_url():
    assert not re.match(
        plugin.Porn300IE._VALID_URL,
        "https://example.com/video/babe-ass-fucked/",
    )


def test_clean_title():
    assert plugin._clean_title("Babe ass fucked - Porn300.com") == (
        "Babe ass fucked"
    )
    assert plugin._clean_title("Babe ass fucked") == "Babe ass fucked"


def test_channel():
    assert plugin._channel(VIDEO_HTML) == ("Babes", "babes")


def test_thumbnail_falls_back_to_player_poster():
    webpage = """
        <video poster="//pics.example/poster.jpg">
          <source src="https://cdn.example/video.mp4" type="video/mp4">
        </video>
    """

    assert plugin._thumbnail_url(
        webpage, "https://www.porn300.com/video/example/") == (
            "https://pics.example/poster.jpg")


def test_thumbnail_handles_reordered_link_attributes():
    webpage = (
        '<link href="https://pics.example/thumb.jpg" '
        'itemprop="thumbnailUrl">'
    )

    assert plugin._thumbnail_url(
        webpage, "https://www.porn300.com/video/example/") == (
            "https://pics.example/thumb.jpg")


def test_source_formats():
    webpage = """
        <source src="https://cdn.example/video.mp4" type="video/mp4">
        <source src="https://cdn.example/video.mp4" type="video/mp4">
        <source srcset="/logo.svg" media="(min-width: 768px)">
    """

    formats = plugin._source_formats(webpage, "https://www.porn300.com/video/x/")

    assert len(formats) == 1
    assert formats[0]["url"] == "https://cdn.example/video.mp4"
    assert formats[0]["format_id"] == "mp4"
    assert formats[0]["ext"] == "mp4"


def test_extract(monkeypatch):
    ie = plugin.Porn300IE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: VIDEO_HTML)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "30667"
    assert info["display_id"] == "babe-ass-fucked"
    assert info["title"] == "Babe ass fucked"
    assert info["duration"] == 480
    assert info["upload_date"] == "20261127"
    assert info["uploader"] == "Babes"
    assert info["uploader_id"] == "babes"
    assert info["uploader_url"] == "https://www.porn300.com/channel/babes/"
    assert info["age_limit"] == 18
    assert info["webpage_url"] == VIDEO_URL
    assert info["thumbnail"] == (
        "https://pics.servitubes.com/thumbs/3/e/9/4/5/"
        "3e945de0e1e6ee39751430e59dc05402b582f42a.mp4/"
        "3e945de0e1e6ee39751430e59dc05402b582f42a.mp4-30667.jpg"
    )
    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["format_id"] == "mp4"
    assert fmt["ext"] == "mp4"
    assert fmt["url"] == (
        "https://cdnst2.servitubes.com/videos/3/e/9/4/5/"
        "3e945de0e1e6ee39751430e59dc05402b582f42a.mp4"
    )
    assert fmt["http_headers"]["Referer"] == VIDEO_URL


def test_embed_uses_watch_page(monkeypatch):
    ie = plugin.Porn300IE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_download(url, *args, **kwargs):
        requested.append(url)
        return VIDEO_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_download)

    info = ie._real_extract("https://www.porn300.com/video/babe-ass-fucked/embed/")

    assert requested == ["https://www.porn300.com/video/babe-ass-fucked/"]
    assert info["id"] == "30667"
    assert info["formats"][0]["format_id"] == "mp4"

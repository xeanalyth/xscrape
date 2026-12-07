import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "aznude.py"
)
SPEC = importlib.util.spec_from_file_location("aznude_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")

VIDEO_ID = "2fb55500d4ad413cad49f98ad2e7e244"
VIDEO_URL = (
    "https://www.aznude.com/azncdn/"
    f"{VIDEO_ID}/{VIDEO_ID}-hd.html"
)


@pytest.mark.parametrize(
    "url",
    [
        VIDEO_URL,
        f"https://aznude.com/azncdn/{VIDEO_ID}/{VIDEO_ID}-hd.html",
        f"https://www.aznude.com/embed/{VIDEO_ID}-hd.html",
    ],
)
def test_valid_url(url):
    assert re.match(plugin.AznudeIE._VALID_URL, url)


def test_invalid_url():
    assert not re.match(
        plugin.AznudeIE._VALID_URL,
        "https://example.com/azncdn/abc/abc-hd.html",
    )


def test_description_duration():
    assert plugin._description_duration(
        "Watch Sara Boustany's scene (1 minute and 9 seconds)."
    ) == 69
    assert plugin._description_duration(
        "Watch a scene (2 minutes 5 seconds)."
    ) == 125
    assert plugin._description_duration("No duration here.") is None


def test_formats_from_page():
    formats = plugin._formats(VIDEO_HTML, VIDEO_URL)

    assert [fmt["format_id"] for fmt in formats] == ["lo", "hi", "hd"]
    assert [fmt["format_note"] for fmt in formats] == ["LQ", "HQ", "HD"]
    assert formats[2]["url"] == (
        f"https://cdn2.aznude.com/{VIDEO_ID}/{VIDEO_ID}-hd.mp4"
    )
    assert all(fmt["ext"] == "mp4" for fmt in formats)
    assert all(".m3u8" not in fmt["url"] for fmt in formats)


def test_formats_derive_from_pattern():
    formats = plugin._formats("", VIDEO_URL, VIDEO_ID, VIDEO_ID)

    assert [fmt["format_id"] for fmt in formats] == ["lo", "hi", "hd"]
    assert [fmt["url"] for fmt in formats] == [
        f"https://cdn2.aznude.com/{VIDEO_ID}/{VIDEO_ID}-lo.mp4",
        f"https://cdn2.aznude.com/{VIDEO_ID}/{VIDEO_ID}-hi.mp4",
        f"https://cdn2.aznude.com/{VIDEO_ID}/{VIDEO_ID}-hd.mp4",
    ]


def test_extract(monkeypatch):
    ie = plugin.AznudeIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: VIDEO_HTML)

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == VIDEO_ID
    assert info["title"] == (
        "Sara Boustany, Kristina Bogic Lesbian, Butt Scene in The Body"
    )
    assert info["duration"] == 69
    assert info["age_limit"] == 18
    assert info["view_count"] == 6420
    assert info["thumbnail"] == (
        f"https://cdn2.aznude.com/{VIDEO_ID}/{VIDEO_ID}-gigantic-4.jpg"
    )
    assert info["webpage_url"] == VIDEO_URL
    assert len(info["formats"]) == 3
    assert [fmt["format_id"] for fmt in info["formats"]] == ["lo", "hi", "hd"]
    assert info["formats"][2]["format_note"] == "HD"
    assert info["formats"][2]["url"].endswith(f"{VIDEO_ID}-hd.mp4")
    assert info["formats"][0]["http_headers"]["Referer"] == VIDEO_URL


def test_extract_embed(monkeypatch):
    ie = plugin.AznudeIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    embed_html = re.sub(
        r'<div class="single-video-views-upload">.*?</div>',
        "",
        VIDEO_HTML,
        flags=re.S,
    )
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: embed_html)

    info = ie._real_extract(f"https://www.aznude.com/embed/{VIDEO_ID}-hd.html")

    assert info["id"] == VIDEO_ID
    assert info["webpage_url"] == VIDEO_URL
    assert info["view_count"] is None
    assert [fmt["format_id"] for fmt in info["formats"]] == ["lo", "hi", "hd"]

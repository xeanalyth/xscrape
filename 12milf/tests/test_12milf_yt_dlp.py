import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "12milf.py"
)
SPEC = importlib.util.spec_from_file_location("twelvemilf_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")

VIDEO_URL = "https://www.12milf.com/helena-prices-steamy-solo-show/"
FRENCH_URL = "https://www.12milf.com/fr/helena-prices-steamy-solo-show/"
POSTER = (
    "https://12milf.com/video-images/"
    "27d3cd69-d428-4a45-bec9-ab3b307f89ce/poster.jpg")

GATE_HTML = """<!DOCTYPE html>
<html><head><title>Pagina laden</title>
<script>document.cookie="tm_ads_visitor_timezone=Europe/Berlin;path=/";
window.location.reload();</script></head>
<body><p>Pagina laden</p></body></html>"""


def make_extractor(pages):
    ie = plugin.TwelveMilfIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    calls = []

    def fake_webpage(url, video_id, *args, **kwargs):
        calls.append((url, video_id, kwargs))
        index = min(len(calls) - 1, len(pages) - 1)
        page = pages[index]
        if isinstance(page, Exception):
            raise page
        return page

    ie._download_webpage = fake_webpage
    return ie, calls


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://12milf.com/helena-prices-steamy-solo-show/",
    FRENCH_URL,
    "https://www.12milf.com/helena-prices-steamy-solo-show",
])
def test_suitable_urls(url):
    assert plugin.TwelveMilfIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.12milf.com/",
    "https://www.12milf.com/actor/helena-price/",
    "https://www.12milf.com/c/milf/",
    "https://www.12milf.com/categories/",
    "https://example.com/helena-prices-steamy-solo-show/",
])
def test_unsuitable_urls(url):
    assert not plugin.TwelveMilfIE.suitable(url)


def test_helpers():
    assert plugin._clean_text("<b>Big Boobs</b>, HD") == "Big Boobs, HD"
    assert plugin._dedupe(["HD", "hd ", "Babe"]) == ["HD", "Babe"]
    assert plugin._attr('<a href="/x" class="y">', "href") == "/x"
    assert plugin._parse_iso_duration("P0DT0H8M7S") == 487
    assert plugin._iso_date("2026-10-23T17:23:01+00:00") == "2026-10-23"
    assert plugin._height_from("720p") == 720


def test_extract():
    ie, calls = make_extractor([SCENE_HTML])
    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "60479"
    assert info["display_id"] == "helena-prices-steamy-solo-show"
    assert info["title"] == "Helena Price\u2019s Steamy Solo Show"
    assert info["duration"] == 487
    assert info["upload_date"] == "20261023"
    assert info["age_limit"] == 18
    assert info["webpage_url"] == VIDEO_URL
    assert info["thumbnail"] == POSTER
    assert info["cast"] == ["Helena Price"]
    assert info["categories"] == [
        "Big Ass", "Brunette", "Female Orgasm", "HD Porn",
        "Masturbation", "MILF", "Pornstar", "Small Tits", "Solo Female"]
    assert "all natural" in info["tags"]
    assert "Helena Price" not in info["tags"]
    assert info["uploader"] == "12MILF"
    assert info["description"].startswith(
        "Get ready for a wild ride as the gorgeous brunette milf")

    assert len(info["formats"]) == 4
    by_height = {fmt["height"]: fmt for fmt in info["formats"]}
    assert set(by_height) == {240, 360, 480, 720}
    assert by_height[720]["format_id"] == "720p"
    assert by_height[720]["ext"] == "mp4"
    assert "play_720p.mp4" in by_height[720]["url"]
    assert "token=HS256-" in by_height[720]["url"]
    assert by_height[720]["http_headers"]["Referer"] == VIDEO_URL
    assert "Chrome/131" in by_height[720]["http_headers"]["User-Agent"]

    assert calls[0][0] == VIDEO_URL
    assert calls[0][2]["headers"]["Cookie"] == (
        "tm_ads_visitor_timezone=Europe/Berlin")


def test_extract_retries_timezone_gate():
    ie, calls = make_extractor([GATE_HTML, SCENE_HTML])
    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "60479"
    assert len(calls) == 2
    for _url, _video_id, kwargs in calls:
        assert kwargs["headers"]["Cookie"] == (
            "tm_ads_visitor_timezone=Europe/Berlin")


def test_extract_raises_if_gate_persists():
    ie, _calls = make_extractor([GATE_HTML, GATE_HTML])
    with pytest.raises(plugin.ExtractorError, match="timezone gate"):
        ie._real_extract(VIDEO_URL)


def test_extract_uses_contenturl_when_iframe_missing():
    webpage = re.sub(
        r"<iframe\b.*?</iframe>", "", SCENE_HTML, flags=re.S | re.I)
    assert "<iframe" not in webpage
    ie, _calls = make_extractor([webpage])
    info = ie._real_extract(VIDEO_URL)

    assert len(info["formats"]) == 1
    assert info["formats"][0]["height"] == 720
    assert info["formats"][0]["url"].startswith(
        "https://stream.12milf.com/"
        "27d3cd69-d428-4a45-bec9-ab3b307f89ce/play_720p.mp4?token=HS256-")


def test_extract_raises_without_sources():
    webpage = re.sub(
        r"<iframe\b.*?</iframe>", "", SCENE_HTML, flags=re.S | re.I)
    webpage = re.sub(
        r'<meta[^>]+itemprop="contentUrl"[^>]*>', "", webpage, flags=re.I)
    webpage = re.sub(
        r',\s*"contentUrl"\s*:\s*"[^"]*"', "", webpage)
    assert "contentUrl" not in webpage

    ie, _calls = make_extractor([webpage])
    with pytest.raises(plugin.ExtractorError, match="No downloadable video"):
        ie._real_extract(VIDEO_URL)


def test_player_decode_sources():
    formats, poster = plugin._find_sources(SCENE_HTML)[:2]
    assert poster == POSTER
    assert [fmt["height"] for fmt in formats] == [240, 360, 480, 720]
    assert all(fmt["ext"] == "mp4" for fmt in formats)

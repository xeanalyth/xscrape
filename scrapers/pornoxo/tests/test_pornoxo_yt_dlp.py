"""Offline tests for the PornoXO yt-dlp extractor."""

import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).resolve().parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "pornoxo.py"
)
SPEC = importlib.util.spec_from_file_location("pornoxo_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "embed.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://www.pornoxo.com/videos/3013690/"
    "japanese-hot-girl-in-stockings-satisfies-horny-legs-lover/"
)
SAMPLE_URL = (
    "https://www.pornoxo.com/videos/2013033/"
    "raunchy-threesome-session-starring-dani-and-gigi/"
)
EMBED_URL = "https://www.pornoxo.com/embed/3013690/9260/600/370/"
POSTER = (
    "https://cdn77-t.pornoxo.com/b-pornoxo/thumbs/pxo-full/2026-12/"
    "9f/a0a443d9f7ac6cf38ab41a408c0362a87.mp4-full-1.jpg"
)
TAGS = [
    "Asian", "Teen (18+)", "Fetish", "Handjob", "Masturbation",
    "Stockings", "Foot Fetish", "Lingerie", "Feet", "Footjob",
    "Beautiful", "Nylons", "JAV", "Tall", "Japanese",
]

AGE_GATE_HTML = """<!DOCTYPE html>
<html><head><title>Porno tube - Adult Streaming Sex Tube Videos at PornoXO
</title></head><body>
<h1>Age Verification is required</h1>
<script>const conf = { ageRequired: true, ageVerified: false };</script>
</body></html>"""


@pytest.mark.parametrize("url", [
    SCENE_URL,
    SAMPLE_URL,
    SCENE_URL + "?tag=anal+threesome",
    "https://pornoxo.com/videos/3013690/slug/?x=1#comments",
    "https://www.pornoxo.com/videos/3013690/slug.html",
    EMBED_URL,
    "https://www.pornoxo.com/embed/3013690/",
])
def test_suitable_urls(url):
    extractor = plugin.PornoXOIE(YoutubeDL({"quiet": True}))
    assert extractor.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.pornoxo.com/",
    "https://www.pornoxo.com/videos/",
    "https://www.pornoxo.com/tags/asian/",
    "https://example.com/videos/3013690/slug/",
    "https://www.pornoxo.com/videos/not-an-id/slug/",
])
def test_unsuitable_urls(url):
    assert not plugin.PornoXOIE.suitable(url)


def make_extractor(webpage):
    ie = plugin.PornoXOIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    calls = []

    def fake_webpage(url, video_id, *args, **kwargs):
        calls.append(url)
        return webpage

    ie._download_webpage = fake_webpage
    hls_calls = []

    def fake_m3u8(url, video_id, ext, **kwargs):
        hls_calls.append((url, video_id, ext, kwargs))
        return [{
            "url": "https://cdn.example/master.m3u8",
            "format_id": "hls-480",
            "ext": "mp4",
            "height": 480,
        }]

    ie._extract_m3u8_formats = fake_m3u8
    return ie, calls, hls_calls


def test_helpers():
    assert plugin._title_from_document(
        "Japanese hot girl | PornoXO"
    ) == "Japanese hot girl"
    assert plugin._title_from_document(
        "PornoXO.com - Japanese hot girl"
    ) == "Japanese hot girl"
    assert plugin._title_from_document(
        "Porno tube - Adult Streaming Sex Tube Videos at PornoXO"
    ) == "Porno tube - Adult Streaming Sex Tube Videos at PornoXO"
    assert plugin._upload_date("2026-12-24T18:45:03+00:00") == "20261224"
    assert plugin._upload_date(None) is None
    assert plugin._parse_quality("720p") == 720
    assert plugin._parse_quality(None) is None
    assert plugin._looks_blocked(AGE_GATE_HTML)


def test_extract_scene_page():
    ie, calls, hls_calls = make_extractor(SCENE_HTML)
    info = ie._real_extract(SCENE_URL)

    assert calls == [SCENE_URL]
    assert info["id"] == "3013690"
    assert info["display_id"] == (
        "japanese-hot-girl-in-stockings-satisfies-horny-legs-lover")
    assert info["title"] == (
        "Japanese hot girl in stockings satisfies horny legs lover")
    assert info["duration"] == 858
    assert info["upload_date"] == "20261224"
    assert info["thumbnail"] == POSTER
    assert info["tags"] == TAGS
    assert info["uploader"] == "AuraVanitas"
    assert info["view_count"] == 12
    assert info["age_limit"] == 18
    assert info["description"] is None
    assert info["webpage_url"] == SCENE_URL

    assert len(hls_calls) == 1
    hls_url, video_id, ext, kwargs = hls_calls[0]
    assert hls_url.startswith("https://cdn.pornoxo.com/key=")
    assert hls_url.endswith("/2026-12/_TPL_.mp4")
    assert video_id == "3013690"
    assert ext == "mp4"
    assert kwargs["entry_protocol"] == "m3u8_native"
    assert kwargs["m3u8_id"] == "hls"

    fmt = info["formats"][0]
    assert fmt["url"] == "https://cdn.example/master.m3u8"
    assert fmt["height"] == 480
    assert fmt["http_headers"]["Referer"] == SCENE_URL


def test_extract_embed_page():
    ie, calls, hls_calls = make_extractor(EMBED_HTML)
    info = ie._real_extract(EMBED_URL)

    assert calls == [EMBED_URL]
    assert info["id"] == "3013690"
    assert info["title"] == (
        "Japanese hot girl in stockings satisfies horny legs lover")
    assert info["duration"] == 858
    assert info["thumbnail"] == POSTER
    assert info["upload_date"] is None
    assert info["tags"] is None
    assert len(hls_calls) == 1
    assert hls_calls[0][0].startswith("https://cdn.pornoxo.com/key=")


def test_extract_mp4_and_hls_source_lists():
    ie = plugin.PornoXOIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    hls_calls = []

    def fake_m3u8(url, video_id, ext, **kwargs):
        hls_calls.append((url, kwargs.get("m3u8_id")))
        return [{
            "url": url,
            "format_id": kwargs.get("m3u8_id"),
            "ext": "mp4",
            "height": 720,
        }]

    ie._extract_m3u8_formats = fake_m3u8
    formats = ie._formats_from_sources({
        "mp4": [
            {"quality": "480p", "src": "https://cdn.example/480.mp4"},
            {"quality": "1080p", "src": "https://cdn.example/1080.mp4"},
        ],
        "hls": [
            {"quality": "720p", "src": "https://cdn.example/720.m3u8"},
        ],
    }, "3013690", SCENE_URL)

    assert len(hls_calls) == 1
    assert hls_calls[0] == ("https://cdn.example/720.m3u8", "hls-720p")
    by_height = {fmt["height"]: fmt for fmt in formats}
    assert set(by_height) == {480, 720, 1080}
    assert by_height[480]["format_id"] == "480p"
    assert by_height[1080]["url"] == "https://cdn.example/1080.mp4"
    assert by_height[1080]["format_note"] == "1080p"


def test_age_gate_retries_through_solver(monkeypatch):
    ie, _calls, _hls = make_extractor(AGE_GATE_HTML)
    solved = []

    def fake_solver(url, proxy=None):
        solved.append((url, proxy))
        return SCENE_HTML

    monkeypatch.setattr(plugin, "_flaresolverr_page", fake_solver)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "3013690"
    assert info["title"] == (
        "Japanese hot girl in stockings satisfies horny legs lover")
    assert solved and solved[0][0] == SCENE_URL


def test_age_gate_without_solver_raises(monkeypatch):
    ie, _calls, _hls = make_extractor(AGE_GATE_HTML)
    monkeypatch.setattr(plugin, "_flaresolverr_page", lambda *a, **k: None)
    with pytest.raises(
            ExtractorError, match="requires age verification"):
        ie._real_extract(SCENE_URL)


def test_missing_source_raises(monkeypatch):
    html = SCENE_HTML.replace('sources: {"hlsAuto"', 'sources: {"other"')
    ie, _calls, _hls = make_extractor(html)
    with pytest.raises(
            ExtractorError, match="No downloadable video source"):
        ie._real_extract(SCENE_URL)

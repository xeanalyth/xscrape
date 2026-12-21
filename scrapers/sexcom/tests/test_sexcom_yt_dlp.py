import importlib.util
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "sexcom.py"
)
SPEC = importlib.util.spec_from_file_location("sexcom_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.sex.com/en/videos/748202"
PAGE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
TITLE = (
    "Nataly Engages in a Wild Threesome Featuring Double Penetration")
THUMBNAIL = (
    "https://images.sxccdn.com/videos/748202/908/"
    "thumbnail.0000064.jpg.jpeg")
MANIFEST = "https://videos2.sex.com/748202/video.m3u8"
COOKIE = (
    "CloudFront-Key-Pair-Id=KEXAMPLEKEYPAIRID; "
    "CloudFront-Signature=SIGNATURE~VALUE; "
    "CloudFront-Policy=eyJleGFtcGxlIjp0cnVlfQ__")


def make_extractor(page=PAGE_HTML, formats=None):
    ie = plugin.SexComIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    calls = []

    def fake_webpage(url, video_id, *args, **kwargs):
        calls.append(("page", url))
        return page

    def fake_m3u8(manifest, video_id, *args, **kwargs):
        calls.append(("m3u8", manifest, kwargs))
        if formats is not None:
            return formats
        return [{
            "url": manifest,
            "format_id": "hls-240p",
            "ext": "mp4",
            "height": 240,
        }]

    ie._download_webpage = fake_webpage
    ie._extract_m3u8_formats = fake_m3u8
    return ie, calls


@pytest.mark.parametrize("url", [
    SCENE_URL,
    "https://sex.com/videos/748202",
    "https://www.sex.com/de/videos/748202",
    "https://www.sex.com/en/videos/748202/some-slug",
    "https://www.sex.com/en/videos/748202?x=1",
])
def test_suitable_urls(url):
    assert plugin.SexComIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.sex.com/en/videos",
    "https://www.sex.com/en/videos?search=test",
    "https://www.sex.com/en/pornstars/8796",
    "https://example.com/en/videos/748202",
])
def test_unsuitable_urls(url):
    assert not plugin.SexComIE.suitable(url)


def test_helpers():
    assert plugin._iso_duration("P0Y0M0DT0H0M354S") == 354
    assert plugin._iso_duration("PT1M30S") == 90
    assert plugin._iso_duration("") is None
    assert plugin._upload_date("2025-01-28T09:10:16Z") == "20250128"
    assert plugin._upload_date(None) is None
    flight = plugin._flight_text(PAGE_HTML)
    assert plugin._video_object(flight, "748202")["title"] == TITLE
    assert plugin._cloudfront_cookies(flight) == COOKIE
    assert plugin._cloudfront_cookies("") is None


def test_extract_with_signed_hls_cookies():
    ie, calls = make_extractor()
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "748202"
    assert info["title"] == TITLE
    assert info["duration"] == 354
    assert info["upload_date"] == "20250128"
    assert info["thumbnail"] == THUMBNAIL
    assert info["age_limit"] == 18
    assert info["cast"] == ["Nataly Von"]
    assert info["tags"] == [
        "Anal", "Big Ass", "Big Cock", "Doggy Style", "Threesome"]
    assert info["webpage_url"] == SCENE_URL
    assert info["formats"][0]["url"] == MANIFEST
    assert info["formats"][0]["http_headers"] == {
        "Referer": SCENE_URL,
        "Cookie": COOKIE,
    }
    assert calls[0] == ("page", SCENE_URL)
    assert calls[1][0] == "m3u8"
    assert calls[1][1] == MANIFEST
    assert calls[1][2]["headers"] == {
        "Referer": SCENE_URL,
        "Cookie": COOKIE,
    }


def test_preview_fallback_when_hls_fails():
    ie, _calls = make_extractor(formats=[])
    info = ie._real_extract(SCENE_URL)

    assert info["formats"] == [{
        "url": "https://videos2.sex.com/748202/preview_240p.mp4",
        "format_id": "preview",
        "ext": "mp4",
        "format_note": "Preview clip",
        "http_headers": {
            "Referer": SCENE_URL,
            "Cookie": COOKIE,
        },
    }]


def test_raises_without_any_media():
    page = (
        '<html><head><title>Scene | Sex.com</title>'
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Scene"}'
        '</script></head><body></body></html>'
    )
    ie = plugin.SexComIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: page
    ie._extract_m3u8_formats = lambda *args, **kwargs: []

    with pytest.raises(ExtractorError, match="No video sources"):
        ie._real_extract(SCENE_URL)

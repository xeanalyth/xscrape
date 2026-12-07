import base64
import importlib.util
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("YTDLP_NO_PLUGINS", "1")

from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "ixxx.py"
)
SPEC = importlib.util.spec_from_file_location("ixxx_ytdlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
AGE_GATE_HTML = (FIXTURES / "age_gate.html").read_text(encoding="utf-8")
CLOUDFLARE_HTML = (FIXTURES / "cloudflare.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://www.ixxx.com/video/323224/"
    "hot-milf-angela-white-crazy-office-sex")
OUT_TARGET = (
    "https://xozilla.xxx/videos/323224/"
    "hot-milf-angela-white-crazy-office-sex/")
OUT_URL = (
    "https://www.ixxx.com/out/?l=3AASPc4U%2BTz9q0xqSVpnQ3FpV2Q0"
    "AtlJaHR0cHM6Ly94b3ppbGxhLnh4eC92aWRlb3MvMzIzMjI0L2hvdC1taWxm"
    "LWFuZ2VsYS13aGl0ZS1jcmF6eS1vZmZpY2Utc2V4L80CSKJ0YwHNBsCncG9w"
    "dWxhcgHZMHsiYWxsIjoiIiwib3JpZW50YXRpb24iOiJzdHJhaWdodCIsInBy"
    "aWNpbmciOiIifc0MX85qGIGDqHBvcm5zdGFyzc5jwNk9W3siMSI6IlNyQ2JN"
    "b2N5a1JLIn0seyIyIjoienQxQzE0RGo3ZE0ifSx7IjMiIjo1cUJTdUI2czU0"
    "WCJ9XQ%3D%3D&c=364d0949b277ea82&v=3&"
)


class FakeURLHandle:
    def __init__(self, url):
        self.url = url

    def geturl(self):
        return self.url


@pytest.fixture
def extractor(monkeypatch):
    ie = plugin.IxxxIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page_calls = []
    m3u8_calls = []

    def fake_handle(url, video_id, *args, **kwargs):
        page_calls.append((url, kwargs))
        return SCENE_HTML, FakeURLHandle(SCENE_URL)

    def fake_m3u8(url, video_id, *args, **kwargs):
        m3u8_calls.append((url, kwargs.get("m3u8_id")))
        return [{
            "url": url,
            "format_id": kwargs.get("m3u8_id") or "hls",
            "ext": "mp4",
            "height": 1080,
            "vcodec": "h264",
            "acodec": "aac",
        }]

    monkeypatch.setattr(ie, "_download_webpage_handle", fake_handle)
    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)
    return ie, page_calls, m3u8_calls


@pytest.mark.parametrize("url", [
    "https://www.ixxx.com/out/?l=abc",
    "https://ixxx.com/out/?l=abc",
])
def test_out_suitable_urls(url):
    assert plugin.IxxxOutIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.ixxx.com/video/323224/hot-milf-angela-white",
    "https://ixxx.com/videos/323224/hot-milf-angela-white",
    "https://www.ixxx.com/v/323224",
    "https://www.ixxx.com/watch/323224",
    "https://www.ixxx.com/embed/323224",
    "https://www.ixxx.com/en/video/323224/hot-milf-angela-white",
])
def test_scene_suitable_urls(url):
    assert plugin.IxxxIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.ixxx.com/",
    "https://www.ixxx.com/pornstar/angela-white",
    "https://www.ixxx.com/out/",
    "https://example.com/video/323224",
])
def test_unsuitable_scene_urls(url):
    assert not plugin.IxxxIE.suitable(url)


def test_helpers():
    assert plugin._parse_date("2025-05-04T10:00:00Z") == "20250504"
    assert plugin._parse_date("") is None
    assert plugin._format_height("1080p60") == 1080
    assert plugin._format_height("720p") == 720
    assert plugin._format_height("") is None
    assert plugin._outbound_target(OUT_URL) == OUT_TARGET
    assert plugin._outbound_target("https://www.ixxx.com/out/?l=nope") is None


def test_extract_scene(extractor):
    ie, page_calls, m3u8_calls = extractor

    info = ie._real_extract(SCENE_URL)

    assert page_calls[0][0] == SCENE_URL
    assert page_calls[0][1]["impersonate"] is True
    assert m3u8_calls
    assert info["id"] == "323224"
    assert info["title"] == "Hot MILF Angela White crazy office sex"
    assert info["description"] == "Angela White takes charge in the office."
    assert info["duration"] == 45 * 60 + 19
    assert info["upload_date"] == "20250504"
    assert info["age_limit"] == 18
    assert info["studio"] == "Xozilla"
    assert info["uploader"] == "Xozilla"
    assert info["cast"] == ["Angela White", "Mick Blue"]
    assert "MILF" in info["tags"]
    assert "Office" in info["tags"]
    assert info["thumbnail"].startswith("https://c2.ttcache.com/")

    format_ids = {fmt["format_id"] for fmt in info["formats"]}
    assert {"hls", "1080p", "720p"} <= format_ids
    assert any(fmt["url"].endswith("master.m3u8")
               for fmt in info["formats"])
    assert all(
        fmt.get("http_headers", {}).get("Referer")
        for fmt in info["formats"])


def test_direct_source_fallback(extractor):
    ie, _page_calls, m3u8_calls = extractor
    ie._download_webpage_handle = lambda *args, **kwargs: (
        re.sub(r"<script>.*?</script>", "", SCENE_HTML, flags=re.S),
        FakeURLHandle(SCENE_URL),
    )

    info = ie._real_extract(SCENE_URL)

    assert not m3u8_calls
    assert {fmt["format_id"] for fmt in info["formats"]} == {
        "1080p", "720p"}
    assert {fmt["height"] for fmt in info["formats"]} == {1080, 720}


def test_hls_only(extractor):
    ie, _page_calls, m3u8_calls = extractor
    webpage = re.sub(r"<source\b[^>]*>", "", SCENE_HTML)
    ie._download_webpage_handle = lambda *args, **kwargs: (
        webpage, FakeURLHandle(SCENE_URL))

    info = ie._real_extract(SCENE_URL)

    assert m3u8_calls
    assert [fmt["format_id"] for fmt in info["formats"]] == ["hls"]


def test_outbound_delegates_to_source(extractor):
    ie, _page_calls, _m3u8_calls = extractor
    out = plugin.IxxxOutIE(ie._downloader)

    result = out._real_extract(OUT_URL)

    assert result["_type"] == "url_transparent"
    assert result["url"] == OUT_TARGET


def test_outbound_direct_media(extractor):
    ie, _page_calls, _m3u8_calls = extractor
    out = plugin.IxxxOutIE(ie._downloader)
    out._extract_m3u8_formats = ie._extract_m3u8_formats
    media = "https://cdn.example/master.m3u8"
    encoded = base64.b64encode(media.encode()).decode()
    out_url = f"https://www.ixxx.com/out/?l={encoded}"

    info = out._real_extract(out_url)

    assert info["formats"]
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["http_headers"]["Referer"] == out_url


def test_outbound_missing_payload(extractor):
    ie, _page_calls, _m3u8_calls = extractor
    out = plugin.IxxxOutIE(ie._downloader)

    with pytest.raises(ExtractorError, match="decode the target URL"):
        out._real_extract("https://www.ixxx.com/out/?l=nope")


def test_age_gate_raises(extractor):
    ie, _page_calls, _m3u8_calls = extractor
    ie._download_webpage_handle = lambda *args, **kwargs: (
        AGE_GATE_HTML, FakeURLHandle(
            "https://www.ixxx.com/age-verification"))

    with pytest.raises(ExtractorError) as error:
        ie._real_extract(SCENE_URL)

    message = str(error.value)
    assert "age verification" in message
    assert "AgeGO" in message


def test_cloudflare_page_raises(extractor):
    ie, _page_calls, _m3u8_calls = extractor
    ie._download_webpage_handle = lambda *args, **kwargs: (
        CLOUDFLARE_HTML, FakeURLHandle(SCENE_URL))

    with pytest.raises(ExtractorError, match="Cloudflare"):
        ie._real_extract(SCENE_URL)


def test_no_formats_raises(extractor):
    ie, _page_calls, _m3u8_calls = extractor
    ie._download_webpage_handle = lambda *args, **kwargs: (
        "<html><head><title>Example</title></head><body></body></html>",
        FakeURLHandle(SCENE_URL),
    )

    with pytest.raises(ExtractorError, match="No video formats found"):
        ie._real_extract(SCENE_URL)

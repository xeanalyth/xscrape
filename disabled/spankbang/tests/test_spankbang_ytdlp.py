import importlib.util
import os
from pathlib import Path

import pytest

os.environ.setdefault("YTDLP_NO_PLUGINS", "1")

from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "spankbang.py"
)
SPEC = importlib.util.spec_from_file_location("spankbang_plugin", PLUGIN)
spankbang = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(spankbang)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
API_HTML = (FIXTURES / "video_api.html").read_text(encoding="utf-8")
REMOVED_HTML = (FIXTURES / "video_removed.html").read_text(encoding="utf-8")
CLOUDFLARE_HTML = (FIXTURES / "cloudflare.html").read_text(encoding="utf-8")

VIDEO_URL = (
    "https://spankbang.com/7xazo/video/"
    "vixen+perfect+models+sonya+lika+have+passionate+threesome"
)
CANONICAL_URL = "https://spankbang.com/7xazo/video/x"
FINAL_URL = (
    "https://spankbang.com/7xazo/video/"
    "vixen+perfect+models+sonya+lika+have+passionate+threesome"
)


class FakeURLHandle:
    def __init__(self, url):
        self.url = url

    def geturl(self):
        return self.url


@pytest.fixture
def extractor(monkeypatch):
    ydl = YoutubeDL({"quiet": True, "no_warnings": True})
    ie = spankbang.SpankBangIE(ydl)
    page_calls = []
    api_calls = []
    m3u8_calls = []

    def fake_handle(url, video_id, *args, **kwargs):
        page_calls.append((url, kwargs))
        return VIDEO_HTML, FakeURLHandle(FINAL_URL)

    def fake_json(url, video_id, *args, **kwargs):
        api_calls.append((url, video_id, kwargs))
        return {
            "hls": [
                "https://hls-uranus.sb-cd.com/hls/1/3/13311204-,720p,"
                ".mp4.urlset/master.m3u8?secure=api"
            ],
            "720p": [
                "https://vdownload-45.sb-cd.com/1/3/13311204-720p.mp4"
                "?secure=api"
            ],
        }

    def fake_m3u8(url, video_id, *args, **kwargs):
        m3u8_calls.append((url, kwargs.get("m3u8_id")))
        return [{
            "url": url,
            "format_id": kwargs.get("m3u8_id"),
            "ext": "mp4",
            "height": 720,
            "vcodec": "h264",
            "acodec": "aac",
        }]

    def fake_mpd(url, video_id, *args, **kwargs):
        return [{
            "url": url,
            "format_id": "dash",
            "ext": "mp4",
        }]

    monkeypatch.setattr(ie, "_download_webpage_handle", fake_handle)
    monkeypatch.setattr(ie, "_download_json", fake_json)
    monkeypatch.setattr(ie, "_extract_m3u8_formats", fake_m3u8)
    monkeypatch.setattr(ie, "_extract_mpd_formats", fake_mpd)
    return ie, page_calls, api_calls, m3u8_calls


@pytest.mark.parametrize("url", [
    "https://spankbang.com/56b3d/video/the+slut+maker+hmv",
    "https://spankbang.com/7xazo/video/x",
    "https://m.spankbang.com/1o2de/video/can+t+remember+her+name",
    "https://spankbang.com/2y3td/embed/",
    "https://spankbang.com/3vvn/play",
    "https://spankbang.party/7xazo/video/x",
    "https://spankbang.studio/7xazo/video/x",
    "https://spankbang.site/7xazo/video/x",
    "https://spankbang.porn/7xazo/video/x",
])
def test_suitable_urls(url):
    assert spankbang.SpankBangIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://spankbang.com/",
    "https://spankbang.com/pornstars",
    "https://spankbang.com/2v7ik-7ecbgu/playlist/latina+booty",
    "https://spankbang.com/56b3d/playlist/example",
    "https://example.com/56b3d/video/example",
])
def test_unsuitable_urls(url):
    assert not spankbang.SpankBangIE.suitable(url)


def test_mirror_extractor():
    for url in (
            "https://spankbang.party/7xazo/video/x",
            "https://spankbang.studio/7xazo/video/x",
            "https://spankbang.site/7xazo/video/x",
            "https://spankbang.porn/7xazo/video/x"):
        assert spankbang.SpankBangMirrorIE.suitable(url)
    assert not spankbang.SpankBangMirrorIE.suitable(VIDEO_URL)
    assert spankbang.SpankBangMirrorIE.ie_key() == "SpankBangMirror"


def test_mirror_extractor_delegates_to_same_logic(extractor):
    ie, _page_calls, _api_calls, _m3u8_calls = extractor
    mirror_ie = spankbang.SpankBangMirrorIE(ie._downloader)
    mirror_ie._download_webpage_handle = ie._download_webpage_handle
    mirror_ie._download_json = ie._download_json
    mirror_ie._extract_m3u8_formats = ie._extract_m3u8_formats
    mirror_ie._extract_mpd_formats = ie._extract_mpd_formats

    info = mirror_ie._real_extract("https://spankbang.party/7xazo/video/x")

    assert info["id"] == "7xazo"
    assert info["title"].startswith("VIXEN Perfect models")
    assert info["formats"]


def test_extracts_current_stream_data(extractor):
    ie, page_calls, _api_calls, m3u8_calls = extractor

    info = ie._real_extract(VIDEO_URL)

    assert page_calls[0][0] == CANONICAL_URL
    assert page_calls[0][1]["impersonate"] is True
    assert m3u8_calls

    assert info["id"] == "7xazo"
    assert info["title"] == (
        "VIXEN Perfect models Sonya & Lika have passionate threesome")
    assert info["description"] == (
        "VIXEN Perfect models Sonya & Lika have passionate threesome")
    assert info["duration"] == 752
    assert info["timestamp"]
    assert info["upload_date"] == "20230306"
    assert info["view_count"] == 2599
    assert info["uploader"] == "Vixen"
    assert info["uploader_id"] == "vixen"
    assert info["channel_id"] == "47"
    assert info["uploader_url"] == "https://spankbang.com/47/channel/vixen/"
    assert "3Some" in info["tags"]
    assert "HD Porn" in info["tags"]
    assert info["age_limit"] == 18
    assert info["webpage_url"] == FINAL_URL
    assert info["thumbnail"].startswith("https://tbi.sb-cd.com/")
    assert any("w:1280" in thumb["url"] for thumb in info["thumbnails"])

    format_ids = {fmt["format_id"] for fmt in info["formats"]}
    assert {
        "hls", "http-240p", "http-480p", "http-720p", "http-1080p",
    } <= format_ids
    assert "http-320p" not in format_ids
    assert all(
        fmt.get("http_headers", {}).get("Referer")
        for fmt in info["formats"])


def test_embed_url_uses_canonical_video_page(extractor):
    ie, page_calls, _api_calls, _m3u8_calls = extractor

    info = ie._real_extract("https://spankbang.com/7xazo/embed/")

    assert page_calls[0][0] == CANONICAL_URL
    assert info["id"] == "7xazo"
    assert info["formats"]


def test_api_stream_fallback(extractor):
    ie, _page_calls, api_calls, _m3u8_calls = extractor
    ie._download_webpage_handle = lambda url, video_id, *args, **kwargs: (
        API_HTML, FakeURLHandle(FINAL_URL))

    info = ie._real_extract(VIDEO_URL)

    assert api_calls
    assert api_calls[0][0] == "https://spankbang.com/api/videos/stream"
    assert b"id=MTMzMTEyMDQ" in api_calls[0][2]["data"]
    assert {fmt["format_id"] for fmt in info["formats"]} == {
        "hls", "http-720p"}


def test_cloudflare_403_has_install_hint(extractor):
    ie, _page_calls, _api_calls, _m3u8_calls = extractor

    def raise_403(url, video_id, *args, **kwargs):
        raise ExtractorError(
            "Unable to download webpage: HTTP Error 403: Forbidden")

    ie._download_webpage_handle = raise_403

    with pytest.raises(ExtractorError) as error:
        ie._real_extract(VIDEO_URL)

    message = str(error.value)
    assert "Cloudflare" in message
    assert "curl_cffi" in message


def test_cloudflare_page_is_rejected(extractor):
    ie, _page_calls, _api_calls, _m3u8_calls = extractor
    ie._download_webpage_handle = lambda url, video_id, *args, **kwargs: (
        CLOUDFLARE_HTML, FakeURLHandle(url))

    with pytest.raises(ExtractorError, match="Cloudflare"):
        ie._real_extract(VIDEO_URL)


def test_missing_impersonation_has_install_hint(extractor):
    ie, _page_calls, _api_calls, _m3u8_calls = extractor

    def raise_missing(url, video_id, *args, **kwargs):
        raise ExtractorError(
            "Impersonate target 'chrome' is not available. "
            "Please install yt-dlp[default]")

    ie._download_webpage_handle = raise_missing

    with pytest.raises(ExtractorError) as error:
        ie._real_extract(VIDEO_URL)

    assert "curl_cffi" in str(error.value)


def test_removed_video_raises(extractor):
    ie, _page_calls, _api_calls, _m3u8_calls = extractor
    ie._download_webpage_handle = lambda url, video_id, *args, **kwargs: (
        REMOVED_HTML, FakeURLHandle(url))

    with pytest.raises(ExtractorError, match="not available"):
        ie._real_extract(VIDEO_URL)


def test_no_formats_raises(extractor):
    ie, _page_calls, _api_calls, _m3u8_calls = extractor
    ie._download_webpage_handle = lambda url, video_id, *args, **kwargs: (
        "<html></html>", FakeURLHandle(url))
    ie._download_json = lambda *args, **kwargs: {}

    with pytest.raises(ExtractorError, match="No video formats found"):
        ie._real_extract(VIDEO_URL)

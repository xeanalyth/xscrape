import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "pornflip.py"
)
SPEC = importlib.util.spec_from_file_location("pornflip_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")

VIDEO_URL = (
    "https://www.pornflip.com/MsxN9dglcSs/pc/"
    "brazzers-she-likes-a-big-load-with-lucy-foxx-money-birdette-"
    "ethan-seeks"
)
HLS_URL = (
    "https://cdn-v2.userscontent.net/uls2/,588/9569/"
    "f4d6ae8f04be7ce32c9b16958cef5fb4.mp4,588/9569/"
    "405b4e393594b844c03a70e6ba411b2b.mp4,588/9569/"
    "34c7aef6f74dac9078ebea0b62944f7e.mp4,588/9569/"
    "53add4e118b77ed7e60a72be799bhd4b.mp4,.urlset/master.m3u8"
    "?seclink=-pAyd83armv5a8qlwhDWQQ&sectime=1796237481"
)


def _extractor():
    return plugin.PornFlipIE(YoutubeDL({"quiet": True, "no_warnings": True}))


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://www.pornflip.com/47Z1KrGKJmS/"
    "two-young-damsels-smooching-and-sharing-his-large-dick",
    "https://www.pornflip.com/v/47Z1KrGKJmS",
    "https://www.pornflip.com/sv/47Z1KrGKJmS",
    "https://www.pornflip.com/embed/47Z1KrGKJmS",
])
def test_valid_url(url):
    assert re.match(plugin.PornFlipIE._VALID_URL, url)


@pytest.mark.parametrize("url", [
    "https://www.pornflip.com/pornstar/Chanel-Preston",
    "https://www.pornflip.com/pornstars",
    "https://www.pornflip.com/categories",
])
def test_non_video_urls_do_not_match(url):
    assert re.match(plugin.PornFlipIE._VALID_URL, url) is None


def test_find_media_urls_keeps_query_entities_intact():
    hls, dash, direct = _extractor()._find_media_urls(VIDEO_HTML)

    assert hls == [HLS_URL]
    assert dash == []
    assert direct == []
    assert "§" not in hls[0]


def test_extract(monkeypatch):
    ie = _extractor()
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: VIDEO_HTML)
    monkeypatch.setattr(
        ie,
        "_extract_m3u8_formats",
        lambda *a, **k: [{
            "url": "https://cdn.example/master.m3u8",
            "format_id": "hls-720",
            "ext": "mp4",
            "height": 720,
        }],
    )

    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "MsxN9dglcSs"
    assert info["display_id"] == (
        "brazzers-she-likes-a-big-load-with-lucy-foxx-money-birdette-"
        "ethan-seeks")
    assert info["title"] == (
        "Brazzers - She Likes A Big Load With Lucy Foxx, "
        "Money Birdette, Ethan Seeks")
    assert info["duration"] == 456
    assert info["upload_date"] == "20250325"
    assert info["timestamp"] == 1742925672
    assert info["uploader"] == "Brazzers"
    assert info["uploader_id"] == "Brazzers"
    assert info["uploader_url"] == "https://www.pornflip.com/Brazzers"
    assert info["view_count"] == 99770
    assert "Money\u2019s man" in info["description"]
    assert info["cast"] == ["Ethan Seeks", "Money Birdette"]
    assert info["categories"] == [
        "Deepthroat", "POV Blowjob", "Cheating"]
    assert "brazzersexxtra" in info["tags"]
    assert info["age_limit"] == 18
    assert info["formats"][0]["format_id"] == "hls-720"


def test_embed_url_fetches_canonical_page(monkeypatch):
    ie = _extractor()
    seen = {}

    def fake_download(url, video_id, *args, **kwargs):
        seen["url"] = url
        seen["video_id"] = video_id
        return VIDEO_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    monkeypatch.setattr(ie, "_extract_m3u8_formats", lambda *a, **k: [{
        "url": "https://cdn.example/master.m3u8",
        "format_id": "hls",
        "ext": "mp4",
    }])

    info = ie._real_extract("https://www.pornflip.com/embed/MsxN9dglcSs")

    assert seen == {
        "url": "https://www.pornflip.com/v/MsxN9dglcSs",
        "video_id": "MsxN9dglcSs",
    }
    assert info["id"] == "MsxN9dglcSs"


def test_dash_source(monkeypatch):
    html = (
        "<html><head><title>DASH scene</title></head><body>"
        '<h1>DASH scene</h1>'
        '<div class="detail-block"><p>Dash description</p></div>'
        "<video><source "
        'src="https://cdn.example/dash/1/manifest.mpd?x=1&amp;y=2" '
        'type="application/dash+xml"></video>'
        "</body></html>"
    )
    ie = _extractor()
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: html)
    monkeypatch.setattr(ie, "_extract_mpd_formats", lambda *a, **k: [{
        "url": "https://cdn.example/dash/1/720.m4s",
        "format_id": "dash-720",
        "ext": "mp4",
        "height": 720,
    }])

    info = ie._real_extract("https://www.pornflip.com/47Z1KrGKJmS/dash-scene")

    assert info["title"] == "DASH scene"
    assert info["description"] == "Dash description"
    assert info["formats"][0]["format_id"] == "dash-720"


def test_direct_mp4_source(monkeypatch):
    html = (
        '<h1>Direct scene</h1>'
        '<video src="https://cdn.example/videos/direct.mp4"></video>'
    )
    ie = _extractor()
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: html)

    info = ie._real_extract("https://www.pornflip.com/47Z1KrGKJmS/direct-scene")

    assert info["title"] == "Direct scene"
    assert info["formats"] == [{
        "url": "https://cdn.example/videos/direct.mp4",
        "format_id": "http",
        "ext": "mp4",
        "http_headers": {
            "User-Agent": plugin._HEADERS["User-Agent"],
            "Accept": plugin._HEADERS["Accept"],
            "Accept-Language": plugin._HEADERS["Accept-Language"],
            "Referer": "https://www.pornflip.com/47Z1KrGKJmS/direct-scene",
        },
    }]


def test_hls_manifest_fallback_when_extraction_fails(monkeypatch):
    html = (
        '<h1>Fallback scene</h1>'
        '<video><source src="https://cdn.example/master.m3u8"></video>'
    )
    ie = _extractor()
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: html)
    monkeypatch.setattr(ie, "_extract_m3u8_formats", lambda *a, **k: [])

    info = ie._real_extract("https://www.pornflip.com/47Z1KrGKJmS/fallback")

    assert info["formats"][0]["url"] == "https://cdn.example/master.m3u8"
    assert info["formats"][0]["protocol"] == "m3u8_native"


def test_no_media_raises(monkeypatch):
    ie = _extractor()
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *a, **k: "<h1>No media</h1>")

    with pytest.raises(ExtractorError):
        ie._real_extract("https://www.pornflip.com/47Z1KrGKJmS/no-media")

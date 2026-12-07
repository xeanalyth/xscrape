import importlib.util
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "pornone.py"
)
SPEC = importlib.util.spec_from_file_location("pornone_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_HTML = (FIXTURES / "video.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "embed.html").read_text(encoding="utf-8")

VIDEO_URL = (
    "https://pornone.com/myvideo/"
    "lilly-james-when-dad-is-away/278298257/"
)
EMBED_URL = "https://pornone.com/embed/278298257/"
MEDIA_URL = (
    "https://s315.pornone.com/vid2/nFuub1On8wRx4xdJFVMopQ/"
    "1796225504/57/278298257/278298257_720x406_500k.mp4"
)


@pytest.fixture
def extractor(monkeypatch):
    ie = plugin.PornOneIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(url)
        if "/embed/" in url:
            return EMBED_HTML
        return VIDEO_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)
    return ie, requested


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://www.pornone.com/myvideo/"
    "lilly-james-when-dad-is-away/278298257/",
    "https://pornone.com/de/myvideo/"
    "lilly-james-when-dad-is-away/278298257/",
    "https://pornone.com/myvideo/"
    "lilly-james-when-dad-is-away/278298257",
    EMBED_URL,
    "https://pornone.com/embed/278298257",
])
def test_suitable_urls(url):
    assert plugin.PornOneIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://pornone.com/myvideo/",
    "https://pornone.com/pornstars/",
    "https://example.com/myvideo/lilly-james-when-dad-is-away/278298257/",
])
def test_unsuitable_urls(url):
    assert not plugin.PornOneIE.suitable(url)


def test_helpers():
    assert plugin._parse_iso_duration("P0DT0H40M21S") == 2421
    assert plugin._parse_iso_duration("PT1H2M3S") == 3723
    assert plugin._parse_iso_duration("P1DT0H0M1S") == 86401
    assert plugin._parse_iso_duration("") is None
    assert plugin._clean_text("<b>Big Boobs,</b>") == "Big Boobs,"
    assert plugin._split_list(["Big Boobs,", "<span>MILF,</span>"]) == [
        "Big Boobs", "MILF"]


def test_extract(extractor):
    ie, requested = extractor
    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "278298257"
    assert info["display_id"] == "lilly-james-when-dad-is-away"
    assert info["title"] == "Lilly James When Dad Is Away2"
    assert info["duration"] == 2421
    assert info["upload_date"] == "20230206"
    assert info["timestamp"] == 1675716950
    assert info["age_limit"] == 18
    assert info["webpage_url"] == VIDEO_URL
    assert info["thumbnail"] == (
        "https://th-eu4.pornone.com/t/57/278298257/b25.jpg")
    assert info["view_count"] == 349847
    assert info["uploader"] == "viejosebas"
    assert info["uploader_url"] == (
        "https://pornone.com/submitted/viejosebas/7438757/")
    assert info["categories"] == [
        "Big Boobs", "Cougar", "MILF", "Mom", "Stepmom", "Straight", "720p",
    ]
    assert info["tags"] == info["categories"] + ["james", "lilly"]

    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["url"] == MEDIA_URL
    assert fmt["format_id"] == "480p"
    assert fmt["ext"] == "mp4"
    assert fmt["height"] == 480
    assert fmt["http_headers"]["Referer"] == VIDEO_URL

    assert requested == [VIDEO_URL, EMBED_URL]


def test_embed_input_uses_canonical_page(extractor):
    ie, requested = extractor
    info = ie._real_extract(EMBED_URL)

    assert info["id"] == "278298257"
    assert info["title"] == "Lilly James When Dad Is Away2"
    assert info["webpage_url"] == VIDEO_URL
    assert requested == [EMBED_URL, VIDEO_URL]


def test_fallback_format_from_watch_page(monkeypatch):
    ie = plugin.PornOneIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    embed_page = EMBED_HTML.replace("<source", "<not-a-source")

    def fake_webpage(url, video_id, *args, **kwargs):
        if "/embed/" in url:
            return embed_page
        return VIDEO_HTML.replace(
            "</body>", f'<script>var file = "{MEDIA_URL}";</script></body>')

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)

    info = ie._real_extract(VIDEO_URL)

    assert len(info["formats"]) == 1
    assert info["formats"][0]["url"] == MEDIA_URL
    assert info["formats"][0]["ext"] == "mp4"


def test_no_formats_raises(monkeypatch):
    ie = plugin.PornOneIE(YoutubeDL({"quiet": True, "no_warnings": True}))

    def fake_webpage(url, video_id, *args, **kwargs):
        if "/embed/" in url:
            return "<html><body>No media</body></html>"
        return VIDEO_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)

    with pytest.raises(
            plugin.ExtractorError, match="No downloadable video files"):
        ie._real_extract(VIDEO_URL)

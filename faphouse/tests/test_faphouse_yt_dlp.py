import importlib.util
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "faphouse.py"
)
SPEC = importlib.util.spec_from_file_location("faphouse_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")

VIDEO_URL = "https://faphouse.com/videos/wrong-cum-stepsister-jWz804"
FHCHANNEL_URL = "https://fhchannel.com/videos/wrong-cum-stepsister-jWz804"


@pytest.fixture
def extractor(monkeypatch):
    ie = plugin.FapHouseIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(("page", url))
        return SCENE_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)
    return ie, requested


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    VIDEO_URL + "/",
    VIDEO_URL + "?x=1",
    VIDEO_URL + "#fragment",
    "https://www.faphouse.com/videos/wrong-cum-stepsister-jWz804",
    "https://de.faphouse.com/videos/wrong-cum-stepsister-jWz804",
    FHCHANNEL_URL,
    "https://www.fhchannel.com/videos/wrong-cum-stepsister-jWz804/",
    "https://fhchannel.com/videos/5May77",
    "https://fhchannel.com/videos/5May77?referrer=https%3A%2F%2Fwww.ixxx.com%2F&utm_campaign=pbw",
    # Short redirect host used by aggregator outbound links.
    "https://fhgte.com/videos/XiC11G",
])
def test_suitable_urls(url):
    assert plugin.FapHouseIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://faphouse.com/",
    "https://faphouse.com/videos/",
    "https://faphouse.com/pornstars/brianna-beach",
    "https://faphouse.com/models/xev-bellringer",
    "https://faphouse.com/search/videos?q=stepsister",
    "https://example.com/videos/wrong-cum-stepsister-jWz804",
])
def test_unsuitable_urls(url):
    assert not plugin.FapHouseIE.suitable(url)


def test_helpers():
    assert plugin._parse_iso_duration("1595") == 1595
    assert plugin._parse_iso_duration("26:35") == 1595
    assert plugin._parse_iso_duration("PT1H2M3S") == 3723
    assert plugin._parse_iso_duration("") is None
    assert plugin._clean_text("<b>Big Boobs,</b>") == "Big Boobs,"
    assert plugin._normalize("Big Boobs & More") == "big boobs and more"


def test_extract(extractor):
    ie, requested = extractor
    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "7579434"
    assert info["display_id"] == "jWz804"
    assert info["title"] == (
        "Its Not Wrong if You Dont Cum Inside Your Stepsister")
    assert info["duration"] == 1595
    assert info["upload_date"] == "20260923"
    assert info["timestamp"] == 1790121600
    assert info["age_limit"] == 18
    assert info["webpage_url"] == VIDEO_URL
    assert info["thumbnail"].startswith("https://ic-nss.flixcdn.com/")
    assert info["uploader"] == "Xev Bellringer"
    assert info["uploader_url"] == (
        "https://faphouse.com/models/xev-bellringer")
    assert info["cast"] == ["Xev Bellringer"]
    assert {"Babe", "Cumshot", "Creampie", "Taboo"} <= set(
        info["categories"])

    assert len(info["formats"]) == 1
    fmt = info["formats"][0]
    assert fmt["format_id"] == "trailer-720p"
    assert fmt["height"] == 720
    assert fmt["ext"] == "mp4"
    assert fmt["protocol"] == "https"
    assert fmt["url"].endswith("/jW/jWz804/trailer/720.mp4")
    assert "purchase-gated" in fmt["format_note"]
    assert fmt["http_headers"]["Referer"] == VIDEO_URL

    assert requested == [("page", VIDEO_URL)]


def test_extract_from_fhchannel_uses_given_host(extractor):
    ie, requested = extractor
    info = ie._real_extract(FHCHANNEL_URL)

    assert info["display_id"] == "jWz804"
    assert info["webpage_url"] == VIDEO_URL
    assert requested[0] == ("page", FHCHANNEL_URL)


def test_extract_bare_short_id(extractor):
    ie, requested = extractor
    url = "https://fhchannel.com/videos/5May77?utm_source=pbweb"

    info = ie._real_extract(url)

    assert info["id"] == "7579434"
    assert info["display_id"] == "5May77"
    assert requested[0] == ("page", "https://fhchannel.com/videos/5May77")


def test_extract_retries_when_trailer_is_missing(monkeypatch):
    ie = plugin.FapHouseIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []
    no_trailer = SCENE_HTML.replace("/trailer/720.mp4", "/nottrailer/720.mp4")

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(url)
        if len(requested) == 1:
            return no_trailer
        return SCENE_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)

    info = ie._real_extract(VIDEO_URL)

    assert len(requested) == 2
    assert requested[0] == VIDEO_URL
    assert requested[1] == VIDEO_URL + "?fhcb=1"
    assert info["formats"][0]["format_id"] == "trailer-720p"


def test_no_public_media_raises_expected_error(monkeypatch):
    ie = plugin.FapHouseIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []
    no_trailer = SCENE_HTML.replace("/trailer/720.mp4", "/nottrailer/720.mp4")

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(url)
        return no_trailer

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)

    with pytest.raises(
            plugin.ExtractorError, match="purchase-gated"):
        ie._real_extract(VIDEO_URL)

    assert len(requested) == 4


def test_html_fallback_metadata(monkeypatch):
    ie = plugin.FapHouseIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    markup = """
    <html><head>
      <meta property="og:title" content="Fallback Title">
      <meta property="og:description" content="Fallback description.">
      <meta property="og:image" content="https://example.com/poster.jpg">
      <link rel="canonical" href="https://faphouse.com/videos/fallback-abc123">
      <link rel="preload" as="fetch"
            href="https://video-nss.flixcdn.com/abc,1/fa/fallback-abc123/trailer/1080.mp4">
    </head><body>
      <h1 class="video__title">Fallback Title</h1>
      <span class="video-publish-date">Published: 23.09.2026</span>
      <span class="video-info-details__video-duration">01:02:03</span>
      <div class="video-info-details__categories">
        <a href="/c/milf/videos">MILF</a>
      </div>
    </body></html>
    """
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *a, **k: markup)

    info = ie._real_extract(
        "https://faphouse.com/videos/fallback-abc123")

    assert info["id"] == "abc123"
    assert info["title"] == "Fallback Title"
    assert info["duration"] == 3723
    assert info["upload_date"] == "20260923"
    assert info["description"] == "Fallback description."
    assert info["thumbnail"] == "https://example.com/poster.jpg"
    assert info["formats"][0]["height"] == 1080
    assert info["categories"] == ["MILF"]

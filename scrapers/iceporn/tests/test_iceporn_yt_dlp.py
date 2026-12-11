import datetime
import importlib.util
import json
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "iceporn.py"
)
SPEC = importlib.util.spec_from_file_location("iceporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
PLAYER = json.loads((FIXTURES / "player.json").read_text(encoding="utf-8"))

VIDEO_URL = (
    "https://www.iceporn.com/video/7736566/"
    "abella-danger-returns-to-suck-fuck-and-deliver-a-joi")
EMBED_URL = "https://www.iceporn.com/embed/7736566"


@pytest.fixture
def extractor(monkeypatch):
    monkeypatch.setattr(plugin, "_today", lambda: datetime.date(2026, 12, 2))
    ie = plugin.IcePornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(("page", url))
        return SCENE_HTML

    def fake_json(url, video_id, *args, **kwargs):
        requested.append(("json", url, kwargs))
        return PLAYER

    monkeypatch.setattr(ie, "_download_webpage", fake_webpage)
    monkeypatch.setattr(ie, "_download_json", fake_json)
    return ie, requested


@pytest.mark.parametrize("url", [
    VIDEO_URL,
    "https://iceporn.com/video/7736566/abella-danger-returns-to-suck-fuck-and-deliver-a-joi",
    "https://m.iceporn.com/video/7736566/abella-danger-returns-to-suck-fuck-and-deliver-a-joi",
    "https://www.iceporn.club/video/7736566/abella-danger-returns-to-suck-fuck-and-deliver-a-joi",
    "https://www.iceporn.net/video/7736566/abella-danger-returns-to-suck-fuck-and-deliver-a-joi",
    "https://iceporn.tv/video/abella-danger-returns-to-suck-fuck-and-deliver-a-joi",
    "https://iceporn.tv/video/7736566/abella-danger-returns-to-suck-fuck-and-deliver-a-joi",
    "https://www.iceporn.com/video/7736566",
    EMBED_URL,
    "https://www.iceporn.com/embed/7736566/",
])
def test_suitable_urls(url):
    assert plugin.IcePornIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.iceporn.com/",
    "https://www.iceporn.com/pornstar/abella-danger",
    "https://example.com/video/7736566/title",
])
def test_unsuitable_urls(url):
    assert not plugin.IcePornIE.suitable(url)


def test_helpers():
    assert plugin._clean_text("<b>Big Boobs</b>, HD") == "Big Boobs, HD"
    assert plugin._dedupe(["HD", "hd ", "Babe"]) == ["HD", "Babe"]
    assert plugin._attr('<a href="/x" class="y">', "href") == "/x"


def test_extract(extractor):
    ie, requested = extractor
    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "7736566"
    assert info["display_id"] == (
        "abella-danger-returns-to-suck-fuck-and-deliver-a-joi")
    assert info["title"] == (
        "Abella Danger Returns To Suck Fuck And Deliver A JOI")
    assert info["duration"] == 603
    assert info["upload_date"] == "20261125"
    assert info["age_limit"] == 18
    assert info["webpage_url"] == VIDEO_URL
    assert info["thumbnail"] == (
        "https://g9.iceppsn.com/media/videos/tmb/7736566/preview/20.jpg")
    assert info["uploader"] == "Mr Pov"
    assert info["uploader_url"] == (
        "https://www.iceporn.com/channel/2339/mr-pov")
    assert info["channel"] == "Mr Pov"
    assert info["cast"] == ["Abella Danger"]
    assert info["categories"] == [
        "Amateur", "Big boobs", "Blowjob", "Brunette", "Casting",
        "Doggystyle", "Facial", "Handjob", "Hardcore", "Hd", "Pov",
        "Small tits"]
    assert "Mr Pov" not in info["categories"]

    assert len(info["formats"]) == 3
    by_id = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert set(by_id) == {"lq", "hq", "4k"}
    assert by_id["lq"]["height"] == 320
    assert by_id["hq"]["height"] == 720
    assert by_id["4k"]["height"] == 2160
    assert by_id["4k"]["ext"] == "mp4"
    assert by_id["4k"]["http_headers"]["Referer"] == VIDEO_URL

    json_request = requested[1]
    assert json_request[0] == "json"
    assert json_request[2]["headers"]["Accept"] == plugin._JSON_ACCEPT
    assert json_request[2]["query"]["vid"] == "7736566"


def test_embed_input(extractor):
    ie, requested = extractor
    info = ie._real_extract(EMBED_URL)

    assert info["id"] == "7736566"
    assert requested[0][1] == "https://www.iceporn.com/video/7736566"


def test_missing_date_is_omitted(extractor):
    ie, _requested = extractor
    webpage = SCENE_HTML.replace(
        "Added on: <strong>7 days</strong> ago", "")
    ie._download_webpage = lambda *args, **kwargs: webpage
    info = ie._real_extract(VIDEO_URL)
    assert info["upload_date"] is None


def test_empty_player_still_requires_formats(monkeypatch):
    ie = plugin.IcePornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: SCENE_HTML)
    monkeypatch.setattr(ie, "_download_json", lambda *args, **kwargs: [])

    with pytest.raises(
            plugin.ExtractorError, match="No downloadable video files"):
        ie._real_extract(VIDEO_URL)


def test_slug_url_uses_page_player_sources(monkeypatch):
    ie = plugin.IcePornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    webpage = """
        <html><head>
        <title>Slug Scene - IcePorn.Tv</title>
        <meta property="og:title" content="Slug Scene - IcePorn.Tv">
        <meta property="og:image" content="https://iceporn.tv/cover.jpg">
        <meta property="og:url" content="https://iceporn.tv/video/slug-scene">
        </head><body>
        <script>
        const id = 49399;
        const sources = {"file":"https:\\/\\/example.com\\/master.m3u8"};
        </script>
        <script>
        playerOpts.sources = [
          {"file": "https://example.com/fallback.mp4",
           "height": 720, "label": "MP4 720px"}
        ];
        </script>
        </body></html>
    """
    monkeypatch.setattr(ie, "_download_webpage", lambda *args, **kwargs: webpage)
    monkeypatch.setattr(ie, "_download_json", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        ie, "_extract_m3u8_formats",
        lambda url, video_id, *args, **kwargs: [{
            "url": url, "format_id": "hls", "ext": "mp4"}])

    info = ie._real_extract("https://iceporn.tv/video/slug-scene")

    assert info["id"] == "49399"
    assert info["display_id"] == "slug-scene"
    assert info["title"] == "Slug Scene"
    assert info["webpage_url"] == "https://iceporn.tv/video/slug-scene"
    assert info["thumbnail"] == "https://iceporn.tv/cover.jpg"
    assert {fmt["url"] for fmt in info["formats"]} == {
        "https://example.com/master.m3u8",
        "https://example.com/fallback.mp4",
    }


def test_no_formats_raises(monkeypatch):
    ie = plugin.IcePornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: SCENE_HTML)
    monkeypatch.setattr(
        ie, "_download_json",
        lambda *args, **kwargs: {"title": "x", "files": {}})

    with pytest.raises(
            plugin.ExtractorError, match="No downloadable video files"):
        ie._real_extract(VIDEO_URL)

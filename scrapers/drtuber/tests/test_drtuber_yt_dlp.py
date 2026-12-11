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
    / "drtuber.py"
)
SPEC = importlib.util.spec_from_file_location("drtuber_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
PLAYER = json.loads((FIXTURES / "player.json").read_text(encoding="utf-8"))

VIDEO_URL = (
    "https://www.drtuber.com/video/9307190/"
    "brazzers-kendra-sunderland-kayley-gunner-fight")
EMBED_URL = "https://www.drtuber.com/embed/9307190"


@pytest.fixture
def extractor(monkeypatch):
    ie = plugin.DrTuberIE(YoutubeDL({"quiet": True, "no_warnings": True}))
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
    "https://drtuber.com/video/9307190/brazzers-kendra-sunderland-kayley-gunner-fight",
    "https://m.drtuber.com/video/9307190/brazzers-kendra-sunderland-kayley-gunner-fight",
    "https://www.drtuber.com/video/9307190",
    EMBED_URL,
    "https://www.drtuber.com/embed/9307190/",
])
def test_suitable_urls(url):
    assert plugin.DrTuberIE.suitable(url)


@pytest.mark.parametrize("url", [
    "https://www.drtuber.com/",
    "https://www.drtuber.com/pornstar/abella-danger",
    "https://example.com/video/9307190/title",
])
def test_unsuitable_urls(url):
    assert not plugin.DrTuberIE.suitable(url)


def test_helpers():
    assert plugin._clean_text("<b>Big Tits</b>, HD") == "Big Tits, HD"
    assert plugin._dedupe(["HD", "hd ", "Babe"]) == ["HD", "Babe"]
    assert plugin._attr('<a href="/x" class="y">', "href") == "/x"


def test_extract(extractor):
    ie, requested = extractor
    info = ie._real_extract(VIDEO_URL)

    assert info["id"] == "9307190"
    assert info["display_id"] == (
        "brazzers-kendra-sunderland-kayley-gunner-fight")
    assert info["title"] == (
        "BRAZZERS - Kendra Sunderland Kayley Gunner Fight")
    assert info["duration"] == 600
    assert info["age_limit"] == 18
    assert info["webpage_url"] == VIDEO_URL
    assert info["thumbnail"] == (
        "https://g4.drtst.com/media/videos/tmb/9307190/preview/19.jpg")
    assert info["uploader"] == "Brazzers"
    assert info["uploader_url"] == (
        "https://www.drtuber.com/channel/brazzers")
    assert info["channel"] == "Brazzers"
    assert info["cast"] == ["Kendra Sunderland", "Kayley Gunner"]
    assert info["categories"] == [
        "Babe", "Big Cock", "Big Tits", "Blonde", "Blowjob",
        "Doggystyle", "HD", "Threesome"]
    assert "Babe Blowjob" in info["tags"]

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
    assert json_request[2]["query"]["vid"] == "9307190"


def test_embed_input(extractor):
    ie, requested = extractor
    info = ie._real_extract(EMBED_URL)

    assert info["id"] == "9307190"
    assert requested[0][1] == "https://www.drtuber.com/video/9307190"


def test_empty_player_raises(monkeypatch):
    ie = plugin.DrTuberIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: SCENE_HTML)
    monkeypatch.setattr(ie, "_download_json", lambda *args, **kwargs: [])

    with pytest.raises(
            plugin.ExtractorError, match="player metadata is empty"):
        ie._real_extract(VIDEO_URL)


def test_no_formats_raises(monkeypatch):
    ie = plugin.DrTuberIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda *args, **kwargs: SCENE_HTML)
    monkeypatch.setattr(
        ie, "_download_json",
        lambda *args, **kwargs: {"title": "x", "files": {}})

    with pytest.raises(
            plugin.ExtractorError, match="No downloadable video files"):
        ie._real_extract(VIDEO_URL)

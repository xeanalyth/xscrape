import importlib.util
import re
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "empflix.py")
SPEC = importlib.util.spec_from_file_location("empflix_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.empflix.com/fr/bigcock-porn/"
    "sexy-petite-blonde-teen-piper-perri/video1840439"
    "?utm_medium=organic&utm_source=yasmartcamera")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def make_extractor():
    return plugin.EMPFlixIE(YoutubeDL({"quiet": True, "no_warnings": True}))


def test_valid_urls():
    cases = [
        (SCENE_URL, {"id": "1840439",
                     "display_id": "sexy-petite-blonde-teen-piper-perri"}),
        (
            "https://www.empflix.com/bigcock-porn/slug/video562296",
            {"id": "562296", "display_id": "slug"},
        ),
        (
            "https://www.empflix.com/video/1840439",
            {"short_id": "1840439"},
        ),
        (
            "https://www.empflix.com/fr/video/1840439",
            {"short_id": "1840439"},
        ),
        (
            "https://player.empflix.com/video/1840439",
            {"short_id": "1840439"},
        ),
        (
            "https://www.empflix.com/videos/Amateur-Finger-Fuck-33051.html",
            {"legacy_id": "33051"},
        ),
    ]
    for url, expected in cases:
        match = re.match(plugin.EMPFlixIE._VALID_URL, url)
        assert match, url
        for key, value in expected.items():
            assert match.group(key) == value


def test_invalid_urls():
    for url in (
        "https://www.empflix.com/",
        "https://www.empflix.com/search?what=piper",
        "https://www.empflix.com/profile/Riley-Reid",
        "https://www.tnaflix.com/bigcock-porn/slug/video1840439",
        "https://example.com/bigcock-porn/slug/video1840439",
    ):
        assert not re.match(plugin.EMPFlixIE._VALID_URL, url), url


def test_real_extract(monkeypatch):
    ie = make_extractor()
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: fixture("scene.html"))

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "1840439"
    assert info["display_id"] == "sexy-petite-blonde-teen-piper-perri"
    assert info["title"] == "Sexy Petite Blonde Teen Piper Perri"
    assert info["description"] == "Sexy Petite Blonde Teen Piper Perri"
    assert info["duration"] == 480
    assert info["upload_date"] == "20180128"
    assert info["age_limit"] == 18
    assert info["uploader"] == "vilolo"
    assert info["tags"] == [
        "Big Cock", "Blonde", "Blowjobs & Oral Sex", "Hardcore Porn",
        "Petite", "Porn Stars", "Teens 18+"]
    assert info["thumbnails"][0]["url"] == (
        "https://img.empflix.com/a16:8q80w356r/"
        "201/18/40/1840439/thumbs/17.jpg")
    assert info["webpage_url"] == SCENE_URL.split("?", 1)[0]

    formats = {entry["format_id"]: entry for entry in info["formats"]}
    assert set(formats) == {"720p", "480p", "360p", "240p", "144p"}
    assert formats["720p"]["height"] == 720
    assert formats["720p"]["ext"] == "mp4"
    assert formats["720p"]["url"].startswith(
        "https://sl201.empflix.com/18/40/1840439/"
        "sexy-petite-blonde-teen-piper-perri-720p.mp4?"
        "rs=269k&rb=2075k&secure=")
    assert formats["720p"]["http_headers"]["Referer"] == SCENE_URL


def test_ajax_player_fallback(monkeypatch):
    ie = make_extractor()
    minimal = (
        "<title>Example EMPFlix Porn Videos</title>"
        "<script type=\"application/ld+json\">"
        '{"@type":"VideoObject","name":"Example"}</script>')
    requested = []

    def fake_json(url, video_id, *args, **kwargs):
        requested.append(url)
        return {"success": True, "html": fixture("scene.html")}

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: minimal)
    monkeypatch.setattr(ie, "_download_json", fake_json)

    info = ie._real_extract(SCENE_URL)
    assert requested == [
        "https://www.empflix.com/ajax/video-player/1840439"]
    assert info["title"] == "Example"
    assert len(info["formats"]) == 5


def test_missing_formats_raises(monkeypatch):
    ie = make_extractor()
    minimal = (
        '<meta property="og:title" content="Example">'
        '<script type="application/ld+json">'
        '{"@type":"VideoObject","name":"Example"}</script>')

    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: minimal)
    monkeypatch.setattr(
        ie, "_download_json",
        lambda *args, **kwargs: {"success": True, "html": ""})

    with pytest.raises(ExtractorError, match="player configuration"):
        ie._real_extract(SCENE_URL)


def test_clean_title():
    assert plugin._clean_title(
        "Sexy Petite Blonde Teen Piper Perri EMPFlix Porn Videos") == (
        "Sexy Petite Blonde Teen Piper Perri")
    assert plugin._clean_title(
        "Example - EMPFlix.com") == "Example"
    assert plugin._clean_title("") is None
    assert plugin._clean_title(None) is None


def test_scene_only_classes():
    assert plugin.__all__ == ["EMPFlixIE"]

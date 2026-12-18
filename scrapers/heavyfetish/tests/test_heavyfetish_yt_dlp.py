import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "heavyfetish.py"
)
SPEC = importlib.util.spec_from_file_location("heavyfetish_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SCENE_MODEL_HTML = (FIXTURES / "scene_model.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "embed.html").read_text(encoding="utf-8")
CHALLENGE_HTML = (FIXTURES / "challenge.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://heavyfetish.com/videos/91280/"
    "sex-and-submission-katrina-colt/"
)
MODEL_SCENE_URL = (
    "https://heavyfetish.com/videos/26493/"
    "fetish-nation-ashley-bound-part-3/"
)
PERFORMER_URL = "https://heavyfetish.com/fetish-models/ashley-graham/"
THUMB = (
    "https://heavyfetish.com/contents/videos_screenshots/"
    "91000/91280/preview.jpg"
)


@pytest.mark.parametrize("url", [
    SCENE_URL,
    SCENE_URL.rstrip("/"),
    "https://heavyfetish.com/videos/sensually-training-charlotte/",
    "https://heavyfetish.com/videos/sensually-training-charlotte",
    "https://heavyfetish.com/embed/91280/",
    "https://heavyfetish.com/embed/91280",
    "https://www.heavyfetish.com/videos/91280/sex-and-submission-katrina-colt/?x=1",
])
def test_valid_url(url):
    assert re.match(plugin.HeavyFetishIE._VALID_URL, url)


@pytest.mark.parametrize("url", [
    "https://heavyfetish.com/fetish-models/ashley-graham/",
    "https://example.com/videos/91280/sex-and-submission-katrina-colt/",
    "https://heavyfetish.com/videos/",
])
def test_invalid_url(url):
    assert not re.match(plugin.HeavyFetishIE._VALID_URL, url)


def test_challenge_detection():
    assert plugin._looks_like_challenge(CHALLENGE_HTML)
    assert not plugin._looks_like_challenge(SCENE_HTML)
    assert not plugin._looks_like_challenge(
        '<html><head><script src="/.bunny-shield/bd/bunnyprint.js">'
        "</script></head><body>ok</body></html>")


def test_proxy_normalization():
    assert plugin._normalize_proxy(
        "socks5://user:pass@host:1080") == (
            "socks5h://user:pass@host:1080")
    assert plugin._normalize_proxy("socks4://host:1080") == (
        "socks4a://host:1080")


def test_persistent_metadata_helpers_are_not_required():
    # Guard against accidental dependency on the Stash script scraper module.
    assert "heavyfetish_scraper" not in PLUGIN.read_text(encoding="utf-8")


def test_flashvars_parser():
    data = plugin._find_flashvars(SCENE_HTML)

    assert data["video_id"] == "91280"
    assert data["video_title"] == "Sex and Submission - Katrina Colt"
    assert data["video_models"] == ""
    assert data["video_alt_url2_text"] == "1080p"
    assert "_720p.mp4" in data["video_alt_url"]


def test_formats():
    data = plugin._find_flashvars(SCENE_HTML)
    formats = plugin._formats(data, SCENE_URL)

    assert [fmt["height"] for fmt in formats] == [480, 720, 1080]
    assert [fmt["format_id"] for fmt in formats] == [
        "480p", "720p", "1080p"]
    assert all(fmt["ext"] == "mp4" for fmt in formats)
    assert "_1080p.mp4" in formats[-1]["url"]
    assert formats[0]["http_headers"]["Referer"] == SCENE_URL


def test_formats_model_scene():
    data = plugin._find_flashvars(SCENE_MODEL_HTML)
    formats = plugin._formats(data, MODEL_SCENE_URL)

    assert [fmt["height"] for fmt in formats] == [480, 720]
    assert [fmt["format_id"] for fmt in formats] == ["480p", "720p"]


def test_scene_models():
    data = plugin._find_flashvars(SCENE_MODEL_HTML)
    assert plugin._scene_models(SCENE_MODEL_HTML, MODEL_SCENE_URL, data) == [{
        "name": "Ashley Graham",
        "url": PERFORMER_URL,
    }]
    assert plugin._scene_models(SCENE_HTML, SCENE_URL,
                                plugin._find_flashvars(SCENE_HTML)) == []


def test_extract(monkeypatch):
    ie = plugin.HeavyFetishIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: SCENE_HTML)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "91280"
    assert info["display_id"] == "sex-and-submission-katrina-colt"
    assert info["title"] == "Sex and Submission - Katrina Colt"
    assert info["duration"] == 3675
    assert info["upload_date"] == "20250307"
    assert info["thumbnail"] == THUMB
    assert info["age_limit"] == 18
    assert info["uploader"] == "HeavyFetish"
    assert "uploader_id" not in info
    assert info["categories"] == [
        "Bondage", "Humiliation", "Masochism", "Pain", "Sadism", "Slave"]
    assert "BDSM" in info["tags"]
    assert info["webpage_url"] == SCENE_URL
    assert "description" not in info
    assert len(info["formats"]) == 3


def test_extract_model_scene(monkeypatch):
    ie = plugin.HeavyFetishIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *a, **k: SCENE_MODEL_HTML)

    info = ie._real_extract(MODEL_SCENE_URL)

    assert info["id"] == "26493"
    assert info["display_id"] == "fetish-nation-ashley-bound-part-3"
    assert info["title"] == "Fetish Nation Ashley Bound Part 3"
    assert info["duration"] == 537
    assert info["upload_date"] == "20211201"
    assert info["uploader"] == "Ashley Graham"
    assert info["uploader_id"] == "ashley-graham"
    assert info["uploader_url"] == PERFORMER_URL
    assert [fmt["format_id"] for fmt in info["formats"]] == ["480p", "720p"]


def test_embed_extract(monkeypatch):
    ie = plugin.HeavyFetishIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: EMBED_HTML)

    info = ie._real_extract("https://heavyfetish.com/embed/91280/")

    assert info["id"] == "91280"
    assert info["webpage_url"] == SCENE_URL
    assert info["title"] == "Sex and Submission - Katrina Colt"
    assert [fmt["format_id"] for fmt in info["formats"]] == ["480p", "720p"]
    assert info.get("upload_date") is None
    assert info.get("duration") is None


def test_challenge_falls_back_to_curl_cffi(monkeypatch):
    ie = plugin.HeavyFetishIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *a, **k: CHALLENGE_HTML)
    monkeypatch.setattr(
        ie, "_curl_cffi_webpage", lambda *a, **k: SCENE_HTML)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "91280"
    assert len(info["formats"]) == 3

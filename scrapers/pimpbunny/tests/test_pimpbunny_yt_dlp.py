import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1]
    / "yt_dlp_plugins" / "extractor" / "pimpbunny.py"
)
SPEC = importlib.util.spec_from_file_location("pimpbunny_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "embed.html").read_text(encoding="utf-8")
CHALLENGE_HTML = (FIXTURES / "challenge.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://pimpbunny.com/videos/"
    "aria-taylor-gags-while-trying-to-fit-a-bbc-dildo-in-her-mouth/"
)
THUMB = "https://pimpbunny.com/contents/videos_screenshots/629000/629731/preview.jpg"


@pytest.mark.parametrize("url", [
    SCENE_URL,
    "https://pimpbunny.com/videos/aria-taylor-gags-while-trying-to-fit-a-bbc-dildo-in-her-mouth",
    "https://pimpbunny.com/embed/629731/",
    "https://pimpbunny.com/embed/629731",
])
def test_valid_url(url):
    assert re.match(plugin.PimpBunnyIE._VALID_URL, url)


def test_invalid_url():
    assert not re.match(
        plugin.PimpBunnyIE._VALID_URL,
        "https://example.com/videos/aria-taylor/",
    )


def test_challenge_detection():
    assert plugin._looks_like_challenge(CHALLENGE_HTML)
    assert not plugin._looks_like_challenge(SCENE_HTML)


def test_proxy_normalization():
    assert plugin._normalize_proxy(
        "socks5://user:pass@host:1080") == (
            "socks5h://user:pass@host:1080")


def test_flashvars_parser():
    data = plugin._find_flashvars(SCENE_HTML)

    assert data["video_id"] == "629731"
    assert data["video_title"].startswith("Aria Taylor Gags")
    assert data["video_models"] == "Aria Taylor"
    assert "_360p.mp4" in data["video_url"]
    assert data["video_alt_url3_text"] == "1080p"


def test_formats():
    data = plugin._find_flashvars(SCENE_HTML)
    formats = plugin._formats(data, SCENE_URL)

    assert [fmt["height"] for fmt in formats] == [360, 480, 720, 1080, 1440]
    assert [fmt["format_id"] for fmt in formats] == [
        "360p", "480p", "720p", "1080p", "1440p"]
    assert all(fmt["ext"] == "mp4" for fmt in formats)
    assert "_1440p.mp4" in formats[-1]["url"]
    assert formats[0]["http_headers"]["Referer"] == SCENE_URL


def test_astro_player_parser():
    import html
    import json

    props = {
        "videoId": [0, 421519],
        "initialSource": [0, "https://cdn.example/421519_720p.mp4"],
        "sources": [1, [
            [0, {
                "name": [0, "1080p"],
                "src": [0, "https://cdn.example/421519_1080p.mp4"],
            }],
        ]],
    }
    markup = (
        '<astro-island component-url="/OpenPlayer.js" props="{props}">'
        "</astro-island>"
    ).format(props=html.escape(json.dumps(props)))

    data = plugin._astro_player(markup)
    assert data["video_id"] == 421519
    assert data["video_url"].endswith("_720p.mp4")
    assert data["video_alt_url"].endswith("_1080p.mp4")
    assert data["video_alt_url_text"] == "1080p"

    formats = plugin._formats(data, SCENE_URL)
    assert [fmt["height"] for fmt in formats] == [720, 1080]


def test_extract(monkeypatch):
    ie = plugin.PimpBunnyIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: SCENE_HTML)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "629731"
    assert info["display_id"] == (
        "aria-taylor-gags-while-trying-to-fit-a-bbc-dildo-in-her-mouth")
    assert info["title"] == (
        "Aria Taylor Gags While Trying To Fit A BBC Dildo In Her Mouth")
    assert info["duration"] == 460
    assert info["upload_date"] == "20261202"
    assert info["thumbnail"] == THUMB
    assert info["age_limit"] == 18
    assert info["uploader"] == "Aria Taylor"
    assert info["uploader_id"] == "aria-taylor-leaked"
    assert info["uploader_url"] == (
        "https://pimpbunny.com/onlyfans-creators/aria-taylor-leaked/")
    assert info["categories"] == ["Big Boobs", "Masturbation"]
    assert "Black Lingerie" in info["tags"]
    assert info["webpage_url"] == SCENE_URL
    assert len(info["formats"]) == 5


def test_embed_extract(monkeypatch):
    ie = plugin.PimpBunnyIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: EMBED_HTML)

    info = ie._real_extract("https://pimpbunny.com/embed/629731/")

    assert info["id"] == "629731"
    assert info["webpage_url"] == SCENE_URL
    assert info["title"].startswith("Aria Taylor Gags")
    assert [fmt["format_id"] for fmt in info["formats"]] == ["480p", "720p"]


def test_challenge_falls_back_to_curl_cffi(monkeypatch):
    ie = plugin.PimpBunnyIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *a, **k: CHALLENGE_HTML)
    monkeypatch.setattr(
        ie, "_curl_cffi_webpage", lambda *a, **k: SCENE_HTML)

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "629731"
    assert len(info["formats"]) == 5

"""yt-dlp plugin tests for Noa Porn."""

import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).resolve().parents[1]
    / "yt_dlp_plugins" / "extractor" / "noaporn.py"
)
SPEC = importlib.util.spec_from_file_location("noaporn_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://noaporn.com/video/ikobolo70ea/"
    "bisexual-orgy-with-victoria-pure-and-nicole-sweet"
)
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")


def test_valid_urls():
    assert re.match(plugin.NoaPornIE._VALID_URL, SCENE_URL)
    assert re.match(
        plugin.NoaPornIE._VALID_URL,
        "https://www.noaporn.com/video/ikobolo70ea")
    assert re.match(
        plugin.NoaPornIE._VALID_URL,
        "https://noaporn.com/video/ikobolo70ea/?x=1")
    assert not re.match(
        plugin.NoaPornIE._VALID_URL,
        "https://noaporn.com/pornstar/victoria-pure")


def test_ng_state_and_json_ld_parsers():
    video = plugin._ng_video(SCENE_HTML)
    assert video["embedId"] == "ikobolo70ea"
    assert video["title"] == (
        "Bisexual orgy with Victoria Pure and Nicole Sweet")
    assert video["source"] == "xvideos"
    ld = plugin._json_ld_video(SCENE_HTML)
    assert ld["name"] == video["title"]
    assert ld["embedUrl"] == "https://www.xvideos.com/embedframe/ikobolo70ea"


def test_embed_url_sources():
    assert plugin._embed_url("xvideos", "abc", {}) == (
        "https://www.xvideos.com/embedframe/abc")
    assert plugin._embed_url("pornhub", "abc", {}) == (
        "https://www.pornhub.com/embed/abc")
    assert plugin._embed_url("", "", {"embedUrl": "https://example.test/e"}) == (
        "https://example.test/e")
    assert plugin._embed_url("", "", {}) is None


def test_real_extract_transparent_url_result(monkeypatch):
    ie = plugin.NoaPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: SCENE_HTML)

    result = ie._real_extract(SCENE_URL)

    assert result["_type"] == "url_transparent"
    assert result["url"] == "https://www.xvideos.com/embedframe/ikobolo70ea"
    assert result["id"] == "ikobolo70ea"
    assert result["title"] == (
        "Bisexual orgy with Victoria Pure and Nicole Sweet")
    assert result["duration"] == 370
    assert result["upload_date"] == "20180622"
    assert result["age_limit"] == 18
    assert result["thumbnail"].startswith(
        "https://thumb-cdn77.others-cdn.com/")


def test_real_extract_rejects_self_pointing_source(monkeypatch):
    ie = plugin.NoaPornIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    page = (
        '<script id="ld-json" type="application/ld+json">'
        '{"@type":"VideoObject","name":"Self",'
        '"embedUrl":"https://noaporn.com/embed/abc"}</script>'
    )
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, video_id, *args, **kwargs: page)

    with pytest.raises(Exception, match="points back to itself"):
        ie._real_extract(SCENE_URL)

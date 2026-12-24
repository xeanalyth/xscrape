"""Offline tests for the JizzBunker yt-dlp extractor."""

import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402
from yt_dlp.utils import ExtractorError  # noqa: E402

PLUGIN = (
    Path(__file__).resolve().parents[1]
    / "yt_dlp_plugins"
    / "extractor"
    / "jizzbunker.py"
)
SPEC = importlib.util.spec_from_file_location("jizzbunker_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://jizzbunker.com/2014445/"
    "bisexual-orgy-with-victoria-pure-and-nicole-sweet.html"
)
EMBED_URL = "https://jizzbunker.com/embed/2014445"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
EMBED_HTML = (FIXTURES / "embed.html").read_text(encoding="utf-8")


def test_valid_and_invalid_urls():
    for url in (
        SCENE_URL,
        "https://jizzbunker.com/6665531/slug.html?x=1",
        "https://www.jizzbunker.com/2014445/slug.html",
        EMBED_URL,
        "https://jizzbunker.com/fr/2014445/orgie.html",
        "https://jizzbunker2.com/4312939/arab-love.html",
        "https://www.jizzbunker2.com/4312939/arab-love.html",
    ):
        assert re.match(plugin.JizzBunkerIE._VALID_URL, url)
    for url in (
        "https://jizzbunker.com/search?query=test",
        "https://jizzbunker.com/channel/bisexual",
        "https://example.com/2014445/slug.html",
    ):
        assert not re.match(plugin.JizzBunkerIE._VALID_URL, url)


def test_helpers_read_json_ld_and_media():
    info = plugin._video_object(SCENE_HTML)

    assert info["name"] == (
        "bisexual orgy with victoria pure and nicole sweet")
    assert info["duration"] == "PT00H06M10S"
    assert plugin._duration(info.get("duration")) == 370
    assert plugin._title(SCENE_HTML, info, "2014445") == (
        "bisexual orgy with victoria pure and nicole sweet")
    assert plugin._upload_date(SCENE_HTML, info) == "20180817"
    assert plugin._thumbnail(SCENE_HTML, info) == (
        "https://t6.cdn3x.com/t/480/0002014445/006.jpg")
    assert plugin._tags(SCENE_HTML) == [
        "gay", "anal", "bisexual", "blowjobs", "group sex", "orgy",
    ]
    media = plugin._media_urls(SCENE_HTML)
    assert len(media) == 1
    assert media[0].startswith("https://d02.cdn3x.com/v/")
    assert media[0].endswith("/0002014445.480")


def test_embed_helpers_resolve_media_and_title():
    info = plugin._video_object(EMBED_HTML)
    assert info == {}
    assert plugin._title(EMBED_HTML, info, "2014445") == (
        "bisexual orgy with victoria pure and nicole sweet")
    assert plugin._thumbnail(EMBED_HTML, info) == (
        "https://t0.cdn3x.com/t/480/0002014445/000.jpg")
    assert plugin._upload_date(EMBED_HTML, info) is None
    media = plugin._media_urls(EMBED_HTML)
    assert len(media) == 1
    assert media[0].endswith("/0002014445.480")


def test_real_extract_uses_direct_mp4_source():
    ie = plugin.JizzBunkerIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: SCENE_HTML
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "2014445"
    assert info["title"] == (
        "bisexual orgy with victoria pure and nicole sweet")
    assert info["age_limit"] == 18
    assert info["webpage_url"] == SCENE_URL
    assert info["duration"] == 370
    assert info["upload_date"] == "20180817"
    assert info["thumbnail"] == (
        "https://t6.cdn3x.com/t/480/0002014445/006.jpg")
    assert len(info["formats"]) == 1
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["format_id"] == "source"
    assert info["formats"][0]["url"].startswith("https://d02.cdn3x.com/v/")
    assert info["formats"][0]["http_headers"]["Referer"] == SCENE_URL
    assert "bisexual" in info["tags"]


def test_missing_media_raises():
    ie = plugin.JizzBunkerIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: (
        "<html><head><title>Scene | JizzBunker.com</title></head>"
        "<body><h1>Scene</h1></body></html>")
    with pytest.raises(ExtractorError, match="No downloadable video sources"):
        ie._real_extract(SCENE_URL)


def test_mirror_domain_is_accepted_and_uses_page_host():
    ie = plugin.JizzBunkerIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    mirror_url = "https://jizzbunker2.com/4312939/arab-love.html"
    html = (
        '<html><head><title>arab love | JizzBunker.com</title></head>'
        '<body><h1 class="vp-title">arab love</h1>'
        '<script>sources.push({type:"video/mp4",'
        'src:"/media/0004312939.480"});</script>'
        '<a class="tag-row__item">Gay</a></body></html>')
    ie._download_webpage = lambda *args, **kwargs: html
    info = ie._real_extract(mirror_url)
    assert info["id"] == "4312939"
    assert info["title"] == "arab love"
    assert info["formats"][0]["url"] == (
        "https://jizzbunker2.com/media/0004312939.480")
    assert info["tags"] == ["Gay"]

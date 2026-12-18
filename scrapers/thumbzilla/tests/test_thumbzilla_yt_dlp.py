import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "thumbzilla.py"
SPEC = importlib.util.spec_from_file_location("thumbzilla_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://www.thumbzilla.com/watch/314883491/",
        "https://www.thumbzilla.com/embed/314883491/",
    ):
        assert re.match(plugin.ThumbzillaIE._VALID_URL, url)


def test_media_definitions_parser():
    webpage = """
    {"mediaDefinitions":[{"format":"hls","videoUrl":"https://x/hls"},
    {"format":"mp4","videoUrl":"https://x/mp4"}],"video_unavailable_country":"false"}
    """
    items = plugin._media_definitions(webpage)
    assert [item["format"] for item in items] == ["hls", "mp4"]


def test_media_definitions_nested_and_without_marker():
    webpage = """
    {"mediaDefinitions":[{"format":"mp4","videoUrl":"https://x/mp4",
    "extra":[1,2]}],"other":"value"}
    """
    items = plugin._media_definitions(webpage)
    assert [item["format"] for item in items] == ["mp4"]


def test_resolves_media_endpoints_without_poster_as_video():
    ydl = __import__("yt_dlp").YoutubeDL({"quiet": True})
    ie = plugin.ThumbzillaIE(ydl)
    poster = "https://pix.example/poster.mp4/plain/rs:fit:1280:720"
    webpage = f"""
    <html><head>
    <meta property="og:url"
      content="https://www.thumbzilla.com/watch/317472491/">
    <meta property="og:title" content="Example">
    <meta property="og:image" content="{poster}">
    <script type="application/ld+json">
    {{"@context":"https://schema.org","@graph":[
      {{"@type":"ImageObject","thumbnail":"{poster}","contentUrl":"{poster}"}},
      {{"@type":"VideoObject","name":"Example","thumbnailUrl":"{poster}"}}
    ]}}
    </script>
    </head><body>
    "mediaDefinitions":[
      {{"format":"mp4","videoUrl":"https://www.thumbzilla.com/media/mp4/?s=x"}},
      {{"format":"hls","videoUrl":"https://www.thumbzilla.com/media/hls/?s=x"}}
    ],"other":"value"
    </body></html>
    """
    resolved = {
        "https://www.thumbzilla.com/media/mp4/?s=x": [
            {
                "format": "mp4",
                "quality": "720",
                "videoUrl": "https://cdn.example/720P.mp4",
            },
        ],
        "https://www.thumbzilla.com/media/hls/?s=x": [
            {
                "format": "hls",
                "quality": "1080",
                "height": 404,
                "width": 720,
                "videoUrl": "https://cdn.example/1080P/master.m3u8",
            },
        ],
    }
    ie._download_webpage = lambda *a, **k: webpage
    ie._download_json = lambda url, *a, **k: resolved[url]

    info = ie._real_extract("https://www.thumbzilla.com/watch/317472491/")
    ids = {fmt["format_id"]: fmt for fmt in info["formats"]}
    assert set(ids) == {"mp4-720", "hls-1080"}
    assert ids["mp4-720"]["url"] == "https://cdn.example/720P.mp4"
    assert ids["mp4-720"]["height"] == 720
    assert ids["hls-1080"]["protocol"] == "m3u8_native"
    assert ids["hls-1080"]["height"] == 1080
    assert all(poster not in fmt["url"] for fmt in info["formats"])

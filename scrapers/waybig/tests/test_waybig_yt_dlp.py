import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "waybig.py"
)
SPEC = importlib.util.spec_from_file_location("waybig_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

BLOG_URL = (
    "https://www.waybig.com/blog/2017/09/19/"
    "american-college-sex-galen-rockys-bi-three-way-bareback/"
)
VIDEO_URL = (
    "https://www.waybig.com/video/"
    "ander-gets-showered-rocky-tate-tops-noah-knox-corbin-fisher-496183.html"
)

BLOG_HTML = """
<html><head>
<link rel="canonical" href="{blog}" />
<meta property="og:title" content="American College Sex: Galen &amp; Rocky's Bi Three Way (Bareback)" />
<meta property="og:description" content="Galen and Rocky put on a show." />
<meta property="og:image" content="https://www.waybig.com/blog/wp-content/uploads/thumb.jpg" />
<script type="application/ld+json">
{{"@context":"https://schema.org","@graph":[
  {{"@type":"Article","headline":"American College Sex: Galen &amp; Rocky's Bi Three Way (Bareback)",
    "datePublished":"2017-09-20T04:35:01+00:00"}}
]}}
</script></head><body>
<article id="post-108361">
<h1 class="entry-title">American College Sex: Galen &amp; Rocky's Bi Three Way (Bareback)</h1>
<div class="entry-content">
<video preload="metadata"><source type="video/mp4" src="https://www.waybig.com/blog/videos/clip.mp4"></video>
</div>
<script>var embedVars = {{"postId":108361}};</script>
</article></body></html>
""".format(blog=BLOG_URL)

VIDEO_HTML = """
<html><head>
<link rel="canonical" href="{video}" />
<meta property="og:image" content="https://cdn.example/thumb.jpg" />
<script type="application/ld+json">
{{"@context":"https://schema.org","@type":"VideoObject",
  "name":"Ander Gets Showered: Rocky Tate Tops Noah Knox",
  "description":"Scene description.",
  "thumbnailUrl":["https://cdn.example/thumb.jpg"],
  "uploadDate":"2026-09-08T04:51:43-04:00",
  "duration":"PT120S"}}
</script></head><body>
<header class="video-page-masthead"><h1>Ander Gets Showered: Rocky Tate Tops Noah Knox</h1></header>
<div class="stage"><video id="thisPlayer" poster="https://cdn.example/poster.jpg">
<source src="https://cdn.example/clip.mp4" type="video/mp4"></video></div>
<div class="content-base-info"><div class="info-elem -length">02:00</div></div>
<div class="content-download"><div class="download-item">
<span class="resolution">720p</span><span class="size">23.28 MB</span>
<a href="https://cdn.example/clip.mp4">Download Now</a></div></div>
</body></html>
""".format(video=VIDEO_URL)

EMBED_HTML = """
<html><body><video poster="https://cdn.example/poster.jpg">
<source src="https://cdn.example/embed.mp4" type="video/mp4"></video></body></html>
"""

BLOG_IFRAME_HTML = """
<html><head><title>Post - WAYBIG</title></head><body>
<h1 class="entry-title">Embedded Scene</h1>
<iframe class="embed-responsive-item" src="https://www.waybig.com/embed/496183"></iframe>
</body></html>
"""


@pytest.mark.parametrize("url", [
    BLOG_URL,
    BLOG_URL + "?utm_medium=organic&utm_source=yasmartcamera",
    VIDEO_URL,
    "https://waybig.com/video/foo-123.html",
    "https://www.waybig.com/embed/496183",
])
def test_valid_urls(url):
    assert re.match(plugin.WayBigIE._VALID_URL, url)


def test_invalid_url():
    assert not re.match(
        plugin.WayBigIE._VALID_URL,
        "https://www.waybig.com/pornstars/rocky-tate-4826.html")


def test_extract_id_and_source_helpers():
    assert plugin._extract_id(BLOG_URL) == (
        "american-college-sex-galen-rockys-bi-three-way-bareback", "blog")
    assert plugin._extract_id(VIDEO_URL) == ("496183", "video")
    assert plugin._extract_id("https://www.waybig.com/embed/496183") == (
        "496183", "embed")
    assert plugin._video_source(BLOG_HTML) == (
        "https://www.waybig.com/blog/videos/clip.mp4")
    assert plugin._embed_url(BLOG_IFRAME_HTML) == (
        "https://www.waybig.com/embed/496183")


def test_extract_blog(monkeypatch):
    ie = plugin.WayBigIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, *a, **k: BLOG_HTML if "waybig.com" in url else "")

    result = ie._real_extract(BLOG_URL)

    assert result["id"] == "108361"
    assert result["title"] == (
        "American College Sex: Galen & Rocky's Bi Three Way (Bareback)")
    assert result["formats"][0]["url"] == (
        "https://www.waybig.com/blog/videos/clip.mp4")
    assert result["upload_date"] == "20170920"
    assert result["age_limit"] == 18
    assert result["thumbnail"].endswith("/thumb.jpg")


def test_extract_video(monkeypatch):
    ie = plugin.WayBigIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage",
        lambda url, *a, **k: VIDEO_HTML if "waybig.com" in url else "")

    result = ie._real_extract(VIDEO_URL)

    assert result["id"] == "496183"
    assert result["title"] == "Ander Gets Showered: Rocky Tate Tops Noah Knox"
    assert result["duration"] == 120
    assert result["upload_date"] == "20260908"
    assert result["formats"][0]["url"] == "https://cdn.example/clip.mp4"
    assert result["formats"][0]["height"] == 720
    assert result["formats"][0]["format_id"] == "720p"


def test_extract_blog_follows_embed_iframe(monkeypatch):
    ie = plugin.WayBigIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    calls = []

    def fake_download(url, *args, **kwargs):
        calls.append(url)
        if "/embed/496183" in url:
            return EMBED_HTML
        return BLOG_IFRAME_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_download)
    result = ie._real_extract(
        "https://www.waybig.com/blog/2026/12/21/some-scene/")
    assert result["title"] == "Embedded Scene"
    assert result["formats"][0]["url"] == "https://cdn.example/embed.mp4"
    assert any("/embed/496183" in url for url in calls)

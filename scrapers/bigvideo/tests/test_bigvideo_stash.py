import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bigvideo_scraper as bv  # noqa: E402

VIDEO_HTML = """
<html><head>
<link rel="canonical" href="https://bigvideo.net/video-jwvJs5efFwC/slug/">
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"VideoObject",
 "name":"0$HUN 2026 03 21 Beautiful Whore",
 "description":"0$HUN 2026 03 21 Beautiful Whore - 60 min video. Categories: Curly Hair. Complete on Bigvideo.net.",
 "thumbnailUrl":"https://cdn.example/thumb.jpg",
 "uploadDate":"2026-12-06T20:00:49+00:00",
 "duration":"PT1H0M34S"}
</script></head><body>
<div class="play-info-card play-meta" id="video-page_details">
  <h1 class="play-title"><span class="play-title__text">0$HUN 2026 03 21 Beautiful Whore</span></h1>
  <div class="play-meta-row" id='video_tube_show'>
    Tube : <a href="/tag/eporner/" class="play-tag item_cs">Eporner</a>
  </div>
  <div class="play-meta-row" id='video_duration_show'>Duration</div>
  <div class="play-meta-row">
    <a href="/category/curly-hair/">Curly Hair</a>
    <a href="/star/riley-reid/">Riley Reid</a>
  </div>
</div>
<div class="play__side"></div>
</body></html>
"""

SEARCH_HTML = """
<span class="item" id='post-kOIaFYoGuRS'>
  <a target="_self" class="item_a" href="/video-kOIaFYoGuRS/my-wife/"
     title="My wife"><img src="https://cdn.example/one.jpg"
     class="img_thumb" alt="My wife"></a>
  <span class="item_info_link">
    <a href="/tag/xhamster/" class="item_cs">xHamster</a>
    <a href="/category/indian/"><span class="item_cs">Indian</span></a>
    <a href="/category/wife-swap/"><span class="item_cs">Wife Swap</span></a>
  </span>
  <span class="duration">00:59</span>
</span>
<span class="item" id='post-RDu9jQfQ9XH'>
  <a target="_self" class="item_a" href="/video-RDu9jQfQ9XH/office/"
     title="Office Girl"><img src="https://cdn.example/two.jpg"
     class="img_thumb" alt="Office Girl"></a>
  <span class="item_info_link">
    <a href="/tag/eporner/" class="item_cs">Eporner</a>
    <a href="/category/indian/"><span class="item_cs">Indian</span></a>
  </span>
  <span class="duration">02:34</span>
</span>
</div></div>
"""


def test_parse_scene():
    scene = bv.parse_scene(
        VIDEO_HTML,
        "https://bigvideo.net/video-jwvJs5efFwC/0-dollar-hun/",
    )
    assert scene["title"] == "0$HUN 2026 03 21 Beautiful Whore"
    assert scene["code"] == "jwvJs5efFwC"
    assert scene["date"] == "2026-12-06"
    assert scene["duration"] == 3634
    assert scene["studio"] == {"name": "Eporner"}
    assert scene["tags"] == [{"name": "Curly Hair"}]
    assert scene["performers"] == [{"name": "Riley Reid"}]
    assert "Complete on Bigvideo" not in scene["details"]


def test_parse_scene_list():
    scenes = bv.parse_scene_list(SEARCH_HTML)
    assert scenes[0]["url"] == "https://bigvideo.net/video-kOIaFYoGuRS/my-wife/"
    assert scenes[0]["duration"] == 59
    assert scenes[0]["studio"] == {"name": "xHamster"}
    assert {"name": "Wife Swap"} in scenes[0]["tags"]
    assert scenes[1]["studio"] == {"name": "Eporner"}


def test_clean_title_strips_site_and_resolution():
    assert bv.clean_title(
        "Beautiful Whore - BigVideo.Net - 1080p.mp4") == "Beautiful Whore"


STAR_HTML = """
<html><head>
<link rel="canonical" href="https://bigvideo.net/star/riley-reid/">
<meta property="og:image" content="https://cdn.example/riley.jpg">
<meta property="og:description" content="Riley Reid videos.">
<title>Riley Reid Porn Videos - BigVideo.Net</title>
</head><body><h1>Riley Reid Porn Videos</h1></body></html>
"""


def test_fetch_performer(monkeypatch):
    monkeypatch.setattr(bv, "http_text", lambda url, proxy=None: STAR_HTML)
    performer = bv.fetch_performer("https://bigvideo.net/star/riley-reid/")
    assert performer == {
        "name": "Riley Reid",
        "url": "https://bigvideo.net/star/riley-reid/",
        "image": "https://cdn.example/riley.jpg",
        "details": "Riley Reid videos.",
    }


def test_search_performers(monkeypatch):
    markup = ('<a href="/star/riley-reid/" title="Riley Reid Porn Videos">'
              "Riley Reid</a>")
    monkeypatch.setattr(bv, "http_text", lambda url, proxy=None: markup)
    assert bv.search_performers("Riley Reid") == [{
        "name": "Riley Reid",
        "urls": ["https://bigvideo.net/star/riley-reid/"],
    }]


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

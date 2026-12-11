import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import teentuber_scraper as tt  # noqa: E402

SCENE_HTML = """
<html><head>
<link rel="canonical" href="https://www.teentuber.xxx/v-nook/601548/slug">
<script type="application/ld+json">
{"@context":"https://schema.org/","@type":"VideoObject",
 "name":"Daddy i want you to fuck your goddaughter",
 "description":"",
 "thumbnailUrl":"//cdn-pic.teentuber.xxx/static/thumbs/p/13/601548.jpg",
 "contentUrl":"https://vcdn1.teentuber.xxx/video.mp4?e=1",
 "uploadDate":"2026-04-23T10:04:53+00:00",
 "duration":"PT00H12M18S",
 "keywords":"Teen,Uncle,Big ass"}
</script></head><body>
<ul data-blocktags="1">
  <li><a href="/categories/604/teen" title="Teen">Teen</a></li>
  <li><a href="/categories/631/uncle" title="Uncle">Uncle</a></li>
</ul>
</body></html>
"""

SEARCH_HTML = """
<div class="unit">
  <a class='lnk' data-s='/v-nook/' data-i='502544'
     data-u='/i-feel-so-thrilled-with-this-hard'
     title="I Feel So Thrilled with This Hard Anal Fuck">
    <div class="unit-pic">
      <img src="/static/img/zero.png"
           data-src="//cdn-pic.teentuber.xxx/t/288x162/923/5163.jpg">
      <span class="unit-t">02:32</span>
    </div>
  </a>
  <p>I Feel So Thrilled with This Hard Anal Fuck</p>
</div>
"""


def test_parse_scene():
    scene = tt.parse_scene(
        SCENE_HTML,
        "https://www.teentuber.xxx/v-nook/601548/daddy-i-want-you-to-fuck-your",
    )
    assert scene["title"] == "Daddy i want you to fuck your goddaughter"
    assert scene["code"] == "601548"
    assert scene["date"] == "2026-04-23"
    assert scene["duration"] == 738
    assert scene["image"] == (
        "https://cdn-pic.teentuber.xxx/static/thumbs/p/13/601548.jpg")
    assert scene["tags"] == [
        {"name": "Teen"}, {"name": "Uncle"}, {"name": "Big ass"}]
    assert "details" not in scene


def test_parse_scene_list():
    scenes = tt.parse_scene_list(SEARCH_HTML)
    assert scenes == [{
        "title": "I Feel So Thrilled with This Hard Anal Fuck",
        "url": (
            "https://www.teentuber.xxx/v-nook/502544/"
            "i-feel-so-thrilled-with-this-hard/"
        ),
        "image": "https://cdn-pic.teentuber.xxx/t/288x162/923/5163.jpg",
        "duration": 152,
    }]


def test_clean_title_strips_site_and_resolution():
    assert tt.clean_title(
        "Some Scene - TeenTuber.xxx - 1080p.mp4") == "Some Scene"


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

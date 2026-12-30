import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import thumbzilla_scraper as tz  # noqa: E402

VIDEO_HTML = """
<html><head>
<link rel="canonical" href="https://www.thumbzilla.com/watch/314883491/">
<meta property="og:title" content="Pool Party Scene">
<meta property="video:duration" content="979">
<title>Pool Party Scene</title>
<script type="application/ld+json">
{"@context":"http://schema.org","@graph":[
 {"@type":"ImageObject","author":"MofosNetwork","datePublished":"2026-12-06T12:06:52+00:00",
  "contentUrl":"https://cdn.example/video.mp4"},
 {"@type":"VideoObject","name":"Pool Party Scene","description":"Watch Pool Party Scene online on Thumbzilla.com. Generic.",
  "thumbnailUrl":"https://cdn.example/thumb.jpg","uploadDate":"2026-12-06T12:06:52+00:00",
  "duration":"PT979S","embedUrl":"https://www.thumbzilla.com/embed/314883491/"}
]}
</script></head><body>
<a class="button bubble-button bubble-porntag tm_carousel_tag" href="/pornstar/chloe-marie/">Chloe Marie</a>
<a class="button bubble-button bubble-porntag categories-tags tm_carousel_tag" href="/category/bigass/">Big Ass</a>
<a class="button bubble-button bubble-porntag tm_carousel_tag" href="/porntags/pool-party/">Pool Party</a>
</body></html>
"""

SEARCH_HTML = """
<article class="video-box" data-video-id="314883491" data-uploader-name="MofosNetwork">
  <a href="/watch/314883491/"><img data-src="https://cdn.example/thumb.jpg" alt="Pool Party Scene"></a>
  <a class="video-title-text" href="/watch/314883491/"><span>Pool Party Scene</span></a>
  <div class="video-duration"><span>16:19</span></div>
</article>
"""


def test_video_id_from_urls():
    assert tz.video_id_from("https://www.thumbzilla.com/watch/314883491/") == "314883491"
    assert tz.video_id_from("https://www.thumbzilla.com/embed/314883491/") == "314883491"
    assert tz.video_id_from("314883491") == "314883491"


def test_parse_scene():
    scene = tz.parse_scene(VIDEO_HTML, "https://www.thumbzilla.com/watch/314883491/")
    assert scene["title"] == "Pool Party Scene"
    assert scene["code"] == "314883491"
    assert scene["date"] == "2026-12-06"
    assert scene["duration"] == 979
    assert scene["studio"] == {"name": "MofosNetwork"}
    assert scene["performers"] == [{"name": "Chloe Marie"}]
    assert {"name": "Big Ass"} in scene["tags"]
    assert {"name": "Pool Party"} in scene["tags"]
    assert "details" not in scene


def test_parse_scene_list():
    scenes = tz.parse_scene_list(SEARCH_HTML)
    assert scenes == [{
        "title": "Pool Party Scene",
        "url": "https://www.thumbzilla.com/watch/314883491/",
        "image": "https://cdn.example/thumb.jpg",
        "duration": 979,
        "studio": {"name": "MofosNetwork"},
    }]


def test_stash_scene_by_name_exposes_thumbnail(monkeypatch):
    monkeypatch.setattr(
        tz, "http_text", lambda url, proxy=None: SEARCH_HTML)
    results = tz.stash_action("sceneByName", {"name": "Pool Party Scene"})
    assert results[0]["image"] == "https://cdn.example/thumb.jpg"
    assert results[0]["url"] == "https://www.thumbzilla.com/watch/314883491/"


def test_yml_does_not_strip_search_thumbnails():
    text = (ROOT / "thumbzilla.yml").read_text(encoding="utf-8")
    assert "thumbzilla_scraper.py" in text
    assert "search_images_scraper.py" not in text


def test_clean_title_strips_site_and_resolution():
    assert tz.clean_title("Pool Party Scene - Thumbzilla.com - 1080p.mp4") == (
        "Pool Party Scene"
    )


PERFORMER_HTML = """
<html><head><title>Abella Danger Porn Videos</title></head><body>
<h1 class="name-title">Abella Danger</h1>
<div class="avatar-wrapper"><img data-src="https://cdn.example/abella.jpg"></div>
<div class="profile-bio">A performer bio.</div>
<ul class="profile-info">
<li class="info-stat"><p class="info-stat-label">Performer AKA</p><p class="info-stat-data">Bella Danger</p></li>
<li class="info-stat"><p class="info-stat-label">Date of Birth</p><p class="info-stat-data">1995-11-19</p></li>
<li class="info-stat"><p class="info-stat-label">Height</p><p class="info-stat-data">5 ft 4 in (162 cm)</p></li>
<li class="info-stat"><p class="info-stat-label">Weight</p><p class="info-stat-data">130 lbs (59 kg)</p></li>
<li class="info-stat"><p class="info-stat-label">Measurements</p><p class="info-stat-data">32C-24-32</p></li>
<li class="info-stat"><p class="info-stat-label">Birth Place</p><p class="info-stat-data">Miami, Florida, United States of America</p></li>
</ul></body></html>
"""


def test_parse_performer_page():
    performer = tz.parse_performer_page(
        PERFORMER_HTML, "https://www.thumbzilla.com/pornstar/abella-danger/")
    assert performer["name"] == "Abella Danger"
    assert performer["birthdate"] == "1995-11-19"
    assert performer["height"] == "162 cm"
    assert performer["weight"] == "59 kg"
    assert performer["measurements"] == "32C-24-32"
    assert performer["country"] == "US"
    assert performer["aliases"] == "Bella Danger"
    assert performer["details"] == "A performer bio."


def test_fetch_performer(monkeypatch):
    monkeypatch.setattr(tz, "http_text", lambda url, proxy=None: PERFORMER_HTML)
    performer = tz.fetch_performer(
        "https://www.thumbzilla.com/pornstar/abella-danger/")
    assert performer["name"] == "Abella Danger"


def test_search_performers(monkeypatch):
    markup = '<a href="/pornstar/abella-danger/">Abella Danger</a>'
    seen = {}

    def fake_http(url, proxy=None):
        seen["url"] = url
        return markup

    monkeypatch.setattr(tz, "http_text", fake_http)
    assert tz.search_performers("Abella Danger") == [{
        "name": "Abella Danger",
        "urls": ["https://www.thumbzilla.com/pornstar/abella-danger/"],
    }]
    assert "query=Abella+Danger" in seen["url"]


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

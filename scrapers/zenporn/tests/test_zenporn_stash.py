import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import zenporn_scraper as zp  # noqa: E402

VIDEO_HTML = """
<html><head>
<link rel="canonical" href="https://zenporn.com/video/31291175/riley-reid/">
<meta property="og:title" content="Riley Reid Scene">
<script type="application/ld+json">
{"@context":"http://schema.org","@type":"VideoObject",
 "name":"Riley Reid Scene",
 "description":"Watch free porn Riley Reid Scene",
 "thumbnailUrl":"https://cdn.example/thumb.webp",
 "uploadDate":"2026-07-22T02:44:24+00:00",
 "duration":"PT00H02M06S",
 "actors":[{"@type":"Person","name":"`Riley Reid`"}],
 "embedUrl":"https://videopornl.com/embed/3919099/?promo=33921"}
</script></head><body>
<h1 class="video__title">Riley Reid Scene</h1>
<div class="video__info">
  <div class="video__row">Added from
    <a id="source" href="/videos/rated/pornl/"> PornL </a></div>
  <div class="video__row video__row--tag">
    <a href="/search/big+tits/" class="tag-inline">big tits</a>
    <a href="/search/pornstar/" class="tag-inline">pornstar</a>
  </div>
  <div class="video__row video__row--tag">
    <a href="/pornstar/riley-reid/" class="tag-inline">Riley Reid</a>
    <a href="/pornstar/dredd/" class="tag-inline">Dredd</a>
  </div>
</div>
<div class="video__side"></div>
</body></html>
"""

SEARCH_HTML = """
<article class="thumb">
  <a href="/video/31291175/riley-reid/" class="thumb__img">
    <img data-lazy="https://cdn.example/one.webp" alt="Thumb" />
    <span class="thumb__time">02:06</span>
  </a>
  <a href="/video/31291175/riley-reid/" class="thumb__title">Riley Reid Scene</a>
  <div class="thumb__meta">
    <span class="thumb__date"><i class="i i-calendar"></i> 22 Jul 2026</span>
    <a class="thumb__site" href="/videos/rated/pornl/">PornL</a>
  </div>
</article>
<article class="thumb">
  <a href="/video/304/other/" class="thumb__img">
    <img data-lazy="https://cdn.example/two.webp" alt="Thumb" />
    <span class="thumb__time">24:01</span>
  </a>
  <a href="/video/304/other/" class="thumb__title">Other Scene</a>
  <div class="thumb__meta">
    <span class="thumb__date"><i class="i i-calendar"></i> 14 Mar 2021</span>
    <a class="thumb__site" href="/videos/rated/txxx/">TXXX</a>
  </div>
</article>
"""

PERFORMER_HTML = """
<html><head>
<link rel="canonical" href="https://zenporn.com/pornstar/riley-reid/">
</head><body>
<div class="model__photo"><span><img src="https://cdn.example/riley.webp"
  alt="Riley Reid"></span></div>
<h1 class="model__name">Riley Reid</h1>
</body></html>
"""


def test_parse_scene():
    scene = zp.parse_scene(VIDEO_HTML, "https://zenporn.com/video/31291175/riley-reid/")
    assert scene["title"] == "Riley Reid Scene"
    assert scene["code"] == "31291175"
    assert scene["date"] == "2026-07-22"
    assert scene["duration"] == 126
    assert scene["studio"] == {"name": "PornL"}
    assert {"name": "Riley Reid"} in scene["performers"]
    assert {"name": "Dredd"} in scene["performers"]
    assert {"name": "pornstar"} not in scene["performers"]
    assert {"name": "big tits"} in scene["tags"]
    assert "details" not in scene


def test_parse_scene_list():
    scenes = zp.parse_scene_list(SEARCH_HTML)
    assert scenes[0] == {
        "title": "Riley Reid Scene",
        "url": "https://zenporn.com/video/31291175/riley-reid/",
        "image": "https://cdn.example/one.webp",
        "date": "2026-07-22",
        "duration": 126,
        "studio": {"name": "PornL"},
    }
    assert scenes[1]["duration"] == 1441


def test_parse_performer():
    performer = zp.parse_performer(
        PERFORMER_HTML, "https://zenporn.com/pornstar/riley-reid/")
    assert performer == {
        "name": "Riley Reid",
        "url": "https://zenporn.com/pornstar/riley-reid/",
        "image": "https://cdn.example/riley.webp",
    }


def test_clean_title_strips_site_and_resolution():
    assert zp.clean_title("Riley Reid Scene – ZenPorn.com – 1080p.mp4") == (
        "Riley Reid Scene")


NO_ACTOR_HTML = """
<html><head>
<link rel="canonical" href="https://zenporn.com/video/1834381/tickle/">
<script type="application/ld+json">
{"@context":"http://schema.org","@type":"VideoObject",
 "name":"Tickle torture and feet tickle abused with Cathy Crown - Belgium porn star",
 "description":"Watch free porn Tickle torture",
 "thumbnailUrl":"https://tn.zenporn.com/t.webp",
 "uploadDate":"2021-08-01T06:35:39+00:00",
 "duration":"PT00H08M48S",
 "actors":"[]",
 "embedUrl":"https://videohclips.com/embed/5181304/?promo=33921"}
</script></head><body>
<h1 class="video__title">Tickle torture and feet tickle abused with Cathy Crown - Belgium porn star</h1>
<div class="video__info">
  <div class="video__row">Added from
    <a id="source" href="/videos/rated/hclips/"> HClips </a></div>
  <div class="video__row video__row--tag">
    <a href="/search/amateur/" class="tag-inline">amateur</a>
  </div>
</div>
<div class="video__side"></div>
</body></html>
"""


def test_parse_scene_handles_empty_string_actors():
    scene = zp.parse_scene(
        NO_ACTOR_HTML, "https://zenporn.com/video/1834381/tickle/")
    assert scene["performers"] == [{"name": "Cathy Crown"}]
    assert scene["studio"] == {"name": "HClips"}


def test_actor_names_decodes_json_string():
    assert zp._actor_names('["Cathy Crown","Jane Doe"]') == [
        "Cathy Crown", "Jane Doe"]


def test_actor_names_ignores_empty_json_string():
    assert zp._actor_names("[]") == []


def test_performers_from_title_is_conservative():
    assert zp.performers_from_title(
        "Tickle torture with Cathy Crown - Belgium porn star") == [
        "Cathy Crown"]
    assert zp.performers_from_title(
        "Brooke wants Sean to teach her a lesson with his huge cock") == []
    assert zp.performers_from_title(
        "Scene starring Ada Lovelace and Grace Hopper") == [
        "Ada Lovelace", "Grace Hopper"]


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

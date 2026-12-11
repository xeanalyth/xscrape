import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import familystrokes_scraper as fs  # noqa: E402

SCENE_HTML = """
<html><head>
<link rel="canonical" href="https://www.familystrokes.com/movies/test-scene">
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"VideoObject",
 "name":"Testing Limits",
 "description":"<p>Stepbrother and stepsister test their limits.</p>",
 "thumbnailUrl":"https://cdn.example/thumb.jpg",
 "embedUrl":"https://iframe.videodelivery.net/fbe8b73831cb56762e12a4e9fcb012af",
 "uploadDate":"2026-12-12T00:00:00",
 "actor":[{"@type":"Person","name":"Gigi Sweets",
           "url":"https://www.familystrokes.com/models/gigi-sweets"}],
 "genre":["null"]}
</script></head><body>
<ul class="tags meta-tags">
  <li class="tag">null</li>
  <li class="tag">Step Fantasy</li>
</ul>
</body></html>
"""

SEARCH_HTML = """
<div class="rg-cell">
  <a class="vcard" href="/movies/lana-smalls-double-life">
    <div class="vcard-thumb">
      <img src="https://cdn.example/lana.jpg" alt="Lana Smalls Scene">
    </div>
    <div class="vcard-info">
      <div class="vcard-title">Lana Smalls Scene</div>
      <div class="vcard-meta">
        <span class="vcard-series">Family Strokes</span>
        <span class="vcard-sep"></span>
        <span class="vcard-views">Lana Smalls, Lexi Luna</span>
      </div>
    </div>
  </a>
</div>
<div class="rg-cell">
  <a class="vcard" href="/movies/lana-smalls-double-life">
    <div class="vcard-title">Duplicate</div>
  </a>
</div>
"""

PERFORMER_HTML = """
<html><head>
<link rel="canonical" href="https://www.familystrokes.com/models/lana-smalls">
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"ProfilePage",
 "mainEntity":{"@type":"Person","name":"Lana Smalls",
 "url":"https://www.familystrokes.com/models/lana-smalls",
 "image":"https://cdn.example/lana-profile.jpg",
 "description":"Lana Smalls"}}
</script></head><body></body></html>
"""


def test_parse_scene():
    scene = fs.parse_scene(
        SCENE_HTML, "https://www.familystrokes.com/movies/test-scene")
    assert scene["title"] == "Testing Limits"
    assert scene["code"] == "test-scene"
    assert scene["date"] == "2026-12-12"
    assert scene["image"] == "https://cdn.example/thumb.jpg"
    assert scene["studio"] == {"name": "Family Strokes"}
    assert scene["performers"] == [{
        "name": "Gigi Sweets",
        "url": "https://www.familystrokes.com/models/gigi-sweets",
    }]
    assert scene["tags"] == [{"name": "Step Fantasy"}]
    assert scene["details"] == "Stepbrother and stepsister test their limits."


def test_parse_scene_list():
    scenes = fs.parse_scene_list(SEARCH_HTML)
    assert scenes == [{
        "title": "Lana Smalls Scene",
        "url": "https://www.familystrokes.com/movies/lana-smalls-double-life",
        "image": "https://cdn.example/lana.jpg",
        "studio": {"name": "Family Strokes"},
        "performers": [{"name": "Lana Smalls"}, {"name": "Lexi Luna"}],
    }]


def test_parse_performer():
    performer = fs.parse_performer(
        PERFORMER_HTML, "https://www.familystrokes.com/models/lana-smalls")
    assert performer == {
        "name": "Lana Smalls",
        "url": "https://www.familystrokes.com/models/lana-smalls",
        "image": "https://cdn.example/lana-profile.jpg",
    }


def test_clean_title_strips_site_and_resolution():
    assert fs.clean_title(
        "FamilyStrokes - Testing Limits - 1080p.mp4"
    ) == "Testing Limits"
    assert fs.clean_title(
        "Testing Limits | FamilyStrokes.com Porn Video"
    ) == "Testing Limits"


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "fetishshrine_scraper.py"
SPEC = importlib.util.spec_from_file_location("fetishshrine_scraper", SCRAPER)
fs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fs)

SCENE_URL = (
    "https://www.fetishshrine.com/videos/4912805/"
    "watch-as-busty-housewife-gets-banged-while-husband-watches-in-awe/"
)
PERFORMER_URL = "https://www.fetishshrine.com/pornstars/zoey-uso/"

SCENE_HTML = """
<html><head>
<meta property="og:url" content="https://www.fetishshrine.com/videos/4912805/slug/?utm_source=pbw">
<meta property="og:title" content="Watch as busty housewife gets banged while husband watches in awe">
<meta property="og:description" content="Husband watching his busty wife get fucked">
<script type="application/ld+json">
{"@type": "VideoObject",
 "name": "Watch as busty housewife gets banged while husband watches in awe",
 "description": "Husband watching his busty wife get fucked",
 "thumbnailUrl": "https://cdn.example/preview.jpg",
 "uploadDate": "2025-11-18T06:36:04Z",
 "duration": "PT0H38M07S"}
</script></head><body>
<script>
var flashvars = {
  video_id: '4912805',
  video_title: 'Watch as busty housewife gets banged while husband watches in awe',
  video_categories: 'Blowjob, Cumshot, Milf',
  video_tags: 'milf, wife, housewife, big tits, facial',
  video_models: 'Zoey Uso',
  video_url: 'https://www.fetishshrine.com/get_file/3/hash/4912000/4912805/4912805.mp4/?v-acctoken=abc',
  video_url_hd: '1',
  preview_url: 'https://cdn.example/preview.jpg'
};
</script>
</body></html>
"""

PERFORMER_HTML = """
<html><head>
<meta property="og:url" content="https://www.fetishshrine.com/pornstars/zoey-uso/">
<title>Most Recent Zoey Uso Porn Videos</title>
</head><body>
<h2>PornStar Zoey Uso </h2>
<div class="block-model">
  <div class="avatar">
    <img src="https://cdn.example/zoey.jpg" alt="Zoey Uso">
  </div>
</div>
</body></html>
"""


def test_video_url_normalisation():
    assert fs.video_id_from(SCENE_URL) == 4912805
    assert fs.video_url_from("4912805") == (
        "https://www.fetishshrine.com/embed/4912805")
    assert fs.video_url_from(SCENE_URL) == (
        "https://www.fetishshrine.com/videos/4912805/"
        "watch-as-busty-housewife-gets-banged-while-husband-watches-in-awe/")


def test_parse_scene_without_thumbnail():
    html = SCENE_HTML.replace(
        '"thumbnailUrl": "https://cdn.example/preview.jpg",', "")
    scene = fs.parse_scene(html, SCENE_URL)
    assert scene["title"]
    assert isinstance(scene.get("image") or "", str)


def test_parse_scene():
    scene = fs.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == (
        "Watch as busty housewife gets banged while husband watches in awe")
    assert scene["details"] == "Husband watching his busty wife get fucked"
    assert scene["date"] == "2025-11-18"
    assert scene["duration"] == 2287
    assert scene["image"] == "https://cdn.example/preview.jpg"
    assert scene["url"] == (
        "https://www.fetishshrine.com/videos/4912805/slug/")
    assert scene["performers"] == [{"name": "Zoey Uso"}]
    assert [tag["name"] for tag in scene["tags"]] == [
        "Blowjob", "Cumshot", "Milf", "wife", "housewife", "big tits",
        "facial"]


def test_parse_performer():
    performer = fs.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer == {
        "name": "Zoey Uso",
        "url": PERFORMER_URL,
        "image": "https://cdn.example/zoey.jpg",
    }


def test_performer_url_from():
    assert fs.performer_url_from("Zoey Uso") == PERFORMER_URL
    assert fs.performer_url_from("/pornstars/zoey-uso/") == PERFORMER_URL
    assert fs.performer_url_from(PERFORMER_URL) == PERFORMER_URL


def test_scene_by_url_uses_input_url(monkeypatch):
    requested = []

    def fake_http_text(url, **kwargs):
        requested.append(url)
        return SCENE_HTML

    monkeypatch.setattr(fs, "http_text", fake_http_text)
    scene = fs.stash_action("sceneByURL", {"url": SCENE_URL})
    assert scene["title"].startswith("Watch as busty")
    assert requested == [SCENE_URL]


def test_stash_protocol_error_returns_empty(monkeypatch, capsys):
    def fail(url):
        raise fs.ScraperError("no page")

    monkeypatch.setattr(fs, "fetch_scene", fail)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))

    assert fs.main(["--stash", "sceneByURL"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {}
    assert "no page" in captured.err


def test_manifest_content_hash_matches_files():
    import hashlib
    import re

    root = Path(__file__).parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["fetishshrine.yml", "fetishshrine_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((root / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

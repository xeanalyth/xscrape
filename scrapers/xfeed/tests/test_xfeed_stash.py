import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "xfeed_scraper.py"
SPEC = importlib.util.spec_from_file_location("xfeed_scraper", SCRAPER)
xf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(xf)

VIDEO_URL = "https://xfeed.com/video/Sauna-prg-4P-foursome-XQAc"

SCENE_HTML = """
<html><head>
<meta property="og:url" content="https://xfeed.com/video/Sauna-prg-4P-foursome-XQAc">
<meta property="og:title" content="Sauna prg 4P foursome">
<meta property="og:image" content="https://cdn.example/poster.jpg">
<script>
window.EMBED_URL = "https://cdn.example/main.m3u8"
window.EMBED_ADDED = parseInt("1769960050")
window.EMBED_DURATION = parseInt("2773")
window.VIDEO_ID = 618323
window.EMBED_TITLES = ["Sauna prg 4P foursome", "", "", ""]
window.VIDEO_INFO = {embed_url: "https://cdn.example/main.m3u8",
 duration: parseInt("2773"), video_id: 618323, title: "Sauna prg 4P foursome",
 description: "A sauna foursome", tags: ["amateur blowjob", "cumshot", "sauna"],
 d_url: "https://cdn.example/video.mp4"}
window.USER_INFO = {nickname: "henrylaforge90"}
</script></head><body></body></html>
"""

SEARCH_HTML = (
    'window.VIDEOS_JSON = {"checksum":0,"videos":[{"t":"Sauna prg 4P foursome",'
    '"u":"https://xfeed.com/video/Sauna-prg-4P-foursome-XQAc","d":2773,'
    '"add":1769960050,"upu":"//cdn.example/thumb.jpg","id":618323}]}\n'
)


def test_video_url_from():
    assert xf.video_url_from(VIDEO_URL) == VIDEO_URL
    assert xf.video_url_from("/video/Sauna-prg-4P-foursome-XQAc") == VIDEO_URL
    assert xf.video_url_from("Sauna-prg-4P-foursome-XQAc") == VIDEO_URL


def test_parse_scene():
    scene = xf.parse_scene(SCENE_HTML, VIDEO_URL)

    assert scene["title"] == "Sauna prg 4P foursome"
    assert scene["details"] == "A sauna foursome"
    assert scene["duration"] == 2773
    assert scene["date"] == "2026-02-01"
    assert scene["image"] == "https://cdn.example/poster.jpg"
    assert scene["url"] == VIDEO_URL
    assert [tag["name"] for tag in scene["tags"]] == [
        "amateur blowjob", "cumshot", "sauna"]


def test_parse_scene_list():
    scenes = xf.parse_scene_list(SEARCH_HTML)

    assert scenes == [{
        "title": "Sauna prg 4P foursome",
        "url": VIDEO_URL,
        "image": "https://cdn.example/thumb.jpg",
        "date": "2026-02-01",
        "duration": 2773,
    }]


def test_scene_by_url(monkeypatch):
    monkeypatch.setattr(xf, "http_text", lambda url, **k: SCENE_HTML)
    scene = xf.stash_action("sceneByURL", {"url": VIDEO_URL})
    assert scene["title"] == "Sauna prg 4P foursome"


def test_stash_protocol_error_returns_empty(monkeypatch, capsys):
    def fail(url):
        raise xf.ScraperError("no page")

    monkeypatch.setattr(xf, "fetch_scene", fail)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"url": VIDEO_URL})))

    assert xf.main(["--stash", "sceneByURL"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {}
    assert "no page" in captured.err


def test_manifest_content_hash_matches_files():
    import hashlib
    import re

    root = Path(__file__).parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["xfeed.yml", "xfeed_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((root / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

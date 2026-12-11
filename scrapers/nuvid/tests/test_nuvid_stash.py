import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import nuvid_scraper as nv  # noqa: E402

SCENE_HTML = """
<html><head>
<link rel="canonical" href="https://www.nuvid.com/video/6513023/italian-babe">
</head><body>
<div class="discription">italian babe</div>
<div class="add-info clearfix">
  <div class="add-by"><i></i> Added by
    <a href="/user/punkyvegan/videos/public" rel="nofollow">punkyvegan</a>
    1900 days
  </div>
  <div class="runtime"><i></i><span class="valign">
    <span>Runtime:</span> 05:21</span></div>
</div>
<div class="tags-box">
  <div class="video-cat">
    <span>Categories:</span>
    <a title="Amateur" href="https://www.nuvid.com/amateur-porn">Amateur</a>
    <a title="Italian" href="https://www.nuvid.com/italian-porn">Italian</a>
  </div>
  <div class="clear"></div>
</div>
<a href="/pornstar/69/lisa-ann">Lisa Ann</a>
</body></html>
"""

CONFIG = {
    "title": "italian babe",
    "poster": "https://g2.nvdst.com/preview/15.jpg",
    "duration": 321,
    "files": {"lq": "https://cdn.example/lq.mp4", "hq": None},
}

SEARCH_HTML = """
<div id="search_results">
  <div class="box-tumb related_vid">
    <a href="/video/5283136/hot-lesbian-compilation"
       title="Hot lesbian compilation" class="th video-thumb vid_link">
      <span class="container_image">
        <img src="https://g1.nvdst.com/240_147/17.jpg" alt="Hot lesbian compilation">
        <i class="time">12:30</i>
      </span>
    </a>
  </div>
  <div class="box-tumb related_vid">
    <a href="/video/5283135/super-hot-lesbian"
       title="Super hot lesbian" class="th video-thumb vid_link">
      <span class="container_image">
        <img src="https://g2.nvdst.com/240_147/17.jpg" alt="Super hot lesbian">
        <i class="time">12:36</i>
      </span>
    </a>
  </div>
</div>
"""

PERFORMER_HTML = """
<html><head>
<link rel="canonical" href="https://www.nuvid.com/pornstar/69/lisa-ann">
</head><body>
<h1 class="title2 rfix">Lisa Ann: Porn Star Videos</h1>
</body></html>
"""


def test_parse_scene():
    scene = nv.parse_scene(
        SCENE_HTML, CONFIG,
        "https://www.nuvid.com/video/6513023/italian-babe")
    assert scene["title"] == "italian babe"
    assert scene["code"] == "6513023"
    assert scene["duration"] == 321
    assert scene["image"] == "https://g2.nvdst.com/preview/15.jpg"
    assert scene["studio"] == {"name": "punkyvegan"}
    assert scene["performers"] == [{
        "name": "Lisa Ann",
        "url": "https://www.nuvid.com/pornstar/69/lisa-ann",
    }]
    assert scene["tags"] == [{"name": "Amateur"}, {"name": "Italian"}]
    assert "details" not in scene


def test_parse_scene_list():
    scenes = nv.parse_scene_list(SEARCH_HTML)
    assert scenes[0]["url"] == (
        "https://www.nuvid.com/video/5283136/hot-lesbian-compilation")
    assert scenes[0]["duration"] == 750
    assert scenes[1]["duration"] == 756


def test_parse_performer():
    performer = nv.parse_performer(
        PERFORMER_HTML, "https://www.nuvid.com/pornstar/69/lisa-ann")
    assert performer == {
        "name": "Lisa Ann",
        "url": "https://www.nuvid.com/pornstar/69/lisa-ann",
    }


def test_clean_title_strips_site_and_resolution():
    assert nv.clean_title("Italian Babe - Nuvid.com - 1080p.mp4") == (
        "Italian Babe")


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

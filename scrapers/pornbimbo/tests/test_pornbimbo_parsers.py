import datetime as dt
import importlib.util
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE.parent / "_xscrape_kvs" / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("pornbimbo_kvs", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

SCENE_URL = (
    "https://pornbimbo.com/video/6112/"
    "cumeatingcuckolds-edyn-blair-hardcore"
)
SCENE_WITH_CAST_URL = (
    "https://pornbimbo.com/video/29707/hecilior-record-from-live-stream"
)
MODEL_URL = "https://pornbimbo.com/models/hecilior/"

SCENE_HTML = """
<html><head>
<title>CumEatingCuckolds - Edyn Blair Hardcore</title>
<meta property="og:title" content="CumEatingCuckolds - Edyn Blair Hardcore">
<meta property="og:description"
      content="This excellent video clip showcases Edyn getting hot and heavy.">
<link rel="canonical" href="https://pornbimbo.com/video/6112/cumeatingcuckolds-edyn-blair-hardcore">
</head><body>
<div class="headline"><h1>CumEatingCuckolds - Edyn Blair Hardcore</h1></div>
<div class="info">
  <div class="item">
    <span>Duration: <em>37:20</em></span>
    <span>Views: <em>23 151</em></span>
    <span>Submitted: <em>8 years ago</em></span>
  </div>
  <div class="item">Categories:
    <a href="https://pornbimbo.com/categories/cuckold/">Cuckold</a>
    <a href="https://pornbimbo.com/categories/femdom/">Femdom</a>
  </div>
  <div class="item">Tags:
    <a href="https://pornbimbo.com/tags/cumeatingcuckolds/">CumEatingCuckolds</a>
    <a href="https://pornbimbo.com/tags/edyn-blair/">Edyn Blair</a>
  </div>
</div>
<script>
var flashvars = {
  video_id: '6112',
  video_title: 'CumEatingCuckolds - Edyn Blair Hardcore',
  video_categories: 'Cuckold, Femdom, Sissy Porn',
  video_tags: 'CumEatingCuckolds, Edyn Blair, FEMDOM',
  video_models: '',
  preview_url: 'https://www.pornbimbo.com/contents/videos_screenshots/6000/6112/preview.jpg',
  video_url: 'https://pornbimbo.com/get_file/1/hash/6000/6112/6112.mp4/',
  video_url_text: '480p',
  postfix: '.mp4'
};
</script>
</body></html>
"""

SCENE_WITH_CAST_HTML = """
<html><head>
<meta property="og:description" content="Free Kinky Fetish Porn Videos">
</head><body>
<div class="info">
  <div class="item">
    <span>Duration: <em>25:17</em></span>
    <span>Submitted: <em>5 years ago</em></span>
  </div>
  <div class="item">Categories:
    <a href="https://pornbimbo.com/categories/fetish/">Fetish</a>
    <a href="https://pornbimbo.com/categories/manyvids/">ManyVids</a>
  </div>
  <div class="item">Pornstars:
    <a href="https://pornbimbo.com/models/hecilior/">Hecilior</a>
  </div>
</div>
<script>
var flashvars = {
  video_id: '29707',
  video_title: 'Hecilior - Record From Live Stream',
  video_categories: 'Fetish, ManyVids',
  video_tags: '',
  video_models: 'Hecilior',
  preview_url: 'https://www.pornbimbo.com/contents/videos_screenshots/29000/29707/preview.jpg',
  video_url: 'https://pornbimbo.com/get_file/1/hash/29000/29707/29707.mp4/',
  postfix: '.mp4'
};
</script>
</body></html>
"""

MODEL_HTML = """
<html><head>
<title>Watch Hecilior's Porn Videos for free!</title>
<link rel="canonical" href="https://pornbimbo.com/models/hecilior/">
</head><body>
<div class="sidebar"><div class="headline">
  <h2><a href="https://pornbimbo.com/models/">Top Pornstars</a></h2>
</div></div>
<div class="main-container">
  <div class="headline"><h2>Hecilior</h2></div>
  <div class="img">
    <img class="thumb" src="https://pornbimbo.com/contents/models/208/s2_Hecilior2.jpg" alt="Hecilior">
    <ul class="model-list">
      <li>Country: <span>N/A</span></li>
      <li>City: <span>N/A</span></li>
      <li>Age: <span>0</span></li>
      <li>Height: <span>N/A</span></li>
      <li>Weight: <span>N/A</span></li>
    </ul>
    <div class="desc" title="Hi there">Hi there, I am a cam model.</div>
  </div>
</div>
</body></html>
"""

SEARCH_HTML = """
<div class="list-videos"><div class="margin-fix">
<div class="item  ">
  <a href="https://pornbimbo.com/video/5317/edyn-blair-restrained-ass-smother-and-pussy-worship" title="Edyn Blair - Restrained Ass Smother">
    <div class="img">
      <img class="thumb lazy-load"
           data-original="https://www.pornbimbo.com/contents/videos_screenshots/5000/5317/180x135/1.jpg"
           alt="Edyn Blair - Restrained Ass Smother">
    </div>
    <strong class="title">Edyn Blair - Restrained Ass Smother</strong>
    <div class="wrap"><div class="duration">10:26</div></div>
  </a>
</div>
<div class="item  ">
  <a href="https://pornbimbo.com/video/6112/cumeatingcuckolds-edyn-blair-hardcore" title="CumEatingCuckolds - Edyn Blair Hardcore">
    <strong class="title">CumEatingCuckolds - Edyn Blair Hardcore</strong>
    <div class="wrap"><div class="duration">37:20</div></div>
  </a>
</div>
</div></div>
"""

MODELS_INDEX_HTML = """
<div class="list-models"><div class="margin-fix">
<a class="item" href="https://pornbimbo.com/models/hecilior/" title="Hecilior">
  <div class="img"><img class="thumb" src="https://pornbimbo.com/contents/models/208/s1_Hecilior1.jpg" alt="Hecilior"></div>
  <strong class="title">Hecilior</strong>
</a>
<a class="item" href="https://pornbimbo.com/models/amouranth/" title="Amouranth">
  <div class="img"><img class="thumb" src="https://pornbimbo.com/contents/models/1/s1_Amouranth1.jpg" alt="Amouranth"></div>
  <strong class="title">Amouranth</strong>
</a>
</div></div>
"""


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setattr(
        kvs, "_now",
        lambda: dt.datetime(2026, 12, 14, 3, 0, tzinfo=dt.timezone.utc))


def test_site_detection():
    assert kvs.site_from_url(SCENE_URL) == "pornbimbo"
    assert kvs.site_from_url(MODEL_URL) == "pornbimbo"
    assert kvs.is_scene_url("pornbimbo", SCENE_URL)
    assert kvs.is_scene_url(
        "pornbimbo", "https://pornbimbo.com/embed/6112")
    assert kvs.is_model_url("pornbimbo", MODEL_URL)


def test_parse_scene():
    scene = kvs.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == "CumEatingCuckolds - Edyn Blair Hardcore"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2018-12-16"
    assert scene["duration"] == 2240
    assert scene["image"] == (
        "https://www.pornbimbo.com/contents/videos_screenshots/"
        "6000/6112/preview.jpg")
    assert scene["details"].startswith("This excellent video clip")
    assert "performers" not in scene
    assert [tag["name"] for tag in scene["tags"]] == [
        "Cuckold", "Femdom", "Sissy Porn", "CumEatingCuckolds", "Edyn Blair"]


def test_parse_scene_with_cast():
    scene = kvs.parse_scene(SCENE_WITH_CAST_HTML, SCENE_WITH_CAST_URL)

    assert scene["title"] == "Hecilior - Record From Live Stream"
    assert scene["duration"] == 1517
    assert scene["performers"] == [
        {"name": "Hecilior", "url": MODEL_URL}]


def test_parse_search_results():
    scenes = kvs.parse_scene_list(SEARCH_HTML, "pornbimbo", limit=5)

    assert [scene["title"] for scene in scenes] == [
        "Edyn Blair - Restrained Ass Smother",
        "CumEatingCuckolds - Edyn Blair Hardcore",
    ]
    assert scenes[0]["duration"] == 626
    assert scenes[1]["duration"] == 2240
    assert scenes[0]["image"].endswith("/5000/5317/180x135/1.jpg")


def test_parse_performer():
    performer = kvs.parse_performer(MODEL_HTML, MODEL_URL)

    assert performer["name"] == "Hecilior"
    assert performer["url"] == MODEL_URL
    assert performer["image"].endswith("/208/s2_Hecilior2.jpg")
    assert performer["details"] == "Hi there, I am a cam model."
    assert "country" not in performer
    assert "height" not in performer


def test_parse_model_index():
    entries = kvs._parse_model_index(MODELS_INDEX_HTML, "pornbimbo")

    assert entries == [
        {"name": "Hecilior", "url": MODEL_URL},
        {"name": "Amouranth",
         "url": "https://pornbimbo.com/models/amouranth/"},
    ]


def test_ytdlp_extractor():
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        PACKAGE.parent / "_xscrape_kvs" / "yt_dlp_plugins" / "extractor"
        / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("pornbimbo_kvs_ytdlp", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    assert plugin.PornBimboIE.suitable(SCENE_URL)
    ie = plugin.PornBimboIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: SCENE_HTML

    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "6112"
    assert info["duration"] == 2240
    assert info["title"] == "CumEatingCuckolds - Edyn Blair Hardcore"
    assert {fmt["format_id"] for fmt in info["formats"]} == {"480p"}
    assert all(
        fmt["http_headers"]["Referer"] == SCENE_URL
        for fmt in info["formats"])

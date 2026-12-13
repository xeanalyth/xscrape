import importlib.util
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_new_sites", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

ANALDIN_SCENE = (
    "https://www.analdin.xxx/videos/508564/"
    "remy-lacroix-rough-gangbang-porn-video/"
)
ANALDIN_MODEL = "https://www.analdin.xxx/models/remy-lacroix/"
XGROOVY_SCENE = (
    "https://xgroovy.com/videos/775767/"
    "curly-ginger-got-pounded-rough-before-him-cumming-into-her-mouth/"
)
XGROOVY_MODEL = "https://xgroovy.com/pornstars/dolly-sky/"

ANALDIN_SCENE_HTML = """
<html><head><title>Remy Lacroix rough gangbang porn video / Analdin.com</title>
<meta property="og:description" content="A rough gangbang scene." /></head>
<body>
<link rel="canonical" href="%s" />
<li class="hp-duration">62min 45sec</li>
<div class="item">
  <span class="hp-info-item-label">Models:</span>
  <div style="overflow: hidden;">
    <a href="https://www.analdin.xxx/models/remy-lacroix/">Remy Lacroix</a>
  </div>
</div>
<script>
var flashvars = {
  video_id: '508564',
  video_title: 'Remy Lacroix rough gangbang porn video',
  video_models: 'Remy Lacroix',
  video_categories: 'BDSM, Gangbang',
  video_tags: 'bondage, gangbang',
  preview_url: 'https://i.analdin.com/contents/videos_screenshots/508000/508564/preview.jpg',
  video_url: 'https://www.analdin.xxx/get_file/6/hash/508000/508564/508564.mp4/',
  postfix: '.mp4'
};
</script>
</body></html>
""" % ANALDIN_SCENE

XGROOVY_SCENE_HTML = """
<html><head><title>Curly ginger got pounded rough</title>
<meta property="og:title" content="Curly ginger got pounded rough, before him cumming into her mouth" />
<meta property="og:description" content="Pretty ginger girl gets pounded hard." />
<meta property="og:image" content="https://i.xgroovy.com/preview.jpg" />
</head><body>
<div class="page-title"><h1>Curly ginger got pounded rough</h1></div>
<div class="meta-data js-dyn-sort">
  <ul><li><a href="https://xgroovy.com/tags/petite/">petite</a></li>
  <li><a href="https://xgroovy.com/tags/rough-sex/">rough-sex</a></li></ul>
</div>
<video id="main_video"><source id="video_source_4"
  src="https://xgroovy.com/get_file/1/hash/775000/775767/775767_1080p.mp4/?br=2009"
  type="video/mp4" title="1080p"></video>
<script type="application/ld+json">
{"@context":"http://schema.org/","@type":"VideoObject",
 "name":"Curly ginger got pounded rough, before him cumming into her mouth",
 "description":"Pretty ginger girl gets pounded hard.",
 "duration":"PT00H11M17S","uploadDate":"2026-08-31T18:00:28+00:00",
 "thumbnailUrl":"https://i.xgroovy.com/preview.jpg"}
</script>
</body></html>
"""

ANALDIN_MODEL_HTML = """
<html><head><title>Remy Lacroix's - 68 Movies / Analdin.com</title></head>
<body><div class="block-model"><div class="block-model-inner">
<div class="model-image-holder">
  <div class="img"><img class="thumb" src="https://i.analdin.com/models/191/s2_b.jpg" /></div>
  <div class="wrap no-padding no-margin"></div>
</div>
<div class="bm-right">
  <div class="headline"><h2>Remy Lacroix</h2></div>
  <div class="desc"><strong>Alias:</strong> <span>Remi La Croix</span></div>
  <ul class="model-list">
    <li><span>Country: </span>United States</li>
    <li><span>Height: </span>157 cm</li>
    <li><span>Eye Color: </span>Brown</li>
  </ul>
</div></div></div></body></html>
"""

XGROOVY_MODEL_HTML = """
<html><head><title>HD Sex Movies with  Dolly Sky</title></head><body>
<div class="block-model">
  <div class="img img2"><img class="thumb" src="https://xgroovy.com/contents/models/10705/dolly_sky_2.jpg" /></div>
  <div class="block-inner">
    <h2 class="object-title">Dolly Sky</h2>
    <div class="model-desc"></div>
  </div>
</div></body></html>
"""

SCENE_LIST_HTML = """
<div class="list-videos"><div class="margin-fix">
<div class="item   " data-video-id="365151">
  <a href="https://example.test/videos/365151/some-title/" class="popito">
    <div class="img"><img src="https://i.example.test/365151.jpg" alt="Some Title" /></div>
    <strong class="title">Some Title</strong>
    <div class="wrap"><div class="duration">9 min</div></div>
  </a>
</div>
<div class="item   " data-video-id="365152">
  <a href="https://example.test/videos/365152/another-title/" class="popito">
    <div class="img"><img data-original="https://i.example.test/365152.jpg" alt="Another Title" /></div>
    <strong class="title">Another Title</strong>
    <div class="wrap"><div class="duration">1:02:03</div></div>
  </a>
</div>
</div></div>
"""


def test_sites_registered():
    assert kvs.SITES["analdin"]["base"] == "https://www.analdin.xxx"
    assert kvs.SITES["xgroovy"]["base"] == "https://xgroovy.com"
    assert kvs.site_from_url(ANALDIN_SCENE) == "analdin"
    assert kvs.site_from_url(XGROOVY_SCENE) == "xgroovy"


def test_parse_analdin_scene():
    scene = kvs.parse_scene(ANALDIN_SCENE_HTML, ANALDIN_SCENE, "analdin")
    assert scene["title"] == "Remy Lacroix rough gangbang porn video"
    assert scene["duration"] == 3765
    assert scene["performers"] == [
        {"name": "Remy Lacroix", "url": ANALDIN_MODEL}]
    assert {tag["name"] for tag in scene["tags"]} == {
        "BDSM", "Gangbang", "bondage"}


def test_parse_xgroovy_scene():
    scene = kvs.parse_scene(XGROOVY_SCENE_HTML, XGROOVY_SCENE, "xgroovy")
    assert scene["title"] == (
        "Curly ginger got pounded rough, before him cumming into her mouth")
    assert scene["duration"] == 677
    assert scene["date"] == "2026-08-31"
    assert {tag["name"] for tag in scene["tags"]} == {"petite", "rough-sex"}
    assert "performers" not in scene


def test_parse_analdin_performer():
    performer = kvs.parse_performer(
        ANALDIN_MODEL_HTML, ANALDIN_MODEL, "analdin")
    assert performer["name"] == "Remy Lacroix"
    assert performer["aliases"] == "Remi La Croix"
    assert performer["country"] == "US"
    assert performer["height"] == "157"
    assert performer["image"].endswith("/191/s2_b.jpg")


def test_parse_analdin_performer_without_bm_right_wrapper():
    page = ANALDIN_MODEL_HTML.replace(
        '<div class="bm-right">\n  <div class="headline">',
        '<div class="content">\n  <div class="headline">').replace(
        "</div>\n</div></div>", "</div></div>")
    assert 'class="bm-right"' not in page
    performer = kvs.parse_performer(page, ANALDIN_MODEL, "analdin")
    assert performer["name"] == "Remy Lacroix"


def test_parse_xgroovy_performer():
    performer = kvs.parse_performer(
        XGROOVY_MODEL_HTML, XGROOVY_MODEL, "xgroovy")
    assert performer["name"] == "Dolly Sky"
    assert performer["image"].endswith("/10705/dolly_sky_2.jpg")


@pytest.mark.parametrize("site", ["analdin", "xgroovy"])
def test_parse_card_list(site):
    scenes = kvs.parse_scene_list(SCENE_LIST_HTML, site, limit=10)
    assert [scene["title"] for scene in scenes] == ["Some Title", "Another Title"]
    assert scenes[0]["duration"] == 540
    assert scenes[1]["duration"] == 3723


def test_iso_duration_parser():
    assert kvs._parse_duration("PT00H11M17S") == 677
    assert kvs._parse_duration("PT1H06M17S") == 3977
    assert kvs._parse_duration("P1DT2H3M4S") == 93784


yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = PACKAGE / "yt_dlp_plugins" / "extractor" / "kvs.py"
PLUGIN_SPEC = importlib.util.spec_from_file_location("kvs_new_ytdlp", PLUGIN)
plugin = importlib.util.module_from_spec(PLUGIN_SPEC)
PLUGIN_SPEC.loader.exec_module(plugin)


def test_ytdlp_valid_urls():
    assert plugin.AnaldinIE.suitable(ANALDIN_SCENE)
    assert plugin.XGroovyIE.suitable(XGROOVY_SCENE)


def test_xgroovy_extract(monkeypatch):
    ie = plugin.XGroovyIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: XGROOVY_SCENE_HTML)
    info = ie._real_extract(XGROOVY_SCENE)
    assert info["id"] == "775767"
    assert info["duration"] == 677
    assert info["upload_date"] == "20260831"
    assert info["formats"][0]["url"].endswith("775767_1080p.mp4/?br=2009")
    assert {tag for tag in info["tags"]} == {"petite", "rough-sex"}


def test_analdin_extract(monkeypatch):
    ie = plugin.AnaldinIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: ANALDIN_SCENE_HTML)
    info = ie._real_extract(ANALDIN_SCENE)
    assert info["id"] == "508564"
    assert info["duration"] == 3765
    assert info["cast"] == ["Remy Lacroix"]

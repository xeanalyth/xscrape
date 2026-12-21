import importlib.util
import re
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_gay0day", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

SCENE_URL = (
    "https://gay0day.com/videos/257350/"
    "inexperienced-teens-bisexual-threesome-way-mmf/"
)
MODEL_URL = "https://gay0day.com/models/andrei-karenin/"

SCENE_HTML = """
<html><head>
<title>Inexperienced teens bisexual threesome way mmf</title>
<link href="https://gay0day.com/videos/257350/inexperienced-teens-bisexual-threesome-way-mmf/" rel="canonical">
<meta property="og:title" content="inexperienced teens bisexual threesome way mmf">
<meta property="og:description" content="Watch inexperienced teens bisexual threesome way mmf gay porn video hd as completely free. Gay xxx inexperienced teens bisexual threesome way mmf video">
<meta property="og:image" content="https://gay0day.com/contents/videos_screenshots/257000/257350/preview.jpg">
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "VideoObject",
  "name": "inexperienced teens bisexual threesome way mmf",
  "description": "Watch inexperienced teens bisexual threesome way mmf gay porn video hd as completely free. Gay xxx inexperienced teens bisexual threesome way mmf video",
  "thumbnailUrl": "https://gay0day.com/contents/videos_screenshots/257000/257350/preview.jpg",
  "uploadDate": "2022-06-23T01:38:59+00:00",
  "duration": "PT9M00S",
  "contentUrl": "https://video.example.invalid/gay0day/257000/257350/257350_720p.mp4",
  "author": {"@type": "Organization", "name": "Gay0Day", "url": "https://gay0day.com/"}
}
</script>
</head><body>
<div class="player"><video id="video-id-kvs">
  <source src="https://gay0day.com/get_file/3/hash/257000/257350/257350_720p.mp4/" type="video/mp4" />
</video></div>
<div id="tab_video_info">
  <div class="item">
    Categories:
    <a href="https://gay0day.com/categories/teen/">Teen</a>
    <a href="https://gay0day.com/categories/threesome/">Threesome</a>
  </div>
  <div class="item">
    Tags:
    <a href="https://gay0day.com/tags/young/" title="young">young</a>
    <a href="https://gay0day.com/tags/threesome/" title="threesome">threesome</a>
    <a href="https://gay0day.com/tags/teens/" title="teens">teens</a>
    <a href="https://gay0day.com/tags/bisexual/" title="bisexual">bisexual</a>
  </div>
</div>
</body></html>
"""

SEARCH_HTML = """
<div class="list-videos"><div class="margin-fix">
<div class="item">
  <a href="https://gay0day.com/videos/257350/inexperienced-teens-bisexual-threesome-way-mmf/" title="Inexperienced teens bisexual threesome way mmf">
    <div class="img">
      <img class="thumb" src="https://gay0day.com/contents/videos_screenshots/257000/257350/385x217/1.jpg" alt="Inexperienced teens bisexual threesome way mmf">
      <span class="is-hd">9:00</span>
    </div>
    <strong class="title">Inexperienced teens bisexual threesome way mmf</strong>
  </a>
</div>
<div class="item">
  <a href="https://gay0day.com/videos/5674/naughty-bisexual-threesome/" title="Naughty bisexual threesome">
    <div class="img">
      <img class="thumb" src="https://gay0day.com/contents/videos_screenshots/5000/5674/385x217/1.jpg" alt="Naughty bisexual threesome">
      <span class="is-hd">12:34</span>
    </div>
    <strong class="title">Naughty bisexual threesome</strong>
  </a>
</div>
</div></div>
"""

MODEL_HTML = """
<html><head>
<title>Andrei Karenin's Gay porn model</title>
<link href="https://gay0day.com/models/andrei-karenin/" rel="canonical">
</head><body>
<div class="headline"><h2>Gay actors Andrei Karenin</h2></div>
<div class="block-model">
  <div class="img"><img class="thumb" src="https://gay0day.com/contents/models/1072/s1_Andrei Karenin.jpg" alt="Andrei Karenin"></div>
  <ul class="model-list">
    <li>Country: <span>United States</span></li>
    <li>Age: <span>32</span></li>
    <li>Height: <span>180 cm</span></li>
    <li>Weight: <span>75 kg</span></li>
  </ul>
  <div class="desc" title="">Andrei Karenin - gay porn star/porn actor.</div>
</div>
</body></html>
"""

MODELS_HTML = """
<div class="list-models"><div class="margin-fix">
<a class="item" href="https://gay0day.com/models/andrei-karenin/" title="Andrei Karenin">
  <div class="img"><img class="thumb" src="https://gay0day.com/contents/models/1072/s1_Andrei Karenin.jpg" alt="Andrei Karenin"></div>
  <strong class="title">Andrei Karenin</strong>
</a>
<a class="item" href="https://gay0day.com/models/luke-wilder/" title="Luke Wilder">
  <div class="img"><span class="no-thumb">no image</span></div>
  <strong class="title">Luke Wilder</strong>
</a>
</div></div>
"""


def test_site_registration_and_urls():
    assert kvs.SITES["gay0day"]["base"] == "https://gay0day.com"
    for url in (
        SCENE_URL,
        "https://www.gay0day.com/videos/257350/slug/",
    ):
        assert kvs.site_from_url(url) == "gay0day"
        assert kvs.is_scene_url("gay0day", url)
    assert kvs.site_from_url(MODEL_URL) == "gay0day"
    assert kvs.is_model_url("gay0day", MODEL_URL)


def test_parse_scene():
    scene = kvs.parse_scene(SCENE_HTML, SCENE_URL, "gay0day")

    assert scene["title"] == "inexperienced teens bisexual threesome way mmf"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2022-06-23"
    assert scene["duration"] == 540
    assert scene["image"].endswith("/257000/257350/preview.jpg")
    assert [tag["name"] for tag in scene["tags"]] == [
        "Teen", "Threesome", "young", "teens", "bisexual"]
    assert "details" not in scene
    assert "performers" not in scene
    assert "studio" not in scene


def test_parse_search_results():
    scenes = kvs.parse_scene_list(SEARCH_HTML, "gay0day", limit=10)

    assert [scene["title"] for scene in scenes] == [
        "Inexperienced teens bisexual threesome way mmf",
        "Naughty bisexual threesome",
    ]
    assert scenes[0]["url"] == SCENE_URL
    assert scenes[0]["duration"] == 540
    assert scenes[1]["duration"] == 754
    assert scenes[0]["image"].endswith("/257350/385x217/1.jpg")


def test_parse_performer_and_model_index():
    performer = kvs.parse_performer(MODEL_HTML, MODEL_URL, "gay0day")

    assert performer["name"] == "Andrei Karenin"
    assert performer["url"] == MODEL_URL
    assert performer["image"].endswith("/1072/s1_Andrei Karenin.jpg")
    assert performer["country"] == "US"
    assert performer["height"] == "180"
    assert performer["weight"] == "75"
    assert performer["details"] == "Andrei Karenin - gay porn star/porn actor."

    assert kvs._parse_model_index(MODELS_HTML, "gay0day") == [
        {"name": "Andrei Karenin", "url": MODEL_URL},
        {"name": "Luke Wilder",
         "url": "https://gay0day.com/models/luke-wilder/"},
    ]


def test_stash_result_renames_urls():
    scene = kvs._stash_result(kvs.parse_scene(SCENE_HTML, SCENE_URL, "gay0day"))
    assert scene["urls"] == [SCENE_URL]


yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = PACKAGE / "yt_dlp_plugins" / "extractor" / "kvs.py"
PLUGIN_SPEC = importlib.util.spec_from_file_location("kvs_gay0day_yt", PLUGIN)
plugin = importlib.util.module_from_spec(PLUGIN_SPEC)
PLUGIN_SPEC.loader.exec_module(plugin)


def test_ytdlp_valid_urls():
    assert re.match(plugin.Gay0DayIE._VALID_URL, SCENE_URL)
    assert re.match(
        plugin.Gay0DayIE._VALID_URL,
        "https://www.gay0day.com/videos/257350/slug/",
    )


def test_ytdlp_extract(monkeypatch):
    ie = plugin.Gay0DayIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    requested = []

    def fake_download_webpage(page_url, video_id, *args, **kwargs):
        requested.append(page_url)
        return SCENE_HTML

    monkeypatch.setattr(ie, "_download_webpage", fake_download_webpage)
    info = ie._real_extract(SCENE_URL)

    assert requested == [SCENE_URL]
    assert info["id"] == "257350"
    assert info["title"] == "inexperienced teens bisexual threesome way mmf"
    assert info["webpage_url"] == SCENE_URL
    assert info["duration"] == 540
    assert info["upload_date"] == "20220623"
    assert info["thumbnail"].endswith("/257000/257350/preview.jpg")
    assert info["categories"] == ["Teen", "Threesome"]
    assert info["tags"] == ["young", "threesome", "teens", "bisexual"]
    assert "description" not in info
    assert info["formats"][0]["url"] == (
        "https://gay0day.com/get_file/3/hash/257000/257350/257350_720p.mp4/")
    assert info["formats"][0]["ext"] == "mp4"
    assert info["formats"][0]["http_headers"] == {"Referer": SCENE_URL}

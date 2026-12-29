import importlib.util
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_pornoreino", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

SCENE_URL = (
    "https://en.pornoreino.com/videos/example-scene-slug"
)
SCENE_URL_NO_CAST = (
    "https://en.pornoreino.com/videos/"
    "deni-leni-follada-por-dos-chicos-a-la-vez"
)
MODEL_URL = "https://en.pornoreino.com/pornstar/alina-li"
SEARCH_URL = "https://en.pornoreino.com/search-porn/Alina%20Li"

SCENE_HTML = """
<html><head>
<title>Alina Li rides a hard white cock » PornoReino.com</title>
<meta property="video:duration" content="318" />
<meta property="og:description"
  content="Watch Alina Li rides a hard white cock on PornoReino.com &bull; The hottest Asian free porn videos." />
<link rel="canonical" href="https://en.pornoreino.com/videos/example-scene-slug" />
<script type=application/ld+json>{ "@context": "https://schema.org",
"@graph": [ { "@type": "WebPage", "mainEntity": {
  "@type": "VideoObject",
  "name": "Alina Li rides a hard white cock",
  "description": "Boilerplate description",
  "uploadDate": "2017-04-24T05:04:00+02:00",
  "duration": "PT5M18S",
  "author": { "@type": "Organization", "name": "New Sensations",
    "url": "https://en.pornoreino.com/estudio/new-sensations" },
  "actor": [
    { "@type": "Person", "name": "Alina Li",
      "url": "https://en.pornoreino.com/pornstar/alina-li" },
    { "@type": "Person", "name": "Erik Everhard",
      "url": "https://en.pornoreino.com/pornstar/erik-everhard" }
  ]
} } ] }</script>
</head><body>
<div class="description">
  The cute asian teenager Alina Li rides a hard white cock.
</div>
<span class="pornstars ">
  Pornstars:
  <h3>
    <a href="https://en.pornoreino.com/pornstar/alina-li">Alina Li</a>
    <a href="https://en.pornoreino.com/pornstar/erik-everhard">Erik Everhard</a>
  </h3>
</span>
<script>
var flashvars = {
  video_id: '13550',
  video_title: 'Alina Li rides a hard white cock',
  video_categories: 'Asian, Interracial, Small Tits',
  video_tags: 'asian pussy, adolescente, skin',
  preview_url: 'https://images.pornoreino.com/contents/videos_screenshots/13000/13550/preview.jpg',
  video_url: 'function/0/https://en.pornoreino.com/get_file/4/hash/13000/13550/13550/?br=612',
  postfix: '_480p.mp4',
  video_url_text: '480p',
  video_alt_url: 'function/0/https://en.pornoreino.com/get_file/4/hash/13000/13550/13550/',
  video_alt_url_text: '720p'
};
</script>
</body></html>
"""

SCENE_WITHOUT_CAST_HTML = """
<html><head>
<title>Deni Leni fucked by two guys at once » PornoReino.com</title>
<meta property="video:duration" content="570" />
<link rel="canonical"
  href="https://en.pornoreino.com/videos/deni-leni-follada-por-dos-chicos-a-la-vez" />
<script type="application/ld+json">{"@context": "https://schema.org",
 "@type": "VideoObject", "name": "Deni Leni fucked by two guys at once",
 "description": "Watch Deni Leni fucked by two guys at once on PornoReino.com • The hottest German free porn videos.",
 "uploadDate": "2020-06-05T14:28:00+02:00",
 "author": {"@type": "Organization", "name": "My Dirty Hobby",
   "url": "https://en.pornoreino.com/estudio/mydirtyhobby"},
 "actor": []}</script>
</head><body>
<script>
var flashvars = {
  video_id: '25154',
  video_title: 'Deni Leni fucked by two guys at once',
  video_categories: 'German, Amateur',
  video_tags: 'oral sex, teen',
  preview_url: 'https://images.pornoreino.com/contents/videos_screenshots/25000/25154/preview.jpg',
  video_url: 'https://en.pornoreino.com/get_file/4/hash/25000/25154/25154/',
  video_url_text: '480p'
};
</script>
</body></html>
"""

MODEL_HTML = """
<html><head><title>Alina Li 2026: Free Porn Star Videos</title></head>
<body>
<div class="headline"><h1>Alina Li's New Videos</h1></div>
<div class="block-model">
  <div class="img">
    <img class="thumb lazyload"
      data-src="https://images.pornoreino.com/contents/models/341/s2_alina li pornstar.jpg"
      alt="Alina Li">
  </div>
  <ul class="model-list">
    <li>Country: <span>China</span></li>
    <li>City: <span>Shanghai</span></li>
    <li>Age: <span>32</span></li>
    <li>Height: <span>5 feet, 7 inches (170 cm)</span></li>
    <li>Weight: <span>110 lbs (50 kg)</span></li>
  </ul>
  <div class="desc"></div>
</div>
</body></html>
"""

MODEL_INDEX_HTML = """
<html><body>
<a class="item" href="https://en.pornoreino.com/pornstar/alina-li" title="Alina Li">
  <div class="img"><img src="https://images.pornoreino.com/contents/models/341/s1_alina li.jpg"></div>
  <strong class="title">Alina Li</strong>
</a>
<a class="item" href="https://en.pornoreino.com/pornstar/riley-reid" title="Riley Reid">
  <strong class="title">Riley Reid</strong>
</a>
</body></html>
"""

SEARCH_HTML = """
<html><body>
<div class="list-videos"><div class="margin-fix">
<div class="item  ">
  <a href="https://en.pornoreino.com/videos/example-scene-slug"
     title="Alina Li rides a hard white cock">
    <div class="img">
      <img class="thumb lazyload" src="data:image/svg+xml,%3Csvg%3E"
        data-src="https://images.pornoreino.com/contents/videos_screenshots/13000/13550/320x180/1.jpg"
        alt="Alina Li rides a hard white cock">
      <span class="duration">5:18</span>
    </div>
    <strong class="title">Alina Li rides a hard white cock</strong>
  </a>
</div>
<div class="item  ">
  <a href="https://en.pornoreino.com/videos/second-scene"
     title="Second scene">
    <div class="img">
      <img class="thumb" data-original="https://images.pornoreino.com/second.jpg">
      <span class="duration">1:02:03</span>
    </div>
    <strong class="title">Second scene</strong>
  </a>
</div>
</div></div>
</body></html>
"""


def test_site_registration_and_urls():
    assert kvs.site_from_url(SCENE_URL) == "pornoreino"
    assert kvs.site_from_url(MODEL_URL) == "pornoreino"
    assert kvs.site_from_url(SCENE_URL.replace("en.", "pt.")) == "pornoreino"
    assert kvs.is_scene_url("pornoreino", SCENE_URL)
    assert kvs.is_scene_url(
        "pornoreino", "https://www.pornoreino.com/embed/25154")
    assert kvs.is_model_url("pornoreino", MODEL_URL)


def test_parse_scene():
    scene = kvs.parse_scene(SCENE_HTML, SCENE_URL, "pornoreino")

    assert scene["title"] == "Alina Li rides a hard white cock"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2017-04-24"
    assert scene["duration"] == 318
    assert scene["image"].endswith("/13000/13550/preview.jpg")
    assert scene["details"] == (
        "The cute asian teenager Alina Li rides a hard white cock.")
    assert scene["studio"] == {
        "name": "New Sensations",
        "url": "https://en.pornoreino.com/estudio/new-sensations",
    }
    assert scene["performers"] == [
        {"name": "Alina Li", "url": MODEL_URL},
        {
            "name": "Erik Everhard",
            "url": "https://en.pornoreino.com/pornstar/erik-everhard",
        },
    ]
    assert [tag["name"] for tag in scene["tags"]] == [
        "Asian", "Interracial", "Small Tits",
        "asian pussy", "adolescente", "skin",
    ]


def test_parse_scene_without_cast_and_generic_description():
    scene = kvs.parse_scene(
        SCENE_WITHOUT_CAST_HTML, SCENE_URL_NO_CAST, "pornoreino")

    assert scene["title"] == "Deni Leni fucked by two guys at once"
    assert scene["date"] == "2020-06-05"
    assert scene["duration"] == 570
    assert scene["studio"] == {
        "name": "My Dirty Hobby",
        "url": "https://en.pornoreino.com/estudio/mydirtyhobby",
    }
    assert "performers" not in scene
    assert "details" not in scene


def test_parse_performer():
    performer = kvs.parse_performer(MODEL_HTML, MODEL_URL, "pornoreino")

    assert performer["name"] == "Alina Li"
    assert performer["url"] == MODEL_URL
    assert performer["image"] == (
        "https://images.pornoreino.com/contents/models/341/"
        "s2_alina li pornstar.jpg"
    )
    assert performer["country"] == "CN"
    assert performer["height"] == "170"
    assert performer["weight"] == "50"


def test_parse_performer_current_h1_markup():
    markup = """
    <html><head><title>Alina Li 2026: Free Porn Videos XXX</title></head>
    <body><h1>Alina Li Porn Videos</h1></body></html>
    """
    performer = kvs.parse_performer(markup, MODEL_URL, "pornoreino")
    assert performer["name"] == "Alina Li"


def test_parse_search_list():
    scenes = kvs.parse_scene_list(SEARCH_HTML, "pornoreino", limit=10)

    assert [scene["title"] for scene in scenes] == [
        "Alina Li rides a hard white cock", "Second scene"]
    assert scenes[0]["url"] == SCENE_URL
    assert scenes[0]["duration"] == 318
    assert scenes[0]["image"].endswith("/13000/13550/320x180/1.jpg")
    assert scenes[1]["duration"] == 3723
    assert scenes[1]["image"] == "https://images.pornoreino.com/second.jpg"


def test_parse_model_index():
    entries = kvs._parse_model_index(MODEL_INDEX_HTML, "pornoreino")

    assert entries == [
        {"name": "Alina Li", "url": MODEL_URL},
        {
            "name": "Riley Reid",
            "url": "https://en.pornoreino.com/pornstar/riley-reid",
        },
    ]


yt_dlp = pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = PACKAGE / "yt_dlp_plugins" / "extractor" / "kvs.py"
PLUGIN_SPEC = importlib.util.spec_from_file_location(
    "kvs_pornoreino_ytdlp", PLUGIN)
plugin = importlib.util.module_from_spec(PLUGIN_SPEC)
PLUGIN_SPEC.loader.exec_module(plugin)


def test_ytdlp_valid_urls():
    assert plugin.PornoReinoIE.suitable(SCENE_URL)
    assert plugin.PornoReinoIE.suitable(
        "https://en.pornoreino.com/embed/25154")


def test_ytdlp_extract(monkeypatch):
    ie = plugin.PornoReinoIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(
        ie, "_download_webpage", lambda *args, **kwargs: SCENE_HTML)
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "13550"
    assert info["title"] == "Alina Li rides a hard white cock"
    assert info["duration"] == 318
    assert info["upload_date"] == "20170424"
    assert info["cast"] == ["Alina Li", "Erik Everhard"]
    assert info["description"] == (
        "The cute asian teenager Alina Li rides a hard white cock.")
    assert [fmt["format_id"] for fmt in info["formats"]] == ["480p", "720p"]

import importlib.util
from pathlib import Path

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_gayxnow", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

SCENE_URL = (
    "https://www.gayxnow.com/video/200950/"
    "brunette-bareback-tristan-adler-nicholas-romero/"
)
MODEL_URL = "https://www.gayxnow.com/pornstars/tim-walker/"

SCENE_HTML = """
<html><head>
<title>Brunette Bareback | GayXNow</title>
<link rel="canonical" href="%s">
<meta property="og:title" content="Brunette Bareback">
<meta property="og:image" content="https://www.gayxnow.com/contents/preview.jpg">
<meta property="video:release_date" content="2025-04-24T16:01:04+02:00">
<meta property="video:duration" content="1141">
<script type="application/ld+json">
{"@context": "https://schema.org", "@type": "VideoObject",
 "name": "Brunette Bareback - Tristan Adler, Nicholas Romero",
 "actor": [
   {"@type": "Person", "name": "Tristan Adler",
    "url": "https://www.gayxnow.com/pornstars/tristan-adler/"},
   {"@type": "Person", "name": "Nicholas Romero",
    "url": "https://www.gayxnow.com/pornstars/nicholas-romero/"}
 ]}
</script>
</head><body>
<script>
flashvars = {
  video_id: '200950',
  video_title: 'Brunette Bareback - Tristan Adler, Nicholas Romero',
  video_categories: 'Anal Play, Pornstars, Teen',
  video_tags: 'twinks',
  video_models: 'Tristan Adler, Nicholas Romero',
  preview_url: 'https://www.gayxnow.com/contents/videos_screenshots/200000/200950/preview.jpg',
  video_url: 'https://www.gayxnow.com/file/hash.mp4/'
};
</script>
</body></html>
""" % SCENE_URL

SEARCH_HTML = """
<ul class="grid-temp">
  <li>
    <div class="thumb thumb_rel item vxg-thumb-card  "
         data-video-id="188574"
         data-video-title="Tim Walker &amp; Mickey Moon"
         data-video-url="https://www.gayxnow.com/video/188574/tim-walker-mickey-moon/"
         data-vxg-duration="132">
      <a class="vxg-card-thumb-link" href="https://www.gayxnow.com/video/188574/tim-walker-mickey-moon/">
        <img src="https://www.gayxnow.com/contents/videos_screenshots/188000/188574/480x270/1.jpg" alt="Tim Walker &amp; Mickey Moon">
      </a>
      <time datetime="2024-06-19">2 yr</time>
    </div>
  </li>
  <li>
    <div class="thumb thumb_rel item vxg-thumb-card  "
         data-video-id="200950"
         data-video-title="Brunette Bareback"
         data-video-url="https://www.gayxnow.com/video/200950/brunette-bareback/"
         data-vxg-duration="1141">
      <a class="vxg-card-thumb-link" href="https://www.gayxnow.com/video/200950/brunette-bareback/">
        <img src="https://www.gayxnow.com/contents/videos_screenshots/200000/200950/480x270/1.jpg" alt="Brunette Bareback">
      </a>
      <time datetime="2025-04-24">1 yr</time>
    </div>
  </li>
</ul>
"""

MODEL_HTML = """
<html><head><title>Tim Walker Gay Porn Videos | GayXNow</title></head><body>
<div class="vxg-mh" data-vxg-profile-country-code="cz">
  <div class="vxg-mh-hero">
    <img src="https://www.gayxnow.com/contents/models/1559/s1_tim-walker.jpg" alt="">
  </div>
  <h1 class="vxg-mh-h1">Tim Walker</h1>
  <div class="vxg-mh-meta">
    <span class="vxg-mh-mitem">Czech Republic</span>
    <span class="vxg-mh-mitem">32 years old</span>
  </div>
  <p class="vxg-mh-bio no-pp" data-vxg-mh-bio>Tim Walker is a Czech adult performer born in 1992.</p>
</div>
<dl class="vxg-mh-dl">
  <div class="vxg-mh-det"><dt>Age</dt><dd>32 years old</dd></div>
  <div class="vxg-mh-det"><dt>Origin</dt><dd>Czech Republic</dd></div>
  <div class="vxg-mh-det"><dt>Height</dt><dd>175 cm</dd></div>
  <div class="vxg-mh-det"><dt>Hair</dt><dd>Blond</dd></div>
  <div class="vxg-mh-det"><dt>Measurements</dt><dd>20.3 cm</dd></div>
</dl>
</body></html>
"""

MODEL_INDEX_HTML = """
<ul class="vxg-mc-grid">
  <li>
    <div class="vxg-mc" data-mid="4570">
      <a class="vxg-mc-link" href="https://www.gayxnow.com/pornstars/adam-snow/" title="Adam Snow">
        <img data-original="https://www.gayxnow.com/contents/models/4570/s1_adam-snow2.jpg" alt="Adam Snow">
      </a>
    </div>
  </li>
  <li>
    <div class="vxg-mc" data-mid="1559">
      <a class="vxg-mc-link" href="https://www.gayxnow.com/pornstars/tim-walker/" title="Tim Walker">
        <img data-original="https://www.gayxnow.com/contents/models/1559/s1_tim-walker.jpg" alt="Tim Walker">
      </a>
    </div>
  </li>
</ul>
"""


def test_site_detection():
    assert kvs.site_from_url(SCENE_URL) == "gayxnow"
    assert kvs.site_from_url(MODEL_URL) == "gayxnow"
    assert kvs.is_scene_url("gayxnow", SCENE_URL)
    assert kvs.is_model_url("gayxnow", MODEL_URL)


def test_parse_scene():
    scene = kvs.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == (
        "Brunette Bareback - Tristan Adler, Nicholas Romero")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2025-04-24"
    assert scene["duration"] == 1141
    assert scene["image"].endswith("/200950/preview.jpg")
    assert [p["name"] for p in scene["performers"]] == [
        "Tristan Adler", "Nicholas Romero"]
    assert scene["performers"][0]["url"] == (
        "https://www.gayxnow.com/pornstars/tristan-adler/")
    assert {tag["name"] for tag in scene["tags"]} == {
        "Anal Play", "Pornstars", "Teen", "twinks"}
    assert "studio" not in scene


def test_parse_search_results():
    scenes = kvs.parse_scene_list(SEARCH_HTML, "gayxnow", limit=10)

    assert [scene["title"] for scene in scenes] == [
        "Tim Walker & Mickey Moon", "Brunette Bareback"]
    assert scenes[0]["duration"] == 132
    assert scenes[0]["date"] == "2024-06-19"
    assert scenes[0]["image"].endswith("/1.jpg")


def test_parse_performer():
    performer = kvs.parse_performer(MODEL_HTML, MODEL_URL, "gayxnow")

    assert performer["name"] == "Tim Walker"
    assert performer["url"] == MODEL_URL
    assert performer["image"].endswith("/1559/s1_tim-walker.jpg")
    assert performer["country"] == "CZ"
    assert performer["height"] == "175"
    assert performer["hair_color"] == "Blond"
    assert performer["measurements"] == "20.3 cm"
    assert performer["details"].startswith("Tim Walker is a Czech adult performer")


def test_model_index():
    entries = kvs._parse_model_index(MODEL_INDEX_HTML, "gayxnow")

    assert entries == [
        {"name": "Adam Snow",
         "url": "https://www.gayxnow.com/pornstars/adam-snow/"},
        {"name": "Tim Walker",
         "url": "https://www.gayxnow.com/pornstars/tim-walker/"},
    ]


def test_yt_dlp_extractor():
    import pytest
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("kvs_gayxnow_yt", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    assert plugin.GayXNowIE.suitable(SCENE_URL)

    ie = plugin.GayXNowIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: SCENE_HTML
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "200950"
    assert info["title"] == (
        "Brunette Bareback - Tristan Adler, Nicholas Romero")
    assert info["duration"] == 1141
    assert info["upload_date"] == "20250424"
    assert info["cast"] == ["Tristan Adler", "Nicholas Romero"]
    assert info["formats"][0]["url"] == "https://www.gayxnow.com/file/hash.mp4/"

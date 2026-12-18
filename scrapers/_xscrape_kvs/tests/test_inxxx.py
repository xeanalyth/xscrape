import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_inxxx", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

SCENE_URL = "https://www.inxxx.com/v/example-scene-title.xxx-video"
EMBED_URL = "https://www.inxxx.com/embed/135240"
MODEL_URL = "https://www.inxxx.com/pornstars/example-model/"

SCENE_HTML = """
<html><head>
<title>Example Scene Title - inXXX.com</title>
<meta name="description" content="Example Scene Title. Video duration: 5 minutes 55 seconds."/>
<link rel="canonical" href="https://www.inxxx.com/v/example-scene-title.xxx-video"/>
<meta property="og:image" content="https://www.inxxx.com/contents/videos_screenshots/135000/135240/preview.jpg"/>
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"VideoObject",
 "name":"Example Scene Title",
 "uploadDate":"2024-01-16T12:01:00Z",
 "duration":"PT5M55S"}
</script>
</head><body>
<div class="primary-tags no-tab">
  <div class="primary-tags-content">
    <a class="tag-pornstar" href="https://www.inxxx.com/pornstars/example-model/" title="Example Model">Example Model</a>
    <a href="https://www.inxxx.com/tags/outdoors/" title="outdoors">outdoors</a>
    <a href="https://www.inxxx.com/tags/blonde/" title="blonde">blonde</a>
  </div>
</div>
<script>
var flashvars = {
  video_id: '135240',
  video_title: 'Example Scene Title',
  video_categories: '',
  video_tags: 'outdoors, blonde',
  video_models: 'Example Model',
  preview_url: 'https://www.inxxx.com/contents/videos_screenshots/135000/135240/preview.jpg',
  video_url: 'https://www.inxxx.com/get_file/4/hash/135000/135240/135240.mp4/',
  video_url_text: '480p',
  postfix: '.mp4'
};
</script>
</body></html>
"""

EMBED_HTML = """
<html><head>
<title>Example Scene Title</title>
<link rel="canonical" href="https://www.inxxx.com/v/example-scene-title.xxx-video"/>
</head><body>
<script>
var flashvars = {
  video_id: '135240',
  video_title: 'Example Scene Title',
  video_categories: '',
  video_tags: 'outdoors, blonde',
  video_models: 'Example Model',
  preview_url: 'https://www.inxxx.com/contents/videos_screenshots/135000/135240/preview.jpg',
  video_url: 'https://www.inxxx.com/get_file/4/hash/135000/135240/135240.mp4/',
  video_url_text: '480p',
  postfix: '.mp4'
};
</script>
</body></html>
"""

SEARCH_HTML = """
<div class="list-videos">
  <a class="item  drclass" href="https://www.inxxx.com/v/first-scene.xxx-video" title="Porn Video First Scene">
    <div class="img">
      <img loading="lazy" class="thumb" src="https://www.inxxx.com/contents/videos_screenshots/135000/135240/320x180/2.jpg" alt="First Scene"/>
      <div class="duration">5:55</div>
    </div>
    <div class="video-title">First Scene</div>
  </a>
  <a class="item-sidebar  drclass" href="https://www.inxxx.com/v/sidebar-scene.xxx-video" title="Porn Video Sidebar Scene">
    <div class="video-title">Sidebar Scene</div>
  </a>
  <a class="item  drclass" href="https://www.inxxx.com/v/second-scene.xxx-video" title="Porn Video Second Scene">
    <div class="img">
      <img loading="lazy" class="thumb" src="https://www.inxxx.com/contents/videos_screenshots/200000/200001/320x180/1.jpg" alt="Second Scene"/>
      <div class="duration">1:02:03</div>
    </div>
    <div class="video-title">Second Scene</div>
  </a>
</div>
"""

MODEL_HTML = """
<html><head>
<title>Example Model Nude XXX Videos &amp; Porn Movies - inXXX.com</title>
<link rel="canonical" href="https://www.inxxx.com/pornstars/example-model/"/>
</head><body>
<div class="main-container">
  <div class="headline">
    <h1>Example Model</h1>
  </div>
</div>
</body></html>
"""

MODELS_HTML = """
<div id="list_models_models_list">
  <div class="item">
    <a href="https://www.inxxx.com/pornstars/example-model/" title="Example Model">
      <div class="img"><img class="thumb" src="https://www.inxxx.com/contents/models/1/model.jpg" alt="Example Model"/></div>
    </a>
  </div>
  <div class="item">
    <a href="https://www.inxxx.com/pornstars/other-model/" title="Other Model">
      <div class="img"><span class="no-thumb">no image</span></div>
    </a>
  </div>
</div>
"""


def test_site_detection():
    assert kvs.site_from_url(SCENE_URL) == "inxxx"
    assert kvs.site_from_url(EMBED_URL) == "inxxx"
    assert kvs.site_from_url(MODEL_URL) == "inxxx"
    assert kvs.is_scene_url("inxxx", SCENE_URL)
    assert kvs.is_scene_url("inxxx", EMBED_URL)
    assert kvs.is_model_url("inxxx", MODEL_URL)


def test_parse_scene():
    scene = kvs.parse_scene(SCENE_HTML, SCENE_URL)
    assert scene["title"] == "Example Scene Title"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2024-01-16"
    assert scene["duration"] == 355
    assert scene["image"].endswith("/135240/preview.jpg")
    assert scene["performers"] == [
        {"name": "Example Model",
         "url": "https://www.inxxx.com/pornstars/example-model/"},
    ]
    assert [tag["name"] for tag in scene["tags"]] == ["outdoors", "blonde"]
    assert "details" not in scene


def test_parse_embed_scene():
    scene = kvs.parse_scene(EMBED_HTML, EMBED_URL)
    assert scene["title"] == "Example Scene Title"
    assert scene["url"] == SCENE_URL
    assert scene["performers"] == [{"name": "Example Model"}]
    assert [tag["name"] for tag in scene["tags"]] == ["outdoors", "blonde"]


def test_parse_search_results():
    scenes = kvs.parse_scene_list(SEARCH_HTML, "inxxx")
    assert [scene["title"] for scene in scenes] == [
        "First Scene", "Second Scene"]
    assert scenes[0]["url"] == (
        "https://www.inxxx.com/v/first-scene.xxx-video")
    assert scenes[0]["duration"] == 355
    assert scenes[0]["image"].endswith("/135240/320x180/2.jpg")
    assert scenes[1]["duration"] == 3723


def test_parse_performer():
    performer = kvs.parse_performer(MODEL_HTML, MODEL_URL)
    assert performer["name"] == "Example Model"
    assert performer["url"] == MODEL_URL


def test_model_index():
    entries = kvs._parse_model_index(MODELS_HTML, "inxxx")
    assert entries == [
        {"name": "Example Model",
         "url": "https://www.inxxx.com/pornstars/example-model/"},
        {"name": "Other Model",
         "url": "https://www.inxxx.com/pornstars/other-model/"},
    ]


def test_yt_dlp_extractor():
    import pytest
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("kvs_inxxx_yt", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    ie = plugin.InxxxIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: SCENE_HTML
    info = ie._real_extract(SCENE_URL)
    assert info["id"] == "135240"
    assert info["title"] == "Example Scene Title"
    assert info["duration"] == 355
    assert info["upload_date"] == "20240116"
    assert info["cast"] == ["Example Model"]
    assert info["tags"] == ["outdoors", "blonde"]
    assert "description" not in info
    assert [fmt["format_id"] for fmt in info["formats"]] == ["480p"]

    embed = plugin.InxxxIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    embed._download_webpage = lambda *args, **kwargs: EMBED_HTML
    embed_info = embed._real_extract(EMBED_URL)
    assert embed_info["id"] == "135240"
    assert embed_info["webpage_url"] == SCENE_URL

import importlib.util
from pathlib import Path

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_okxxx", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

SCENE_URL = "https://ok.xxx/video/123456/"
EMBED_URL = "https://ok.xxx/embed/123456"
MODEL_URL = "https://ok.xxx/models/test-model/"

SCENE_HTML = """
<html><head>
<title>Video 🌶️ Test Model Scene Title - OK.XXX</title>
<link rel="canonical" href="https://ok.xxx/video/123456/"/>
<meta property="og:title" content="Test Model Scene Title"/>
<meta property="og:image" content="https://static.ok.xxx/contents/videos_screenshots/123000/123456/640x360/1.jpg"/>
<meta property="og:duration" content="386"/>
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "VideoObject",
  "name": "Test Model Scene Title",
  "description": "A longer scene description used for details.",
  "actor": ["Test Model", "Second Model"],
  "author": "Test Studio",
  "keywords": ["hd", "blowjob", "anal"],
  "duration": "PT00H06M26S",
  "thumbnailUrl": "https://static.ok.xxx/contents/videos_screenshots/123000/123456/640x360/1.jpg",
  "embedUrl": "https://ok.xxx/embed/123456",
  "uploadDate": "2025-08-16T02:37:11+00:00"
}
</script>
</head><body>
<div class="video-info">
  <div class="video-link">Channel: <a href="/sites/test-studio/" class="js-thumb_dvd" data-setup='{"dvd_group_id": "1", "url": "/sites/test-studio/", "title": "Test Studio"}'>Test Studio</a></div>
  <div class="video-link">Pornstars: <a href="/models/test-model/" class="js-thumb_model" data-setup='{"model_id": "1", "url": "/models/test-model/", "title": "Test Model"}'>Test Model</a></div>
  <ul class="video-tags">
    <li><a href="/tags/hd/" class="js-thumb_tags" data-setup='{"tag_id": "1", "url": "/tags/hd/", "title": "hd"}'><i class="fa fa-tag"></i> hd</a></li>
    <li><a href="/tags/blowjob/" class="js-thumb_tags" data-setup='{"tag_id": "2", "url": "/tags/blowjob/", "title": "blowjob"}'><i class="fa fa-tag"></i> blowjob</a></li>
    <li><a href="/search/anal/" class="js-thumb_tags" data-setup='{"tag_id": "3", "url": "/tags/anal/", "title": "anal"}'><i class="fa fa-tag"></i> anal</a></li>
  </ul>
  <div class="desc">Test Model Scene Title</div>
  <div class="desc">Description: A longer scene description used for details.</div>
</div>
</body></html>
"""

TITLE_ONLY_SCENE_HTML = SCENE_HTML.replace(
    '"description": "A longer scene description used for details."',
    '"description": "Test Model Scene Title"',
).replace(
    '<div class="desc">Description: A longer scene description used for details.</div>',
    "",
)

MODEL_HTML = """
<html><head>
<title>Hot 🌶️ Test Model free porn videos - OK.XXX</title>
<link rel="canonical" href="https://ok.xxx/models/test-model/"/>
</head><body>
<h1>Test Model videos</h1>
<a href="#" class="js-favourites" data-action="" data-type="model" data-object_id="1"
   data-setup='{"model_id": "1", "url": "/models/test-model/", "title": "Test Model", "screenshot": "https://ok.xxx/contents/models/1/s1_1.jpg"}'>
  Favorite
</a>
</body></html>
"""

MODELS_HTML = """
<html><body>
<a href="/models/videos/" title="Videos">Videos</a>
<a href="/models/abc/A/">A</a>
<li class="pagination-dots"><a href="/models/10/">...</a></li>
<a href="/models/test-model/" title="Test Model"><img alt="Test Model"></a>
<a href="/models/other-model/" title="Other Model"><img alt="Other Model"></a>
</body></html>
"""

SEARCH_HTML = """
<div class="list_video_wrapper">
<div class="  item thumb-bl thumb-bl-video video_1">
  <div class="thumb thumb-video">
    <a href="/video/123456/" title="Test Model Scene Title">
      <img class="thumb lazy-load" src="data:image/gif;base64,R0lGODlhAQABAAAAACw="
           data-original="https://static.ok.xxx/contents/videos_screenshots/123000/123456/640x360/1.jpg"
           alt="Test Model Scene Title" width="640" height="360"/>
    </a>
  </div>
  <div class="thumb-bl-info">
    <ul class="video-meta">
      <li><i class="fa fa-clock-o"></i><span>6:26</span></li>
      <li><i class="fa fa-calendar-o"></i><span>1 year ago</span></li>
    </ul>
  </div>
</div>
</div>
"""


def test_site_registration_and_urls():
    assert kvs.SITES["okxxx"]["base"] == "https://ok.xxx"
    for url in (
        SCENE_URL,
        EMBED_URL,
        "https://de.ok.xxx/video/123456/?utm_source=test",
    ):
        assert kvs.site_from_url(url) == "okxxx"
        assert kvs.is_scene_url("okxxx", url)
    assert kvs.site_from_url(MODEL_URL) == "okxxx"
    assert kvs.is_model_url("okxxx", MODEL_URL)
    assert not kvs.is_model_url("okxxx", "https://ok.xxx/models/videos/")
    assert not kvs.is_model_url("okxxx", "https://ok.xxx/models/abc/A/")


def test_parse_scene():
    scene = kvs.parse_scene(SCENE_HTML, SCENE_URL, "okxxx")

    assert scene["title"] == "Test Model Scene Title"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2025-08-16"
    assert scene["duration"] == 386
    assert scene["image"] == (
        "https://static.ok.xxx/contents/videos_screenshots/"
        "123000/123456/640x360/1.jpg"
    )
    assert scene["details"] == "A longer scene description used for details."
    assert scene["studio"] == {
        "name": "Test Studio",
        "url": "https://ok.xxx/sites/test-studio/",
    }
    assert scene["performers"] == [
        {"name": "Test Model", "url": MODEL_URL},
        {"name": "Second Model"},
    ]
    assert [tag["name"] for tag in scene["tags"]] == [
        "hd", "blowjob", "anal"]


def test_scene_title_description_is_dropped():
    scene = kvs.parse_scene(TITLE_ONLY_SCENE_HTML, SCENE_URL, "okxxx")

    assert scene["title"] == "Test Model Scene Title"
    assert "details" not in scene


def test_fetch_scene_from_embed_uses_canonical_page(monkeypatch):
    requested = []
    monkeypatch.setattr(
        kvs, "http_text",
        lambda url, *a, **k: requested.append(url) or SCENE_HTML,
    )
    monkeypatch.setattr(kvs, "embed_image", lambda image: None)

    scene = kvs.fetch_scene(EMBED_URL)

    assert requested == [SCENE_URL]
    assert scene["url"] == SCENE_URL
    assert scene["performers"][0]["name"] == "Test Model"


def test_parse_performer_and_model_index():
    performer = kvs.parse_performer(MODEL_HTML, MODEL_URL, "okxxx")

    assert performer == {
        "name": "Test Model",
        "url": MODEL_URL,
        "image": "https://ok.xxx/contents/models/1/s1_1.jpg",
    }

    assert kvs._parse_model_index(MODELS_HTML, "okxxx") == [
        {"name": "Test Model", "url": MODEL_URL},
        {"name": "Other Model", "url": "https://ok.xxx/models/other-model/"},
    ]


def test_parse_search_results():
    scenes = kvs.parse_scene_list(SEARCH_HTML, "okxxx", limit=5)

    assert scenes == [{
        "title": "Test Model Scene Title",
        "url": SCENE_URL,
        "image": (
            "https://static.ok.xxx/contents/videos_screenshots/"
            "123000/123456/640x360/1.jpg"
        ),
        "duration": 386,
    }]


def test_stash_result_renames_urls():
    scene = kvs._stash_result(
        kvs.parse_scene(SCENE_HTML, SCENE_URL, "okxxx"))
    assert scene["urls"] == [SCENE_URL]
    assert scene["performers"][0]["urls"] == [MODEL_URL]

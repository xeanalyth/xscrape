import importlib.util
from pathlib import Path

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_xcafe", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"

SCENE_URL = "https://xcafe.com/23724/"
EMBED_URL = "https://xcafe.com/embed/23724/"
MODEL_URL = "https://xcafe.com/models/leila/"

SCENE_HTML = (FIXTURES / "xcafe_scene.html").read_text(encoding="utf-8")

SEARCH_HTML = """
<ul class="list_blocks masonry masonry-video masonry-mini">
<li  data-rotator="30" data-rotator-path="https://i.xcafe.com/videos_screenshots/23000/23724/300x170/" data-default-image="1" data-video_id="23724"><a href="https://xcafe.com/23724/" class="popfire"><img loading="lazy" src="https://i.xcafe.com/videos_screenshots/23000/23724/300x170/1.jpg" alt="Long haired slim beauty Leila exposes her tight body in the wild"><span class="data"><span class="title">Long haired slim beauty Leila exposes her tight body in the wild</span></span></a>&nbsp;<span class="time">9:30</span></li>
<li class="big" data-rotator="30" data-default-image="1" data-rotator-path="https://i.xcafe.com/videos_screenshots/23000/23725/600x340/" data-video_id="23725"><a href="https://xcafe.com/23725/" class="popfire"><img loading="lazy" src="https://i.xcafe.com/videos_screenshots/23000/23725/600x340/1.jpg" alt="Sexy brunette chick Leila gives blowjob outdoors to her fellow"><span class="data"><span class="title">Sexy brunette chick Leila gives blowjob outdoors to her fellow</span></span></a>&nbsp;<span class="time">9:30</span></li>
</ul>
"""

MODEL_HTML = """
<html><head><title>Leila HD Porn Videos - xCafe</title>
<link href="https://xcafe.com/models/leila/" rel="canonical"/>
</head><body>
<ul class="list_blocks masonry masonry-video masonry-mini">
<li class="big view_block pull-left"><div class="view_block_wrapper"><img loading="lazy" src="https://i.xcafe.com/videos_screenshots/20000/20329/600x340/17.jpg" alt="Leila"><div class="title">Leila</div><div class="rating pull-right"></div></div></li>
</ul></body></html>
"""

MODELS_HTML = """
<ul class="list_blocks masonry masonry-mini models_list">
<li>
  <a href="https://xcafe.com/models/johnny-castle/" title="Johnny Castle Porn Videos" class="popfire">
    <img loading="lazy" src="https://i.xcafe.com/videos_screenshots/358000/358201/300x170/1.jpg" alt="Johnny Castle">
    <span class="data2"><span class="title">Johnny Castle</span></span>
  </a>
</li>
<li>
  <a href="https://xcafe.com/models/abella-danger/" title="Abella Danger Porn Videos" class="popfire">
    <img loading="lazy" src="https://i.xcafe.com/videos_screenshots/315000/315105/300x170/1.jpg" alt="Abella Danger">
    <span class="data2"><span class="title">Abella Danger</span></span>
  </a>
</li>
</ul>
"""


def test_site_detection():
    assert kvs.site_from_url(SCENE_URL) == "xcafe"
    assert kvs.site_from_url(EMBED_URL) == "xcafe"
    assert kvs.site_from_url(MODEL_URL) == "xcafe"
    assert kvs.is_scene_url("xcafe", SCENE_URL)
    assert kvs.is_scene_url("xcafe", EMBED_URL)
    assert kvs.is_model_url("xcafe", MODEL_URL)
    assert not kvs.is_model_url("xcafe", "https://xcafe.com/models/leila/teen/")


def test_parse_scene():
    scene = kvs.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == (
        "Long haired slim beauty Leila exposes her tight body in the wild")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2015-05-24"
    assert scene["image"] == (
        "https://i.xcafe.com/videos_screenshots/23000/23724/preview.jpg")
    assert scene["duration"] == 570
    assert scene["details"].startswith("Stunning brunette chick")
    assert scene["studio"] == {
        "name": "WTF Pass",
        "url": "https://xcafe.com/channels/wtf-pass/",
    }
    assert scene["performers"] == [
        {"name": "Leila", "url": "https://xcafe.com/models/leila/"}]
    assert {tag["name"] for tag in scene["tags"]} == {
        "Amateur", "Teen 18+", "Babe", "Small Tits", "Solo", "Softcore",
        "Outdoor", "Masturbation",
    }


def test_parse_search_results():
    scenes = kvs.parse_scene_list(SEARCH_HTML, "xcafe", limit=10)

    assert [scene["title"] for scene in scenes] == [
        "Long haired slim beauty Leila exposes her tight body in the wild",
        "Sexy brunette chick Leila gives blowjob outdoors to her fellow",
    ]
    assert scenes[0]["url"] == SCENE_URL
    assert scenes[0]["duration"] == 570
    assert scenes[0]["image"].endswith("/23000/23724/300x170/1.jpg")
    assert scenes[1]["url"] == "https://xcafe.com/23725/"


def test_search_scenes_uses_query_url(monkeypatch):
    requested = []

    def fake_http_text(url, *args, **kwargs):
        requested.append(url)
        return SEARCH_HTML

    monkeypatch.setattr(kvs, "http_text", fake_http_text)

    scenes = kvs.search_scenes("xcafe", "Long haired slim beauty Leila")

    assert requested == [
        "https://xcafe.com/videos/?q=Long%20haired%20slim%20beauty%20Leila"]
    assert scenes[0]["url"] == SCENE_URL


def test_fetch_scene_from_embed_uses_canonical_page(monkeypatch):
    requested = []

    def fake_http_text(url, *args, **kwargs):
        requested.append(url)
        return SCENE_HTML

    monkeypatch.setattr(kvs, "http_text", fake_http_text)

    scene = kvs.fetch_scene(EMBED_URL)

    assert requested == [SCENE_URL]
    assert scene["url"] == SCENE_URL
    assert scene["performers"][0]["name"] == "Leila"


def test_parse_performer_and_model_index():
    performer = kvs.parse_performer(MODEL_HTML, MODEL_URL, "xcafe")

    assert performer["name"] == "Leila"
    assert performer["url"] == MODEL_URL
    assert performer["image"] == (
        "https://i.xcafe.com/videos_screenshots/20000/20329/600x340/17.jpg")

    entries = kvs._parse_model_index(MODELS_HTML, "xcafe")
    assert entries == [
        {"name": "Johnny Castle",
         "url": "https://xcafe.com/models/johnny-castle/"},
        {"name": "Abella Danger",
         "url": "https://xcafe.com/models/abella-danger/"},
    ]


def test_duration_accepts_bare_iso_time():
    assert kvs._parse_duration("T9M30S") == 570
    assert kvs._parse_duration("PT1H2M3S") == 3723

import importlib.util
from pathlib import Path

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_teenporn24", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

SCENE_URL = (
    "https://teenporn24.net/videos/4942/"
    "lucky-guy-gets-to-bang-these-two-petite-sexy-babes-"
    "sandra-luberc-and-angie-koks/"
)
MAC_SCENE_URL = (
    "https://mac.teenporn24.net/videos/4942/"
    "lucky-guy-gets-to-bang-these-two-petite-sexy-babes-"
    "sandra-luberc-and-angie-koks/"
)
MODEL_URL = "https://teenporn24.net/models/sandra-luberc/"
SCENE_HTML = """
<html><head>
<title>Lucky guy gets to bang these two petite sexy babes</title>
<link rel="canonical" href="https://teenporn24.net/videos/4942/lucky-guy-gets-to-bang-these-two-petite-sexy-babes-sandra-luberc-and-angie-koks/" />
<meta name="description" content="Watch Lucky guy gets to bang these two petite sexy babes Sandra Luberc and Angie Koks. TeenPorn24.net is the best XXX site for teen porn lovers" />
</head><body>
<div class="block-details"><div class="info">
  <div class="item">
    <span><i class="icon icon-time"></i><em>23:41</em></span>
    <span><i class="icon icon-eye"></i><em>26 632</em></span>
    <span><i class="icon icon-calendar"></i><em>6 years ago</em></span>
  </div>
  <div class="item">
    <i class="icon icon-video"></i>
    <a href="https://mac.teenporn24.net/sites/eporner/">eporner</a>
  </div>
  <div class="item">
    <i class="icon icon-model"></i>
    <a href="https://mac.teenporn24.net/models/sandra-luberc/">Sandra Luberc</a>
    <a href="https://mac.teenporn24.net/models/angie-koks/">Angie Koks</a>
  </div>
</div></div>
<script>
var flashvars = {
  video_id: '4942',
  video_title: 'Lucky guy gets to bang these two petite sexy babes Sandra Luberc and Angie Koks',
  video_categories: 'threesome, sexy, brunette, blonde, petite',
  video_tags: 'threesome, two, sexy, teens, brunette, blonde, petite, teen, young',
  video_models: 'Sandra Luberc, Angie Koks',
  preview_url: 'https://teenporn24.net/contents/videos_screenshots/4000/4942/preview.jpg',
  postfix: '.mp4'
};
</script></body></html>
"""
MODEL_HTML = """
<html><head><title>Sandra Luberc - Teen Porn Videos</title></head><body>
<div class="headline"><h2>Sandra Luberc</h2></div>
<div class="headline"><h1>Sandra Luberc's New Porn Videos</h1></div>
</body></html>
"""
MODELS_HTML = """
<html><body>
<a href="https://teenporn24.net/models/" id="item8">Models</a>
<a href="https://teenporn24.net/models/A/">A</a>
<div class="item">
  <a href="https://teenporn24.net/models/sandra-luberc/" title="Sandra Luberc" class="item-link">
    <div class="cat-title"><span>SANDRA LUBERC</span></div>
  </a>
</div>
<div class="item">
  <a href="https://teenporn24.net/models/angie-koks/" title="Angie Koks" class="item-link">
    <div class="cat-title"><span>ANGIE KOKS</span></div>
  </a>
</div>
</body></html>
"""
SEARCH_HTML = """
<div class="list-videos"><div class="margin-fix"><div class="item">
  <a href="https://mac.teenporn24.net/videos/4942/lucky-guy-gets-to-bang-these-two-petite-sexy-babes-sandra-luberc-and-angie-koks/" title="Lucky guy gets to bang these two petite sexy babes Sandra Luberc and Angie Koks">
    <div class="img"><img class="thumb" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" data-original="https://teenporn24.net/contents/videos_screenshots/4000/4942/405x237/1.jpg" alt="Lucky guy gets to bang these two petite sexy babes Sandra Luberc and Angie Koks" /></div>
    <strong class="title">Lucky guy gets to bang these two petite sexy babes Sandra Luberc and Angie Koks</strong>
    <div class="wrap"><div class="duration">23:41</div></div>
  </a>
</div></div></div>
"""


def test_site_registered_for_both_hosts():
    assert kvs.SITES["teenporn24"]["base"] == "https://teenporn24.net"
    for url in (SCENE_URL, MAC_SCENE_URL):
        assert kvs.site_from_url(url) == "teenporn24"
        assert kvs.is_scene_url("teenporn24", url)
    assert kvs.site_from_url(MODEL_URL) == "teenporn24"
    assert kvs.is_model_url("teenporn24", MODEL_URL)


def test_parse_scene_extracts_performers_tags_and_both_urls():
    scene = kvs.parse_scene(SCENE_HTML, SCENE_URL, "teenporn24")

    assert scene["title"] == (
        "Lucky guy gets to bang these two petite sexy babes "
        "Sandra Luberc and Angie Koks"
    )
    assert scene["url"] == SCENE_URL
    assert scene["urls"] == [SCENE_URL, MAC_SCENE_URL]
    assert scene["duration"] == 1421
    assert scene["date"]
    assert scene["studio"] == {
        "name": "eporner",
        "url": "https://mac.teenporn24.net/sites/eporner/",
    }
    assert scene["details"] == (
        "Watch Lucky guy gets to bang these two petite sexy babes "
        "Sandra Luberc and Angie Koks."
    )
    assert scene["performers"] == [
        {
            "name": "Sandra Luberc",
            "url": "https://mac.teenporn24.net/models/sandra-luberc/",
        },
        {
            "name": "Angie Koks",
            "url": "https://mac.teenporn24.net/models/angie-koks/",
        },
    ]
    assert {tag["name"] for tag in scene["tags"]} == {
        "threesome", "sexy", "brunette", "blonde", "petite", "two",
        "teens", "teen", "young",
    }


def test_parse_scene_from_mac_host_records_canonical_url_too():
    scene = kvs.parse_scene(
        SCENE_HTML, MAC_SCENE_URL + "?utm_medium=organic", "teenporn24")
    assert scene["url"] == SCENE_URL
    assert scene["urls"] == [SCENE_URL, MAC_SCENE_URL]


def test_stash_scene_by_url_returns_url_list():
    scene = kvs.stash_action("sceneByURL", {"url": MAC_SCENE_URL})
    assert scene["urls"] == [SCENE_URL, MAC_SCENE_URL]


def test_parse_performer_and_model_index():
    performer = kvs.parse_performer(MODEL_HTML, MODEL_URL, "teenporn24")
    assert performer["name"] == "Sandra Luberc"
    assert performer["url"] == MODEL_URL

    entries = kvs._parse_model_index(MODELS_HTML, "teenporn24")
    assert [entry["name"] for entry in entries] == [
        "Sandra Luberc", "Angie Koks"]


def test_parse_search_cards():
    scenes = kvs.parse_scene_list(SEARCH_HTML, "teenporn24", limit=5)
    assert scenes == [{
        "title": (
            "Lucky guy gets to bang these two petite sexy babes "
            "Sandra Luberc and Angie Koks"
        ),
        "url": MAC_SCENE_URL,
        "image": (
            "https://teenporn24.net/contents/videos_screenshots/"
            "4000/4942/405x237/1.jpg"
        ),
        "duration": 1421,
    }]

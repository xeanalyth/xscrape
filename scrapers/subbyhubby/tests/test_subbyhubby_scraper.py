import importlib.util
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "subbyhubby_scraper.py"
SPEC = importlib.util.spec_from_file_location("subbyhubby_scraper", SCRAPER)
sh = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sh)

SCENE_URL = (
    "https://www.subbyhubby.com/tour/trailers/NadiaWhiteSeducedBiBJ.html")
MODEL_URL = "https://www.subbyhubby.com/tour/models/NadiaWhite.html"

SCENE_HTML = """
<html><head>
<link rel="canonical" href="https://www.subbyhubby.com/tour/trailers/NadiaWhiteSeducedBiBJ.html">
<title>Subby Hubby - Nadia White Seduced Bi BJ</title>
</head><body>
<div class="section"><div class="wrapper">
  <div class="title"><h3>Nadia White Seduced Bi BJ</h3></div>
  <div class="trailer no-margin">
    <div class="trailerblock">
      <div class="videoplayer">
        <img src0_1x="//www.subbyhubby.com/tour/content//contentthumbs/84/81/8481-1x.jpg"
             src0_2x="//www.subbyhubby.com/tour/content//contentthumbs/84/81/8481-2x.jpg"
             src0_3x="//www.subbyhubby.com/tour/content//contentthumbs/84/81/8481-3x.jpg">
      </div>
    </div>
    <div id="trailerOverlay">
      <a href="/tour/categories/movies/1/latest/">View More Updates</a>
    </div>
  </div>
  <div class="trailer-info">
    <h1>Nadia White Seduced Bi BJ</h1>
    <h5><strong>Runtime:</strong> 05:05 |
        <strong>Release date:</strong> 03/04/2014</h5>
    <span class="categories"><ul>
      <li><a href="//www.subbyhubby.com/tour/categories/BiBlowJob/1/latest/">Bi BlowJob</a></li>
      <li><a href="//www.subbyhubby.com/tour/categories/Forcedbi/1/latest/">Forced bi</a></li>
    </ul></span>
    <span class="models_list"><ul>
      <li class="label"><strong>Featuring Models:</strong></li>
      <li><a href="//www.subbyhubby.com/tour/models/NadiaWhite.html">
        <span>Nadia White</span>
      </a></li>
    </ul></span>
  </div>
</div></div>
</body></html>
"""

SEARCH_HTML = """
<div class="photoslider">
  <div class="modelfeature grabthis">
    <div class="modelimg">
      <a href="//www.subbyhubby.com/tour/updates/NadiaWhiteSeducedBiBJ.html"
         title="Nadia White Seduced Bi BJ"><img src="images/p20.jpg"></a>
    </div>
    <div class="modeldetails"><div class="modeldata">
      <h3><a href="//www.subbyhubby.com/tour/updates/NadiaWhiteSeducedBiBJ.html"
             title="Nadia White Seduced Bi BJ">Nadia White Seduced Bi BJ</a></h3>
      <p>05:05 | 2014-03-04</p>
    </div></div>
  </div>
  <div class="modelfeature grabthis">
    <div class="modelimg">
      <a href="//www.subbyhubby.com/tour/updates/Nadia-White--Goddess-Valora-Bi.html"
         title="Nadia White &amp; Goddess Valora Bi Photos"><img src="images/p20.jpg"></a>
    </div>
    <div class="modeldetails"><div class="modeldata">
      <h3><a href="//www.subbyhubby.com/tour/updates/Nadia-White--Goddess-Valora-Bi.html"
             title="Nadia White &amp; Goddess Valora Bi Photos">Nadia White &amp; Goddess Valora Bi Photos</a></h3>
      <p>46&nbsp;Photos | 2017-01-27</p>
    </div></div>
  </div>
  <div class="modelfeature last grabthis">
    <div class="modelimg">
      <a href="//www.subbyhubby.com/tour/updates/Dominant-Valentines-Dinner-Gone-Wrong.html"
         title="Dominant Valentine's Dinner Gone Wrong"><img src="images/p20.jpg"></a>
    </div>
    <div class="modeldetails"><div class="modeldata">
      <h3><a href="//www.subbyhubby.com/tour/updates/Dominant-Valentines-Dinner-Gone-Wrong.html"
             title="Dominant Valentine's Dinner Gone Wrong">Dominant Valentine's Dinner Gone Wrong</a></h3>
      <p>32:22 | 2017-02-14</p>
    </div></div>
  </div>
</div>
"""

MODEL_HTML = """
<html><head><title>Nadia White - Cuckold Sissy Maids &amp; Sissy Boys Cuckold</title></head>
<body><div class="section"><div class="wrapper">
  <div class="title"><h3>Scenes Featuring <strong>Nadia White</strong></h3></div>
</div></div></body></html>
"""

MODEL_INDEX_HTML = """
<div class="items six-per-row">
  <div class="item">
    <span class="item-thumb"><a href="//www.subbyhubby.com/tour/models/AdaraJordin.html"
       title="Adara Jordin"><img src="images/p16.jpg"></a></span>
    <span class="item-meta"><h2><a href="//www.subbyhubby.com/tour/models/AdaraJordin.html"
       title="Adara Jordin">Adara Jordin</a></h2></span>
  </div>
  <div class="item">
    <span class="item-thumb"><a href="//www.subbyhubby.com/tour/models/AdrianaLily.html"
       title="Adriana Lily"><img src0_3x="//www.subbyhubby.com/tour/content//contentthumbs/06/36/636-set-3x.jpg"></a></span>
    <span class="item-meta"><h2><a href="//www.subbyhubby.com/tour/models/AdrianaLily.html"
       title="Adriana Lily">Adriana Lily</a></h2></span>
  </div>
</div>
<div class="pagination">
  <ul><li class="next"><a href="//www.subbyhubby.com/tour/models/2/name/"><img src="arrow.png"></a></li></ul>
</div>
"""


def test_parse_scene():
    scene = sh.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == "Nadia White Seduced Bi BJ"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2014-03-04"
    assert scene["duration"] == 305
    assert scene["image"].endswith("/84/81/8481-3x.jpg")
    assert scene["studio"] == {
        "name": "Subby Hubby", "url": "https://www.subbyhubby.com/"}
    assert scene["performers"] == [{"name": "Nadia White", "url": MODEL_URL}]
    assert [tag["name"] for tag in scene["tags"]] == [
        "Bi BlowJob", "Forced bi"]


def test_parse_scene_list_skips_photo_updates_and_maps_trailer_urls():
    scenes = sh.parse_scene_list(SEARCH_HTML)

    assert [scene["title"] for scene in scenes] == [
        "Nadia White Seduced Bi BJ",
        "Dominant Valentine's Dinner Gone Wrong",
    ]
    assert scenes[0]["url"] == SCENE_URL
    assert scenes[0]["date"] == "2014-03-04"
    assert scenes[0]["duration"] == 305
    assert "image" not in scenes[0]


def test_parse_performer():
    performer = sh.parse_performer(MODEL_HTML, MODEL_URL)

    assert performer == {"name": "Nadia White", "url": MODEL_URL}


def test_model_entries_and_image():
    entries = sh._model_entries(MODEL_INDEX_HTML)

    assert entries[0] == {
        "name": "Adara Jordin",
        "url": "https://www.subbyhubby.com/tour/models/AdaraJordin.html",
    }
    assert entries[1]["image"].endswith("/06/36/636-set-3x.jpg")


def test_model_slug():
    assert sh._model_slug("Nadia White") == "NadiaWhite"
    assert sh._model_slug("Goddess Valora") == "GoddessValora"
    assert sh._model_slug("Kiki O'Brien") == "KikiOBrien"


def test_trailer_url_mapping():
    assert sh._trailer_url(
        "https://www.subbyhubby.com/tour/updates/Scene.html"
    ) == "https://www.subbyhubby.com/tour/trailers/Scene.html"
    assert sh._trailer_url(SCENE_URL) == SCENE_URL


def test_clean_title():
    assert sh.clean_title(
        "Nadia White Seduced Bi BJ - SubbyHubby.com - 720p.mp4"
    ) == "Nadia White Seduced Bi BJ"


def test_pick_best():
    items = [
        {"title": "Nadia White Seduced Bi BJ"},
        {"title": "Parker Seduced Bi"},
    ]
    assert sh.pick_best(items, "Nadia White Seduced Bi BJ") is items[0]

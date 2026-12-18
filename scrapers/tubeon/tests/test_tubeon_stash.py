import datetime as dt
import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "tubeon_scraper.py"
SPEC = importlib.util.spec_from_file_location("tubeon_scraper", SCRAPER)
tubeon = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tubeon)

VIDEO_URL = (
    "https://www.tubeon.com/nl/video/162184/"
    "tattooed-brunette-fulfills-her-lesbian-urges-and-enjoys-a-thick-cock"
)

VIDEO_HTML = """
<html><head>
<title>Tattooed Brunette Fulfills Her Lesbian Urges And Enjoys A Thick Cock
 - HD Sex Tube - Tubeon.com</title>
<link rel="canonical" href="{url}" />
</head><body>
<video id="html5_video"
  poster="https://g3.tbnpsn.com/media/videos/tmb/162184/player/3.jpg"></video>
<div class="player-info">
  <h1 class="title">Tattooed brunette fulfills her lesbian urges and enjoys a thick cock</h1>
  <div class="player-info-row">
    <div class="player-info-col">
      <div class="player-info-item">Submitted by
        <a class="player-info-link"
           href="/nl/paysite/2701/smutmerchants-com">SmutMerchants.com</a>
      </div>
      <div class="player-info-item">Published 3605 days geleden</div>
    </div>
  </div>
  <div class="player-info-row">
    <ul class="player-tags">
      <li class="player-tag">
        <a class="secondary-btn" title="Babe" href="/nl/babe"> Babe </a>
      </li>
      <li class="player-tag">
        <a class="secondary-btn" title="Lesbisch" href="/nl/lesbian"> Lesbisch </a>
      </li>
      <li class="player-tag">
        <a class="secondary-btn" title="Rijp" href="/nl/mature"> Rijp </a>
      </li>
      <li class="player-tag">
        <a class="secondary-btn" title="Trio" href="/nl/threesome"> Trio </a>
      </li>
    </ul>
  </div>
  <div class="share_social"></div>
</div>
</body></html>
""".format(url=VIDEO_URL)

SEARCH_HTML = """
<html><body><div class="thumbs">
  <div class="thumb wrap-better-content">
    <a class="thumb-link" href="/nl/video/162184/test-scene">
      <div class="img-scaler-shadowed">
        <img src="https://g1.tbnpsn.com/media/videos/tmb/162184/235_132/3.jpg"
             alt="Test Scene" />
        <div class="duration">14:55</div>
      </div>
      <div class="thumb-desc">Test Scene</div>
    </a>
  </div>
</div></body></html>
"""

PERFORMER_HTML = """
<html><head>
<link rel="canonical" href="https://www.tubeon.com/nl/pornstar/adriana-chechik" />
<title>Adriana Chechik - Pornstar / Channel page - Tubeon.com</title>
</head><body>
<div class="partner-img-wrap">
  <img class="partner-img"
       src="https://g3.tbnpsn.com/media/videos/tmb/1828100/240_180/9.jpg"
       alt="Adriana Chechik">
</div>
<h1 class="title">Adriana Chechik: Pornstar Videos</h1>
</body></html>
"""


def test_parse_video_extracts_tags_metadata_and_relative_date():
    scene = tubeon.parse_video(
        VIDEO_HTML, VIDEO_URL, today=dt.date(2026, 12, 19))
    assert scene["title"] == (
        "Tattooed brunette fulfills her lesbian urges and enjoys a thick cock")
    assert scene["code"] == "162184"
    assert scene["urls"] == [VIDEO_URL]
    assert scene["image"] == (
        "https://g3.tbnpsn.com/media/videos/tmb/162184/player/3.jpg")
    assert scene["studio"] == {"name": "SmutMerchants.com"}
    assert scene["tags"] == [
        {"name": "Babe"},
        {"name": "Lesbian"},
        {"name": "Mature"},
        {"name": "Threesome"},
    ]
    assert scene["date"] == "2017-02-04"


def test_parse_video_keeps_display_tag_names_when_slug_missing():
    markup = """
    <html><head><link rel="canonical" href="https://www.tubeon.com/nl/video/1/x" /></head>
    <body><h1 class="title">Scene</h1>
    <ul class="player-tags"><li><a title="Big Tits">Big Tits</a></li></ul>
    </body></html>
    """
    scene = tubeon.parse_video(markup, "https://www.tubeon.com/nl/video/1/x")
    assert scene["tags"] == [{"name": "Big Tits"}]


def test_parse_scene_list():
    scenes = tubeon.parse_scene_list(SEARCH_HTML)
    assert len(scenes) == 1
    assert scenes[0]["title"] == "Test Scene"
    assert scenes[0]["code"] == "162184"
    assert scenes[0]["urls"] == [
        "https://www.tubeon.com/nl/video/162184/test-scene"]
    assert scenes[0]["duration"] == 895
    assert scenes[0]["image"] == (
        "https://g1.tbnpsn.com/media/videos/tmb/162184/235_132/3.jpg")


def test_fetch_performer(monkeypatch):
    monkeypatch.setattr(tubeon, "http_text", lambda url, proxy=None: PERFORMER_HTML)
    performer = tubeon.fetch_performer(
        "https://www.tubeon.com/nl/pornstar/adriana-chechik")
    assert performer == {
        "name": "Adriana Chechik",
        "urls": ["https://www.tubeon.com/nl/pornstar/adriana-chechik"],
        "image": "https://g3.tbnpsn.com/media/videos/tmb/1828100/240_180/9.jpg",
    }


def test_scene_by_fragment_uses_search_and_hydrates(monkeypatch):
    def fake_http(url, proxy=None):
        if "/video/" in url:
            return VIDEO_HTML
        return SEARCH_HTML

    monkeypatch.setattr(tubeon, "http_text", fake_http)
    scene = tubeon.stash_action("sceneByFragment", {
        "files": [{"path": "/media/Test Scene.mp4"}],
    })
    assert scene["code"] == "162184"
    assert scene["title"] == (
        "Tattooed brunette fulfills her lesbian urges and enjoys a thick cock")
    assert [tag["name"] for tag in scene["tags"]] == [
        "Babe", "Lesbian", "Mature", "Threesome"]
    assert scene["duration"] == 895


def test_scene_by_name_hydrates_leading_cards(monkeypatch):
    def fake_http(url, proxy=None):
        if "/video/" in url:
            return VIDEO_HTML
        return SEARCH_HTML

    monkeypatch.setattr(tubeon, "http_text", fake_http)
    scenes = tubeon.stash_action("sceneByName", {"name": "Test Scene"})
    assert len(scenes) == 1
    assert scenes[0]["title"] == (
        "Tattooed brunette fulfills her lesbian urges and enjoys a thick cock")
    assert scenes[0]["studio"] == {"name": "SmutMerchants.com"}
    assert [tag["name"] for tag in scenes[0]["tags"]] == [
        "Babe", "Lesbian", "Mature", "Threesome"]
    assert scenes[0]["duration"] == 895


def test_scene_by_name_falls_back_to_card_when_hydration_fails(monkeypatch):
    def fake_http(url, proxy=None):
        if "/video/" in url:
            raise tubeon.ScraperError("blocked")
        return SEARCH_HTML

    monkeypatch.setattr(tubeon, "http_text", fake_http)
    scenes = tubeon.stash_action("sceneByName", {"name": "Test Scene"})
    assert len(scenes) == 1
    assert scenes[0]["title"] == "Test Scene"
    assert scenes[0]["code"] == "162184"
    assert scenes[0]["duration"] == 895


def test_stash_scene_by_url_returns_normalised_tags(monkeypatch):
    monkeypatch.setattr(tubeon, "http_text", lambda url, proxy=None: VIDEO_HTML)
    scene = tubeon._stash_result(
        tubeon.stash_action("sceneByURL", {"url": VIDEO_URL}))
    assert [tag["name"] for tag in scene["tags"]] == [
        "Babe", "Lesbian", "Mature", "Threesome"]

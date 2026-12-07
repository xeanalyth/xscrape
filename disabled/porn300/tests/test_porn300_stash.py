import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "porn300_scraper.py"
SPEC = importlib.util.spec_from_file_location("porn300_scraper", SCRAPER)
porn300 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(porn300)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "stash_scene.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "stash_search.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "stash_performer.html").read_text(encoding="utf-8")
PORNSTARS_HTML = (FIXTURES / "stash_pornstars.html").read_text(encoding="utf-8")

VIDEO_URL = "https://www.porn300.com/video/babe-ass-fucked/"
PERFORMER_URL = "https://www.porn300.com/pornstar/lana-rhoades/"
THUMB = (
    "https://pics.servitubes.com/thumbs/3/e/9/4/5/"
    "3e945de0e1e6ee39751430e59dc05402b582f42a.mp4/"
    "3e945de0e1e6ee39751430e59dc05402b582f42a.mp4-30667.jpg"
)


def test_parse_scene():
    scene = porn300.parse_scene(SCENE_HTML, VIDEO_URL)

    assert scene["title"] == "Babe ass fucked"
    assert scene["url"] == VIDEO_URL
    assert scene["date"] == "2026-11-27"
    assert scene["image"] == THUMB
    assert scene["details"].startswith("This brunette babe")
    assert scene["duration"] == 480
    assert scene["studio"] == {
        "name": "Babes",
        "url": "https://www.porn300.com/channel/babes/",
    }
    assert scene["tags"] == [
        {"name": "anal fuck"},
        {"name": "brunette"},
    ]
    assert "performers" not in scene


def test_parse_scene_falls_back_to_player_poster():
    markup = """
        <html><body>
        <video poster="//pics.example/poster.jpg">
          <source src="https://cdn.example/video.mp4" type="video/mp4">
        </video>
        <h2 itemprop="name">Poster scene - Porn300.com</h2>
        <time itemprop="duration" datetime="PT1M2S">
          <strong>1:02</strong>
        </time>
        </body></html>
    """

    scene = porn300.parse_scene(markup, VIDEO_URL)

    assert scene["title"] == "Poster scene"
    assert scene["duration"] == 62
    assert scene["image"] == "https://pics.example/poster.jpg"


def test_parse_scene_list():
    scenes = porn300.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 2
    assert scenes[0]["title"] == "Babe ass fucked"
    assert scenes[0]["url"] == VIDEO_URL
    assert scenes[0]["image"] == (
        "https://pics.porn300.com/thumbs/3/3/3/improved/1.jpg")
    assert scenes[0]["duration"] == 480
    assert scenes[1]["title"] == "Busty local babe ass fucked"
    assert scenes[1]["url"] == (
        "https://www.porn300.com/video/busty-local-babe-ass-fucked/")
    assert scenes[1]["image"] == (
        "https://pics.porn300.com/thumbs/a/2/c/b/d/"
        "a2cbd063265cba0c203970fb369d025572b57e07.mp4/improved/99.jpg")
    assert scenes[1]["duration"] == 1126


def test_parse_scene_list_uses_srcset_when_lazy_attrs_missing():
    markup = """
        <a href="/video/srcset-scene/">
          <figure class="grid__item__img">
            <img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///y=="
                 srcset="https://pics.example/small.jpg 175w,
                         https://pics.example/large.jpg 350w"
                 alt="Srcset scene">
          </figure>
          <h3 class="grid__item__title">Srcset scene</h3>
          <span class="duration-video">1:00</span>
        </a>
    """

    scenes = porn300.parse_scene_list(markup)

    assert scenes == [{
        "title": "Srcset scene",
        "url": "https://www.porn300.com/video/srcset-scene/",
        "image": "https://pics.example/large.jpg",
        "duration": 60,
    }]


@pytest.mark.parametrize("value,expected", [
    ("Babe ass fucked - Porn300.com", "Babe ass fucked"),
    ("Babe ass fucked [Porn300]", "Babe ass fucked"),
    ("Babe.ass.fucked.mp4", "Babe ass fucked"),
])
def test_clean_title(value, expected):
    assert porn300.clean_title(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("PT8M0S", 480),
    ("PT00H14M59S", 899),
    ("8:00", 480),
    ("1h 2m 3s", 3723),
    ("", None),
])
def test_parse_duration(value, expected):
    assert porn300._parse_duration(value) == expected


def test_pick_best_scene():
    scenes = porn300.parse_scene_list(SEARCH_HTML)

    assert porn300.pick_best_scene(scenes, "babe ass fucked") is scenes[0]
    assert porn300.pick_best_scene(
        scenes, "babe ass fucked extended") is scenes[0]
    assert porn300.pick_best_scene([], "anything") is None


def test_meta_allows_apostrophes():
    markup = '<meta name="description" content="Lana\'s scene description">'
    assert porn300._meta(markup, "description") == (
        "Lana's scene description")


def test_parse_performer():
    performer = porn300.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Lana Rhoades"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == (
        "https://pics.porn300.com/misc/"
        "pornstar59899c1f138794.58405091.jpg")
    assert performer["details"].startswith("After a little over a year")


def test_parse_performer_falls_back_to_profile_image():
    markup = """
        <html><body>
        <h2 class="section-header__title section-header__title--pornstar">
          <a href="/pornstar/nina-hartley/">Nina Hartley</a>
        </h2>
        <img class="jsblur blur" src="//pics.example/nina-hartley.jpg">
        </body></html>
    """

    performer = porn300.parse_performer(markup, PERFORMER_URL)

    assert performer["name"] == "Nina Hartley"
    assert performer["image"] == "https://pics.example/nina-hartley.jpg"


def test_performer_index_and_search(monkeypatch):
    monkeypatch.setattr(
        porn300, "http_text", lambda *args, **kwargs: PORNSTARS_HTML)

    entries = porn300.parse_performer_index(PORNSTARS_HTML)
    assert entries == [
        {"name": "Lana Rhoades",
         "url": "https://www.porn300.com/pornstar/lana-rhoades/",
         "image": "https://pics.porn300.com/misc/"
                  "pornstar59899c1f138794.58405091.jpg"},
        {"name": "Lena Paul",
         "url": "https://www.porn300.com/pornstar/lena-paul/",
         "image": "https://pics.porn300.com/misc/pornstar-lena-paul.jpg"},
    ]

    results = porn300.search_performers("lana")
    assert results[0] == {
        "name": "Lana Rhoades",
        "url": "https://www.porn300.com/pornstar/lana-rhoades/",
        "image": "https://pics.porn300.com/misc/"
                 "pornstar59899c1f138794.58405091.jpg",
    }


def test_search_performers_falls_back_to_direct_slug(monkeypatch):
    performer_html = """
        <html><head>
        <link rel="canonical" href="https://www.porn300.com/pornstar/nina-hartley/" />
        </head><body>
        <h2 class="section-header__title section-header__title--pornstar">
        <a href="/pornstar/nina-hartley/">Nina Hartley</a></h2>
        </body></html>
    """

    def fake_http(url, *args, **kwargs):
        if "/pornstars/" in url:
            return "<html></html>"
        return performer_html

    monkeypatch.setattr(porn300, "http_text", fake_http)

    assert porn300.search_performers("Nina Hartley") == [{
        "name": "Nina Hartley",
        "url": "https://www.porn300.com/pornstar/nina-hartley/",
    }]


def test_video_url_helpers():
    assert porn300.video_slug_from(VIDEO_URL) == "babe-ass-fucked"
    assert porn300.video_slug_from(
        "https://www.porn300.com/video/babe-ass-fucked/embed/") == (
            "babe-ass-fucked")
    assert porn300.scene_url_from("babe-ass-fucked") == VIDEO_URL

    with pytest.raises(porn300.ScraperError):
        porn300.video_slug_from("https://example.com/video/babe-ass-fucked/")


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        porn300, "http_text", lambda *args, **kwargs: SCENE_HTML)

    scene = porn300.stash_action("sceneByURL", {"url": VIDEO_URL})

    assert scene["title"] == "Babe ass fucked"
    assert scene["date"] == "2026-11-27"
    assert scene["studio"]["name"] == "Babes"


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        porn300, "http_text", lambda *args, **kwargs: SEARCH_HTML)

    scenes = porn300.stash_action("sceneByName", {"name": "babe ass fucked"})

    assert len(scenes) == 2
    assert scenes[0]["url"] == VIDEO_URL


def test_stash_scene_by_fragment(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return SEARCH_HTML if "/search/" in url else SCENE_HTML

    monkeypatch.setattr(porn300, "http_text", fake_http)

    scene = porn300.stash_action("sceneByFragment", {
        "files": [{"path": "/data/media/Babe ass fucked - Porn300.com.mp4"}],
    })

    assert scene["title"] == "Babe ass fucked"
    assert scene["url"] == VIDEO_URL
    assert scene["duration"] == 480


def test_stash_scene_by_fragment_no_match(monkeypatch):
    monkeypatch.setattr(
        porn300, "http_text", lambda *args, **kwargs: "<html></html>")

    assert porn300.stash_action(
        "sceneByFragment", {"title": "nothing"}) == {}


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        porn300, "http_text", lambda *args, **kwargs: PERFORMER_HTML)

    performer = porn300.stash_action(
        "performerByURL", {"url": PERFORMER_URL})

    assert performer["name"] == "Lana Rhoades"
    assert performer["image"].endswith(".jpg")


def test_stash_performer_by_name(monkeypatch):
    monkeypatch.setattr(
        porn300, "http_text", lambda *args, **kwargs: PORNSTARS_HTML)

    performers = porn300.stash_action(
        "performerByName", {"name": "lana"})

    assert performers[0]["name"] == "Lana Rhoades"


def test_stash_performer_by_fragment_name(monkeypatch):
    def fake_http(url, *args, **kwargs):
        if "/pornstars/" in url:
            return PORNSTARS_HTML
        return PERFORMER_HTML

    monkeypatch.setattr(porn300, "http_text", fake_http)

    performer = porn300.stash_action(
        "performerByFragment", {"name": "Lana Rhoades"})

    assert performer["name"] == "Lana Rhoades"
    assert performer["url"] == PERFORMER_URL

import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "pornmegaload_scraper.py"
SPEC = importlib.util.spec_from_file_location("pornmegaload_scraper", SCRAPER)
pml = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pml)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SCENE_18_HTML = (FIXTURES / "scene_18eighteen.html").read_text(encoding="utf-8")
PERFORMER_HTML = (FIXTURES / "performer.html").read_text(encoding="utf-8")
LISTING_HTML = (FIXTURES / "listing.html").read_text(encoding="utf-8")
MODEL_INDEX_HTML = (FIXTURES / "model_index.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://www.pornmegaload.com/hd-porn-scenes/Blu-Diamond/53895/")
SCENE_18_URL = (
    "https://www.18eighteen.com/xxx-teen-videos/Megan-Salinas/39152/")
PERFORMER_URL = (
    "https://www.pornmegaload.com/porn-models/Brittany-Andrews/422/")


def test_parse_scene():
    scene = pml.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == "Big Texas Anal"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-11-23"
    assert scene["image"] == (
        "https://cdn77.scoreuniverse.com/modeldir/data/posting/"
        "53/895/posting_53895_lg.jpg")
    assert scene["duration"] == 1400
    assert scene["details"].startswith("They say the stars at night")
    assert scene["studio"] == {"name": "Bootylicious Mag"}
    assert scene["performers"] == [
        {
            "name": "Blu Diamond",
            "url": (
                "https://www.pornmegaload.com/porn-models/"
                "Blu-Diamond/6968/"),
        },
        {
            "name": "Juan Largo",
            "url": (
                "https://www.pornmegaload.com/male-performer/"
                "Juan-Largo/8218/"),
            "gender": "MALE",
        },
    ]
    assert {"name": "Anal"} in scene["tags"]
    assert {"name": "Ebony"} in scene["tags"]


def test_parse_scene_on_member_site():
    scene = pml.parse_scene(SCENE_18_HTML, SCENE_18_URL)

    assert scene["title"].startswith("Bitchy MILF Rocks")
    assert scene["date"] == "2026-12-01"
    assert scene["duration"] == 1395
    assert scene["studio"] == {"name": "Naughty Mag"}
    assert [p["name"] for p in scene["performers"]] == [
        "Megan Salinas", "Raven LeChance", "Zoey Foxx"]
    assert all(p["url"].startswith("https://www.18eighteen.com/")
               for p in scene["performers"])


def test_parse_performer():
    performer = pml.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer["name"] == "Brittany Andrews"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == (
        "https://cdn77.scoreuniverse.com/modeldir/data/photos/0/422/"
        "photo_422_xl.jpg")
    assert performer["gender"] == "FEMALE"
    assert performer["ethnicity"] == "White"
    assert performer["hair_color"] == "Blonde"
    assert performer["height"] == "170"
    assert performer["weight"] == "51"
    assert performer["measurements"] == "40-24-34"


def test_parse_scene_list():
    scenes = pml.parse_scene_list(LISTING_HTML, pml.DEFAULT_BASE, limit=3)

    assert len(scenes) == 3
    assert scenes[0]["title"] == "Wet Tits, Plump Cunt"
    assert scenes[0]["url"] == (
        "https://www.pornmegaload.com/hd-porn-scenes/Anna-Beck/45661/")
    assert scenes[0]["duration"] == 1440
    assert scenes[1]["title"] == "Tokyo Pick-Up"
    assert scenes[1]["duration"] == 3480
    assert all(scene["url"].startswith("https://www.pornmegaload.com/")
               for scene in scenes)


@pytest.mark.parametrize("value,expected", [
    ("23:20", 1400),
    ("1:02:03", 3723),
    ("23 mins", 1380),
    ("", None),
])
def test_parse_duration(value, expected):
    assert pml._parse_duration(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("November 23rd, 2026", "2026-11-23"),
    ("December 1st, 2026", "2026-12-01"),
    ("2026-11-23T16:00:00+00:00", "2026-11-23"),
    ("nonsense", None),
])
def test_parse_date(value, expected):
    assert pml._date(value) == expected


def test_url_helpers():
    assert pml.is_scene_url(SCENE_URL)
    assert not pml.is_scene_url(
        "https://www.pornmegaload.com/porn-models/Blu-Diamond/6968/")
    assert pml.is_model_url(PERFORMER_URL)
    assert pml.is_model_url(
        "https://www.pornmegaload.com/male-performer/Juan-Largo/8218/")
    assert pml.domain_from_url(SCENE_18_URL) == "18eighteen.com"

    with pytest.raises(pml.ScraperError):
        pml.domain_from_url("https://example.com/video/1/")


def test_proxy_normalization():
    assert pml._normalize_proxy("socks5://127.0.0.1:1080") == (
        "socks5h://127.0.0.1:1080")
    assert pml._normalize_proxy("http://proxy:8080") == "http://proxy:8080"


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        pml, "http_text", lambda *args, **kwargs: SCENE_HTML)

    scene = pml.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"] == "Big Texas Anal"
    assert scene["duration"] == 1400


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        pml, "http_text", lambda *args, **kwargs: LISTING_HTML)

    scenes = pml.stash_action("sceneByName", {"name": "wet tits"})

    assert scenes[0]["title"] == "Wet Tits, Plump Cunt"


def test_stash_scene_by_fragment(monkeypatch):
    def fake_http(url, *args, **kwargs):
        if "?page=" in url or "/search-es/" in url:
            return LISTING_HTML
        return SCENE_HTML

    monkeypatch.setattr(pml, "http_text", fake_http)

    scene = pml.stash_action("sceneByFragment", {
        "files": [{"path": "/media/Wet Tits, Plump Cunt.mp4"}],
    })

    assert scene["title"] == "Big Texas Anal"
    assert scene["url"] == SCENE_URL


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        pml, "http_text", lambda *args, **kwargs: PERFORMER_HTML)

    performer = pml.stash_action(
        "performerByURL", {"url": PERFORMER_URL})

    assert performer["name"] == "Brittany Andrews"
    assert performer["height"] == "170"


def test_stash_performer_by_name(monkeypatch):
    monkeypatch.setattr(
        pml, "http_text", lambda *args, **kwargs: MODEL_INDEX_HTML)

    performers = pml.stash_action(
        "performerByName", {"name": "Babe Morgan"})

    assert performers[0]["name"] == "Babe Morgan"
    assert performers[0]["url"].endswith("/porn-models/Babe-Morgan/8087/")


def test_stash_performer_by_fragment(monkeypatch):
    profile_html = """
        <html><head>
        <link rel="canonical"
              href="https://www.pornmegaload.com/porn-models/Babe-Morgan/8087/" />
        <meta property="og:image"
              content="https://cdn77.scoreuniverse.com/modeldir/data/photos/8/087/photo_8087.jpg" />
        </head><body><h1>Babe Morgan's Profile</h1></body></html>
    """

    def fake_http(url, *args, **kwargs):
        if "/browse/" in url:
            return MODEL_INDEX_HTML
        return profile_html

    monkeypatch.setattr(pml, "http_text", fake_http)

    performer = pml.stash_action(
        "performerByFragment", {"name": "Babe Morgan"})

    assert performer["name"] == "Babe Morgan"
    assert performer["url"].endswith("/porn-models/Babe-Morgan/8087/")

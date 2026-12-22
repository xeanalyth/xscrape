"""Offline tests for the King Twinks scraper."""

import datetime as dt
import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).resolve().parents[1] / "kingtwinks_scraper.py"
SPEC = importlib.util.spec_from_file_location("kingtwinks_scraper", SCRAPER)
kt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kt)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.kingtwinks.com/view/"
    "gallery-1741021-busty-blonde-alexa-bold-in-a-lovely-bisexual-3some.html"
)
CHANNEL_SCENE_URL = (
    "https://www.kingtwinks.com/view/"
    "gallery-2189024-boyfun-nicolas-alongside-nicolas-greey-at-the-audition.html"
)
PERFORMER_URL = "https://www.kingtwinks.com/pornstar/alexa-bold"
NOW = dt.datetime(2026, 12, 22)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = kt.parse_scene(fixture("scene.html"), SCENE_URL, now=NOW)

    assert scene["title"] == (
        "busty blonde Alexa bold In A lovely bisexual 3some")
    assert scene["code"] == "1741021"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2021-12-23"
    assert scene["image"] == (
        "https://icdn05.kingtwinks.com/63778/3188861_4.jpg")
    assert scene["studio"] == {
        "name": "King Twinks",
        "url": "https://www.kingtwinks.com/",
    }
    assert scene["performers"] == [{
        "name": "Alexa Bold",
        "url": PERFORMER_URL,
    }]
    names = [tag["name"] for tag in scene["tags"]]
    assert names[:5] == ["Anal", "Bisexual", "Blonde", "Cum", "Cumshot"]
    assert "school-uniform" in names
    assert names.count("Anal") == 1
    assert "Alexa Bold" not in names


def test_parse_scene_with_channel_studio():
    scene = kt.parse_scene(
        fixture("scene_channel.html"), CHANNEL_SCENE_URL, now=NOW)

    assert scene["title"] == (
        "BoyFun - Nicolas alongside Nicolas Greey at the audition")
    assert scene["studio"] == {
        "name": "BoyFun",
        "url": "https://www.kingtwinks.com/channels/boyfun",
    }
    assert scene["performers"] == [{
        "name": "Nicolas Greey",
        "url": "https://www.kingtwinks.com/pornstar/nicolas-greey",
    }]
    assert [tag["name"] for tag in scene["tags"]] == ["Audition"]


def test_parse_scene_not_found():
    try:
        kt.parse_scene(fixture("not_found.html"), SCENE_URL, now=NOW)
    except kt.ScraperError:
        pass
    else:
        raise AssertionError("expected ScraperError for a not-found page")


def test_parse_scene_list():
    results = kt.parse_scene_list(fixture("search.html"))

    assert len(results) == 3
    first = results[0]
    assert first["title"] == (
        "blonde teen James Strokes His Needy shlong To sperm!")
    assert first["url"] == (
        "https://www.kingtwinks.com/view/"
        "gallery-2161582-blonde-teen-james-strokes-his-needy-shlong-to-"
        "sperm.html")
    assert first["image"].endswith("/74691/3734501_4.jpg")
    assert first["duration"] == 23 * 60 + 14


def test_search_scenes_builds_search_url(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(kt, "http_text", fake_http)
    results = kt.search_scenes("Blonde", limit=2)

    assert requested == ["https://www.kingtwinks.com/search/Blonde"]
    assert len(results) == 2


def test_scene_for_title_fetches_best_match(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        if "/search/" in url:
            return fixture("search.html")
        return fixture("scene.html")

    monkeypatch.setattr(kt, "http_text", fake_http)
    monkeypatch.setattr(kt, "_image_data_url", lambda *a, **k: "data:image/jpeg;base64,AA==")
    scene = kt.scene_for_title(
        "busty blonde Alexa bold In A lovely bisexual 3some")

    assert len(requested) == 2
    assert "/search/" in requested[0]
    assert requested[1] == SCENE_URL
    assert scene["code"] == "1741021"


def test_fetch_scene_embeds_image(monkeypatch):
    monkeypatch.setattr(kt, "http_text", lambda url, proxy=None: fixture("scene.html"))
    monkeypatch.setattr(
        kt, "_image_data_url",
        lambda url, page_url, cache=None: "data:image/jpeg;base64,AA==")
    scene = kt.fetch_scene(SCENE_URL)
    assert scene["image"] == "data:image/jpeg;base64,AA=="


def test_parse_performer():
    performer = kt.parse_performer(fixture("performer.html"), PERFORMER_URL)
    assert performer == {
        "name": "Alexa Bold",
        "url": PERFORMER_URL,
    }


def test_search_performers_derives_slug(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        return fixture("performer.html")

    monkeypatch.setattr(kt, "http_text", fake_http)
    results = kt.search_performers("Alexa Bold")
    assert requested == [PERFORMER_URL]
    assert results == [{
        "name": "Alexa Bold",
        "urls": [PERFORMER_URL],
    }]


def test_url_helpers():
    assert kt.is_scene_url(SCENE_URL)
    assert kt.is_scene_url("https://kingtwinks.com/view/gallery-1741021.html")
    assert not kt.is_scene_url("https://www.kingtwinks.com/pornstar/alexa-bold")
    assert kt.is_performer_url(PERFORMER_URL)
    assert not kt.is_performer_url(SCENE_URL)
    assert kt.scene_url_from(
        "kingtwinks.com/view/gallery-1741021-slug.html?x=1") == (
        "https://www.kingtwinks.com/view/gallery-1741021-slug.html")
    assert kt.performer_url_from("Alexa Bold") == PERFORMER_URL


def test_relative_date():
    assert kt._relative_date("5 years ago", NOW) == "2021-12-23"
    assert kt._relative_date("3 years ago", NOW) == "2023-12-23"
    assert kt._relative_date("2 weeks ago", NOW) == "2026-12-08"
    assert kt._relative_date("yesterday", NOW) == "2026-12-21"
    assert kt._relative_date("unknown", NOW) is None


def test_stash_action_shape():
    # URL validation and unsupported action handling
    try:
        kt.stash_action("sceneByURL", {"url": "https://example.com/x"})
    except kt.ScraperError:
        pass
    else:
        raise AssertionError("expected ScraperError")
    try:
        kt.stash_action("unknownAction", {})
    except kt.ScraperError:
        pass
    else:
        raise AssertionError("expected ScraperError")

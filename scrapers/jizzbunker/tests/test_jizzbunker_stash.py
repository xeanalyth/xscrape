"""Offline tests for the JizzBunker scraper."""

import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).resolve().parents[1] / "jizzbunker_scraper.py"
SPEC = importlib.util.spec_from_file_location("jizzbunker_scraper", SCRAPER)
jb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(jb)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://jizzbunker.com/2014445/"
    "bisexual-orgy-with-victoria-pure-and-nicole-sweet.html"
)
EMBED_URL = "https://jizzbunker.com/embed/2014445"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = jb.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == (
        "bisexual orgy with victoria pure and nicole sweet")
    assert scene["code"] == "2014445"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2018-08-17"
    assert scene["duration"] == 370
    assert scene["image"] == (
        "https://t6.cdn3x.com/t/480/0002014445/006.jpg")
    names = [tag["name"] for tag in scene["tags"]]
    assert names == [
        "Gay", "Anal", "Bisexual", "Blowjobs", "Group Sex", "Orgy",
    ]
    assert names.count("Anal") == 1
    assert "performers" not in scene
    assert "studio" not in scene


def test_parse_embed_resolves_canonical_scene():
    scene = jb.parse_scene(fixture("embed.html"), EMBED_URL)

    assert scene["title"] == (
        "bisexual orgy with victoria pure and nicole sweet")
    assert scene["code"] == "2014445"
    assert scene["url"] == SCENE_URL
    assert scene["image"] == (
        "https://t0.cdn3x.com/t/480/0002014445/000.jpg")
    assert scene.get("date") is None
    assert scene.get("duration") is None
    assert not scene.get("tags")


def test_parse_scene_not_found():
    try:
        jb.parse_scene(fixture("not_found.html"), SCENE_URL)
    except jb.ScraperError:
        pass
    else:
        raise AssertionError("expected ScraperError for a not-found page")


def test_parse_scene_list():
    results = jb.parse_scene_list(fixture("search.html"), limit=2)

    assert len(results) == 2
    first = results[0]
    assert first["title"] == (
        "Victoria Pure Blonde Gangbang Slut Takes Bukkake Pounding")
    assert first["url"] == (
        "https://jizzbunker.com/6665531/"
        "victoria-pure-blonde-gangbang-slut-takes-bukkake-pounding.html")
    assert first["image"] == (
        "https://t0.cdn3x.com/t/640x360/0006665531/010.jpg")
    assert first["duration"] == 5 * 60 + 21


def test_search_scenes_builds_search_url(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(jb, "http_text", fake_http)
    results = jb.search_scenes("Victoria Pure", limit=2)

    assert requested == [
        "https://jizzbunker.com/search?query=Victoria+Pure"]
    assert len(results) == 2


def test_scene_for_title_fetches_best_match(monkeypatch):
    requested = []

    def fake_http(url, proxy=None):
        requested.append(url)
        if "/search" in url:
            return fixture("search.html")
        return fixture("scene.html")

    monkeypatch.setattr(jb, "http_text", fake_http)
    monkeypatch.setattr(
        jb, "_image_data_url",
        lambda *a, **k: "data:image/jpeg;base64,AA==")
    scene = jb.scene_for_title(
        "Victoria Pure Blonde Gangbang Slut Takes Bukkake Pounding")

    assert len(requested) == 2
    assert requested[0].startswith("https://jizzbunker.com/search?query=")
    assert requested[1] == (
        "https://jizzbunker.com/6665531/"
        "victoria-pure-blonde-gangbang-slut-takes-bukkake-pounding.html")
    assert scene["title"] == (
        "bisexual orgy with victoria pure and nicole sweet")
    assert scene["image"] == "data:image/jpeg;base64,AA=="


def test_fetch_scene_embeds_image(monkeypatch):
    monkeypatch.setattr(
        jb, "http_text", lambda url, proxy=None: fixture("scene.html"))
    monkeypatch.setattr(
        jb, "_image_data_url",
        lambda url, page_url, cache=None: "data:image/jpeg;base64,AA==")
    scene = jb.fetch_scene(SCENE_URL)
    assert scene["image"] == "data:image/jpeg;base64,AA=="


def test_url_helpers():
    assert jb.is_scene_url(SCENE_URL)
    assert jb.is_scene_url(EMBED_URL)
    assert jb.is_scene_url(
        "https://jizzbunker.com/fr/2014445/orgie.html")
    assert jb.is_scene_url("https://jizzbunker.com/fr/embed/2014445")
    assert not jb.is_scene_url("https://jizzbunker.com/search?query=test")
    assert not jb.is_scene_url("https://example.com/2014445/slug.html")
    assert jb.scene_url_from(SCENE_URL + "?x=1#frag") == SCENE_URL
    assert jb.scene_url_from("jizzbunker.com/2014445/slug.html") == (
        "https://jizzbunker.com/2014445/slug.html")
    assert jb.scene_url_from("2014445") == EMBED_URL
    assert jb.is_scene_url(
        "https://jizzbunker2.com/4312939/arab-love.html")
    assert jb.scene_url_from(
        "https://jizzbunker2.com/4312939/arab-love.html") == (
        "https://jizzbunker.com/4312939/arab-love.html")


def test_stash_action_shape():
    try:
        jb.stash_action("sceneByURL", {"url": "https://example.com/x"})
    except jb.ScraperError:
        pass
    else:
        raise AssertionError("expected ScraperError")
    try:
        jb.stash_action("unknownAction", {})
    except jb.ScraperError:
        pass
    else:
        raise AssertionError("expected ScraperError")


def test_stash_result_maps_url_and_tags():
    result = jb._stash_result({
        "title": "Example",
        "url": SCENE_URL,
        "tags": [{"name": "group sex"}, {"name": "Group Sex"}],
    })
    assert result == {
        "title": "Example",
        "urls": [SCENE_URL],
        "tags": [{"name": "Group Sex"}],
    }

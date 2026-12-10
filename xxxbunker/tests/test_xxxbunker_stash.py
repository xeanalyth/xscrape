import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "xxxbunker_scraper.py"
SPEC = importlib.util.spec_from_file_location("xxxbunker_scraper", SCRAPER)
xb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(xb)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://xxxbunker.com/10612459"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = xb.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == (
        "Pregnant Latina MILF Wants Another Baby - "
        "Homemade Hotel Sex With Moodbo")
    assert scene["url"] == SCENE_URL
    assert scene["image"] == "https://xxxbunker.com/10612459.jpg"
    assert scene["duration"] == 639
    assert [t["name"] for t in scene["tags"]] == [
        "Baby", "Homemade", "Hotel", "Latina", "MILF", "Pregnant", "Sex"]


def test_parse_scene_list():
    scenes = xb.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == "Lovely Latina Fingers Her Sweet Pussy"
    assert scenes[0]["url"] == (
        "https://xxxbunker.com/lovely_latina_fingers_her_sweet_pussy")
    assert scenes[0]["duration"] == 120
    assert scenes[2]["url"] == "https://xxxbunker.com/48765"


def test_clean_title():
    assert xb.clean_title(
        "Lovely Latina - XXXBunker.com - XXX Videos [720p].mp4"
    ) == "Lovely Latina"


def test_fetch_scene_rejects_non_scene_path():
    try:
        xb.fetch_scene("https://xxxbunker.com/categories")
    except xb.ScraperError as exc:
        assert "Not an XXXBunker scene URL" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ScraperError")


def test_pick_best():
    items = [{"title": "Lovely Latina 2"}, {"title": "Lovely Latina"}]
    assert xb.pick_best(items, "Lovely Latina") is items[1]


def test_parse_pornstar_index():
    performers = xb.parse_pornstar_index(fixture("pornstars.html"))

    assert performers == [
        {
            "name": "Aaliyah Love",
            "image": "https://thumbs.xxxbunker.com/aaliyah_love.jpg",
        },
        {
            "name": "Aaralyn Barra",
            "image": "https://thumbs.xxxbunker.com/3438323.jpg",
        },
    ]


def test_performer_for_name_searches_letter_pages(monkeypatch):
    pages = {
        "https://xxxbunker.com/pornstars?letter=r": (
            '<title>Pornstars : R : Page 1 of 2</title>'
            '<a href="/search/r"><span class="title">Rachel Rotten</span>'
            '<img data-src="https://thumbs.xxxbunker.com/rachel.jpg"></a>'),
        "https://xxxbunker.com/pornstars/page-2?letter=r": (
            '<title>Page 2 of 2</title>'
            '<a href="/search/r"><span class="title">Riley Reid</span>'
            '<img data-src="https://thumbs.xxxbunker.com/r.jpg"></a>'),
    }
    monkeypatch.setattr(
        xb, "http_text", lambda url, *a, **k: pages[url])

    performer = xb.performer_for_name("Riley Reid")

    assert performer == {
        "name": "Riley Reid",
        "image": "https://thumbs.xxxbunker.com/r.jpg",
    }


def test_performer_for_name_returns_none_for_unknown(monkeypatch):
    monkeypatch.setattr(
        xb, "http_text",
        lambda *a, **k: '<title>Page 1 of 1</title>'
        '<a href="/search/a"><span class="title">Aaliyah Love</span>'
        '<img data-src="https://thumbs.xxxbunker.com/a.jpg"></a>')

    assert xb.performer_for_name("Nobody Here") is None


def test_stash_performer_actions(monkeypatch):
    monkeypatch.setattr(
        xb, "performer_for_name",
        lambda name: {"name": name, "image": "https://example.test/a.jpg"})

    assert xb.stash_action("performerByName", {"name": "Aaliyah Love"}) == [
        {"name": "Aaliyah Love", "image": "https://example.test/a.jpg"}]
    assert xb.stash_action("performerByFragment", {"name": "Aaliyah Love"}) == {
        "name": "Aaliyah Love", "image": "https://example.test/a.jpg"}

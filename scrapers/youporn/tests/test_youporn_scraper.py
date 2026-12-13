import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import youporn_scraper as yp  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.youporn.com/watch/14691129/"
    "bait-bus-straight-guy-tony-douglas-gets-picked-up-on-the-streets-of-"
    "miami-and-tricked/"
)
PERFORMER_URL = "https://www.youporn.com/pornstar/riley-reid/"
NOT_FOUND = (
    "<html><head><title>YouPorn - 404 Page Not Found Desktop</title></head>"
    "<body><h1>WE TRIED</h1></body></html>")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_scene_fields_parse():
    scene = yp.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"].startswith("BAIT BUS - Straight Guy Tony Douglas")
    assert scene["date"] == "2018-07-18"
    assert scene["duration"] == 720
    assert scene["studio"] == {"name": "BaitBus"}
    assert scene["image"].startswith("https://fi1.ypncdn.com/")
    assert scene["urls"] == [SCENE_URL]
    assert scene["details"].startswith("Watch BAIT BUS")


def test_scene_tags_are_normalised():
    scene = yp.parse_scene(fixture("scene.html"), SCENE_URL)

    names = [tag["name"] for tag in scene["tags"]]
    assert "Baitbus" in names
    assert "Bubble Butt" in names
    assert names == sorted(names, key=names.index)


def test_scene_performers_fall_back_to_channel_label():
    scene = yp.parse_scene(fixture("scene.html"), SCENE_URL)

    assert [p["name"] for p in scene["performers"]] == ["Juven"]


def test_performer_fields_parse():
    performer = yp.parse_performer(fixture("performer.html"), PERFORMER_URL)

    assert performer["name"] == "Riley Reid"
    assert performer["birthdate"] == "1991-07-09"
    assert performer["country"] == "United States of America"
    assert performer["height"] == "162"
    assert performer["measurements"] == "32A-25-36"
    assert performer["aliases"] == "riley reed, paige riley"
    assert performer["urls"] == [PERFORMER_URL]
    assert performer["image"].startswith("https://ei.phncdn.com/")


def test_scene_fragment_uses_watch_url(monkeypatch):
    monkeypatch.setattr(yp, "fetch_page", lambda url: fixture("scene.html"))

    result = yp.scene_fragment({"urls": [SCENE_URL]})

    assert result["title"].startswith("BAIT BUS")
    assert result["urls"] == [SCENE_URL]


def test_scene_fragment_searches_by_title(monkeypatch):
    calls = []

    def fake_fetch(url):
        calls.append(url)
        if "/search/" in url:
            return fixture("search.html")
        return fixture("scene.html")

    monkeypatch.setattr(yp, "fetch_page", fake_fetch)

    result = yp.scene_fragment(
        {"title": "Almost Seen by Bus Passenger when She Helped a Stranger "
                  "To Ejaculate on Bus Floor"})

    assert result["title"].startswith("BAIT BUS")
    assert any("/search/" in url for url in calls)


def test_performer_fragment_uses_url(monkeypatch):
    monkeypatch.setattr(yp, "fetch_page", lambda url: fixture("performer.html"))

    result = yp.performer_fragment({"urls": [PERFORMER_URL]})

    assert result["name"] == "Riley Reid"


def test_not_found_pages_return_empty_fragment():
    assert yp.parse_scene(NOT_FOUND, SCENE_URL) == {}
    assert yp.parse_performer(NOT_FOUND, PERFORMER_URL) == {}


def test_stash_scene_name_prints_list(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(
        '{"name": "Almost Seen by Bus Passenger when She Helped a Stranger '
        'To Ejaculate on Bus Floor"}'))
    monkeypatch.setattr(yp, "fetch_page", lambda url: fixture("search.html"))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    assert yp._stash("sceneByName") == 0

    payload = json.loads(out.getvalue())
    assert isinstance(payload, list)
    assert payload[0]["urls"] == ["https://www.youporn.com/watch/220154031/"]


def test_stash_fragment_error_prints_empty_object(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"title": "anything"}'))

    def fail(url):
        raise yp.ScraperError("region blocked")

    monkeypatch.setattr(yp, "fetch_page", fail)
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    assert yp._stash("sceneByQueryFragment") == 0
    assert out.getvalue().strip() == "{}"


def test_stash_name_error_prints_empty_list(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"name": "Riley Reid"}'))

    def fail(url):
        raise yp.ScraperError("region blocked")

    monkeypatch.setattr(yp, "fetch_page", fail)
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    assert yp._stash("sceneByName") == 0
    assert out.getvalue().strip() == "[]"
    assert yp._stash("performerByName") == 0
    assert out.getvalue().strip() == "[]\n[]"


def test_stash_invalid_json_still_prints_json(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("not json"))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    assert yp._stash("sceneByFragment") == 0
    assert out.getvalue().strip() == "{}"


def test_performer_name_results_are_a_list(monkeypatch):
    monkeypatch.setattr(yp, "_performer_search", lambda name: [
        {"name": "Riley Reid", "url": PERFORMER_URL},
        {"name": "Riley Reid", "url": PERFORMER_URL},
    ])

    results = yp.stash_action("performerByName", {"name": "Riley Reid"})

    assert results == [{"name": "Riley Reid", "url": PERFORMER_URL}]


def test_performer_search_ignores_popular_sidebars(monkeypatch):
    markup = """
    <html><body>
      <div class="header"><a href="/pornstar/lana-rhoades/"
        title="Lana Rhoades">Lana Rhoades</a></div>
      <div class="tm_search_result_pornstars">
        <a href="/pornstar/riley-reid/" title="Riley Reid">Riley Reid</a>
      </div>
    </body></html>
    """
    monkeypatch.setattr(yp, "fetch_page", lambda url: markup)

    results = yp._performer_search("Riley Reid")

    assert results == [{"name": "Riley Reid", "url": PERFORMER_URL}]


def test_search_with_no_results_is_a_miss(monkeypatch):
    def missing(url):
        raise yp.ScraperError("Not found", status=404)

    monkeypatch.setattr(yp, "fetch_page", missing)

    assert yp.search_scenes("Nothing matches this") == []


def test_removed_watch_id_is_a_miss(monkeypatch):
    def missing(url):
        raise yp.ScraperError("Not found", status=404)

    monkeypatch.setattr(yp, "fetch_page", missing)

    assert yp.scene_fragment(
        {"urls": ["https://www.youporn.com/watch/3541561/"]}) == {}


def test_missing_performer_is_a_miss(monkeypatch):
    def missing(url):
        raise yp.ScraperError("Not found", status=404)

    monkeypatch.setattr(yp, "fetch_page", missing)

    assert yp.performer_fragment(
        {"urls": ["https://www.youporn.com/pornstar/nobody-here/"]}) == {}


def test_stash_result_renames_url_key():
    assert yp._stash_result({"url": "https://example.com/x"}) == {
        "urls": ["https://example.com/x"]}

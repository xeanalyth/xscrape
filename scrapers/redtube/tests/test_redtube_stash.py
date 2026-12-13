import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "redtube_scraper.py"
SPEC = importlib.util.spec_from_file_location("redtube_scraper", SCRAPER)
rt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rt)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.redtube.com/102090921"
PERFORMER_URL = "https://www.redtube.com/pornstar/marseline+black"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = rt.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == (
        "Won a blowjob on a Blowjob day _ Marseline top porn 2023")
    assert scene["date"] == "2023-06-25"
    assert scene["duration"] == 902
    assert scene["code"] == "102090921"
    assert scene["performers"] == [{"name": "Marseline Black"}]
    tags = [t["name"] for t in scene["tags"]]
    assert tags[:4] == ["Blowjob", "Masturbation", "HD", "Verified Amateurs"]


def test_parse_scene_list():
    scenes = rt.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"].startswith("I cheat on my step-sister")
    assert scenes[0]["url"] == "https://www.redtube.com/191059371"
    assert scenes[0]["duration"] == 944


def test_parse_performer():
    performer = rt.parse_performer(fixture("performer.html"), PERFORMER_URL)
    assert performer["name"] == "Marseline Black"
    assert performer["url"] == PERFORMER_URL
    assert performer["ethnicity"] == "Middle Eastern"
    assert performer["tattoos"] == "Yes"
    assert performer["piercings"] == "Yes"


def test_clean_title():
    assert rt.clean_title(
        "Won a blowjob - RedTube.com - XXX Videos [1080p].mp4"
    ) == "Won a blowjob"


def test_pick_best():
    items = [{"title": "Won a blowjob 2"}, {"title": "Won a blowjob"}]
    assert rt.pick_best(items, "Won a blowjob") is items[1]


def test_pick_best_matches_partial_and_reordered_titles():
    items = [
        {"title": "I surprise my little stepsister with my shirt on"},
        {"title": "Stepbrother's Shower Surprise: Bellatrix Taboo Encounter"},
    ]
    wanted = items[1]
    assert rt.pick_best(items, "stepbrother shower surprise") is wanted
    assert rt.pick_best(items, "shower surprise bellatrix") is wanted
    assert rt.pick_best(items, "bellatrix taboo encounter") is wanted


def test_search_treats_404_as_no_results(monkeypatch):
    def missing(url, *args, **kwargs):
        raise rt.ScraperError("HTTP 404", status=404)

    monkeypatch.setattr(rt, "http_text", missing)

    assert rt.search_scenes("nothing matches this") == []


def test_curl_text_reports_http_status(monkeypatch):
    class Result:
        returncode = 0
        stdout = "<html></html>\n__HTTP_STATUS__404"
        stderr = ""

    monkeypatch.setattr(
        rt.subprocess, "run", lambda *a, **k: Result())

    import pytest
    with pytest.raises(rt.ScraperError) as excinfo:
        rt._curl_text("https://example.test/", "http://proxy:3128")
    assert excinfo.value.status == 404


def test_pick_best_rejects_unrelated_results():
    items = [
        {"title": "Cumming inside my wife's hot friend, every day"},
        {"title": "Son's Best Friend Cums Inside Busty Mom"},
    ]
    assert rt.pick_best(items, "bellatrix taboo encounter") is None

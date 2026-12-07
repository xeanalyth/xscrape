import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "pornslash_scraper.py"
SPEC = importlib.util.spec_from_file_location("pornslash_scraper", SCRAPER)
ps = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ps)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.pornslash.com/watch/P1xNo765gwa"
MODEL_URL = "https://www.pornslash.com/pornstar/lucy-everleigh"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = ps.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"].startswith("owen gray and lucy everleigh")
    assert scene["date"] == "2018-07-23"
    assert scene["duration"] == 1637
    assert scene["image"].endswith("/HxktwMwkzeuQzwkQeoez.jpeg")
    assert scene["performers"] == [
        {"name": "Lucy Everleigh"}, {"name": "Owen Gray"}]
    tags = [t["name"] for t in scene["tags"]]
    assert "big tits" in tags
    assert "daddy" in tags


def test_master_url():
    assert ps.master_url(fixture("scene.html")) == (
        "https://editorial-ltd-friends-oops.trycloudflare.com/master/"
        "HxktwMwkzeuQzwkQeoez")


def test_parse_scene_list():
    scenes = ps.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == (
        "fakeagent - adara love - spanish babe rides agent s cock young")
    assert scenes[0]["url"] == "https://www.pornslash.com/watch/EemD6QJQaxQ"
    assert scenes[0]["duration"] == 1754


def test_parse_performer():
    performer = ps.parse_performer(fixture("model.html"), MODEL_URL)
    assert performer["name"] == "Lucy Everleigh"
    assert performer["url"] == MODEL_URL
    assert performer["image"].endswith("/LbxZeUUpEHN.jpg")


def test_clean_title():
    assert ps.clean_title(
        "fakeagent adara love - PornSlash - XXX Videos [1080p].mp4"
    ) == "fakeagent adara love"


def test_pick_best():
    items = [{"title": "fakeagent adara love 2"},
             {"title": "fakeagent adara love"}]
    assert ps.pick_best(items, "fakeagent adara love") is items[1]

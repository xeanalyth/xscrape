import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "eastboys_scraper.py"
SPEC = importlib.util.spec_from_file_location("eastboys_scraper", SCRAPER)
eb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(eb)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.eastboys.com/tour/eastboys-trailer/3701/"
    "valentin-bonett-handjob-in-medellin"
)
MODEL_URL = "https://www.eastboys.com/actor-from-eastboys/1807/valentin-bonett"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = eb.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == "Valentin Bonett - Handjob in Medellin"
    assert scene["date"] == "2026-02-01"
    assert scene["duration"] == 1008
    assert scene["image"].endswith("/valentin-bonett-03/0.jpg")
    assert scene["performers"] == [{"name": "Valentin Bonett"}]
    assert scene["studio"] == {
        "name": "Eastboys", "url": "https://www.eastboys.com/"}
    names = [t["name"] for t in scene["tags"]]
    assert names[:4] == ["Jerking off", "Muscle worship", "Cumshot", "Outdoor"]


def test_parse_scene_list():
    scenes = eb.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == "Valentin Bonett - Handjob 2"
    assert scenes[0]["duration"] == 1546
    assert scenes[1]["title"] == "Handjob Casting - Valentin Bonett"


def test_parse_performer():
    performer = eb.parse_performer(fixture("model.html"), MODEL_URL)
    assert performer["name"] == "Valentin Bonett"
    assert performer["url"] == MODEL_URL
    assert performer["details"].startswith("Are you looking for Valentin Bonett")


def test_actor_entries():
    entries = eb._actor_entries(fixture("search.html"))
    assert entries[0] == {
        "name": "Valentin Bonett",
        "url": MODEL_URL,
    }


def test_clean_title():
    assert eb.clean_title(
        "Valentin Bonett - Handjob - eastboys.com - XXX Videos.mp4"
    ) == "Valentin Bonett Handjob"


def test_pick_best():
    items = [{"title": "Valentin Bonett Handjob 2"},
             {"title": "Valentin Bonett Handjob"}]
    assert eb.pick_best(items, "Valentin Bonett Handjob") is items[1]

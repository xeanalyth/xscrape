import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "pornbaker_scraper.py"
SPEC = importlib.util.spec_from_file_location("pornbaker_scraper", SCRAPER)
pb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pb)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://pornbaker.com/33976-fantasy-rough-horror-gangbang/"
ACTOR_URL = "https://pornbaker.com/actor/13245-vyxen-steel/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = pb.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "Fantasy Rough Horror Gangbang"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2019-08-16"
    assert scene["image"] == (
        "https://pornbaker.com/storage/2019/08/"
        "fantasy-rough-horror-gangbang.jpg")
    assert scene["duration"] == 309
    assert scene["details"].startswith(
        "You’ve never seen Fantasy Rough Horror Gangbang")
    assert [p["name"] for p in scene["performers"]] == [
        "Tommy Pistol", "Vyxen Steel"]
    assert [t["name"] for t in scene["tags"]] == [
        "big tits", "hardcore", "blonde", "anal", "rough"]


def test_parse_scene_list():
    scenes = pb.parse_scene_list(fixture("search.html"))
    assert len(scenes) == 20
    assert scenes[0]["title"] == (
        "A Late Night creampie Fantasy in Roblox Animation")
    assert scenes[0]["url"] == (
        "https://pornbaker.com/"
        "1134685-a-late-night-creampie-fantasy-in-roblox-animation/")
    assert scenes[0]["duration"] == 120


def test_parse_performer():
    performer = pb.parse_performer(fixture("actor.html"), ACTOR_URL)

    assert performer["name"] == "Vyxen Steel"
    assert performer["url"] == ACTOR_URL
    assert performer["image"] == (
        "https://pornbaker.com/storage/2023/06/"
        "ask-a-porn-star-does-your-family-know-you-do-porn.jpg")
    assert performer["details"].startswith("Watch free 4K porn videos starring")


def test_actor_entries():
    entries = pb._actor_entries(fixture("actors.html"))
    assert {"name": "Riley Reid",
            "url": "https://pornbaker.com/actor/2677-riley-reid/"} in entries


def test_clean_title_removes_downloader_noise():
    assert pb.clean_title(
        "Fantasy Rough Horror Gangbang - PornBaker.com - XXX Videos.mp4"
    ) == "Fantasy Rough Horror Gangbang"


def test_pick_best_prefers_exact_title():
    items = [
        {"title": "Fantasy Rough Horror Gangbang 2"},
        {"title": "Fantasy Rough Horror Gangbang"},
    ]
    assert pb.pick_best(items, "Fantasy Rough Horror Gangbang") is items[1]

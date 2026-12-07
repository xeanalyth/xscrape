import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "darknessporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("darknessporn_scraper", SCRAPER)
ds = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ds)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://darknessporn.com/123418-step-dad-punishes-in-dungeon/"
)
ACTOR_URL = "https://darknessporn.com/actor/11478-lydia-black/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = ds.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "Step Dad Punishes In Dungeon"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2023-08-26"
    assert scene["image"] == (
        "https://darknessporn.com/storage/2023/08/"
        "step-dad-punishes-in-dungeon.jpg")
    assert scene["duration"] == 837
    assert scene["details"] == (
        "Behind closed doors: Step Dad Punishes In Dungeon. "
        "Featuring CNC, Humiliation, Dungeon.")
    assert [p["name"] for p in scene["performers"]] == [
        "Lydia Black", "Rocco Siffredi", "Sergeant Miles"]
    assert [t["name"] for t in scene["tags"]] == [
        "hardcore", "rough", "humiliation", "deepthroat", "tattoo"]


def test_parse_scene_list():
    scenes = ds.parse_scene_list(fixture("search.html"))
    assert len(scenes) == 20
    assert scenes[0]["title"] == "Angry Daddy Fucks His Step Daughter"
    assert scenes[0]["url"] == (
        "https://darknessporn.com/"
        "28616-angry-daddy-fucks-his-step-daughter/")
    assert scenes[0]["duration"] == 120
    assert scenes[1]["title"] == "Step Dad Punishes In Dungeon"
    assert scenes[1]["duration"] == 780


def test_parse_performer():
    performer = ds.parse_performer(fixture("actor.html"), ACTOR_URL)

    assert performer["name"] == "Lydia Black"
    assert performer["url"] == ACTOR_URL
    assert performer["image"] == (
        "https://darknessporn.com/storage/2022/01/Lydia-Black.jpg")
    assert performer["details"].startswith("Lydia Black extreme porn videos")


def test_actor_entries():
    entries = ds._actor_entries(fixture("actors.html"))
    assert {"name": "Riley Reid",
            "url": "https://darknessporn.com/actor/436-riley-reid/"} in entries


def test_clean_title_removes_downloader_noise():
    assert ds.clean_title(
        "Step Dad Punishes In Dungeon - Darknessporn.com - XXX Videos.mp4"
    ) == "Step Dad Punishes In Dungeon"


def test_pick_best_prefers_exact_title():
    items = [
        {"title": "Step Dad Punishes In Dungeon 2"},
        {"title": "Step Dad Punishes In Dungeon"},
    ]
    assert ds.pick_best(items, "Step Dad Punishes In Dungeon") is items[1]

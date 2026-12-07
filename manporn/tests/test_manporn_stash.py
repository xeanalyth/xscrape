import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "manporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("manporn_scraper", SCRAPER)
mp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mp)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://manporn.xxx/videos/3414133/"
    "a-personal-trainer-helps-his-client-get-in-shape-with-some-intense-action/"
)
MODEL_URL = "https://manporn.xxx/models/armond-rizzo/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = mp.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == (
        "A personal trainer helps his client get in shape with some intense action")
    assert scene["date"] == "2026-10-28"
    assert scene["duration"] == 415
    assert scene["image"].endswith("/3414133/preview.mp4.jpg")
    assert scene["studio"] == {"name": "ManPorn", "url": "https://manporn.xxx/"}
    assert [t["name"] for t in scene["tags"]] == [
        "Twink", "Muscle", "Young (18-25)"]


def test_parse_scene_list():
    scenes = mp.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"].startswith("Hardcore desi boy")
    assert scenes[0]["duration"] == 720
    assert scenes[0]["url"].startswith("https://manporn.xxx/videos/3399081/")


def test_parse_performer():
    performer = mp.parse_performer(fixture("model.html"), MODEL_URL)
    assert performer["name"] == "Armond Rizzo"
    assert performer["url"] == MODEL_URL
    assert performer["details"].startswith("Watch pornstar Armond Rizzo")


def test_model_index_entries():
    entries = mp._model_index_entries(fixture("models.html"))
    assert entries[:2] == [
        {"name": "Armond Rizzo",
         "url": "https://manporn.xxx/models/armond-rizzo/"},
        {"name": "Antonio Biaggi",
         "url": "https://manporn.xxx/models/antonio-biaggi/"},
    ]


def test_clean_title():
    assert mp.clean_title(
        "A personal trainer - manporn.xxx - XXX Videos [1080p].mp4"
    ) == "A personal trainer"


def test_pick_best():
    items = [{"title": "A personal trainer 2"},
             {"title": "A personal trainer"}]
    assert mp.pick_best(items, "A personal trainer") is items[1]

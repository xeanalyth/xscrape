import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "xcavy_scraper.py"
SPEC = importlib.util.spec_from_file_location("xcavy_scraper", SCRAPER)
xcavy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(xcavy)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://xcavy.com/videos/1652/"
    "lala-and-the-bizarre-dungeon-gallery/"
)
MODEL_URL = "https://xcavy.com/models/mia-khalifa/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = xcavy.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == (
        "Lala and the Bizarre Dungeon Gallery - hentai bdsm videos")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2020-08-20"
    assert scene["image"] == (
        "https://xcavy.com/contents/videos_screenshots/1000/1652/preview.jpg")
    assert scene["duration"] == 878
    assert "details" not in scene
    names = [tag["name"] for tag in scene["tags"]]
    assert names[:3] == ["Blowjob", "Bukkake", "Compilation"]
    assert "Anime BDSM" in names
    assert "tentical hentai" in names


def test_parse_scene_list():
    scenes = xcavy.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == "bondage ea"
    assert scenes[0]["url"] == "https://xcavy.com/videos/23607/bondage-ea/"
    assert scenes[0]["duration"] == 748
    assert scenes[0]["image"].endswith("/23000/23607/320x180/1.jpg")
    assert scenes[1]["title"] == "Latex Bondage"


def test_parse_performer():
    performer = xcavy.parse_performer(fixture("model.html"), MODEL_URL)

    assert performer["name"] == "Mia Khalifa"
    assert performer["url"] == MODEL_URL
    assert performer["image"] == (
        "https://xcavy.com/contents/models/5124/s2_861_for_is.jpg")
    assert performer["height"] == "157"
    assert performer["weight"] == "55"
    assert performer["details"].startswith("Small in size")


def test_model_index_entries():
    entries = xcavy._model_index_entries(fixture("models.html"))
    assert entries[:3] == [
        {"name": "Leolulu", "url": "https://xcavy.com/models/leolulu/"},
        {"name": "Indigo White", "url": "https://xcavy.com/models/indigo-white/"},
        {"name": "Johnny Sins", "url": "https://xcavy.com/models/johnny-sins/"},
    ]


@pytest.mark.parametrize(
    "value,expected",
    [
        ("5 ft 2 in (157 cm)", 157),
        ("5'2\"", 157),
        ("170", 170),
        ("N/A", None),
    ],
)
def test_height_cm(value, expected):
    assert xcavy._height_cm(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("121 lbs (55 kg)", 55),
        ("121 lbs", 55),
        ("55", 55),
        ("N/A", None),
    ],
)
def test_weight_kg(value, expected):
    assert xcavy._weight_kg(value) == expected


def test_clean_title_removes_downloader_noise():
    assert xcavy.clean_title(
        "Latex Bondage - xcavy.com - XXX Videos [1080p].mp4") == "Latex Bondage"


def test_pick_best_prefers_exact_title():
    items = [
        {"title": "Latex Bondage 2"},
        {"title": "Latex Bondage"},
    ]
    assert xcavy.pick_best(items, "Latex Bondage") is items[1]

import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "tnaflix_scraper.py"
SPEC = importlib.util.spec_from_file_location("tnaflix_scraper", SCRAPER)
tf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tf)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.tnaflix.com/anal-porn/"
    "Petite-anal-babe-rimmed-then-ass-banged/video7555021"
)
PROFILE_URL = "https://www.tnaflix.com/profile/lacey-starr"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = tf.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == "Petite anal babe rimmed then ass banged"
    assert scene["date"] == "2022-07-21"
    assert scene["duration"] == 376
    assert scene["image"].endswith("/7555021/thumbs/12.jpg")
    names = [t["name"] for t in scene["tags"]]
    assert names[:5] == [
        "Anal & Ass Fucking", "Babes Fucking", "Cumshots", "HD Porn",
        "Petite Girls Fucking"]
    assert "rimjob" in names
    assert "21Erotica" not in names


def test_parse_scene_list():
    scenes = tf.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == "TF - ES - FOR MORE LINK IN DM"
    assert scenes[0]["url"].endswith("/video7986397")
    assert scenes[0]["duration"] == 1639
    assert scenes[1]["title"] == "As Panteras Sobrinhas - Morena Brazil"


def test_parse_performer():
    performer = tf.parse_performer(fixture("profile.html"), PROFILE_URL)
    assert performer["name"] == "Lacey Starr"
    assert performer["url"] == PROFILE_URL
    assert performer["image"].endswith("/pornstars/3214985.jpg")


def test_clean_title():
    assert tf.clean_title(
        "Petite anal babe - Tnaflix.com - XXX Videos [1080p].mp4"
    ) == "Petite anal babe"


def test_pick_best():
    items = [{"title": "Petite anal babe 2"},
             {"title": "Petite anal babe"}]
    assert tf.pick_best(items, "Petite anal babe") is items[1]

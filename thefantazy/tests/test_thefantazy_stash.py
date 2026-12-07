import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "thefantazy_scraper.py"
SPEC = importlib.util.spec_from_file_location("thefantazy_scraper", SCRAPER)
tf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tf)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://thefantazy.com/video/5e836692fb59747046875e53")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = tf.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == (
        "Zefirka white - Unplanned Jerk off - Helping my Friend get Cum")
    assert scene["date"] == "2020-03-31"
    assert scene["duration"] == 112
    assert scene["image"].endswith(
        "/thumbnail/a709c2ed46829/w960/0")
    tags = [t["name"] for t in scene["tags"]]
    assert tags[:3] == ["Amateur porn", "Teen", "amateur"]
    assert "studio" not in scene


def test_parse_scene_list():
    scenes = tf.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == "Alicia Trece - Latina - FullHD 1080P"
    assert scenes[0]["url"].endswith(
        "/video/alicia-trece-latina-fullhd-1080p-am2oi7")
    assert scenes[0]["duration"] == 2036
    assert scenes[0]["image"].startswith("https://s.xfantazy.com/")


def test_clean_title():
    assert tf.clean_title(
        "Zefirka white - thefantazy.com - XXX Videos [1080p].mp4"
    ) == "Zefirka white"


def test_pick_best():
    items = [{"title": "Zefirka white 2"}, {"title": "Zefirka white"}]
    assert tf.pick_best(items, "Zefirka white") is items[1]

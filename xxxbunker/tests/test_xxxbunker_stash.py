import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "xxxbunker_scraper.py"
SPEC = importlib.util.spec_from_file_location("xxxbunker_scraper", SCRAPER)
xb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(xb)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://xxxbunker.com/10612459"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = xb.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == (
        "Pregnant Latina MILF Wants Another Baby - "
        "Homemade Hotel Sex With Moodbo")
    assert scene["url"] == SCENE_URL
    assert scene["image"] == "https://xxxbunker.com/10612459.jpg"
    assert scene["duration"] == 639
    assert [t["name"] for t in scene["tags"]] == [
        "Baby", "Homemade", "Hotel", "Latina", "MILF", "Pregnant", "Sex"]


def test_parse_scene_list():
    scenes = xb.parse_scene_list(fixture("search.html"))
    assert scenes[0]["title"] == "Lovely Latina Fingers Her Sweet Pussy"
    assert scenes[0]["url"] == (
        "https://xxxbunker.com/lovely_latina_fingers_her_sweet_pussy")
    assert scenes[0]["duration"] == 120
    assert scenes[2]["url"] == "https://xxxbunker.com/48765"


def test_clean_title():
    assert xb.clean_title(
        "Lovely Latina - XXXBunker.com - XXX Videos [720p].mp4"
    ) == "Lovely Latina"


def test_fetch_scene_rejects_non_scene_path():
    try:
        xb.fetch_scene("https://xxxbunker.com/categories")
    except xb.ScraperError as exc:
        assert "Not an XXXBunker scene URL" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected ScraperError")


def test_pick_best():
    items = [{"title": "Lovely Latina 2"}, {"title": "Lovely Latina"}]
    assert xb.pick_best(items, "Lovely Latina") is items[1]

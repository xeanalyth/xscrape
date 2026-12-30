import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "adultsiterunner_scraper", ROOT / "adultsiterunner_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_new_scene_fixture():
    url = "https://www.boundjocks.com/scene/154-leo-forte-drake-jaden"
    scene = module.parse_scene(
        (FIXTURES / "new_scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Leo Forte & Drake Jaden"
    assert scene["code"] == "154"
    assert scene["duration"] == 1320
    assert "date" not in scene
    assert scene["studio"] == {
        "name": "Bound Jocks", "urls": ["https://boundjocks.com"]}
    assert scene["urls"] == [url]
    assert scene["performers"] == [
        {"name": "Drake Jaden",
         "urls": ["https://www.boundjocks.com/profile/98-drake-jaden"]},
        {"name": "Leo Forte",
         "urls": ["https://www.boundjocks.com/profile/55-leo-forte"]},
    ]
    assert [tag["name"] for tag in scene["tags"]] == [
        "Ass Play", "Flogging", "Jockstraps", "Spanking", "Tit Torture"]
    assert scene["details"].startswith("Bound jock Drake Jaden")
    assert scene["image"] == (
        "https://static.boundjocks.com/_thumbs/7/7/c/d/scn_154_77cdce760330bd3f2b3a3b9a897ac252.jpg")


def test_parse_old_scene_fixture():
    url = "https://www.daddycarl.com/scene/369-the-car-sale"
    scene = module.parse_scene(
        (FIXTURES / "old_scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "The Car Sale"
    assert scene["code"] == "369"
    assert scene["studio"] == {
        "name": "Daddy Carl", "urls": ["https://daddycarl.com"]}
    assert scene["urls"] == [url]
    assert [p["name"] for p in scene["performers"]] == [
        "Ari", "Carl", "Jude Marx"]
    assert scene["performers"][0]["urls"] == [
        "https://www.daddycarl.com/profile/283-ari"]
    assert [tag["name"] for tag in scene["tags"]] == [
        "Anal Cumshot", "Bareback", "Cum Swallowing"]
    assert scene["details"].startswith("Ari and mechanic friend Jude Marx")
    assert scene["image"].endswith("scn_369_89503f0bddceb223e949e34e4df8843e.jpg")


def test_parse_performer_fixture():
    url = "https://www.boundjocks.com/profile/55-leo-forte"
    performer = module.parse_performer(
        (FIXTURES / "performer.html").read_text(encoding="utf-8"), url)
    assert performer["name"] == "Leo Forte"
    assert performer["urls"] == [url]
    assert performer["gender"] == "Male"
    assert performer["height"] == "180"
    assert performer["weight"] == "86"
    assert performer["penis_length"] == "20"
    assert performer["circumcised"] == "Cut"
    assert [tag["name"] for tag in performer["tags"]] == ["Muscular", "Top"]
    assert performer["images"] == [
        "https://static.boundjocks.com/_thumbs/6/3/9/3/mod_55_6393b756746d6f4bb6cde6887e554808.jpg"]


def test_routing_and_fragment_misses():
    assert module.is_scene_url(
        "https://www.boundjocks.com/scene/154-leo-forte-drake-jaden")
    assert module.is_scene_url(
        "https://www.daddycarl.com/scene/369-the-car-sale")
    assert module.is_performer_url(
        "https://www.boundjocks.com/profile/55-leo-forte")
    assert not module.is_scene_url("https://www.boundjocks.com/scenes")
    assert not module.is_scene_url("https://www.boundjocks.com/profile/55-leo-forte")
    assert not module.is_performer_url("https://www.boundjocks.com/scene/154-test")
    assert not module.is_scene_url("https://example.com/scene/1-test")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.performer_fragment({"url": "https://example.com/x"}) == {}


def test_normalises_performer_numeric_fields():
    result = module._stash_result({"name": "x", "height": 180, "weight": 86})
    assert result["height"] == "180"
    assert result["weight"] == "86"


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

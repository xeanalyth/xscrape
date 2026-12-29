import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "corbinfisher_scraper", ROOT / "corbinfisher_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://www.corbinfisher.com/sfw/trailers/Seasons-Breedings.html"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Seasons Breedings"
    assert scene["date"] == "2026-12-25"
    assert scene["duration"] == 1943
    assert scene["studio"] == {"name": "Corbin Fisher"}
    assert scene["image"].startswith("https://cdn42.corbinfisher.com/")
    assert [p["name"] for p in scene["performers"]] == [
        "Camden", "Logan", "Zane"]
    assert "Season's breedings" in scene["details"]


def test_parse_performer_fixture():
    performer = module.parse_performer(
        (FIXTURES / "performer.html").read_text(encoding="utf-8"),
        "https://www.corbinfisher.com/sfw/models/beau.html")
    assert performer["name"] == "Beau"
    assert performer["gender"] == "Male"
    assert performer["hair_color"] == "Brown"
    assert performer["eye_color"] == "Brown"
    assert performer["height"] == "175"
    assert performer["weight"] == "75"
    assert performer["disambiguation"] == "Corbin Fisher"
    assert performer["images"]


def test_routing_and_fragment_miss():
    assert module.is_scene_url(
        "https://www.corbinfisher.com/sfw/trailers/Seasons-Breedings.html")
    assert module.is_performer_url(
        "https://www.corbinfisher.com/sfw/models/beau.html")
    assert not module.is_scene_url("https://example.com/trailers/x.html")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.performer_fragment({"name": "Beau"}) == {}

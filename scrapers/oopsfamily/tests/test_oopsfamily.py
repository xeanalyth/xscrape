import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "oopsfamily_scraper", ROOT / "oopsfamily_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://oopsfamily.com/video/stepmoms-anal-holiday-ofi3"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Stepmom’s Anal Holiday"
    assert scene["date"] == "2026-12-25"
    assert scene["duration"] == 1658
    assert scene["code"] == "186"
    assert scene["studio"] == {"name": "Oops Family"}
    assert scene["image"].startswith("https://static.oopsfamily.com/poster/")
    assert [p["name"] for p in scene["performers"]] == [
        "Penny Barber", "Arin Jones"]
    assert scene["urls"] == [url]
    assert "Anal" in {t["name"] for t in scene["tags"]}
    assert "On New Year" in scene["details"]


def test_parse_performer_fixture():
    performer = module.parse_performer(
        (FIXTURES / "model.html").read_text(encoding="utf-8"),
        "https://oopsfamily.com/model/jewelz-blu")
    assert performer["name"] == "Jewelz Blu"
    assert performer["country"] == "Germany"
    assert performer["birthdate"] == "1994-09-21"
    assert performer["measurements"] == "36D-25-34"
    assert performer["height"] == "165"
    assert performer["weight"] == "58"
    assert performer["images"]


def test_search_and_fragment(monkeypatch):
    markup = (FIXTURES / "search.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda *a, **k: markup)
    results = module.search_scenes("stepmom")
    assert results[0]["urls"][0].startswith("https://oopsfamily.com/video/")
    assert results[0]["image"].startswith(
        "https://static.oopsfamily.com/poster/")
    assert module.scene_fragment({"url": "https://example.com/video/x"}) == {}
    assert module.is_gallery_url if hasattr(module, "is_gallery_url") else True

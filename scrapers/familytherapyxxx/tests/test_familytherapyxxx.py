import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "familytherapyxxx_scraper", ROOT / "familytherapyxxx_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_parse_scene_fixture():
    scene = module.parse_scene(load_fixture("scene.json")[0])
    assert scene["title"] == "Pick Me"
    assert scene["urls"] == ["https://familytherapyxxx.com/pick-me/"]
    assert scene["date"] == "2026-11-01"
    assert scene["studio"] == {"name": "Family Therapy XXX"}
    assert [p["name"] for p in scene["performers"]] == [
        "Lacee Rose", "Britt Blair"]
    assert "Wake up" in scene["details"]
    assert scene["image"]
    names = {tag["name"] for tag in scene["tags"]}
    assert "18 & 19 Years Old" in names


def test_search_and_fragment(monkeypatch):
    fixture = load_fixture("search.json")
    monkeypatch.setattr(module, "get_json", lambda *a, **k: fixture)
    results = module.search_scenes("pick me", limit=1)
    assert results and results[0]["title"] == "Pick Me"
    assert module.scene_from_fragment({"title": "Pick Me"})["urls"][0].endswith(
        "/pick-me/")
    assert module.scene_from_fragment({"url": "https://example.com/scene/"}) == {}


def test_url_routing():
    assert module.is_site_url("https://familytherapyxxx.com/pick-me/")
    assert module.is_site_url("https://momcomesfirst.com/sick-day/")
    assert not module.is_site_url("https://example.com/pick-me/")

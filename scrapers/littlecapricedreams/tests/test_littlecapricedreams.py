import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "littlecapricedreams_scraper", ROOT / "littlecapricedreams_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    scene = module.parse_scene(
        markup, "https://www.littlecaprice-dreams.com/project/povdreams-france-fantasy-jade-jadore/",
        image_loader=lambda url: "https://cdn.example/poster.jpg")
    assert scene["title"] == "POVdreams France Fantasy Jade Jadore"
    assert scene["date"] == "2026-12-27"
    assert scene["studio"] == {"name": "POVdreams"}
    assert scene["image"] == "https://cdn.example/poster.jpg"
    assert [p["name"] for p in scene["performers"]] == [
        "Jade Jadoree", "Marcello Bravo"]
    tags = {tag["name"] for tag in scene["tags"]}
    assert "Ball Sucking" in tags
    assert "Povdreams" not in tags


def test_parse_performer_fixture():
    markup = (FIXTURES / "model.html").read_text(encoding="utf-8")
    performer = module.parse_performer(
        markup,
        "https://www.littlecaprice-dreams.com/model/jade-jadoree/")
    assert performer["name"] == "Jade Jadoree"
    assert performer["country"] == "France"
    assert performer["urls"][0].rstrip("/").endswith("/model/jade-jadoree")


def test_search_uses_wp_json(monkeypatch):
    monkeypatch.setattr(module, "get_json", lambda *a, **k: [{
        "title": {"rendered": "POVdreams France Fantasy Jade Jadore"},
        "link": "https://www.littlecaprice-dreams.com/project/povdreams-france-fantasy-jade-jadore/",
        "_embedded": {"wp:featuredmedia": [{"source_url": "https://cdn.example/p.jpg"}]},
    }])
    results = module.search_scenes("jade")
    assert results[0]["title"] == "POVdreams France Fantasy Jade Jadore"
    assert results[0]["image"] == "https://cdn.example/p.jpg"
    assert module.scene_fragment({"title": "jade"})["urls"][0].startswith(
        "https://www.littlecaprice-dreams.com/project/")


def test_url_routing_and_fragment_miss():
    assert module.is_scene_url("https://www.littlecaprice-dreams.com/project/x/")
    assert module.is_performer_url("https://www.littlecaprice-dreams.com/model/x/")
    assert not module.is_scene_url("https://example.com/project/x/")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}

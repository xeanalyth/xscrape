import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "czechav_scraper", ROOT / "czechav_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://czechcasting.com/video/czech-casting-radka-2742/"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Radka (26)"
    assert scene["code"] == "2742"
    assert scene["date"] == "2011-10-31"
    assert scene["urls"] == [url]
    assert scene["studio"] == {"name": "Czech Casting"}
    assert scene["image"].startswith("https://thumbs.hqmediago.com/")
    assert "Blowjob" in {tag["name"] for tag in scene["tags"]}
    assert scene["details"].startswith("Fasten your seatbelts")


def test_search_and_fragment(monkeypatch):
    markup = (FIXTURES / "search.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda *a, **k: markup)
    results = module.search_scenes("Radka")
    assert results and any("Radka" in item["title"] for item in results)
    assert results[0]["image"].startswith(
        "https://thumbs.hqmediago.com/") and "poster" in results[0]["image"]
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}


def test_routing():
    assert module.is_scene_url(
        "https://czechcasting.com/video/czech-casting-radka-2742/")
    assert module.is_scene_url(
        "https://czechamateurs.com/tour/preview/wet-moravian-pussy/")
    assert not module.is_scene_url("https://example.com/video/x/")

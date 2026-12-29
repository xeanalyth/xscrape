import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "subspaceland_scraper", ROOT / "subspaceland_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://www.subspaceland.com/video/maya-luz/in-the-dark"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "In The Dark"
    assert scene["date"] == "2026-12-12"
    assert scene["studio"] == {"name": "Subspaceland"}
    assert scene["image"] == "https://www.subspaceland.com/sets/562/mov_img/movie_preview.jpg"
    assert scene["performers"] == [{"name": "Maya Luz"}]
    assert "BDSM" in {t["name"] for t in scene["tags"]}


def test_search_fixture(monkeypatch):
    markup = (FIXTURES / "search.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda *a, **k: markup)
    results = module.search_scenes("dark")
    assert len(results) > 1
    assert results[0]["urls"] == [
        "https://www.subspaceland.com/video/maya-luz/in-the-dark"]
    assert results[0]["title"] == "In The Dark"


def test_routing_and_fragment_miss():
    assert module.is_scene_url(
        "https://www.subspaceland.com/video/maya-luz/in-the-dark")
    assert not module.is_scene_url("https://www.subspaceland.com/models")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "mydirtyhobby_scraper", ROOT / "mydirtyhobby_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://www.mydirtyhobby.com/profil/128395501-Alice-black/videos/13543381-kneading-breasts"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "kneading breasts"
    assert scene["date"] == "2026-12-29"
    assert scene["duration"] == 24
    assert scene["code"] == "13543381"
    assert scene["studio"] == {"name": "Alice Black"}
    assert scene["performers"] == [{"name": "Alice Black"}]
    assert scene["image"].startswith("https://cdn1-l-ha-e11.mdhcdn.com/")
    assert "Tiny Titties" in {t["name"] for t in scene["tags"]}
    assert scene["details"]
    assert scene["urls"] == [url]


def test_search_api(monkeypatch):
    data = json.loads((FIXTURES / "search.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(module, "get_json", lambda *a, **k: data)
    results = module.search_scenes("test")
    assert results and results[0]["urls"][0].startswith(
        "https://www.mydirtyhobby.com/profil/")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}


def test_routing():
    assert module.is_scene_url(
        "https://www.mydirtyhobby.com/profil/128395501-Alice-black/videos/13543381-kneading-breasts")
    assert not module.is_scene_url(
        "https://www.mydirtyhobby.com/profil/128395501-Alice-black/videos/13543381")
    assert not module.is_scene_url(
        "https://www.mydirtyhobby.com/profil/128395501-Alice-black/")

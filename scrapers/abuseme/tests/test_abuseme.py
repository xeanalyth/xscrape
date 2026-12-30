import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "abuseme_scraper", ROOT / "abuseme_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://abuseme.net/tie-me-up/"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Tie Me Up!"
    assert scene["date"] == "2023-03-28"
    assert scene["studio"] == {"name": "Abuse Me"}
    assert scene["details"].startswith("Camila Cortez has a fantasy")
    assert scene["image"] == "https://abuseme.net/wp-content/uploads/2023/03/am18869.jpg"
    assert [p["name"] for p in scene["performers"]] == [
        "Camila Cortez", "Peter Green"]
    assert scene["performers"][0]["urls"] == [
        "https://abuseme.net/tag/camila-cortez/"]
    tag_names = {tag["name"] for tag in scene["tags"]}
    assert {"Fantasy", "Rough", "Tied", "Tied Up"} <= tag_names
    assert url in scene["urls"]


def test_parse_legacy_markup():
    url = "https://abuseme.com/video/legacy"
    scene = module.parse_scene(
        (FIXTURES / "legacy_scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Legacy Scene"
    assert scene["date"] == "2010-01-02"
    assert scene["details"] == "An older Abuse Me scene."
    assert scene["image"] == "https://cdn.abuseme.com/legacy.jpg"
    assert [p["name"] for p in scene["performers"]] == [
        "Jane Doe", "John Smith"]
    assert {tag["name"] for tag in scene["tags"]} == {"Rough", "Tied Up"}
    assert scene["urls"] == [url]


def test_search_uses_wp_api(monkeypatch):
    data = json.loads((FIXTURES / "search.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(module, "get_json", lambda *a, **k: data)
    results = module.search_scenes("tie me up")
    assert results and results[0]["title"] == "Tie Me Up!"
    assert results[0]["urls"] == ["https://abuseme.net/tie-me-up/"]
    assert results[0]["image"].endswith("am18869.jpg")


def test_routing_and_fragment_miss():
    assert module.is_scene_url("https://abuseme.net/tie-me-up/")
    assert module.is_scene_url("https://abuseme.com/video/123")
    assert not module.is_scene_url("https://abuseme.net/latest/")
    assert not module.is_scene_url("https://abuseme.net/tag/camila-cortez/")
    assert not module.is_scene_url("https://example.com/video/x")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.scene_fragment({"title": ""}) == {}


def test_normalises_urls_for_stash():
    assert module._stash_result(
        {"title": "x", "url": "https://abuseme.net/x/"})["urls"] == [
        "https://abuseme.net/x/"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

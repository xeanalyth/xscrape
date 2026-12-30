import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

_LOAD = importlib.util.spec_from_file_location(
    "hdporn_scraper", ROOT / "hdporn_scraper.py")
module = importlib.util.module_from_spec(_LOAD)
_LOAD.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://hdporn.com/videos/12345/sample-scene/"
SEARCH_URL = "https://hdporn.com/search/sample/"


def test_parse_scene_fixture():
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert scene["title"] == "Sample Scene"
    assert scene["urls"] == [SCENE_URL]
    assert scene["date"] == "2024-05-17"
    assert scene["studio"] == {"name": "HD Porn"}
    assert scene["details"] == "First paragraph of the scene description."
    assert [p["name"] for p in scene["performers"]] == [
        "Jane Doe", "John Smith"]
    assert [t["name"] for t in scene["tags"]] == ["Outdoor", "4K"]
    assert scene["image"] == "https://hdporn.com/uploads/sample-scene.jpg"


def test_routing():
    assert module.is_scene_url(SCENE_URL)
    assert module.is_scene_url("https://www.hdporn.com/videos/1/title")
    assert not module.is_scene_url("https://hdporn.com/")
    assert not module.is_scene_url("https://hdporn.com/tags/outdoor/")
    assert not module.is_scene_url("https://example.com/videos/1/title")


def test_search_and_fragment(monkeypatch):
    search_html = (FIXTURES / "search.html").read_text(encoding="utf-8")
    scene_html = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    def fake_get_text(url, **kwargs):
        if "/search/" in url:
            return search_html
        assert url == SCENE_URL
        return scene_html

    monkeypatch.setattr(module, "get_text", fake_get_text)
    results = module.search_scenes("sample")
    assert [item["title"] for item in results] == [
        "Sample Scene", "Second Scene"]
    assert results[0]["urls"] == [SCENE_URL]
    assert results[0]["image"].endswith("sample-scene.jpg")
    assert module.search_scenes("") == []

    scene = module.scene_fragment({"title": "Sample Scene"})
    assert scene["title"] == "Sample Scene"
    assert scene["urls"] == [SCENE_URL]
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}


def test_cli_search_and_miss(monkeypatch, capsys):
    monkeypatch.setattr(module, "search_scenes", lambda query: [])
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"name": "sample"}'))
    assert module.main(["--stash", "sceneByName"]) == 0
    assert json.loads(capsys.readouterr().out) == []

    monkeypatch.setattr(sys, "stdin", io.StringIO('{"title": ""}'))
    assert module.main(["--stash", "sceneByQueryFragment"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_package_is_standalone():
    source = (ROOT / "hdporn_scraper.py").read_text(encoding="utf-8")
    assert "run_stash_cli" in source
    assert not (ROOT / "yt_dlp_plugins").exists()

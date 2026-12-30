import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

SPEC = importlib.util.spec_from_file_location(
    "boundheat_scraper", ROOT / "boundheat_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://www.boundheat.com/video/bound-scene"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Bound Scene"
    assert scene["urls"] == [url]
    assert scene["details"] == "Bound and gagged for a long session."
    assert [p["name"] for p in scene["performers"]] == [
        "Performer One", "Performer Two"]
    assert scene["image"] == (
        "https://www.boundheat.com/media/videos/bound-scene/poster.jpg")
    assert scene["studio"] == {"name": "Bound Heat"}


def test_parse_search_fixture_and_network_free_search(monkeypatch):
    results = module.parse_search_results(
        (FIXTURES / "search.html").read_text(encoding="utf-8"))
    assert [item["title"] for item in results] == [
        "Bound Scene", "Second Scene"]
    assert results[0]["urls"] == [
        "https://www.boundheat.com/video/bound-scene"]
    assert results[0]["image"] == (
        "https://www.boundheat.com/images/bound-scene.jpg")
    assert module.search_scenes("") == []
    calls = {}

    def fake_get_text(url, **kwargs):
        calls["url"] = url
        calls["site"] = kwargs.get("site")
        return (FIXTURES / "search.html").read_text(encoding="utf-8")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    results = module.search_scenes("Bound Heat")
    assert len(results) == 2
    assert calls["site"] == "boundheat"
    assert "search=Bound+Heat" in calls["url"]


def test_fragment_flow_and_miss(monkeypatch):
    assert module.scene_fragment({"title": ""}) == {}
    assert module.scene_fragment({"url": "https://example.com/video/x"}) == {}
    cards = module.parse_search_results(
        (FIXTURES / "search.html").read_text(encoding="utf-8"))

    def fake_search(query, limit=20):
        return cards

    def fake_fetch(url):
        return module.parse_scene(
            (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)

    monkeypatch.setattr(module, "search_scenes", fake_search)
    monkeypatch.setattr(module, "fetch_scene", fake_fetch)
    scene = module.scene_fragment({"title": "Bound Scene"})
    assert scene["title"] == "Bound Scene"
    assert scene["urls"] == [
        "https://www.boundheat.com/video/bound-scene"]


def test_routing():
    assert module.is_scene_url("https://www.boundheat.com/video/bound-scene")
    assert module.is_scene_url("https://boundheat.com/video/bound-scene")
    assert not module.is_scene_url("https://www.boundheat.com/")
    assert not module.is_scene_url("https://www.boundheat.com/search?search=x")
    assert not module.is_scene_url("https://example.com/video/bound-scene")


def test_manifest_yaml_and_standalone_source():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: studio" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "supersedes:" in manifest
    text = (ROOT / "boundheat.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByFragment",
                   "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    source = (ROOT / "boundheat_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert not hasattr(module, "SPEC")
    assert not (ROOT / "yt_dlp_plugins").exists()

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

SPEC = importlib.util.spec_from_file_location(
    "bbwhighway_scraper", ROOT / "bbwhighway_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_tour_fixture():
    url = "https://bbwhighway.com/tour/trailers/123/tour-scene.html"
    scene = module.parse_tour_scene(
        (FIXTURES / "tour.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Curvy Tour Scene"
    assert scene["urls"] == [url]
    assert scene["details"] == "A curvy model stars in this tour preview."
    assert scene["date"] == "2025-08-15"
    assert scene["tags"] == [{"name": "BBW"}, {"name": "Big Tits"}]
    assert scene["performers"] == [{
        "name": "Curvy Model",
        "urls": ["https://bbwhighway.com/bbwstore/models/curvy-model.html"],
    }]
    assert scene["image"] == (
        "https://bbwhighway.com/content/tour/contentthumb_full.jpg")
    assert scene["studio"] == {"name": "BBW Highway"}


def test_parse_member_fixture_excludes_listing_blocks():
    url = "https://bbwhighway.com/bbwstore/scenes/123/member-scene.html"
    scene = module.parse_scene(
        (FIXTURES / "member.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Member Scene Title"
    assert scene["urls"] == [url]
    assert scene["date"] == "2025-09-02"
    assert scene["details"] == "A full member update description."
    assert [p["name"] for p in scene["performers"]] == [
        "First Model", "Second Model"]
    assert scene["performers"][0]["urls"] == [
        "https://bbwhighway.com/bbwstore/models/first-model.html"]
    assert scene["tags"] == [{"name": "BBW"}, {"name": "Solo"}]
    assert scene["image"] == (
        "https://bbwhighway.com/content/contentthumb_full.jpg")
    assert scene["studio"] == {"name": "BBW Highway"}


def test_parse_search_fixture_and_network_free_search(monkeypatch):
    results = module.parse_search_results(
        (FIXTURES / "search.html").read_text(encoding="utf-8"))
    assert [item["title"] for item in results] == [
        "First Result", "Second Result"]
    assert results[0]["urls"] == [
        "https://bbwhighway.com/bbwstore/scenes/101/first-result.html"]
    assert results[0]["date"] == "2025-10-01"
    assert results[0]["image"] == (
        "https://bbwhighway.com/content/first_full.jpg")
    assert module.search_scenes("") == []
    calls = {}

    def fake_get_text(url, **kwargs):
        calls["url"] = url
        calls["site"] = kwargs.get("site")
        return (FIXTURES / "search.html").read_text(encoding="utf-8")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    results = module.search_scenes("BBW test")
    assert len(results) == 2
    assert calls["site"] == "bbwhighway"
    assert "query=BBW+test" in calls["url"]


def test_fragment_flow_and_misses(monkeypatch):
    assert module.scene_fragment({"title": ""}) == {}
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    cards = module.parse_search_results(
        (FIXTURES / "search.html").read_text(encoding="utf-8"))

    def fake_search(query, limit=20):
        return cards

    def fake_fetch(url):
        return module.parse_member_scene(
            (FIXTURES / "member.html").read_text(encoding="utf-8"), url)

    monkeypatch.setattr(module, "search_scenes", fake_search)
    monkeypatch.setattr(module, "fetch_scene", fake_fetch)
    scene = module.scene_fragment({"title": "First Result"})
    assert scene["title"] == "Member Scene Title"
    assert scene["urls"] == [
        "https://bbwhighway.com/bbwstore/scenes/101/first-result.html"]
    assert module.scene_query_fragment(
        {"url": "https://bbwhighway.com/bbwstore/scenes/101/first-result.html"}
    )["urls"] == [
        "https://bbwhighway.com/bbwstore/scenes/101/first-result.html"]


def test_age_gate_and_routing():
    gate = (FIXTURES / "age_gate.html").read_text(encoding="utf-8")
    assert module.parse_tour_scene(gate) == {}
    assert module.parse_member_scene(gate) == {}
    assert module.is_scene_url(
        "https://bbwhighway.com/tour/trailers/123/tour-scene.html")
    assert module.is_scene_url(
        "https://bbwhighway.com/bbwstore/scenes/123/member-scene.html")
    assert not module.is_scene_url("https://bbwhighway.com/")
    assert not module.is_scene_url("https://bbwhighway.com/tour/trailers/")
    assert not module.is_scene_url(
        "https://bbwhighway.com/bbwstore/search.php?query=x")
    assert not module.is_scene_url("https://example.com/tour/trailers/x")


def test_manifest_yaml_and_standalone_source():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: studio" in manifest
    assert "  preferred_phase: 2" in manifest
    text = (ROOT / "bbwhighway.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByFragment",
                   "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    source = (ROOT / "bbwhighway_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert not hasattr(module, "SPEC")
    assert not (ROOT / "yt_dlp_plugins").exists()

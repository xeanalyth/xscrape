import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

SPEC = importlib.util.spec_from_file_location(
    "boycrush_scraper", ROOT / "boycrush_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = ("https://tour.boycrush.com/boy-crush-watch-gay-movies/"
           "bc290_andy_tyson/Andy--Tyson-Make-Love?nats=tracking")
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Andy & Tyson Make Love"
    assert scene["urls"] == [
        "https://tour.boycrush.com/boy-crush-watch-gay-movies/"
        "bc290_andy_tyson/Andy--Tyson-Make-Love"]
    assert scene["date"] == "2026-12-18"
    assert scene["details"].startswith("This scene starts out with sensual")
    assert scene["image"] == (
        "https://c741015157.mjedge.net/bc/largethumbs/"
        "bc290_andy_tyson-718x404.jpg")
    assert scene["code"] == "bc290"
    assert scene["studio"] == {"name": "BoyCrush"}
    assert scene["performers"] == [
        {
            "name": "Andy Kay",
            "urls": [
                "https://tour.boycrush.com/boy-crush-gay-boy/AndyKay/"
                "Andy+Kay/1410"],
        },
        {
            "name": "Tyson Corrigan",
            "urls": [
                "https://tour.boycrush.com/boy-crush-gay-boy/TysonCorrigan/"
                "Tyson+Corrigan/1427"],
        },
    ]
    assert [tag["name"] for tag in scene["tags"]] == [
        "Fucking", "Trimmed", "Cut", "Muscular", "Cum Eating", "Big Dick"]


def test_studio_mapping_for_other_network_brand():
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8").replace(
        "/bc/largethumbs/bc290_", "/bt/largethumbs/bt070_")
    scene = module.parse_scene(
        markup,
        "https://tour.boycrush.com/boy-crush-watch-gay-movies/"
        "bt070_noah_patrick/Example")
    assert scene["code"] == "bt070"
    assert scene["studio"] == {"name": "BareTwinks"}


def test_routing_fragment_and_network_free_fetch(monkeypatch):
    url = ("https://tour.boycrush.com/boy-crush-watch-gay-movies/"
           "bc290_andy_tyson/Andy--Tyson-Make-Love")
    assert module.is_scene_url(url)
    assert not module.is_scene_url(
        "https://tour.boycrush.com/boy-crush-watch-gay-movies/")
    assert not module.is_scene_url("https://tour.boycrush.com/")
    assert not module.is_scene_url(
        "https://example.com/boy-crush-watch-gay-movies/a/b")
    assert module.scene_fragment({"title": ""}) == {}
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    calls = {}

    def fake_get_text(url, **kwargs):
        calls["site"] = kwargs.get("site")
        calls["headers"] = kwargs.get("headers")
        return (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.scene_fragment({"url": url})
    assert scene["title"] == "Andy & Tyson Make Love"
    assert calls["site"] == "boycrush"
    assert calls["headers"] is None


def test_manifest_yaml_and_standalone_source():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: network" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "supersedes:" in manifest
    text = (ROOT / "boycrush.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    source = (ROOT / "boycrush_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert not hasattr(module, "SPEC")
    assert not (ROOT / "yt_dlp_plugins").exists()

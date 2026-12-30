import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

SPEC = importlib.util.spec_from_file_location(
    "bondagecafe_scraper", ROOT / "bondagecafe_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = ("https://bondagecafe.com/updates/"
           "wmbcv-0441-Emily-Addison-A-Change-of-Color.html")
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "wmbcv-0441: Emily Addison - A Change of Color"
    assert scene["urls"] == [url]
    assert scene["date"] == "2026-12-22"
    assert scene["details"].startswith("Emily decided that she was ready")
    assert scene["tags"] == [
        {"name": "Ball Gag"}, {"name": "Corset"},
        {"name": "Crotch Strap"}, {"name": "Elbows Together"},
    ]
    assert scene["performers"] == [{
        "name": "Emily Addison",
        "urls": ["https://bondagecafe.com/models/EmilyAddison.html"],
    }]
    assert scene["image"] == (
        "https://www.bondagecafe.com/content/0400-0499/wmbcv-0441/0.jpg")
    assert scene["studio"] == {"name": "BondageCafe"}


def test_routing_and_fragment_miss(monkeypatch):
    assert module.is_scene_url(
        "https://bondagecafe.com/updates/wmbcv-0441-Example.html")
    assert module.is_scene_url(
        "https://www.bondagecafe.com/updates/wmbcv-0441-Example.html")
    assert not module.is_scene_url("https://bondagecafe.com/")
    assert not module.is_scene_url(
        "https://bondagecafe.com/models/EmilyAddison.html")
    assert not module.is_scene_url(
        "https://example.com/updates/wmbcv-0441-Example.html")
    assert module.scene_fragment({"title": ""}) == {}
    assert module.scene_fragment(
        {"url": "https://bondagecafe.com/models/EmilyAddison.html"}) == {}
    calls = {}

    def fake_get_text(url, **kwargs):
        calls["site"] = kwargs.get("site")
        return (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    url = ("https://bondagecafe.com/updates/"
           "wmbcv-0441-Emily-Addison-A-Change-of-Color.html")
    assert module.scene_fragment({"url": url})["title"].startswith("wmbcv-0441")
    assert calls["site"] == "bondagecafe"


def test_manifest_yaml_and_standalone_source():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: studio" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "supersedes:" in manifest
    text = (ROOT / "bondagecafe.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    source = (ROOT / "bondagecafe_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert not hasattr(module, "SPEC")
    assert not (ROOT / "yt_dlp_plugins").exists()

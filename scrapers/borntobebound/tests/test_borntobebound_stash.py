import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

SPEC = importlib.util.spec_from_file_location(
    "borntobebound_scraper", ROOT / "borntobebound_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://borntobebound.com/updates/?p=80424"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == (
        "The police won’t help you sweetheart they work for me! "
        "continued storyline from 5/30/26")
    assert scene["urls"] == [url]
    assert scene["code"] == "80424"
    assert scene["date"] == "2026-09-12"
    assert scene["details"].startswith("Rich equestrian Adara Jordin")
    assert "right click here" not in scene["details"]
    assert "run time" not in scene["details"].lower()
    assert scene["image"] == (
        "https://borntobebound.com/updates/wp-content/uploads/2026/09/"
        "adarapart2redleatherTimeline-13_01_01_04_02.jpg")
    assert [p["name"] for p in scene["performers"]][:2] == [
        "Adara Jordin", "big tits"]
    assert scene["tags"][0] == {"name": "Adara Jordin"}
    assert scene["tags"][1] == {"name": "Big Tits"}
    assert scene["studio"] == {"name": "Born to be Bound"}


def test_routing_and_fragment_miss(monkeypatch):
    assert module.is_scene_url(
        "https://borntobebound.com/updates/?p=80424")
    assert module.is_scene_url(
        "https://borntobebound.com/updates/some-post-title/")
    assert not module.is_scene_url("https://borntobebound.com/updates/")
    assert not module.is_scene_url(
        "https://borntobebound.com/updates/?tag=adara-jordin")
    assert not module.is_scene_url(
        "https://borntobebound.com/updates/?attachment_id=80427")
    assert not module.is_scene_url("https://borntobebound.com/")
    assert not module.is_scene_url(
        "https://example.com/updates/?p=80424")
    assert module.scene_fragment({"title": ""}) == {}
    assert module.scene_fragment(
        {"url": "https://borntobebound.com/updates/"}) == {}
    calls = {}

    def fake_get_text(url, **kwargs):
        calls["site"] = kwargs.get("site")
        return (FIXTURES / "scene.html").read_text(encoding="utf-8")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    url = "https://borntobebound.com/updates/?p=80424"
    assert module.scene_fragment({"url": url})["code"] == "80424"
    assert calls["site"] == "borntobebound"


def test_manifest_yaml_and_standalone_source():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: studio" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "supersedes:" in manifest
    text = (ROOT / "borntobebound.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    source = (ROOT / "borntobebound_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert not hasattr(module, "SPEC")
    assert not (ROOT / "yt_dlp_plugins").exists()

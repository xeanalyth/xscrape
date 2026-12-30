import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
_spec = importlib.util.spec_from_file_location(
    "cuckoldwish_scraper", ROOT / "cuckoldwish_scraper.py")
module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://cuckoldwish.com/videos/"
    "nerd-irogenia-first-anal-bbc-part-1-of-2-177.html")


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: studio" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest


def test_yaml_declares_expected_script_actions():
    text = (ROOT / "cuckoldwish.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text


def test_parse_scene_fixture():
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    scene = module.parse_scene(markup, SCENE_URL)
    assert scene["title"] == "Nerd Irogenia First Anal BBC Part 1 of 2"
    assert scene["date"] == "2026-12-24"
    assert scene["urls"] == [SCENE_URL]
    assert scene["studio"] == {"name": "Cuckoldwish"}
    assert scene["image"].startswith("https://cdn.cuckoldwish.com/")
    assert scene["details"].startswith("Irogenia's first anal BBC scene")
    assert scene["performers"] == [{
        "name": "Irogénia",
        "urls": ["https://cuckoldwish.com/models/irogenia-40.html"],
    }]
    tag_names = {tag["name"] for tag in scene["tags"]}
    assert {"Anal Orgasm", "Bonus", "Creamy Pussy",
            "Record For Husband", "Amateur", "Anal", "BBC"} <= tag_names
    assert "Ignored Header Tag" not in tag_names


def test_routing_and_fragment_miss():
    assert module.is_scene_url(SCENE_URL)
    assert not module.is_scene_url("https://cuckoldwish.com/videos/")
    assert not module.is_scene_url("https://cuckoldwish.com/tags/anal/")
    assert not module.is_scene_url("https://example.com/videos/x.html")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.scene_fragment({"title": "Nerd Irogenia"}) == {}


def test_fetch_scene_and_fragment(monkeypatch, capsys):
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    calls = []

    def fake_get_text(url, **kwargs):
        calls.append((url, kwargs))
        return markup

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.scene_fragment({"url": SCENE_URL})
    assert scene["title"] == "Nerd Irogenia First Anal BBC Part 1 of 2"
    assert scene["urls"] == [SCENE_URL]
    assert calls[0][1]["site"] == "cuckoldwish"

    monkeypatch.setattr(sys, "stdin", io.StringIO(
        json.dumps({"url": SCENE_URL})))
    assert module.main(["--stash", "sceneByQueryFragment"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["date"] == "2026-12-24"


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

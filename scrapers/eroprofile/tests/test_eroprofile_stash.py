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
    "eroprofile_scraper", ROOT / "eroprofile_scraper.py")
module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.eroprofile.com/m/videos/view/"
    "Amateur-Sexy-SLUt-raw-and-filthy?lang=en")


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: aggregator" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest


def test_yaml_declares_expected_script_actions():
    text = (ROOT / "eroprofile.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text


def test_parse_scene_fixture():
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    scene = module.parse_scene(markup, SCENE_URL)
    assert scene["title"] == "Amateur Sexy SLUt raw and filthy."
    assert scene["urls"] == [
        "https://www.eroprofile.com/m/videos/view/"
        "Amateur-Sexy-SLUt-raw-and-filthy"]
    assert scene["date"] == "2026-12-30"
    assert scene["tags"] == [{"name": "Swingers / Gangbang"}]
    assert scene["image"].startswith(
        "https://s.cdn.eroprofile.com/videos/p/1931/")
    assert scene["studio"] == {
        "name": "EroProfile", "url": "https://www.eroprofile.com/"}
    assert scene["performers"] == [{
        "name": "Biguyliverpool",
        "urls": ["https://www.eroprofile.com/Biguyliverpool"],
    }]


def test_routing_and_fragment_miss():
    assert module.is_scene_url(SCENE_URL)
    assert module.is_scene_url(
        "https://m.eroprofile.com/p/videos/view/"
        "Amateur-Sexy-SLUt-raw-and-filthy")
    assert not module.is_scene_url("https://www.eroprofile.com/m/videos/home")
    assert not module.is_scene_url("https://example.com/m/videos/view/x")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.scene_fragment({"title": "Amateur"}) == {}


def test_fetch_scene_and_cli(monkeypatch, capsys):
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    calls = []

    def fake_get_text(url, **kwargs):
        calls.append((url, kwargs))
        return markup

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.fetch_scene(SCENE_URL)
    assert scene["performers"][0]["name"] == "Biguyliverpool"
    assert calls[0][1]["site"] == "eroprofile"

    monkeypatch.setattr(sys, "stdin", io.StringIO(
        json.dumps({"url": SCENE_URL})))
    assert module.main(["--stash", "sceneByURL"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["date"] == "2026-12-30"
    assert data["tags"] == [{"name": "Swingers / Gangbang"}]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

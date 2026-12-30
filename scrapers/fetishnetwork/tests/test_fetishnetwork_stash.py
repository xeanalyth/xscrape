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
    "fetishnetwork_scraper", ROOT / "fetishnetwork_scraper.py")
module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://fetishnetwork.com/t2/showgal.php?"
    "g=content/flash/p0019_s0108//p0019_s0108_0009_xeena_mae_video/40390/"
    "819_1&s=1098")


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: network" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest


def test_yaml_declares_expected_script_actions():
    text = (ROOT / "fetishnetwork.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text


def test_parse_scene_fixture():
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    scene = module.parse_scene(markup, SCENE_URL)
    assert scene["title"] == "Punishing The Prostitute"
    assert scene["urls"] == [SCENE_URL]
    assert scene["date"] == "2024-04-05"
    assert scene["details"].startswith(
        "Sexy-ass redheaded call-girl Xeena Mae")
    assert "Description:" not in scene["details"]
    assert scene["image"] == (
        "https://www.fetishnetwork.com/t2/content/flash/p0019_s0108/"
        "p0019_s0108_0009_xeena_mae_video/thumbs/01.jpg")
    assert scene["studio"] == {"name": "BrutalPOV"}
    assert scene["tags"] == [{"name": "Bondage / BDSM"}]
    assert scene["performers"] == [{"name": "Xeena Mae"}]


def test_routing_and_fragment_miss():
    assert module.is_scene_url(SCENE_URL)
    assert module.is_scene_url(
        "https://www.fetishnetwork.com/t2/showgal/example")
    assert not module.is_scene_url("https://fetishnetwork.com/")
    assert not module.is_scene_url("https://example.com/t2/showgal.php")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.scene_fragment({"title": "Punishing"}) == {}


def test_fetch_scene_uses_browser_default_headers(monkeypatch, capsys):
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    calls = []

    def fake_get_text(url, **kwargs):
        calls.append((url, kwargs))
        return markup

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.fetch_scene(SCENE_URL)
    assert scene["title"] == "Punishing The Prostitute"
    assert calls[0][1] == {"site": "fetishnetwork"}

    monkeypatch.setattr(sys, "stdin", io.StringIO(
        json.dumps({"url": SCENE_URL})))
    assert module.main(["--stash", "sceneByURL"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["date"] == "2024-04-05"
    assert data["urls"] == [SCENE_URL]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

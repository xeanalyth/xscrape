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
    "letthemwatch_scraper", ROOT / "letthemwatch_scraper.py")
module = importlib.util.module_from_spec(_LOAD)
_LOAD.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://letthemwatch.com/trailers/"
    "LTW1014-FabianZantosStevenBlanco.html")


def test_parse_scene_fixture():
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert scene["title"] == "Let Them Watch: Park of Desire"
    assert scene["urls"] == [SCENE_URL]
    assert scene["date"] == "2026-12-22"
    assert scene["studio"] == {"name": "Let Them Watch"}
    assert scene["details"].startswith("The homie Juven and Fabian Zantos")
    assert scene["image"] == (
        "https://letthemwatch.com/content//contentthumbs/69/39/"
        "16939-1x.jpg")
    assert scene["duration"] == 23 * 60 + 54
    assert [p["name"] for p in scene["performers"]] == [
        "Fabian Zantos",
        "Juven - Let Them Watch Exclusive",
        "Steven Blanco",
    ]
    assert scene["performers"][0]["urls"] == [
        "https://letthemwatch.com/models/FabianZantos.html"]
    assert "Bareback" in {t["name"] for t in scene["tags"]}


def test_routing_and_network_sites():
    assert module.is_scene_url(SCENE_URL)
    assert module.is_scene_url(
        "https://cumdumpvan.com/trailers/12-Sample-Scene.html")
    assert not module.is_scene_url("https://letthemwatch.com/")
    assert not module.is_scene_url(
        "https://letthemwatch.com/categories/tags.html")
    assert not module.is_scene_url("https://example.com/trailers/x.html")
    assert module._code_from_url(
        "https://letthemwatch.com/trailers/24-Sample.html") == "24"


def test_fetch_and_fragment(monkeypatch):
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda *a, **k: markup)
    assert module.fetch_scene(SCENE_URL)["title"] == (
        "Let Them Watch: Park of Desire")
    assert module.scene_fragment(
        {"urls": [SCENE_URL]})["title"] == "Let Them Watch: Park of Desire"
    assert module.scene_fragment({"title": "anything"}) == {}
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}


def test_cli_fragment_miss(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"title": ""}'))
    assert module.main(["--stash", "sceneByFragment"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_package_is_standalone():
    source = (ROOT / "letthemwatch_scraper.py").read_text(encoding="utf-8")
    assert "run_stash_cli" in source
    assert not (ROOT / "yt_dlp_plugins").exists()

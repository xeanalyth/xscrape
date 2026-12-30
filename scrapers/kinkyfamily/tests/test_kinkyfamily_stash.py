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
    "kinkyfamily_scraper", ROOT / "kinkyfamily_scraper.py")
module = importlib.util.module_from_spec(_LOAD)
_LOAD.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://kinkyfamily.com/index.php/main/view_movie/238/"
    "daddy-stepdaughter-shenanigans")


def test_parse_scene_fixture():
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert scene["title"] == "Daddy-stepdaughter shenanigans"
    assert scene["urls"] == [SCENE_URL]
    assert scene["studio"] == {"name": "kinkyfamily"}
    assert scene["image"] == (
        "https://cdn2.kinkyfamily.com/content/thumbs/version1/"
        "twkf047-5b.jpg")
    assert scene["details"].startswith("It all started when I bought")
    assert "Description:" not in scene["details"]


def test_parse_optional_metadata():
    url = (
        "https://kinkyfamily.com/index.php/main/view_movie/999/"
        "sample-scene?utm_source=test")
    scene = module.parse_scene(
        (FIXTURES / "scene_extras.html").read_text(encoding="utf-8"), url)
    assert scene["urls"] == [
        "https://kinkyfamily.com/index.php/main/view_movie/999/sample-scene"]
    assert scene["date"] == "2024-06-02"
    assert scene["details"] == "A short scene description."
    assert [p["name"] for p in scene["performers"]] == ["Jane Doe"]
    assert scene["performers"][0]["urls"] == [
        "https://kinkyfamily.com/models/jane-doe.html"]
    assert [t["name"] for t in scene["tags"]] == ["Outdoor"]


def test_routing_and_fragment(monkeypatch):
    assert module.is_scene_url(SCENE_URL)
    assert not module.is_scene_url("https://kinkyfamily.com/")
    assert not module.is_scene_url("https://example.com/view_movie/238/x")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}

    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda *a, **k: markup)
    scene = module.fetch_scene(SCENE_URL)
    assert scene["title"] == "Daddy-stepdaughter shenanigans"


def test_cli_fragment_miss(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"title": "unknown"}'))
    assert module.main(["--stash", "sceneByFragment"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_package_is_standalone():
    source = (ROOT / "kinkyfamily_scraper.py").read_text(encoding="utf-8")
    assert "run_stash_cli" in source
    assert not (ROOT / "yt_dlp_plugins").exists()

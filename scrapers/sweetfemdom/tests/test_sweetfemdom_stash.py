import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "sweetfemdom_scraper", ROOT / "sweetfemdom_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://sweetfemdom.com/videos/the_professor_gets_pegged"


def test_parse_scene_fixture():
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert scene["title"] == "The professor gets pegged"
    assert scene["urls"] == [SCENE_URL]
    assert scene["date"] == "2023-11-26"
    assert scene["details"] == "A professor gets pegged by a dominant woman."
    assert scene["tags"] == [
        {"name": "Anal"}, {"name": "Femdom"}, {"name": "Blonde"}]
    assert [p["name"] for p in scene["performers"]] == [
        "Cassidy Luxe", "The Professor"]
    assert scene["performers"][0]["urls"] == [
        "https://sweetfemdom.com/models/cassidy-luxe"]
    assert scene["image"].startswith("https://cdnstatic.imctransfer.com/")
    assert scene["studio"] == {"name": "SweetFemdom"}
    assert scene["duration"] == 996


def test_routing_and_fragments(monkeypatch):
    assert module.is_scene_url(SCENE_URL)
    assert module.is_scene_url(
        "https://sweetfemdom.com/detail/another_scene")
    assert not module.is_scene_url("https://sweetfemdom.com/videos")
    assert not module.is_scene_url("https://example.com/videos/x")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    monkeypatch.setattr(module, "fetch_scene", lambda url: {"title": "S"})
    assert module.scene_fragment({"url": SCENE_URL}) == {"title": "S"}


def test_cli_scene_by_url(monkeypatch, capsys):
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda url, **kw: markup)
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))
    assert module.main(["--stash", "sceneByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["title"] == "The professor gets pegged"
    assert result["studio"] == {"name": "SweetFemdom"}
    assert result["urls"] == [SCENE_URL]

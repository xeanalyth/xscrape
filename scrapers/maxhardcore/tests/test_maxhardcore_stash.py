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
    "maxhardcore_scraper", ROOT / "maxhardcore_scraper.py")
module = importlib.util.module_from_spec(_LOAD)
_LOAD.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://max-hardcore.com/video/movie-preview-paisley-gets-solorized-"
    "for-smoking-by-max-hardcore-in-spooky-park-2434.html"
)


def test_parse_scene_fixture():
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert scene["title"] == (
        "Paisley Gets Solorized for Smoking by Max Hardcore In Spooky Park!")
    assert scene["urls"] == [SCENE_URL]
    assert scene["date"] == "2017-03-28"
    assert scene["studio"] == {"name": "Max-Hardcore"}
    assert [item["name"] for item in scene["performers"]] == [
        "Paisley Hunter", "Max Hardcore"]
    assert "Smoking" in {tag["name"] for tag in scene["tags"]}
    assert scene["image"].startswith("https://www.max-hardcore.com:444/")
    assert scene["details"].startswith("Pretty Paisley")


def test_title_prefixes_and_routing():
    assert module._clean_title("FREE PREVIEW - Scene Name") == "Scene Name"
    assert module._clean_title("MOVIE PREVIEW - Scene Name") == "Scene Name"
    assert module.is_scene_url(SCENE_URL)
    assert not module.is_scene_url("https://max-hardcore.com/pornstars/x.html")
    assert not module.is_scene_url("https://example.com/video/x.html")


def test_fetch_and_fragment(monkeypatch):
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    calls = []

    def fake_get_text(url, **kwargs):
        calls.append(url)
        return markup

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.fetch_scene(SCENE_URL)
    assert scene["title"].startswith("Paisley")
    assert calls == [SCENE_URL]
    assert module.scene_fragment({"urls": [SCENE_URL]})["urls"] == [SCENE_URL]
    assert module.scene_fragment({"title": "missing"}) == {}
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}


def test_cli_fragment_miss_and_search_actions(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"title": ""}'))
    assert module.main(["--stash", "sceneByFragment"]) == 0
    assert json.loads(capsys.readouterr().out) == {}
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    assert module.main(["--stash", "sceneByQueryFragment"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_package_is_standalone():
    source = (ROOT / "maxhardcore_scraper.py").read_text(encoding="utf-8")
    assert "run_stash_cli" in source
    assert not (ROOT / "yt_dlp_plugins").exists()

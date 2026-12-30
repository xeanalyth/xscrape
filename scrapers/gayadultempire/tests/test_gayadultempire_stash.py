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
    "gayadultempire_scraper", ROOT / "gayadultempire_scraper.py")
module = importlib.util.module_from_spec(_LOAD)
_LOAD.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.gaydvdempire.com/4996398/"
    "fraternity-fantasies-passing-the-test-porn-videos.html")
CLIP_URL = (
    "https://www.gaydvdempire.com/clip/1810783/"
    "cum-contest-1-who-cums-more-streaming-scene.html")


def test_parse_scene_fixture():
    scene = module.parse_movie_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert scene["title"] == "Fraternity Fantasies: Passing the Test"
    assert scene["urls"] == [SCENE_URL]
    assert scene["date"] == "2025-08-27"
    assert scene["production_date"] == "2025"
    assert scene["director"] == "Big Mike, Conrad Parker, Walden Woods"
    assert scene["studio"] == {"name": "Next Door Studios"}
    assert scene["image"].startswith("https://imgs4cdn.adultempire.com/")
    assert scene["details"].startswith("In this episode of Fraternity")
    assert scene["performers"][0]["name"] == "Elliot Finn"
    assert scene["performers"][0]["urls"] == [
        "https://www.gaydvdempire.com/porn-videos/713857/"
        "elliot-finn-gay-pornstars.html"]
    assert "Bareback" in {tag["name"] for tag in scene["tags"]}
    assert scene["groups"] == [{"name": scene["title"], "urls": [SCENE_URL]}]


def test_parse_clip_fixture():
    clip = module.parse_clip(
        (FIXTURES / "clip.html").read_text(encoding="utf-8"), CLIP_URL)
    assert clip["title"] == "Cum Contest 1: Who Cums More"
    assert clip["urls"] == [
        "https://www.gaydvdempire.com/5160142/"
        "cum-contest-1-who-cums-more-porn-videos.html"]
    assert clip["studio"] == {"name": "Heteromania"}
    assert clip["groups"][0]["name"] == "Cum Contest 1: Who Cums More?"
    assert clip["date"] == "2026-12-02"
    assert clip["production_date"] == "2024"
    assert clip["duration"] == 28 * 60
    assert [p["name"] for p in clip["performers"]] == [
        "Dimitri", "Gringo the Turk", "Louis Novak", "Sergej Neville"]
    assert clip["image"].startswith("https://imgs4cdn.adultempire.com/")


def test_parse_group_fixture():
    group = module.parse_group(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert group["name"] == "Fraternity Fantasies: Passing the Test"
    assert group["duration"] == 2 * 3600 + 25 * 60
    assert group["studio"] == {"name": "Next Door Studios"}
    assert group["date"] == "2025-08-27"
    assert group["synopsis"].startswith("In this episode")
    assert group["front_image"].endswith("4995348?w=500&h=700&fit=cover")
    assert group["back_image"].endswith("v=back")
    assert group["tags"][0]["name"] == "4K Ultra HD"


def test_routing_and_normalisation():
    assert module.is_scene_url(SCENE_URL)
    assert module.is_clip_url(CLIP_URL)
    assert module.is_scene_url(CLIP_URL)
    assert not module.is_group_url(CLIP_URL)
    assert not module.is_scene_url("https://www.gaydvdempire.com/vod/search?q=x")
    assert not module.is_scene_url("https://example.com/4996398/x.html")
    assert module._normalise_url(
        "https://www.gayempire.com/4996398/x-porn-videos.html") == (
            "https://www.gaydvdempire.com/4996398/x-porn-videos.html")


def test_search_and_fragment(monkeypatch):
    markup = (FIXTURES / "search.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "_fetch", lambda url: markup)
    results = module.search_scenes("Fraternity Fantasies")
    assert len(results) == 20
    assert results[0]["title"] == (
        "Fraternity Fantasies: Brotherhood Confidential")
    assert results[0]["urls"][0].startswith(
        "https://www.gaydvdempire.com/5143894/")
    assert results[0]["image"].startswith("https://imgs4cdn.adultempire.com/")
    assert module.search_scenes("") == []

    monkeypatch.setattr(
        module, "fetch_scene",
        lambda url: {"title": "full scene", "urls": [url]})
    fragment = module.scene_fragment(
        {"title": "Fraternity Fantasies: Passing the Test"})
    assert fragment["title"] == "full scene"
    assert module.scene_fragment({"title": ""}) == {}
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}


def test_cli_search_and_group_miss(monkeypatch, capsys):
    monkeypatch.setattr(module, "search_scenes", lambda query: [])
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"name": "x"}'))
    assert module.main(["--stash", "sceneByName"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"url": "https://example.com/x"}'))
    assert module.main(["--stash", "groupByURL"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_package_is_standalone():
    source = (ROOT / "gayadultempire_scraper.py").read_text(encoding="utf-8")
    assert "run_stash_cli" in source
    assert not (ROOT / "yt_dlp_plugins").exists()

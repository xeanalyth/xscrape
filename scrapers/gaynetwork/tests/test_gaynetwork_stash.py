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
    "gaynetwork_scraper", ROOT / "gaynetwork_scraper.py")
module = importlib.util.module_from_spec(_LOAD)
_LOAD.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://alphamales.com/en/videos/detail/17981-a-fuck-made-to-measure")
GROUP_URL = (
    "https://alphamales.com/en/dvd/detail/17630-out-on-the-con")


def test_parse_scene_fixture():
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert scene["title"] == "A fuck made to measure"
    assert scene["urls"] == [
        "https://www.alphamales.com/en/videos/detail/"
        "17981-a-fuck-made-to-measure"]
    assert scene["date"] == "2024-09-22"
    assert scene["studio"] == {"name": "Alphamales"}
    assert scene["image"].startswith("https://images.gayvideo.network/")
    assert scene["details"].startswith("It's not always easy")
    assert [p["name"] for p in scene["performers"]] == [
        "Aitor Crash", "Mario de Lazarius"]
    assert scene["performers"][0]["urls"] == [
        "https://www.alphamales.com/en/modeles/detail/"
        "33558-aitor-crash"]
    assert scene["groups"][0]["name"] == "Out on the Con"
    assert scene["groups"][0]["urls"] == [
        "https://www.alphamales.com/en/dvd/detail/"
        "17630-out-on-the-con"]
    tags = {tag["name"] for tag in scene["tags"]}
    assert {"BBC", "Muscled", "Rimming"} <= tags


def test_parse_group_fixture_includes_studio_and_duration():
    group = module.parse_group(
        (FIXTURES / "movie.html").read_text(encoding="utf-8"), GROUP_URL)
    assert group["name"] == "Out on the Con"
    assert group["urls"] == [GROUP_URL.replace(
        "alphamales.com", "www.alphamales.com")]
    assert group["date"] == "2014-08-24"
    assert group["studio"] == {"name": "Alphamales"}
    assert group["duration"] == 97 * 60
    assert group["front_image"].endswith("out-on-the-con-us-cover.jpg")
    assert group["synopsis"].startswith("Hard and hairy hunks")


def test_routing_and_fragment():
    assert module.is_scene_url(SCENE_URL)
    assert module.is_group_url(GROUP_URL)
    assert not module.is_group_url(SCENE_URL)
    assert not module.is_scene_url("https://example.com/en/videos/detail/1-x")
    assert module.is_scene_url(
        "https://www.hardkinks.com/en/videos/detail/42-sample")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}


def test_fetch_scene_and_group(monkeypatch):
    scene_html = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    movie_html = (FIXTURES / "movie.html").read_text(encoding="utf-8")

    def fake_get_text(url, **kwargs):
        if "/dvd/detail/" in url:
            return movie_html
        return scene_html

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.fetch_scene(SCENE_URL)
    assert scene["title"] == "A fuck made to measure"
    assert scene["groups"][0]["front_image"].endswith(
        "out-on-the-con-us-cover.jpg")
    group = module.fetch_group(GROUP_URL)
    assert group["studio"] == {"name": "Alphamales"}
    assert group["duration"] == 5820
    assert module.fetch_group(SCENE_URL) == {}


def test_cli_fragment_miss(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"title": "missing"}'))
    assert module.main(["--stash", "sceneByFragment"]) == 0
    assert json.loads(capsys.readouterr().out) == {}
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    assert module.main(["--stash", "groupByURL"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_package_is_standalone():
    source = (ROOT / "gaynetwork_scraper.py").read_text(encoding="utf-8")
    assert "run_stash_cli" in source
    assert not (ROOT / "yt_dlp_plugins").exists()

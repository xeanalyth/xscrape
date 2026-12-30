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
    "enfhub_scraper", ROOT / "enfhub_scraper.py")
module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://enfhub.com/2016/10/"
    "enf-nude-dare-nip-video-naked-reality-show-contestant-runs-through-"
    "the-streets")


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: aggregator" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest


def test_yaml_declares_expected_script_actions():
    text = (ROOT / "enfhub.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByFragment",
                   "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text


def test_parse_scene_fixture():
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    scene = module.parse_scene(markup, SCENE_URL)
    assert scene["title"] == (
        "ENF Nude Dare: Life Stripped Bare Contestants Cross Town")
    assert scene["date"] == "2016-10-25"
    assert scene["urls"] == [SCENE_URL]
    assert scene["image"] == (
        "https://cdn.enfhub.site/thumbnails/17511/v3/17511.jpg")
    assert scene["details"].startswith(
        "Contestants on British reality show Life Stripped Bare")
    assert "Show more" not in scene["details"]
    assert scene["studio"] == {
        "name": "ENF Hub", "url": "https://enfhub.com/"}
    tag_names = {tag["name"] for tag in scene["tags"]}
    assert {"ENF", "Forced Nudity", "Amateur"} <= tag_names
    assert "Nav Only" not in tag_names


def test_search_parsing(monkeypatch):
    markup = (FIXTURES / "search.html").read_text(encoding="utf-8")
    calls = []

    def fake_get_text(url, **kwargs):
        calls.append((url, kwargs))
        return markup

    monkeypatch.setattr(module, "get_text", fake_get_text)
    results = module.search_scenes("nude")
    assert len(results) == 2
    assert results[0]["title"] == (
        "Nude Dare: Amateur Exhibitionist's Naked Walk Across Campus")
    assert results[0]["urls"] == [
        "https://enfhub.com/2025/09/"
        "amateur-exhibitionist-takes-a-naked-walk-and-masturbates-on-the-"
        "college-campus"]
    assert results[0]["image"].startswith("https://cdn.enfhub.site/")
    assert "query=nude" in calls[0][0]
    assert calls[0][1]["site"] == "enfhub"


def test_routing_and_fragment_miss():
    assert module.is_scene_url(SCENE_URL)
    assert not module.is_scene_url("https://enfhub.com/search?query=test")
    assert not module.is_scene_url("https://enfhub.com/tags/enf")
    assert not module.is_scene_url("https://example.com/2016/10/x")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.scene_fragment({"title": ""}) == {}


def test_fragment_search_then_fetch(monkeypatch, capsys):
    search_markup = (FIXTURES / "search.html").read_text(encoding="utf-8")
    scene_markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")

    def fake_get_text(url, **kwargs):
        if "/search" in url:
            return search_markup
        return scene_markup

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.scene_fragment(
        {"title": "ENF Nude Dare: Life Stripped Bare Contestants Cross Town"})
    assert scene.get("title") == (
        "ENF Nude Dare: Life Stripped Bare Contestants Cross Town")
    assert scene.get("date") == "2016-10-25"

    monkeypatch.setattr(sys, "stdin", io.StringIO(
        json.dumps({"name": "ENF Nude Dare"})))
    assert module.main(["--stash", "sceneByName"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["title"].startswith("Nude Dare:")


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

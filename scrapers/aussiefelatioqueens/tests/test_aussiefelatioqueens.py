import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "aussiefelatioqueens_scraper", ROOT / "aussiefelatioqueens_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_api_fixture():
    data = json.loads((FIXTURES / "scene.json").read_text(encoding="utf-8"))
    url = "https://aussiefellatioqueens.com/scene/9961292"
    scene = module.parse_api_response(data, url, "9961292")
    assert scene["title"] == "Peggy Sue Winters - Bikini Blowjob"
    assert scene["date"] == "2026-11-22"
    assert scene["duration"] == 921
    assert scene["details"].startswith("Is there anything better")
    assert scene["performers"] == [{"name": "Peggy Sue Winters"}]
    assert {tag["name"] for tag in scene["tags"]} == {
        "Big Boobs", "Deep Throat", "Titty Fuck", "Cum In Mouth", "Swallow"}
    assert scene["studio"] == {"name": "Aussie Fellatio Queens"}
    assert "https://aussiefellatioqueens.com/scene/9961292/peggy-sue-winters-bikini-blowjob" in scene["urls"]
    assert url in scene["urls"]


def test_parse_html_fallback_fixture():
    url = "https://aussiefellatioqueens.com/scene/123-scene-title"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Scene Title"
    assert scene["details"] == "Scene description text."
    assert [tag["name"] for tag in scene["tags"]] == ["Tag One"]
    assert scene["performers"] == [{"name": "Model Name"}]
    assert scene["studio"] == {"name": "Aussie Fellatio Queens"}
    assert scene["urls"] == [
        "https://aussiefellatioqueens.com/scene/123/scene-title", url]


def test_fetch_scene_uses_api(monkeypatch):
    data = json.loads((FIXTURES / "scene.json").read_text(encoding="utf-8"))
    captured = {}

    def fake_get_json(url, **kwargs):
        captured["url"] = url
        return data

    monkeypatch.setattr(module, "get_json", fake_get_json)
    scene = module.fetch_scene(
        "https://aussiefellatioqueens.com/scene/9961292/peggy-sue-winters-bikini-blowjob")
    assert scene["title"] == "Peggy Sue Winters - Bikini Blowjob"
    assert "_method=content.load" in captured["url"]
    assert "transitParameters%5Bpreset%5D=videos" in captured["url"]
    assert "9961292" in captured["url"]


def test_routing_and_fragment_miss():
    assert module.is_scene_url(
        "https://aussiefellatioqueens.com/scene/9961292/peggy-sue-winters")
    assert not module.is_scene_url("https://aussiefellatioqueens.com/")
    assert not module.is_scene_url(
        "https://aussiefellatioqueens.com/videos")
    assert not module.is_scene_url("https://example.com/scene/1/foo")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.scene_fragment({"title": ""}) == {}


def test_normalises_urls_for_stash():
    assert module._stash_result(
        {"title": "x", "url": "https://aussiefellatioqueens.com/scene/1/x"})[
        "urls"] == ["https://aussiefellatioqueens.com/scene/1/x"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

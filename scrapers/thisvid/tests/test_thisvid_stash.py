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
    "thisvid_scraper", ROOT / "thisvid_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://thisvid.com/videos/big-cock-skater-bro/"
PERFORMER_URL = "https://thisvid.com/members/7326464/"


def test_parse_scene_fixture():
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), SCENE_URL)
    assert scene["title"] == "big cock skater bro"
    assert scene["urls"] == [SCENE_URL]
    assert scene["image"].startswith("https://static.thisvid.com/")
    assert scene["details"] == "Jo"
    assert {tag["name"] for tag in scene["tags"]} == {
        "Gay Handjob", "Jerk", "Jerking", "Cumshot"}
    assert scene["performers"] == [{
        "name": "buttonjf1eh",
        "urls": [PERFORMER_URL],
    }]
    assert scene["code"] == "15111120"
    assert scene["date"] == "2026-12-30"
    assert scene["duration"] == 21
    assert scene["studio"] == {"name": "ThisVid", "url": "https://thisvid.com/"}


def test_video_models_take_precedence_over_uploader():
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    markup = markup.replace(
        "video_models: ''", "video_models: 'Model One, Model Two'")
    scene = module.parse_scene(markup, SCENE_URL)
    assert [p["name"] for p in scene["performers"]] == [
        "Model One", "Model Two"]


def test_parse_performer_fixture():
    performer = module.parse_performer(
        (FIXTURES / "performer.html").read_text(encoding="utf-8"),
        PERFORMER_URL)
    assert performer["name"] == "buttonjf1eh"
    assert performer["urls"] == [PERFORMER_URL]
    assert performer["birthdate"] == "1990-01-02"
    assert performer["country"] == "USA"
    assert performer["gender"] == "Male"
    assert performer["image"] == (
        "https://static.thisvid.com/contents/avatars/"
        "7326000/7326464.jpg")


def test_routing_and_fragments(monkeypatch):
    assert module.is_scene_url(SCENE_URL)
    assert module.is_performer_url(PERFORMER_URL)
    assert not module.is_performer_url(
        "https://thisvid.com/members/7326464/public_videos/")
    assert not module.is_scene_url("https://thisvid.com/categories/anal/")
    assert not module.is_scene_url("https://example.com/videos/x/")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.performer_fragment({"url": "https://example.com/x"}) == {}
    monkeypatch.setattr(module, "fetch_scene", lambda url: {"title": "S"})
    monkeypatch.setattr(module, "fetch_performer", lambda url: {"name": "P"})
    assert module.scene_fragment({"url": SCENE_URL}) == {"title": "S"}
    assert module.performer_fragment({"url": PERFORMER_URL}) == {"name": "P"}


def test_cli_performer_by_url(monkeypatch, capsys):
    markup = (FIXTURES / "performer.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda url, **kw: markup)
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": PERFORMER_URL})))
    assert module.main(["--stash", "performerByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["name"] == "buttonjf1eh"
    assert result["urls"] == [PERFORMER_URL]

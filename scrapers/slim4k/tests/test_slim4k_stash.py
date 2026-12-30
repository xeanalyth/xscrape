import datetime as dt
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
    "slim4k_scraper", ROOT / "slim4k_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.slim4k.com/videos/110/"
    "juicy-babe-getting-her-holes-fucked/")
PERFORMER_URL = "https://www.slim4k.com/models/ally-horny/"


def test_parse_scene_fixture():
    now = dt.datetime(2026, 12, 30, tzinfo=dt.timezone.utc)
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"),
        SCENE_URL, now=now)
    assert scene["title"] == "Juicy babe getting her holes fucked"
    assert scene["urls"] == [SCENE_URL]
    assert scene["date"] == "2019-12-30"
    assert scene["details"].startswith("When Carry Cherry is horny")
    assert scene["image"] == (
        "https://www.slim4k.com/contents/videos_screenshots/0/110/preview.jpg")
    assert scene["studio"] == {"name": "Slim4K"}
    assert {tag["name"] for tag in scene["tags"]} == {
        "Anal", "DP", "Blowjob"}
    assert scene["performers"] == [{
        "name": "Carry Cherry",
        "urls": ["https://www.slim4k.com/models/carry-cherry/"],
    }]


def test_parse_performer_fixture():
    performer = module.parse_performer(
        (FIXTURES / "performer.html").read_text(encoding="utf-8"),
        PERFORMER_URL)
    assert performer["name"] == "Ally Horny"
    assert performer["urls"] == [PERFORMER_URL]
    assert performer["gender"] == "Female"
    assert performer["image"] == (
        "https://www.slim4k.com/contents2/models/s1_280_200.jpg")
    assert performer["height"] == "164"
    assert performer["weight"] == "53"
    assert performer["measurements"] == "81-66-88"
    assert performer["eye_color"] == "Green"
    assert performer["hair_color"] == "Blonde"
    assert performer["country"] == "Russia"
    assert performer["birthdate"] == "2005-04-12"
    assert "details" not in performer


def test_relative_date_parser():
    now = dt.datetime(2026, 12, 30, tzinfo=dt.timezone.utc)
    assert module._parse_date("3 days ago", now) == "2026-12-27"
    assert module._parse_date("yesterday", now) == "2026-12-29"


def test_routing_and_fragments(monkeypatch):
    assert module.is_scene_url(SCENE_URL)
    assert module.is_performer_url(PERFORMER_URL)
    assert not module.is_scene_url("https://www.slim4k.com/videos/")
    assert not module.is_scene_url("https://example.com/videos/1/x/")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.performer_fragment({"url": "https://example.com/x"}) == {}
    monkeypatch.setattr(module, "fetch_scene", lambda url: {"title": "S"})
    monkeypatch.setattr(module, "fetch_performer", lambda url: {"name": "P"})
    assert module.scene_fragment({"url": SCENE_URL}) == {"title": "S"}
    assert module.performer_fragment({"url": PERFORMER_URL}) == {"name": "P"}


def test_cli_scene_by_url(monkeypatch, capsys):
    markup = (FIXTURES / "scene.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda url, **kw: markup)
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))
    assert module.main(["--stash", "sceneByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["title"] == "Juicy babe getting her holes fucked"
    assert result["urls"] == [SCENE_URL]

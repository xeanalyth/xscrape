import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "vidzx_scraper.py"
SPEC = importlib.util.spec_from_file_location("vidzx_scraper_scene", SCRAPER)
vidzx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vidzx)

ROOT = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://vidzx.org/video/136987/"
    "submissive-girlfriend-punished-by-two-black-men-682aeddb/")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_scene_fragment_attaches_named_model(monkeypatch):
    def fake_http(url, proxy=None):
        if url.endswith("/api/v1/models/rachel-james?page=1"):
            return json.dumps({
                "model": {
                    "name": "Rachel James",
                    "slug": "rachel-james",
                    "avatar_url": "https://example.com/rachel.jpg",
                },
                "videos": {"items": []},
            })
        raise vidzx.ScraperError("HTTP 404")

    monkeypatch.setattr(vidzx, "http_text", fake_http)
    video = json.loads(fixture("video.json"))
    video["description"] = "Rachel James takes on two men."
    scene = vidzx.scene_fragment(video, SCENE_URL)

    assert scene["title"] == "Submissive girlfriend punished by two black men"
    assert scene["date"] == "2026-10-08"
    assert scene["code"] == "136987"
    assert scene["urls"] == [SCENE_URL]
    assert scene["duration"] == 706
    assert scene["performers"] == [{
        "name": "Rachel James",
        "urls": ["https://vidzx.org/model/rachel-james"],
        "image": "https://example.com/rachel.jpg",
    }]
    assert {"name": "Teens 18+"} in scene["tags"]
    assert scene["studio"] == {"name": "VidZX"}


def test_scene_without_names_has_no_performers():
    scene = vidzx.scene_fragment(json.loads(fixture("video.json")), SCENE_URL)
    assert "performers" not in scene


def test_parse_iso_duration():
    assert vidzx._parse_iso_duration("PT706S") == 706
    assert vidzx._parse_iso_duration("PT2M") == 120
    assert vidzx._parse_iso_duration(None) is None


def test_parse_search_html_matches_yaml_search_cards():
    scenes = vidzx.parse_search_html(fixture("search.html"))
    assert len(scenes) == 2
    assert scenes[0]["title"] == (
        "Black GF - Schwarze möchte eine Sextape drehen")
    assert scenes[0]["urls"] == [
        "https://vidzx.org/video/7546/"
        "black-gf-schwarze-mochte-eine-sextape-drehen/"]
    assert scenes[0]["image"].startswith("https://a.trueamateurporn.org/")


def test_scene_from_html_fallback(monkeypatch):
    monkeypatch.setattr(vidzx, "_lookup_model", lambda name: None)
    scene = vidzx._scene_from_html(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == "Submissive girlfriend punished by two black men"
    assert scene["date"].startswith("2026-10-08")
    assert scene["code"] == "136987"
    assert scene["duration"] == 706
    assert {"name": "Teens 18+"} in scene["tags"]


def test_scene_from_fragment_returns_empty_on_miss(monkeypatch):
    monkeypatch.setattr(
        vidzx, "search_scenes",
        lambda query, limit=10: [{"title": "Something unrelated",
                                  "urls": ["https://vidzx.org/video/1/x/"]}])
    assert vidzx._scene_from_fragment({"title": "no such scene"}) == {}


def test_pick_best_requires_a_close_title():
    scenes = [
        {"title": "Something unrelated", "urls": ["https://example/1"]},
        {"title": "Submissive girlfriend punished by two black men",
         "urls": ["https://example/2"]},
    ]
    assert vidzx.pick_best(
        [scenes[0]], "no such scene") is None
    assert vidzx.pick_best(
        scenes, "Submissive girlfriend punished by two black men") is scenes[1]


def test_yaml_declares_expected_actions():
    text = (ROOT / "vidzx.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByFragment",
                   "sceneByQueryFragment", "performerByURL",
                   "performerByName", "performerByFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "search_images_scraper.py" in text
    assert "vidzx_scraper.py" in text

import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "faplane_scraper.py"
SPEC = importlib.util.spec_from_file_location("faplane_scraper_scene", SCRAPER)
faplane = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(faplane)

ROOT = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://faplane.com/video/142648/"
    "skinny-teenager-fucks-like-a-champ-5b544da4/")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_scene_fragment_attaches_named_model(monkeypatch):
    calls = []

    def fake_http(url, proxy=None):
        calls.append(url)
        if url.endswith("/api/v1/models/rachel-james?page=1"):
            return json.dumps({
                "model": {
                    "name": "Rachel James",
                    "slug": "rachel-james",
                    "avatar_url": "https://example.com/rachel.jpg",
                },
                "videos": {"items": []},
            })
        raise faplane.ScraperError("HTTP 404")

    monkeypatch.setattr(faplane, "http_text", fake_http)
    scene = faplane.scene_fragment(json.loads(fixture("video.json")), SCENE_URL)

    assert scene["title"] == "Skinny teenager fucks like a champ"
    assert scene["date"] == "2026-10-29"
    assert scene["code"] == "142648"
    assert scene["urls"] == [SCENE_URL]
    assert scene["duration"] == 480
    assert scene["performers"] == [{
        "name": "Rachel James",
        "urls": ["https://faplane.com/model/rachel-james"],
        "image": "https://example.com/rachel.jpg",
    }]
    assert {"name": "teen"} in scene["tags"]
    assert all(tag["name"] != "rachel james" for tag in scene["tags"])
    assert scene["studio"] == {"name": "Faplane"}
    assert (
        "https://faplane.com/api/v1/models/rachel-james?page=1" in calls)


def test_scene_fragment_skips_unknown_names(monkeypatch):
    def fake_http(url, proxy=None):
        raise faplane.ScraperError("HTTP 404")

    monkeypatch.setattr(faplane, "http_text", fake_http)
    video = json.loads(fixture("video.json"))
    video["description"] = "A tiny blonde teen has a good time."
    scene = faplane.scene_fragment(video, SCENE_URL)
    assert "performers" not in scene


def test_scene_fragment_uses_api_performers(monkeypatch):
    monkeypatch.setattr(
        faplane, "http_text",
        lambda url, proxy=None: pytest.fail("no lookup expected"))
    video = json.loads(fixture("video.json"))
    video["description"] = ""
    video["performers"] = [{"name": "Jackie Daniels", "slug": "jackie-daniels"}]
    scene = faplane.scene_fragment(video, SCENE_URL)
    assert scene["performers"][0]["name"] == "Jackie Daniels"


def test_parse_iso_duration():
    assert faplane._parse_iso_duration("PT480S") == 480
    assert faplane._parse_iso_duration("PT1M30S") == 90
    assert faplane._parse_iso_duration("PT1H2M3S") == 3723
    assert faplane._parse_iso_duration("") is None


def test_name_candidates_prefer_two_word_names():
    candidates = faplane._name_candidates(
        "Pornstar Jackie Daniels with natural big tits")
    assert "Jackie Daniels" in candidates
    assert candidates.index("Jackie Daniels") < candidates.index(
        "Pornstar Jackie Daniels")


def test_parse_search_html_matches_yaml_search_cards():
    scenes = faplane.parse_search_html(fixture("search.html"))
    assert len(scenes) == 2
    assert scenes[0]["title"] == (
        "Rachel and Skyla share some office cock - Hot")
    assert scenes[0]["urls"] == [
        "https://faplane.com/video/4936/"
        "rachel-and-skyla-share-some-office-cock-hot/"]
    assert scenes[0]["image"].startswith(
        "https://b.trueamateurporn.org/")


def test_scene_from_html_fallback(monkeypatch):
    monkeypatch.setattr(faplane, "_lookup_model", lambda name: None)
    scene = faplane._scene_from_html(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == "Skinny teenager fucks like a champ"
    assert scene["date"].startswith("2026-10-29")
    assert scene["code"] == "142648"
    assert scene["duration"] == 480
    assert {"name": "Teen"} in scene["tags"]


def test_scene_from_fragment_returns_empty_on_miss(monkeypatch):
    monkeypatch.setattr(
        faplane, "search_scenes",
        lambda query, limit=10: [{"title": "Something unrelated",
                                  "urls": ["https://faplane.com/video/1/x/"]}])
    assert faplane._scene_from_fragment({"title": "no such scene"}) == {}


def test_pick_best_requires_a_close_title():
    scenes = [
        {"title": "Something unrelated", "urls": ["https://example/1"]},
        {"title": "Skinny teenager fucks like a champ",
         "urls": ["https://example/2"]},
    ]
    assert faplane.pick_best(
        [scenes[0]], "no such scene") is None
    assert faplane.pick_best(
        scenes, "Skinny teenager fucks like a champ") is scenes[1]


def test_yaml_declares_expected_actions():
    text = (ROOT / "faplane.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByFragment",
                   "sceneByQueryFragment", "performerByURL",
                   "performerByName", "performerByFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "search_images_scraper.py" in text
    assert "faplane_scraper.py" in text

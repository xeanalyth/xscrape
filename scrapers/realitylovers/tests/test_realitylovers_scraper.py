import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import realitylovers_scraper as rl  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://realitylovers.com/vd/183643070/Perfect-Together/"
PERFORMER_URL = "https://realitylovers.com/girl/183633441/Erika-Heiss"


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_scene_from_data():
    scene = rl.scene_from_data(
        "realitylovers.com", fixture("video.json"), SCENE_URL)

    assert scene["title"] == "Perfect Together"
    assert scene["code"] == "183643070"
    assert scene["date"] == "2026-03-27"
    assert scene["urls"] == [SCENE_URL]
    assert scene["studio"] == {"name": "Reality Lovers"}
    assert [p["name"] for p in scene["performers"]] == [
        "Leila Vale", "Erika Heiss",
    ]
    assert scene["performers"][0]["urls"] == [
        "https://realitylovers.com/girl/183643012/Leila-Vale"
    ]
    assert scene["image"].endswith("voy_main_Perfect-Together-ultra.jpg")
    assert {"name": "Virtual Reality"} in scene["tags"]
    assert {"name": "Non POV"} in scene["tags"]
    assert {"name": "Voyeur"} in scene["tags"]
    assert "Ukrainian beauties" in scene["details"]


def test_scene_from_data_strips_vr_suffix():
    data = dict(fixture("video.json"))
    data["title"] = "Some Scene VR Porn Video"
    data["mainImages"] = []

    scene = rl.scene_from_data("realitylovers.com", data, SCENE_URL)

    assert scene["title"] == "Some Scene"
    assert "image" not in scene


def test_playgirlstories_cross_links():
    data = dict(fixture("video.json"))
    data["title"] = "Play Girl Stories: Perfect Together"

    scene = rl.scene_from_data("realitylovers.com", data, SCENE_URL)

    assert scene["studio"] == {"name": "Play Girl Stories"}
    assert scene["urls"] == [
        "https://playgirlstories.com/vd/183643070/Perfect-Together/",
        "https://realitylovers.com/vd/183643070/Perfect-Together/",
    ]


def test_performer_from_data():
    performer = rl.performer_from_data(
        "realitylovers.com", fixture("actor.json"), PERFORMER_URL)

    assert performer["name"] == "Erika Heiss"
    assert performer["gender"] == "Female"
    assert performer["birthdate"] == "2003-01-01"
    assert performer["country"] == "Ukraine"
    assert performer["measurements"] == "C"
    assert performer["height"] == "163"
    assert performer["urls"][0] == PERFORMER_URL
    assert "https://www.instagram.com/eriksss211" in performer["urls"]
    assert performer["images"][0].endswith("gallery_teaser_gallery_1-medium.jpg")
    assert {"name": "Virtual Reality"} not in performer["tags"]
    assert {"name": "Blonde"} in performer["tags"]


def test_performer_gender_for_ts_domain():
    performer = rl.performer_from_data(
        "tsvirtuallovers.com", fixture("actor.json"), PERFORMER_URL)

    assert performer["gender"] == "Transgender Female"


@pytest.mark.parametrize("value,expected", [
    ("May 29th 2026", "2026-05-29"),
    ("Mar 27th 2026", "2026-03-27"),
    ("Jan 1st 2024", "2024-01-01"),
    ("2026-03-27", None),
])
def test_parse_display_date(value, expected):
    assert rl._parse_display_date(value) == expected


def test_scene_search_dedupes_and_builds_urls(monkeypatch):
    item = fixture("search.json")["contents"][0]
    monkeypatch.setattr(rl, "search_domain", lambda domain, query, limit=50: [item])

    scenes = rl.scene_search("Perfect Together", limit=20)

    assert [scene["urls"][0] for scene in scenes] == [
        "https://playgirlstories.com/vd/183643070/Perfect-Together",
        "https://realitylovers.com/vd/183643070/Perfect-Together",
        "https://tsvirtuallovers.com/vd/183643070/Perfect-Together",
        "https://wearecrazy.com/vd/183643070/Perfect-Together",
    ]
    assert scenes[1]["date"] == "2026-03-27"
    assert scenes[1]["studio"] == {"name": "Reality Lovers"}


def test_scene_search_tolerates_a_failing_domain(monkeypatch):
    item = fixture("search.json")["contents"][0]

    def fake_search(domain, query, limit=50):
        if domain == "tsvirtuallovers.com":
            raise rl.ScraperError("HTTP 503 for search")
        return [item]

    monkeypatch.setattr(rl, "search_domain", fake_search)

    scenes = rl.scene_search("Perfect Together", limit=20)

    assert [scene["urls"][0] for scene in scenes] == [
        "https://playgirlstories.com/vd/183643070/Perfect-Together",
        "https://realitylovers.com/vd/183643070/Perfect-Together",
        "https://wearecrazy.com/vd/183643070/Perfect-Together",
    ]


def test_search_actors_filters_catalogue(monkeypatch):
    monkeypatch.setattr(rl, "_actor_catalogues", {
        "realitylovers.com": fixture("actors.json")["itemList"],
    })

    matches = rl.search_actors("realitylovers.com", "Erika")

    assert [item["name"] for item in matches] == ["Erika Heiss"]


def test_performer_search_uses_domain_gender(monkeypatch):
    item = fixture("actors.json")["itemList"][0]
    monkeypatch.setattr(
        rl, "search_actors",
        lambda domain, query, limit=50: [item] if domain == "tsvirtuallovers.com" else [],
    )

    performers = rl.performer_search("Erika Heiss")

    assert performers == [{
        "name": "Erika Heiss",
        "urls": ["https://tsvirtuallovers.com/girl/183633441/Erika-Heiss"],
        "gender": "Transgender Female",
        "image": performers[0]["image"],
    }]


def test_scene_from_fragment_returns_empty_for_stash(monkeypatch):
    monkeypatch.setattr(rl, "scene_for_title", lambda title: None)

    result = rl.stash_action("sceneByQueryFragment", {"title": "No match"})

    assert result == {}


def test_performer_from_fragment_returns_empty_for_stash(monkeypatch):
    monkeypatch.setattr(rl, "performer_for_name", lambda name: None)

    result = rl.stash_action("performerByFragment", {"name": "No match"})

    assert result == {}


def test_stash_result_normalises_tags():
    result = rl._stash_result({"tags": ["virtual_reality", "big_ass"]})

    assert result["tags"] == [
        {"name": "Virtual Reality"},
        {"name": "Big Ass"},
    ]


def test_id_helpers():
    assert rl.scene_id_from(SCENE_URL) == "183643070"
    assert rl.performer_id_from(PERFORMER_URL) == "183633441"
    assert rl.scene_id_from(PERFORMER_URL) is None
    assert rl.host("https://www.wearecrazy.com/vd/1/x") == "wearecrazy.com"


def test_clean_query_strips_filename_noise():
    assert rl.clean_query("Perfect_Together_1080p.mp4") == "Perfect Together"
    assert rl.clean_query("Perfect Together VR Porn") == "Perfect Together"


def test_performer_for_name_miss_is_silent(monkeypatch, capsys):
    monkeypatch.setattr(rl, "performer_search", lambda name, limit=50: [])
    assert rl.performer_for_name("Nobody Here") is None
    assert capsys.readouterr().err == ""

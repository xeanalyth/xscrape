import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT))

import femalesubmission_scraper as fs  # noqa: E402


def _fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


SCENE = _fixture("scene_144430.json")
PERFORMER = _fixture("performer_58088.json")


def test_scene_and_performer_ids_from_urls():
    assert fs.scene_id_from(
        "https://www.femalesubmission.com/en/video/femalesubmission/"
        "Coming-Home/144430") == "144430"
    assert fs.scene_id_from(
        "https://www.femalesubmission.com/en/video/144430") == "144430"
    assert fs.scene_id_from("144430") == "144430"
    assert fs.performer_id_from(
        "https://www.femalesubmission.com/en/pornstar/view/Avi-Love/58088"
    ) == "58088"


def test_parse_scene_uses_female_submission_studio_and_cast():
    scene = fs.parse_scene(SCENE)
    assert scene["title"] == "Coming Home"
    assert scene["code"] == "144430"
    assert scene["url"] == (
        "https://www.femalesubmission.com/en/video/femalesubmission/"
        "Coming-Home/144430")
    assert scene["date"] == "2019-01-29"
    assert scene["duration"] == 2585
    assert scene["image"].startswith(
        "https://images03-fame.gammacdn.com/movies/74268/")
    assert scene["studio"] == {
        "name": "Female Submission",
        "parent": {"name": "Adult Time Originals"},
    }
    performers = {item["name"]: item for item in scene["performers"]}
    assert {"Seth Gamble", "Whitney Wright", "Casey Calvert"} <= set(performers)
    assert performers["Whitney Wright"]["url"] == (
        "https://www.femalesubmission.com/en/pornstar/view/"
        "Whitney-Wright/50576")
    assert {"name": "Hardcore"} in scene["tags"]
    assert {"name": "Submissive"} in scene["tags"]
    assert "housewife" in scene["details"]


def test_parse_performer_from_recorded_profile():
    performer = fs.parse_performer(PERFORMER)
    assert performer["name"] == "Avi Love"
    assert performer["url"] == (
        "https://www.femalesubmission.com/en/pornstar/view/Avi-Love/58088")
    assert performer["image"] == (
        "https://images03-fame.gammacdn.com/actors/58088/58088_500x750.jpg")
    assert performer["gender"] == "FEMALE"


def test_parse_performer_attributes():
    performer = fs.parse_performer({
        "actor_id": 58088,
        "name": "Avi Love",
        "gender": "female",
        "url_name": "Avi-Love",
        "description": "Avi Love is a performer.",
        "pictures": {"500x750": "/58088/58088_500x750.jpg"},
        "attributes": {
            "alternate_names": "Avi",
            "eye_color": "Hazel",
            "hair_color": "Brunette",
            "ethnicity": "Caucasian",
            "height": "5' 5\"",
            "weight": "120 lbs",
            "home": "United States",
        },
    })
    assert performer["details"] == "Avi Love is a performer."
    assert performer["height"] == "165"
    assert performer["weight"] == "54"
    assert performer["aliases"] == "Avi"
    assert performer["country"] == "United States"


def test_clean_title_strips_site_and_resolution():
    assert fs.clean_title(
        "Coming Home - Female Submission - 1080p.mp4") == "Coming Home"
    assert fs.clean_title(
        "The Secretary - FemaleSubmission.com.mp4") == "The Secretary"


def test_algolia_queries_are_limited_to_female_submission(monkeypatch):
    calls = []

    def fake_search(index, payload):
        calls.append((index, payload))
        return {"hits": []}

    monkeypatch.setattr(fs, "algolia_search", fake_search)
    fs.scene_search("Coming Home")
    fs.scene_by_id("144430")
    fs.performer_search("Avi Love")
    fs.performer_by_id("58088")

    assert calls[0][0] == "all_scenes"
    assert calls[0][1]["filters"] == "sitename:femalesubmission"
    assert calls[1][1]["filters"] == (
        "clip_id:144430 AND sitename:femalesubmission")
    assert calls[2][0] == "all_actors_latest_desc"
    assert calls[2][1]["filters"] == "sitename:femalesubmission"
    assert calls[3][1]["filters"] == (
        "actor_id:58088 AND sitename:femalesubmission")


def test_missing_searches_return_empty_lists(monkeypatch):
    def fail(*args, **kwargs):
        raise fs.ScraperError("boom", status=503)

    monkeypatch.setattr(fs, "algolia_search", fail)
    assert fs.search_scenes("Coming Home") == []
    assert fs.search_performers("Avi Love") == []


def test_stash_result_coerces_fields_and_renames_urls():
    out = fs._stash_result(fs.parse_scene(SCENE))
    assert out["duration"] == "2585"
    assert out["urls"] == [
        "https://www.femalesubmission.com/en/video/femalesubmission/"
        "Coming-Home/144430"]
    assert "url" not in out
    assert out["performers"][0]["urls"][0].startswith(
        "https://www.femalesubmission.com/en/pornstar/view/")
    assert any(tag["name"] == "Hardcore" for tag in out["tags"])


def test_fragment_miss_returns_empty_object():
    assert fs.stash_action("sceneByFragment", {"title": ""}) == {}
    assert fs.stash_action("performerByFragment", {"name": ""}) == {}


def test_index_entries_use_female_submission_scenes(monkeypatch):
    monkeypatch.setattr(fs, "scene_search", lambda *a, **k: [SCENE])
    entries = fs._index_entries(None, 10, 20, "scene")
    assert entries == [{
        "url": (
            "https://www.femalesubmission.com/en/video/femalesubmission/"
            "Coming-Home/144430"),
        "title": "Coming Home",
    }]


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: studio" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "  trigger_words:\n  - FemaleSubmission\n  - Female Submission" in manifest
    assert "  - femalesubmission.com/en/video/" in manifest
    assert "  - femalesubmission.com/en/pornstar/" in manifest

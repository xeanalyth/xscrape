import hashlib
import io
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pornbox_scraper as pb  # noqa: E402


FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://pornbox.com/application/watch-page/5608727"
MODEL_URL = "https://pornbox.com/application/model/228717"


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: marketplace" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  trigger_words:" in manifest
    assert "  index_url: https://pornbox.com/store/trending" in manifest


def test_yaml_declares_expected_stash_actions():
    text = (ROOT / "pornbox.yml").read_text(encoding="utf-8")
    for action in (
        "sceneByURL", "sceneByName", "sceneByFragment",
        "sceneByQueryFragment", "performerByURL", "performerByName",
        "performerByFragment",
    ):
        assert f"{action}:" in text
    assert "--stash" in text
    assert 'queryURL: "{url}"' not in text


def test_wrapper_selects_the_site_config():
    text = (ROOT / "pornbox_scraper.py").read_text(encoding="utf-8")
    assert "run_index_cli" in text
    assert "def main(" in text


def test_scene_fragment():
    fragment = pb.scene_fragment_from_json(
        fixture("contents_scene.json"), SCENE_URL)

    assert fragment["title"] == (
        "Salacious Shalina Devine Initiates An FFM Threesome With Her Cute "
        "Cleaner And Handyman GP3561"
    )
    assert fragment["code"] == "GP3561"
    assert fragment["date"] == "2026-12-10"
    assert fragment["duration"] == 3624
    assert fragment["urls"] == [SCENE_URL]
    assert fragment["studio"] == {"name": "Porn World"}
    assert [item["name"] for item in fragment["performers"]] == [
        "Shalina Devine",
        "Sami Hayes",
        "Lorenzo Viota",
    ]
    assert fragment["performers"][0]["urls"] == [MODEL_URL]
    assert fragment["performers"][0]["gender"] == "Female"
    assert fragment["performers"][2]["gender"] == "Male"
    assert fragment["details"].startswith("Cute teen Sami Hayes")
    assert fragment["image"].startswith(
        "https://cdn77-image.gtflixtv.com/")
    assert {"name": "Facial Cumshot"} in fragment["tags"]
    assert {"name": "1 On 1"} in fragment["tags"]


def test_performer_fragment():
    fragment = pb.performer_fragment_from_json(
        fixture("model_info.json"), MODEL_URL)

    assert fragment["name"] == "Shalina Devine"
    assert fragment["gender"] == "Female"
    assert fragment["country"] == "Romania"
    assert fragment["urls"] == [MODEL_URL]
    assert fragment["aliases"].startswith("Chalina Devine")
    assert fragment["image"].startswith(
        "https://cdn77-image.gtflixtv.com/")
    assert fragment["tags"]


def test_time_and_duration_helpers():
    assert pb._parse_date("2026-12-09T23:00:00.000Z") == "2026-12-10"
    assert pb._parse_date("2026-12-09T21:59:59.000Z") == "2026-12-09"
    assert pb._parse_duration("01:00:24") == 3624
    assert pb._parse_duration("12:34") == 754
    assert pb._parse_duration("") is None


def test_clean_title_strips_noise():
    assert pb.clean_title(
        "Some_Scene.Title_720p.Pornbox.mp4") == "Some Scene Title"
    assert pb.clean_title("Scene - PornBox") == "Scene"


def test_url_ids():
    assert pb.scene_id_from(SCENE_URL) == "5608727"
    assert pb.model_id_from(MODEL_URL) == "228717"
    assert pb.scene_id_from(MODEL_URL) is None
    assert pb.model_id_from(SCENE_URL) is None


def test_pick_best_prefers_code_match():
    rows = fixture("search_title.json")["content"]["contents"]
    terms = [
        {"id": str(row["id"]), "name": row["scene_name"],
         "url": pb.scene_url(row["id"])}
        for row in rows
    ]
    best = pb.pick_best(terms, "Shalina Devine | It's all about pleasure")

    assert best is not None
    assert best["name"] == "Shalina Devine | It's all about pleasure"


def test_scene_for_title_uses_search(monkeypatch):
    rows = fixture("search_title.json")["content"]["contents"]
    terms = [
        {"id": str(row["id"]), "name": row["scene_name"],
         "url": pb.scene_url(row["id"])}
        for row in rows
    ]
    fragment = {"title": "Shalina Devine | It's all about pleasure",
                "urls": [pb.scene_url(133155)]}
    monkeypatch.setattr(pb, "search_scenes", lambda query, limit=20: terms)
    monkeypatch.setattr(pb, "scene_fragment_by_id", lambda scene_id: fragment)

    assert pb.scene_for_title(
        "Shalina Devine | It's all about pleasure") == fragment


def test_search_scenes_and_models_parse_payload(monkeypatch):
    payload = fixture("search_scene.json")
    monkeypatch.setattr(pb, "http_json", lambda url: payload)

    scenes = pb.search_scenes("Shalina Devine")
    models = pb.search_models("Shalina Devine")

    assert scenes[0]["id"] == "133155"
    assert scenes[0]["url"].endswith("/application/watch-page/133155")
    assert models[0]["id"] == "228717"
    assert models[0]["url"] == MODEL_URL


def test_index_entries(monkeypatch):
    monkeypatch.setattr(pb, "http_json", lambda url: fixture("trending.json"))
    entries = pb._index_entries(
        "https://pornbox.com/store/trending", 20, 2, "scene")

    assert entries[0] == {
        "url": "https://pornbox.com/application/watch-page/5697994",
        "title": (
            "Real Life Porno 108 Part 1: P-Sluts Karen and Sweet Cherry - "
            "Rimming, Piss Drinking and Hard Sex."
        ),
    }
    assert len(entries) == 2


def test_stash_action_scene_url(monkeypatch):
    fragment = {"title": "Scene", "urls": [SCENE_URL]}
    monkeypatch.setattr(pb, "scene_fragment", lambda url: fragment)

    assert pb.stash_action("sceneByURL", {"url": SCENE_URL}) == fragment


def test_stash_action_fragment_uses_file_path(monkeypatch):
    fragment = {"title": "Scene", "urls": [SCENE_URL]}
    monkeypatch.setattr(pb, "scene_for_title", lambda title: fragment)

    result = pb.stash_action("sceneByQueryFragment", {
        "files": [{"path": "/data/media/Handyman GP3561.mp4"}],
    })

    assert result == fragment


def test_stash_action_query_fragment_miss_is_empty(monkeypatch):
    monkeypatch.setattr(pb, "scene_for_title", lambda title: None)

    assert pb.stash_action(
        "sceneByQueryFragment", {"title": "Nothing matches"}) == {}


def test_stash_action_scene_name_returns_ranked_list(monkeypatch):
    payload = fixture("search_title.json")
    rows = payload["content"]["contents"]
    terms = [
        {"id": str(row["id"]), "name": row["scene_name"],
         "url": pb.scene_url(row["id"]), "data": row}
        for row in rows
    ]
    # Return the rows in reverse relevance order so the ranking is exercised.
    monkeypatch.setattr(
        pb, "search_scenes", lambda query, limit=20: list(reversed(terms)))
    monkeypatch.setattr(
        pb, "scene_fragment_by_id",
        lambda scene_id: {"title": "Scene", "urls": [pb.scene_url(scene_id)]})

    results = pb.stash_action("sceneByName", {
        "name": "Shalina Devine | It's all about pleasure"})

    assert len(results) == 2
    assert results[0]["urls"] == [pb.scene_url(133155)]
    assert results[1]["urls"] == [pb.scene_url(118015)]


def test_stash_action_performer_url(monkeypatch):
    fragment = {"name": "Shalina Devine", "urls": [MODEL_URL]}
    monkeypatch.setattr(pb, "performer_fragment", lambda url: fragment)

    assert pb.stash_action(
        "performerByURL", {"url": MODEL_URL}) == fragment


def test_stash_action_performer_fragment_by_name(monkeypatch):
    fragment = {"name": "Shalina Devine", "urls": [MODEL_URL]}
    monkeypatch.setattr(pb, "performer_for_name", lambda name: fragment)

    assert pb.stash_action(
        "performerByFragment", {"name": "Shalina Devine"}) == fragment


def test_stash_action_performer_name_returns_list(monkeypatch):
    models = [{
        "id": "228717",
        "name": "Shalina Devine",
        "url": MODEL_URL,
        "image": "https://example.test/headshot.jpg",
    }]
    monkeypatch.setattr(pb, "search_models", lambda name, limit=20: models)

    results = pb.stash_action("performerByName", {"name": "Shalina Devine"})

    assert results == [{
        "name": "Shalina Devine",
        "urls": [MODEL_URL],
        "image": "https://example.test/headshot.jpg",
    }]


def test_stash_result_normalises_tags_and_keeps_duration_int():
    result = pb._stash_result({
        "duration": 3624,
        "tags": ["facial_cumshot", "big_ass", {"name": "pov"}],
    })

    assert result["duration"] == 3624
    assert result["tags"] == [
        {"name": "Facial Cumshot"},
        {"name": "Big Ass"},
        {"name": "POV"},
    ]


def test_stash_main_prints_empty_object_on_error(monkeypatch, capsys):
    monkeypatch.setattr(pb, "stash_action", lambda action, payload: None)
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"title": "missing"}'))

    assert pb.main(["--stash", "sceneByQueryFragment"]) == 0
    assert capsys.readouterr().out.strip() == "{}"

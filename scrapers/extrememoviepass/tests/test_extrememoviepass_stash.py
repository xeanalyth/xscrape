import copy
import hashlib
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
SPEC = importlib.util.spec_from_file_location(
    "extrememoviepass_scraper", ROOT / "extrememoviepass_scraper.py")
emp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(emp)

SCENE_BRAND_URL = "https://allthoseboobs.com/videos/carmen-screws-with-dildo"
SCENE_UMBRELLA_URL = (
    "https://extrememoviepass.com/videos/carmen-screws-with-dildo")
OLD_SCENE_URL = (
    "https://extrememoviepass.com/t7/scenes/atb_carmen_01_vids.html")
PERFORMER_URL = "https://allthoseboobs.com/models/carmen-collins"


def fixture_text(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def fixture_json(name):
    return json.loads(fixture_text(name))


def fixture_props(name):
    return emp.parse_page_props(fixture_text(name))


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: network" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "  trigger_words:" in manifest
    assert "  index_url: https://extrememoviepass.com/videos" in manifest
    assert "  - ExtremeMoviePass" in manifest
    assert "  - Extreme Movie Pass" in manifest


def test_yaml_declares_expected_stash_actions():
    text = (ROOT / "extrememoviepass.yml").read_text(encoding="utf-8")
    for action in (
        "sceneByURL", "sceneByName", "sceneByFragment",
        "sceneByQueryFragment", "performerByURL", "performerByName",
        "performerByFragment",
    ):
        assert f"{action}:" in text
        assert f"- {action}" in text
    assert "search_images_scraper.py" in text
    assert "--stash" in text
    for domain in (
        "allthoseboobs.com/videos", "extrememoviepass.com/t7/scenes/",
        "extrememoviepass.com/videos", "realporn.xxx/videos",
        "vidzflix.com/videos", "allthoseboobs.com/models",
    ):
        assert domain in text


def test_scene_actions_on_brand_host(monkeypatch):
    monkeypatch.setattr(emp, "fetch_props", lambda url: fixture_props(
        "scene_brand.html"))

    scene = emp.scene_from_url(SCENE_BRAND_URL)

    assert scene["title"] == "Carmen screws with dildo"
    assert scene["date"] == "2026-09-15"
    assert scene["details"] == "Atb Carmen-01"
    assert scene["code"] == "158"
    assert scene["duration"] == "944"
    assert scene["urls"] == [SCENE_BRAND_URL]
    assert scene["image"] == (
        "https://thumbs.vidzflix.yppcdn.com/6/a/3/d/c/"
        "6a3dca684d4d7/poster_20008.jpg")
    assert scene["studio"] == {
        "name": "All Those Boobs",
        "urls": ["https://allthoseboobs.com"],
    }
    assert [item["name"] for item in scene["performers"]] == [
        "Carmen Collins", "Cindy Dollar"]
    assert scene["performers"][0]["urls"] == [
        "https://allthoseboobs.com/models/carmen-collins"]
    assert scene["performers"][0]["images"] == [
        "https://thumbs.vidzflix.yppcdn.com/models/6/a/3/d/a/"
        "6a3da9ac6229a/carmen-collins.jpg"]
    assert "Big Boobs" in [tag["name"] for tag in scene["tags"]]
    assert not any(
        tag["name"].casefold().startswith("css - ")
        for tag in scene["tags"])


def test_scene_on_umbrella_resolves_brand_studio(monkeypatch):
    monkeypatch.setattr(emp, "fetch_props", lambda url: fixture_props(
        "scene_umbrella.html"))

    scene = emp.scene_from_url(SCENE_UMBRELLA_URL)

    assert scene["studio"] == {
        "name": "All Those Boobs",
        "urls": ["https://allthoseboobs.com"],
    }
    assert scene["performers"][0]["urls"] == [
        "https://allthoseboobs.com/models/carmen-collins"]
    assert scene["urls"] == [SCENE_UMBRELLA_URL]


def test_scene_on_umbrella_without_brand_omits_studio(monkeypatch):
    props = fixture_props("scene_umbrella.html")
    content = props["content"]
    content["site_domains"] = [
        "allthoseboobs.com", "bangmyboobies.com",
        "extrememoviepass.com", "vidzflix.com"]
    content["description"] = "unknown-prefix-01"
    monkeypatch.setattr(emp, "fetch_props", lambda url: props)

    scene = emp.scene_from_url(SCENE_UMBRELLA_URL)

    assert "studio" not in scene
    assert scene["performers"][0]["urls"] == [
        "https://extrememoviepass.com/models/carmen-collins"]


def test_old_scene_url_and_fragment_lookup(monkeypatch):
    props = fixture_props("scene_brand.html")

    def fake_search(keyword, **kwargs):
        return [{
            "slug": "carmen-screws-with-dildo",
            "description": "Atb Carmen-01",
        }] if keyword.strip() else []

    monkeypatch.setattr(emp, "search_api", fake_search)
    monkeypatch.setattr(emp, "fetch_props", lambda url: props)

    old_scene = emp.scene_from_url(OLD_SCENE_URL)
    assert old_scene["title"] == "Carmen screws with dildo"
    assert old_scene["code"] == "158"

    fragment_scene = emp.scene_from_fragment({
        "files": [{"path": "/downloads/atb_carmen_01_vids.mp4"}],
    })
    assert fragment_scene["title"] == "Carmen screws with dildo"

    coded_scene = emp.stash_action("sceneByFragment", {
        "code": "atb_carmen_01",
    })
    assert coded_scene["title"] == "Carmen screws with dildo"


def test_scene_fragment_title_search_and_miss(monkeypatch):
    props = fixture_props("scene_brand.html")
    search_data = fixture_json("search_scene.json")["data"]

    def fake_search_api(keyword, **kwargs):
        if "carmen" in keyword.casefold():
            return search_data
        return []

    monkeypatch.setattr(emp, "search_api", fake_search_api)
    monkeypatch.setattr(emp, "fetch_props", lambda url: props)

    scene = emp.stash_action("sceneByQueryFragment", {
        "title": "Carmen screws with dildo",
    })
    assert scene["title"] == "Carmen screws with dildo"
    assert scene["code"] == "158"

    miss = emp.stash_action("sceneByQueryFragment", {
        "title": "Definitely not a scene zzz",
        "files": [{"path": "/downloads/unknown-scene.mp4"}],
    })
    assert miss == {}


def test_scene_by_name_returns_lightweight_results(monkeypatch):
    search_data = fixture_json("search_scene.json")["data"]
    monkeypatch.setattr(
        emp, "search_api", lambda keyword, **kwargs: search_data)

    results = emp.stash_action("sceneByName", {
        "name": "Carmen screws with dildo"})

    assert len(results) == 1
    assert results[0]["title"] == "Carmen screws with dildo"
    assert results[0]["urls"] == [
        "https://extrememoviepass.com/videos/carmen-screws-with-dildo"]
    assert results[0]["date"] == "2026-09-15"
    assert results[0]["studio"] == {
        "name": "All Those Boobs",
        "urls": ["https://allthoseboobs.com"],
    }


def test_performer_from_url_maps_details_and_stats(monkeypatch):
    props = fixture_props("model_carmen.html")
    props_dannie = fixture_props("model_dannie.html")
    current = {"props": props}

    monkeypatch.setattr(
        emp, "fetch_props", lambda url: current["props"])

    performer = emp.performer_from_url(PERFORMER_URL)
    assert performer["name"] == "Carmen Collins"
    assert performer["gender"] == "Female"
    assert performer["urls"] == [PERFORMER_URL]
    assert performer["images"] == [
        "https://thumbs.vidzflix.yppcdn.com/models/6/a/3/d/a/"
        "6a3da9ac6229a/carmen-collins.jpg"]
    assert performer["details"].startswith("Carmen Collins is ready")
    assert "Big Boobs" in [tag["name"] for tag in performer["tags"]]
    assert not any(
        tag["name"].casefold().startswith("css - ")
        for tag in performer["tags"])

    current["props"] = props_dannie
    dannie = emp.performer_from_url(
        "https://extrememoviepass.com/models/dannie-1")
    assert dannie["name"] == "Dannie"
    assert dannie["height"] == "159"
    assert dannie["country"] == "Switzerland"
    assert dannie["urls"] == [
        "https://extrememoviepass.com/models/dannie-1"]


def test_performer_name_search_and_fragment(monkeypatch):
    model_data = fixture_json("search_model.json")["data"]
    props = fixture_props("model_carmen.html")

    def fake_search_api(keyword, **kwargs):
        if "carmen" in keyword.casefold():
            return model_data
        return []

    monkeypatch.setattr(emp, "search_api", fake_search_api)
    monkeypatch.setattr(emp, "fetch_props", lambda url: props)

    results = emp.stash_action("performerByName", {
        "name": "Carmen Collins"})
    assert results == [{
        "name": "Carmen Collins",
        "urls": ["https://extrememoviepass.com/models/carmen-collins"],
        "images": [
            "https://thumbs.vidzflix.yppcdn.com/models/6/a/3/d/a/"
            "6a3da9ac6229a/carmen-collins.jpg"],
        "gender": "Female",
    }]

    performer = emp.stash_action("performerByFragment", {
        "name": "Carmen Collins"})
    assert performer["name"] == "Carmen Collins"
    assert performer["details"].startswith("Carmen Collins is ready")

    assert emp.stash_action("performerByFragment", {
        "name": "No Such Person Zzz",
    }) == {}
    assert emp.performer_from_url(
        "https://example.com/models/carmen-collins") is None


def test_performer_fields_parse_imperial_and_metric():
    raw = {
        "Name": "Test Model",
        "Gender": "Female",
        "Height": "5'8\"",
        "Weight": "150 lbs",
        "Measurements": "34D|24|35",
        "Haircolor": "Brunette",
        "Eyes": "Green",
        "Country": "United States",
        "Bio": "<p>First line</p><p>Second line</p>",
        "Tags": "CSS - All Those Boobs,Fetish",
    }
    performer = emp.to_scraped_performer(raw, PERFORMER_URL)
    assert performer["name"] == "Test Model"
    assert performer["height"] == "173"
    assert performer["weight"] == "68"
    assert performer["measurements"] == "34D-24-35"
    assert performer["hair_color"] == "Brunette"
    assert performer["eye_color"] == "Green"
    assert performer["country"] == "United States"
    assert performer["details"] == "First line\nSecond line"
    assert [tag["name"] for tag in performer["tags"]] == ["Fetish"]


def test_parse_page_props_requires_next_data():
    assert emp.parse_page_props("<html><body>No data</body></html>") is None
    assert emp.parse_page_props("") is None


def test_scene_search_ignores_duplicates(monkeypatch):
    item = fixture_json("search_scene.json")["data"][0]
    copy_item = copy.deepcopy(item)
    monkeypatch.setattr(
        emp, "search_api", lambda keyword, **kwargs: [item, copy_item])

    results = emp.scene_search("Carmen screws with dildo")

    assert len(results) == 1
    assert results[0]["urls"] == [
        "https://extrememoviepass.com/videos/carmen-screws-with-dildo"]

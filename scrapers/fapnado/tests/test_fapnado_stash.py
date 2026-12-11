import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "fapnado_scraper.py"
SPEC = importlib.util.spec_from_file_location("fapnado_scraper", SCRAPER)
fapnado = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fapnado)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
MODEL_HTML = (FIXTURES / "model.html").read_text(encoding="utf-8")

SCENE_URL = (
    "https://www.fapnado.xxx/videos/116610/"
    "after-party-foursome-lustful-white-chicks-huge-black-dicks-"
    "escalates-quickly/"
)
MODEL_URL = "https://www.fapnado.xxx/models/karlee-grey/"


def test_url_helpers():
    assert fapnado.video_id_from(SCENE_URL) == 116610
    assert fapnado.video_id_from("116610") == 116610
    assert fapnado.video_id_from(
        "https://www.fapnado.com/embed/116610/") == 116610
    assert fapnado.video_url_from("116610") == (
        "https://www.fapnado.xxx/videos/116610/x/")
    assert fapnado.video_url_from(
        "https://www.fapnado.com/embed/116610/") == (
            "https://www.fapnado.xxx/videos/116610/x/")
    assert fapnado.performer_url_from(MODEL_URL) == MODEL_URL
    assert fapnado.performer_url_from("Karlee Grey") == MODEL_URL

    with pytest.raises(fapnado.ScraperError):
        fapnado.video_url_from("https://example.com/video/1/")


def test_parse_scene():
    scene = fapnado.parse_scene(SCENE_HTML, SCENE_URL)

    assert scene["title"] == (
        "After party foursome lustful white chicks & huge black dicks "
        "escalates quickly")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2022-10-11"
    assert scene["duration"] == 750
    assert scene["image"] == (
        "https://www.fapnado.xxx/contents/videos_screenshots/"
        "116000/116610/preview.jpg")
    assert scene["details"].startswith("Horny party girls Karlee Grey")
    assert scene["studio"] == {
        "name": "Blacked RAW",
        "url": "https://www.fapnado.xxx/sites/blacked-raw/",
    }
    assert [p["name"] for p in scene["performers"]] == [
        "Karlee Grey", "Abigail Mac", "Joss Lescaf", "Jason Luv"]
    tag_names = [t["name"] for t in scene["tags"]]
    for name in ("BBC", "Interracial", "Squirting", "Reality",
                 "Blowjob", "Cumshot"):
        assert name in tag_names


def test_parse_scene_list():
    scenes = fapnado.parse_scene_list(SEARCH_HTML)

    assert len(scenes) >= 10
    assert scenes[0]["title"] == (
        "Three Asian gfs sharing dick in after party foursome")
    assert scenes[0]["url"] == (
        "https://www.fapnado.xxx/videos/333566/"
        "three-asian-gfs-sharing-dick-in-after-party-foursome/")
    assert scenes[0]["duration"] == 365
    assert scenes[0]["image"].endswith(
        "/333000/333566/320x240/1.jpg")


def test_parse_performer():
    performer = fapnado.parse_performer(MODEL_HTML, MODEL_URL)

    assert performer["name"] == "Karlee Grey"
    assert performer["url"] == MODEL_URL


def test_stash_actions(monkeypatch):
    monkeypatch.setattr(
        fapnado, "http_text",
        lambda url, *a, **k: SCENE_HTML if "/videos/" in url else SEARCH_HTML)

    scene = fapnado.stash_action("sceneByURL", {"url": SCENE_URL})
    assert scene["title"].startswith("After party foursome")
    assert scene["performers"]

    results = fapnado.stash_action(
        "sceneByName", {"name": "After party foursome"})
    assert isinstance(results, list)
    assert results

    monkeypatch.setattr(fapnado, "http_text", lambda *a, **k: MODEL_HTML)
    performer = fapnado.stash_action(
        "performerByURL", {"url": MODEL_URL})
    assert performer["name"] == "Karlee Grey"


def test_manifest_content_hash_matches_files():
    root = Path(__file__).parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = ["fapnado.yml", "fapnado_scraper.py"]

    digest = hashlib.sha256()
    for name in files:
        digest.update((root / name).read_bytes())

    assert "content_hash: " + digest.hexdigest() in manifest
    for name in files:
        assert "- " + name in manifest


def test_yml_declares_actions():
    root = Path(__file__).parents[1]
    text = (root / "fapnado.yml").read_text(encoding="utf-8")

    for action in (
        "sceneByURL",
        "sceneByName",
        "sceneByQueryFragment",
        "sceneByFragment",
        "performerByURL",
    ):
        assert action in text
    assert "fapnado_scraper.py" in text

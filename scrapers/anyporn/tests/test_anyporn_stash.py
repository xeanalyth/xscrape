import datetime
import importlib.util
import io
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "anyporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("anyporn_scraper", SCRAPER)
anyporn = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(anyporn)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_HTML = (FIXTURES / "scene.html").read_text(encoding="utf-8")
SCENE_MODELS_HTML = (FIXTURES / "scene_models.html").read_text(encoding="utf-8")
SEARCH_HTML = (FIXTURES / "search.html").read_text(encoding="utf-8")
MODEL_HTML = (FIXTURES / "model.html").read_text(encoding="utf-8")

SCENE_URL = "https://anyporn.com/4003/"
EMBED_URL = "https://anyporn.com/embed/4003/"
MODEL_URL = "https://anyporn.com/models/maxim-white/"
TODAY = datetime.date(2026, 12, 22)


def test_proxy_normalisation(monkeypatch):
    monkeypatch.setenv("ANYPORN_PROXY", "socks5://user:pass@proxy:1080")
    assert anyporn._proxy() == "socks5h://user:pass@proxy:1080"


def test_parse_duration_and_date():
    assert anyporn._parse_duration("PT8M15S") == 495
    assert anyporn._parse_duration("8min 15sec") == 495
    assert anyporn._parse_duration("6m:58s") == 418
    assert anyporn._parse_duration("495") == 495
    assert anyporn._parse_date("2012-11-04T10:47:39+00:00") == "2012-11-04"
    assert anyporn._parse_date("14 years ago", TODAY) == "2012-12-25"
    assert anyporn._parse_date("yesterday", TODAY) == "2026-12-21"


def test_scene_url_helpers():
    assert anyporn.scene_id_from(4003) == 4003
    assert anyporn.scene_id_from("4003") == 4003
    assert anyporn.scene_id_from(SCENE_URL) == 4003
    assert anyporn.scene_id_from(EMBED_URL) == 4003
    assert anyporn.scene_id_from("https://example.com/4003/") is None
    assert anyporn.scene_url_from(EMBED_URL) == SCENE_URL
    assert anyporn.scene_url_from("4003") == SCENE_URL


def test_parse_scene():
    scene = anyporn.parse_scene(SCENE_HTML, SCENE_URL, today=TODAY)

    assert scene["title"] == "Teen Chick Gets Tied Up in the Locker Room"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2012-11-04"
    assert scene["image"] == (
        "https://anyporn.com/contents/videos_screenshots/4000/4003/preview.jpg")
    assert scene["duration"] == 495
    assert scene["details"].startswith("This babe is the proof")
    assert scene["studio"] == {
        "name": "Sex and Submission",
        "url": "https://anyporn.com/channel/sex-and-submission/",
    }
    assert scene["tags"] == [
        {"name": "BDSM"}, {"name": "Bondage"}, {"name": "Rough"}]
    assert "performers" not in scene


def test_parse_scene_with_models_and_content_source_fallback():
    scene = anyporn.parse_scene(SCENE_MODELS_HTML, "https://anyporn.com/1005796/",
                                today=TODAY)

    assert scene["title"] == (
        "Maxim White with shaved pussy and natural tits getting fucked")
    assert scene["date"] == "2024-06-20"
    assert scene["duration"] == 418
    assert "details" not in scene
    assert scene["studio"] == {"name": "Club SweetHearts"}
    assert scene["performers"] == [
        {"name": "Maxim White", "url": MODEL_URL},
        {"name": "Msour Teen"},
    ]
    tag_names = [tag["name"] for tag in scene["tags"]]
    assert "HD Teen" in tag_names
    assert "Pussy Licking" in tag_names
    assert "Maxim White" not in tag_names
    assert "Msour Teen" not in tag_names


def test_parse_search_results():
    scenes = anyporn.parse_scene_list(SEARCH_HTML)

    assert [scene["url"] for scene in scenes] == [
        "https://anyporn.com/1005796/",
        "https://anyporn.com/1033972/",
    ]
    assert scenes[0]["title"] == (
        "Maxim White with shaved pussy and natural tits getting fucked")
    assert scenes[0]["image"] == (
        "https://static-ap3.cdnanp.com/videos_screenshots/1005000/"
        "1005796/240x180/8.jpg")
    assert scenes[0]["duration"] == 418
    assert scenes[1]["duration"] == 478


def test_parse_performer():
    performer = anyporn.parse_performer(MODEL_HTML, MODEL_URL)
    assert performer == {"name": "Maxim White", "url": MODEL_URL}
    assert anyporn.performer_url_from("Maxim White") == MODEL_URL
    assert anyporn.is_performer_url(MODEL_URL)
    assert not anyporn.is_performer_url("https://anyporn.com/4003/")


def test_search_scenes_uses_search_path(monkeypatch):
    requested = []

    def fake_http_text(url, **kwargs):
        requested.append(url)
        return SEARCH_HTML

    monkeypatch.setattr(anyporn, "http_text", fake_http_text)
    results = anyporn.search_scenes("Maxim White", limit=1)

    assert requested == ["https://anyporn.com/search/Maxim+White/"]
    assert len(results) == 1
    assert results[0]["url"] == "https://anyporn.com/1005796/"


def test_stash_action_scene_by_url_and_result_schema(monkeypatch):
    monkeypatch.setattr(anyporn, "http_text", lambda *a, **k: SCENE_HTML)
    result = anyporn.stash_action("sceneByURL", {"url": EMBED_URL})
    normalised = anyporn._stash_result(result)

    assert normalised["urls"] == [SCENE_URL]
    assert "url" not in normalised
    assert normalised["studio"]["urls"] == [
        "https://anyporn.com/channel/sex-and-submission/"]
    assert normalised["tags"] == [
        {"name": "BDSM"}, {"name": "Bondage"}, {"name": "Rough"}]


def test_stash_action_scene_by_fragment_fetches_best_match(monkeypatch):
    pages = {
        "https://anyporn.com/search/Maxim+White/": SEARCH_HTML,
        "https://anyporn.com/1005796/": SCENE_MODELS_HTML,
    }

    def fake_http_text(url, **kwargs):
        return pages[url]

    monkeypatch.setattr(anyporn, "http_text", fake_http_text)
    result = anyporn.stash_action(
        "sceneByFragment", {"title": "Maxim White", "url": ""})

    assert result["title"].startswith("Maxim White")
    assert result["performers"][0]["name"] == "Maxim White"


def test_stash_action_performer_by_name(monkeypatch):
    requested = []

    def fake_http_text(url, **kwargs):
        requested.append(url)
        return MODEL_HTML

    monkeypatch.setattr(anyporn, "http_text", fake_http_text)
    assert anyporn.stash_action("performerByName", {"name": "Maxim White"}) == [
        {"name": "Maxim White", "url": MODEL_URL}]
    assert requested == [MODEL_URL]


def test_stash_cli_returns_json_on_miss(monkeypatch):
    monkeypatch.setattr(anyporn, "http_text", lambda *a, **k: SCENE_HTML)
    stdin = io.StringIO(json.dumps({"url": "https://example.com/4003/"}))
    stdout = io.StringIO()
    monkeypatch.setattr("sys.stdin", stdin)
    monkeypatch.setattr("sys.stdout", stdout)

    assert anyporn.main(["--stash", "sceneByURL"]) == 0
    assert json.loads(stdout.getvalue()) == {}


def test_cli_batch(tmp_path, monkeypatch):
    monkeypatch.setattr(anyporn, "http_text", lambda *a, **k: SCENE_HTML)
    source = tmp_path / "urls.txt"
    source.write_text(SCENE_URL + "\n", encoding="utf-8")
    target = tmp_path / "out.jsonl"

    args = anyporn.build_parser().parse_args(
        ["batch", str(source), "--out", str(target)])
    assert anyporn._cmd_batch(args) == 0
    lines = target.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["title"] == (
        "Teen Chick Gets Tied Up in the Locker Room")

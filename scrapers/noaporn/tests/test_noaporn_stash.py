"""Stash protocol and search tests for the Noa Porn scraper."""

import importlib.util
import io
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).resolve().parents[1] / "noaporn_scraper.py"
SPEC = importlib.util.spec_from_file_location("noaporn_scraper", SCRAPER)
noa = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(noa)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://noaporn.com/video/ph6070570eadfbe/"
    "biphoria-anything-goes-at-couple-s-first-bisexual-orgy-party"
)
PERFORMER_URL = "https://noaporn.com/pornstar/victoria-pure"


def fixture_json(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _fake_http_json(url: str):
    if "/api/video/" in url:
        return fixture_json("video.json")
    if "/api/pornstar/" in url:
        return fixture_json("performer.json")
    if "/api/suggest" in url:
        return fixture_json("suggest.json")
    if "/api/search" in url:
        return fixture_json("search.json")
    raise AssertionError(f"unexpected URL: {url}")


def test_stash_result_renames_url_and_normalises_tags():
    result = noa._stash_result({
        "url": SCENE_URL,
        "tags": [{"name": "Bisexual"}, {"name": "bisexual"}],
        "performers": [{"name": "Victoria Pure", "url": PERFORMER_URL}],
    })

    assert result["urls"] == [SCENE_URL]
    assert "url" not in result
    assert len(result["tags"]) == 1
    assert result["performers"][0]["urls"] == [PERFORMER_URL]


def test_scene_by_url(monkeypatch):
    monkeypatch.setattr(noa, "http_json", _fake_http_json)

    scene = noa.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"] == "Bisexual orgy with Victoria Pure and Nicole Sweet"
    assert scene["code"] == "ikobolo70ea"


def test_scene_by_name_uses_search(monkeypatch):
    monkeypatch.setattr(noa, "http_json", _fake_http_json)

    results = noa.stash_action("sceneByName", {"name": "bisexual orgy"})

    assert isinstance(results, list)
    assert results[0]["code"] == "ph6070570eadfbe"


def test_scene_by_fragment_uses_url_or_title(monkeypatch):
    monkeypatch.setattr(noa, "http_json", _fake_http_json)

    by_url = noa.stash_action("sceneByFragment", {"urls": [SCENE_URL]})
    assert by_url["code"] == "ikobolo70ea"
    assert by_url["title"] == (
        "Bisexual orgy with Victoria Pure and Nicole Sweet")

    by_title = noa.stash_action(
        "sceneByFragment",
        {"title": "BiPhoria - Anything Goes At Couple's First Bisexual Orgy Party"})
    assert by_title["title"] == (
        "Bisexual orgy with Victoria Pure and Nicole Sweet")


def test_performer_actions(monkeypatch):
    monkeypatch.setattr(noa, "http_json", _fake_http_json)

    by_url = noa.stash_action("performerByURL", {"url": PERFORMER_URL})
    assert by_url == {"name": "Victoria Pure", "url": PERFORMER_URL}

    by_name = noa.stash_action("performerByName", {"name": "Victoria Pure"})
    assert by_name[0] == {"name": "Victoria Pure", "url": PERFORMER_URL}

    by_fragment = noa.stash_action(
        "performerByFragment", {"name": "Victoria Pure"})
    assert by_fragment == {"name": "Victoria Pure", "url": PERFORMER_URL}


def test_scene_for_title_falls_back_to_listing_on_fetch_error(monkeypatch):
    def fake_json(url):
        if "/api/search" in url:
            return fixture_json("search.json")
        raise noa.ScraperError("HTTP 404", status=404)

    monkeypatch.setattr(noa, "http_json", fake_json)

    scene = noa.scene_for_title("BiPhoria - Anything Goes")

    assert scene["code"] == "ph6070570eadfbe"


def test_search_treats_rate_limit_as_empty(monkeypatch):
    def fake_json(url):
        raise noa.ScraperError("HTTP 429", status=429)

    monkeypatch.setattr(noa, "http_json", fake_json)
    assert noa.search_scenes("anything") == []
    assert noa.search_performers("Victoria") == []


def test_cli_stash_error_shapes(monkeypatch, capsys):
    def fail(action, payload):
        raise noa.ScraperError("boom")

    monkeypatch.setattr(noa, "stash_action", fail)
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))

    assert noa.main(["--stash", "sceneByName"]) == 0
    assert capsys.readouterr().out.strip() == "[]"

    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    assert noa.main(["--stash", "sceneByURL"]) == 0
    assert capsys.readouterr().out.strip() == "{}"

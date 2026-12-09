import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "faplane_scraper.py"
SPEC = importlib.util.spec_from_file_location("faplane_scraper", SCRAPER)
faplane = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(faplane)

ROOT = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
MODEL_URL = "https://faplane.com/model/jackie-daniels"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_model_maps_profile_fields():
    performer = faplane.parse_model(json.loads(fixture("model.json")), MODEL_URL)
    assert performer["name"] == "Jackie Daniels"
    assert performer["urls"] == [MODEL_URL]
    assert performer["image"].endswith("jackie-daniels.jpg")
    assert performer["details"] == "Jackie Daniels is an American model."
    assert performer["country"] == "USA"
    assert performer["gender"] == "Female"
    assert performer["height"] == "165"
    assert performer["weight"] == "56"
    assert performer["ethnicity"] == "White"
    assert performer["hair_color"] == "Black"
    assert performer["measurements"] == "32B-26-37"
    assert "eye_color" not in performer
    assert "tattoos" not in performer


def test_parse_model_without_stats_or_image():
    performer = faplane.parse_model({
        "model": {"name": "Abella Danger", "slug": "abella-danger"}})
    assert performer == {
        "name": "Abella Danger",
        "urls": ["https://faplane.com/model/abella-danger"],
    }


def test_parse_model_html_fallback():
    performer = faplane.parse_model_html(fixture("model.html"), MODEL_URL)
    assert performer["name"] == "Jackie Daniels"
    assert performer["urls"] == [MODEL_URL]
    assert performer["details"] == "Jackie Daniels is an American model."
    assert performer["image"].endswith("jackie-daniels.jpg")
    assert performer["gender"] == "Female"
    assert performer["country"] == "USA"
    assert performer["height"] == "165"
    assert performer["weight"] == "56"
    assert performer["ethnicity"] == "White"
    assert performer["hair_color"] == "Black"
    assert performer["measurements"] == "32B-26-37"


def test_fetch_performer_accepts_trailing_slash(monkeypatch):
    calls = []

    def fake_http(url, proxy=None):
        calls.append(url)
        return fixture("model.json")

    monkeypatch.setattr(faplane, "http_text", fake_http)
    performer = faplane.fetch_performer(
        "https://faplane.com/model/jackie-daniels/")
    assert performer["name"] == "Jackie Daniels"
    assert performer["urls"] == [MODEL_URL]
    assert calls == [
        "https://faplane.com/api/v1/models/jackie-daniels?page=1"]


def test_fetch_performer_falls_back_to_html(monkeypatch):
    calls = []

    def fake_http(url, proxy=None):
        calls.append(url)
        if "/api/v1/" in url:
            raise faplane.ScraperError("HTTP 503")
        return fixture("model.html")

    monkeypatch.setattr(faplane, "http_text", fake_http)
    performer = faplane.fetch_performer(MODEL_URL)
    assert performer["name"] == "Jackie Daniels"
    assert calls == [
        "https://faplane.com/api/v1/models/jackie-daniels?page=1",
        MODEL_URL,
    ]


def test_performer_for_name_uses_slug_api(monkeypatch):
    calls = []

    def fake_http(url, proxy=None):
        calls.append(url)
        return fixture("model.json")

    monkeypatch.setattr(faplane, "http_text", fake_http)
    performer = faplane.performer_for_name("Jackie Daniels")
    assert performer["name"] == "Jackie Daniels"
    assert calls == [
        "https://faplane.com/api/v1/models/jackie-daniels?page=1"]


def test_performer_for_name_falls_back_to_index(monkeypatch):
    calls = []

    def fake_http(url, proxy=None):
        calls.append(url)
        if "/api/v1/models?" in url:
            return fixture("models.json")
        raise faplane.ScraperError("HTTP 404")

    monkeypatch.setattr(faplane, "http_text", fake_http)
    performer = faplane.performer_for_name("Jackie Daniels")
    assert performer["name"] == "Jackie Daniels"
    assert calls[-1] == (
        "https://faplane.com/api/v1/models?limit=200&sort=name")


def test_performer_for_name_rejects_unknown(monkeypatch):
    def fake_http(url, proxy=None):
        if "/api/v1/models?" in url:
            return fixture("models.json")
        raise faplane.ScraperError("HTTP 404")

    monkeypatch.setattr(faplane, "http_text", fake_http)
    assert faplane.performer_for_name("Nobody Here") == {}


def test_stash_action_by_url(monkeypatch):
    monkeypatch.setattr(
        faplane, "http_text",
        lambda url, proxy=None: fixture("model.json"))
    assert faplane.stash_action(
        "performerByURL", {"url": MODEL_URL})["name"] == "Jackie Daniels"


def test_stash_action_by_name(monkeypatch):
    monkeypatch.setattr(
        faplane, "http_text",
        lambda url, proxy=None: fixture("model.json"))
    assert faplane.stash_action(
        "performerByName", {"name": "Jackie Daniels"})[0]["name"] == (
            "Jackie Daniels")
    assert faplane.stash_action(
        "performerByName", {"name": "Nobody Here"}) == []


def test_stash_action_by_fragment(monkeypatch):
    monkeypatch.setattr(
        faplane, "http_text",
        lambda url, proxy=None: fixture("model.json"))
    assert faplane.stash_action(
        "performerByFragment", {"urls": [MODEL_URL]})["name"] == (
            "Jackie Daniels")
    assert faplane.stash_action(
        "performerByFragment", {"name": "Jackie Daniels"})["name"] == (
            "Jackie Daniels")


def test_yaml_declares_performer_actions():
    text = (ROOT / "faplane.yml").read_text(encoding="utf-8")
    assert "performerByURL:" in text
    assert "performerByName:" in text
    assert "performerByFragment:" in text
    assert "faplane.com/model/" in text
    assert "faplane_scraper.py" in text

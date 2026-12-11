import importlib.util
import json
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "vidzx_scraper.py"
SPEC = importlib.util.spec_from_file_location("vidzx_scraper", SCRAPER)
vidzx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vidzx)

ROOT = Path(__file__).parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
MODEL_URL = "https://vidzx.org/model/bonnie-blue"
BIO = (
    "I'm the girl who fucked 1057 men in 12 hours, barely legal teens, "
    "cheating husbands, dads, sons and anyone who wants to fill my holes")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_model_maps_profile_fields():
    performer = vidzx.parse_model(json.loads(fixture("model.json")), MODEL_URL)
    assert performer["name"] == "Bonnie Blue"
    assert performer["urls"] == [MODEL_URL]
    assert performer["image"].endswith("bonnie-blue-cover.jpg")
    assert performer["details"] == BIO
    assert performer["gender"] == "Female"
    assert performer["height"] == "163"
    assert performer["weight"] == "53"
    assert performer["ethnicity"] == "White"
    assert performer["eye_color"] == "Blue"
    assert performer["hair_color"] == "Blonde"
    assert performer["measurements"] == "C--"
    assert performer["fake_tits"] == "No"
    assert "country" not in performer
    assert "tattoos" not in performer


def test_parse_model_without_stats_or_image():
    performer = vidzx.parse_model({
        "model": {"name": "Abella Danger", "slug": "abella-danger"}})
    assert performer == {
        "name": "Abella Danger",
        "urls": ["https://vidzx.org/model/abella-danger"],
    }


def test_parse_model_html_fallback():
    performer = vidzx.parse_model_html(fixture("model.html"), MODEL_URL)
    assert performer["name"] == "Bonnie Blue"
    assert performer["urls"] == [MODEL_URL]
    assert performer["details"] == BIO
    assert performer["image"].endswith("bonnie-blue-cover.jpg")
    assert performer["gender"] == "Female"
    assert performer["height"] == "163"
    assert performer["weight"] == "53"
    assert performer["ethnicity"] == "White"
    assert performer["eye_color"] == "Blue"
    assert performer["hair_color"] == "Blonde"
    assert performer["measurements"] == "C--"
    assert performer["fake_tits"] == "No"


def test_fetch_performer_accepts_trailing_slash(monkeypatch):
    calls = []

    def fake_http(url, proxy=None):
        calls.append(url)
        return fixture("model.json")

    monkeypatch.setattr(vidzx, "http_text", fake_http)
    performer = vidzx.fetch_performer(
        "https://vidzx.org/model/bonnie-blue/")
    assert performer["name"] == "Bonnie Blue"
    assert performer["urls"] == [MODEL_URL]
    assert calls == [
        "https://vidzx.org/api/v1/models/bonnie-blue?page=1"]


def test_fetch_performer_falls_back_to_html(monkeypatch):
    calls = []

    def fake_http(url, proxy=None):
        calls.append(url)
        if "/api/v1/" in url:
            raise vidzx.ScraperError("HTTP 503")
        return fixture("model.html")

    monkeypatch.setattr(vidzx, "http_text", fake_http)
    performer = vidzx.fetch_performer(MODEL_URL)
    assert performer["name"] == "Bonnie Blue"
    assert calls == [
        "https://vidzx.org/api/v1/models/bonnie-blue?page=1",
        MODEL_URL,
    ]


def test_performer_for_name_uses_slug_api(monkeypatch):
    calls = []

    def fake_http(url, proxy=None):
        calls.append(url)
        return fixture("model.json")

    monkeypatch.setattr(vidzx, "http_text", fake_http)
    performer = vidzx.performer_for_name("Bonnie Blue")
    assert performer["name"] == "Bonnie Blue"
    assert calls == [
        "https://vidzx.org/api/v1/models/bonnie-blue?page=1"]


def test_performer_for_name_falls_back_to_index(monkeypatch):
    calls = []

    def fake_http(url, proxy=None):
        calls.append(url)
        if "/api/v1/models?" in url:
            return fixture("models.json")
        raise vidzx.ScraperError("HTTP 404")

    monkeypatch.setattr(vidzx, "http_text", fake_http)
    performer = vidzx.performer_for_name("Bonnie Blue")
    assert performer["name"] == "Bonnie Blue"
    assert calls[-1] == (
        "https://vidzx.org/api/v1/models?limit=200&sort=name")


def test_performer_for_name_rejects_unknown(monkeypatch):
    def fake_http(url, proxy=None):
        if "/api/v1/models?" in url:
            return fixture("models.json")
        raise vidzx.ScraperError("HTTP 404")

    monkeypatch.setattr(vidzx, "http_text", fake_http)
    assert vidzx.performer_for_name("Nobody Here") == {}


def test_stash_action_by_url(monkeypatch):
    monkeypatch.setattr(
        vidzx, "http_text",
        lambda url, proxy=None: fixture("model.json"))
    assert vidzx.stash_action(
        "performerByURL", {"url": MODEL_URL})["name"] == "Bonnie Blue"


def test_stash_action_by_name(monkeypatch):
    monkeypatch.setattr(
        vidzx, "http_text",
        lambda url, proxy=None: fixture("model.json"))
    assert vidzx.stash_action(
        "performerByName", {"name": "Bonnie Blue"})[0]["name"] == (
            "Bonnie Blue")
    monkeypatch.setattr(
        vidzx, "http_text",
        lambda url, proxy=None: (_ for _ in ()).throw(
            vidzx.ScraperError("HTTP 404")))
    assert vidzx.stash_action(
        "performerByName", {"name": "Nobody Here"}) == []


def test_stash_action_by_fragment(monkeypatch):
    monkeypatch.setattr(
        vidzx, "http_text",
        lambda url, proxy=None: fixture("model.json"))
    assert vidzx.stash_action(
        "performerByFragment", {"urls": [MODEL_URL]})["name"] == (
            "Bonnie Blue")
    assert vidzx.stash_action(
        "performerByFragment", {"name": "Bonnie Blue"})["name"] == (
            "Bonnie Blue")


def test_yaml_declares_performer_actions():
    text = (ROOT / "vidzx.yml").read_text(encoding="utf-8")
    assert "performerByURL:" in text
    assert "performerByName:" in text
    assert "performerByFragment:" in text
    assert "vidzx.org/model/" in text
    assert "vidzx_scraper.py" in text

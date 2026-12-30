import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "pornbasedata_scraper", ROOT / "pornbasedata_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
ENTITY_URL = "https://pornbasedata.com/wiki/Q2"


def _fixtures():
    entity = json.loads(
        (FIXTURES / "entity_q2.json").read_text(encoding="utf-8"))
    labels = json.loads(
        (FIXTURES / "labels.json").read_text(encoding="utf-8"))
    return entity, labels


def test_parse_entity_fixture_to_performer():
    payload, label_payload = _fixtures()
    labels = module.label_map_from_payload(label_payload)
    performer = module.parse_entity(payload, "Q2", labels)
    assert performer["name"] == "Fabio Toba"
    assert performer["aliases"] == "Muhammad Fadly Djalil, Muhammad Djalil"
    assert performer["birthdate"] == "1987-08-20"
    assert performer["death_date"] == "2024-01-02"
    assert performer["height"] == "168"
    assert performer["weight"] == "70"
    assert performer["career_start"] == "2017"
    assert performer["career_end"] == "2021"
    assert performer["gender"] == "Male"
    assert performer["hair_color"] == "Black"
    assert performer["eye_color"] == "Brown"
    assert performer["ethnicity"] == "Asian"
    assert performer["country"] == "Indonesia"
    image_url = (
        "https://pornbasedata.com/wiki/Special:Redirect/file/Fabio%20Toba.jpg")
    assert performer["image"] == image_url
    assert performer["images"] == [image_url]
    assert performer["urls"] == [
        "https://pornbasedata.com/wiki/Q2",
        "https://www.instagram.com/fabiotobax",
        "https://twitter.com/fabiotobaxxx",
    ]


def test_p18_is_used_only_for_image_like_values():
    payload, _ = _fixtures()
    performer = module.parse_entity(payload, "Q2", {})
    assert all("see also" not in value for value in performer["images"])
    payload = {"entities": {"Q9": {
        "id": "Q9",
        "labels": {"en": {"value": "Test Person"}},
        "claims": {"P18": [{
            "rank": "normal",
            "mainsnak": {"snaktype": "value", "datavalue": {
                "value": "File:Test Photo.jpg", "type": "string"}},
        }]},
    }}}
    performer = module.parse_entity(payload, "Q9", {})
    assert performer["image"] == (
        "https://pornbasedata.com/wiki/Special:Redirect/file/Test%20Photo.jpg")


def test_entity_id_from_url_routing():
    assert module.entity_id_from_url(ENTITY_URL) == "Q2"
    assert module.entity_id_from_url(
        "https://www.pornbasedata.com/wiki/Q123?oldid=1") == "Q123"
    assert module.entity_id_from_url(
        "https://pornbasedata.com/wiki/Special:EntityData/Q42.json") == "Q42"
    assert module.is_performer_url(ENTITY_URL)
    assert not module.is_performer_url("https://pornbasedata.com/")
    assert not module.is_performer_url(
        "https://pornbasedata.com/wiki/PBD:Main_Page")
    assert not module.is_performer_url("https://example.com/wiki/Q2")


def test_fetch_performer_uses_api_and_resolves_labels(monkeypatch):
    entity, labels = _fixtures()
    calls = []

    def fake_get_json(url, **kwargs):
        calls.append(url)
        if "props=labels&" in url:
            return labels
        if "ids=Q2" in url:
            return entity
        raise AssertionError(url)

    monkeypatch.setattr(module, "get_json", fake_get_json)
    performer = module.fetch_performer(ENTITY_URL)
    assert performer["name"] == "Fabio Toba"
    assert performer["country"] == "Indonesia"
    assert any("action=wbgetentities" in url for url in calls)
    assert module.performer_fragment({"url": "https://example.com/x"}) == {}
    monkeypatch.setattr(
        module, "fetch_performer", lambda url: {"name": "Fabio Toba"})
    assert module.performer_fragment({"url": ENTITY_URL}) == {
        "name": "Fabio Toba"}


def test_cli_performer_by_url(monkeypatch, capsys):
    entity, labels = _fixtures()

    def fake_get_json(url, **kwargs):
        if "props=labels&" in url:
            return labels
        return entity

    monkeypatch.setattr(module, "get_json", fake_get_json)
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": ENTITY_URL})))
    assert module.main(["--stash", "performerByURL"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["name"] == "Fabio Toba"
    assert payload["height"] == "168"

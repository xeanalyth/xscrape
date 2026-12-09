import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "hgf_network_scraper", ROOT / "hgf_network_scraper.py")
hgf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hgf)

MODEL = {
    "profileName": "Adrian Monroe",
    "squareAvatar": "https://cdn.example/adrian.webp",
    "aboutMe": "A model bio.",
    "physic": {
        "heightData": {"feet": 6, "inches": 0},
        "weight": 180,
        "sexString": "male",
    },
    "location": "Texas, USA",
}


def test_performer_from_model():
    performer = hgf._performer_from_model(
        MODEL, "https://www.biguysfuck.com/model/adrian-monroe")
    assert performer["name"] == "Adrian Monroe"
    assert performer["height"] == "183"
    assert performer["weight"] == "82"
    assert performer["country"] == "US"


def test_search_performers(monkeypatch):
    monkeypatch.setattr(hgf, "http_json", lambda url, site: {
        "videos": {"data": [{
            "name": "Adrian Monroe",
            "slug": "adrian-monroe",
            "avatar": "https://cdn.example/adrian.webp",
        }]}
    })
    assert hgf.search_performers("Adrian", "biguysfuck") == [{
        "name": "Adrian Monroe",
        "url": "https://www.biguysfuck.com/model/adrian-monroe",
        "image": "https://cdn.example/adrian.webp",
    }]


def test_fetch_performer_site_from_url(monkeypatch):
    page = (
        '<script id="__NEXT_DATA__" type="application/json">'
        + json.dumps({"props": {"pageProps": {"dehydratedState": {
            "queries": [{"state": {"data": MODEL}}]}}}})
        + "</script>")
    seen = {}

    def fake_text(url, site, accept="application/json"):
        seen["url"] = url
        seen["site"] = site
        return page

    monkeypatch.setattr(hgf, "http_text", fake_text)
    performer = hgf.fetch_performer(
        "https://www.sugardaddyporn.com/model/adrian-monroe", "biguysfuck")
    assert performer["name"] == "Adrian Monroe"
    assert seen["site"] == "sugardaddyporn"


def test_performer_from_fragment_uses_name(monkeypatch):
    monkeypatch.setattr(hgf, "search_performers", lambda name, site, limit=1: [{
        "name": "Adrian Monroe",
        "url": "https://www.biguysfuck.com/model/adrian-monroe",
    }])
    monkeypatch.setattr(hgf, "fetch_performer",
                        lambda url, site: {"name": "Adrian Monroe"})
    assert hgf.performer_from_fragment(
        {"name": "Adrian Monroe"}, "biguysfuck")["name"] == "Adrian Monroe"

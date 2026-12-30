import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

_LOAD = importlib.util.spec_from_file_location(
    "modelmayhem_scraper", ROOT / "modelmayhem_scraper.py")
module = importlib.util.module_from_spec(_LOAD)
_LOAD.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
PROFILE_URL = "https://www.modelmayhem.com/danehalo"


def test_parse_performer_fixture():
    performer = module.parse_performer(
        (FIXTURES / "profile.html").read_text(encoding="utf-8"), PROFILE_URL)
    assert performer["name"] == "Dana Halo"
    assert performer["urls"] == [PROFILE_URL]
    assert performer["gender"] == "female"
    assert performer["ethnicity"] == "Caucasian"
    assert performer["eye_color"] == "Blue"
    assert performer["hair_color"] == "Blonde"
    assert performer["height"] == "170"
    assert performer["weight"] == "55"
    assert performer["measurements"] == "34C-24-35"
    assert performer["tattoos"] == "None"
    assert performer["piercings"] == "Navel"
    assert performer["country"] == "United States"
    assert performer["birthdate"] == "1995-01-15"
    assert performer["image"] == (
        "https://images.modelmayhem.com/avatars/dana-halo.jpg")


def test_gender_and_measurement_helpers():
    assert module._parse_height("5' 7\"") == "170"
    assert module._parse_weight("120 lbs") == "54"
    assert module._parse_date("January 15, 1995 (Age 30)") == "1995-01-15"
    assert module._parse_date("1995-01-15T00:00:00Z") == "1995-01-15"


def test_routing_and_fragment(monkeypatch):
    assert module.is_performer_url(PROFILE_URL)
    assert module.is_performer_url("https://modelmayhem.com/2528954")
    assert not module.is_performer_url("https://www.modelmayhem.com/search?q=x")
    assert not module.is_performer_url("https://example.com/danehalo")
    assert module.performer_fragment({"name": ""}) == {}

    markup = (FIXTURES / "profile.html").read_text(encoding="utf-8")
    monkeypatch.setattr(module, "get_text", lambda *a, **k: markup)
    performer = module.fetch_performer(PROFILE_URL)
    assert performer["name"] == "Dana Halo"
    assert module.fetch_performer("https://example.com/danehalo") == {}


def test_search_and_fragment(monkeypatch):
    search_html = (FIXTURES / "search.html").read_text(encoding="utf-8")
    profile_html = (FIXTURES / "profile.html").read_text(encoding="utf-8")

    def fake_get_text(url, **kwargs):
        if "/search" in url:
            return search_html
        assert url == PROFILE_URL
        return profile_html

    monkeypatch.setattr(module, "get_text", fake_get_text)
    results = module.search_performers("dana")
    assert [item["name"] for item in results] == ["Dana Halo", "Dana Model"]
    assert results[0]["urls"] == [PROFILE_URL]
    assert results[0]["image"].endswith("dana-halo.jpg")
    assert module.search_performers("") == []

    performer = module.performer_fragment({"name": "Dana Halo"})
    assert performer["country"] == "United States"
    assert performer["birthdate"] == "1995-01-15"
    assert module.performer_fragment(
        {"url": "https://example.com/x"}) == {}


def test_cli_search_and_miss(monkeypatch, capsys):
    monkeypatch.setattr(module, "search_performers", lambda query: [])
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"name": "x"}'))
    assert module.main(["--stash", "performerByName"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"name": ""}'))
    assert module.main(["--stash", "performerByFragment"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_package_is_standalone():
    source = (ROOT / "modelmayhem_scraper.py").read_text(encoding="utf-8")
    assert "run_stash_cli" in source
    assert not (ROOT / "yt_dlp_plugins").exists()

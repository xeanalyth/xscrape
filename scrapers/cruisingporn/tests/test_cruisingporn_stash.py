import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
_spec = importlib.util.spec_from_file_location(
    "cruisingporn_scraper", ROOT / "cruisingporn_scraper.py")
module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
PERFORMER_URL = (
    "https://cruisingporn.com/verify/models/BastianKarim.html")


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: aggregator" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest


def test_yaml_declares_expected_script_actions():
    text = (ROOT / "cruisingporn.yml").read_text(encoding="utf-8")
    for action in ("performerByURL", "performerByFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text


def test_parse_performer_fixture():
    markup = (FIXTURES / "performer.html").read_text(encoding="utf-8")
    performer = module.parse_performer(markup, PERFORMER_URL)
    assert performer["name"] == "Bastian Karim"
    assert performer["gender"] == "Male"
    assert performer["country"] == "Colombian"
    assert performer["height"] == "170"
    assert performer["penis_length"] == "17"
    assert performer["circumcised"] == "Uncut"
    assert performer["tags"] == [{"name": "Bottom"}]
    assert performer["details"].startswith("Bastian Karim has always been")
    assert performer["image"] == (
        "https://cruisingporn.com/verify/content/contentthumbs/02/75/"
        "275-set-3x.jpg")
    assert performer["urls"] == [PERFORMER_URL]


def test_routing_and_fragment_miss():
    assert module.is_performer_url(PERFORMER_URL)
    assert not module.is_performer_url(
        "https://cruisingporn.com/verify/models/models.html")
    assert not module.is_performer_url(
        "https://cruisingporn.com/verify/models/a/models.html")
    assert not module.is_performer_url("https://example.com/models/x.html")
    assert module.performer_fragment({"url": "https://example.com/x"}) == {}
    assert module.performer_fragment({"name": "Bastian Karim"}) == {}


def test_fetch_performer_and_stash_cli(monkeypatch, capsys):
    markup = (FIXTURES / "performer.html").read_text(encoding="utf-8")
    calls = []

    def fake_get_text(url, **kwargs):
        calls.append((url, kwargs))
        return markup

    monkeypatch.setattr(module, "get_text", fake_get_text)
    performer = module.fetch_performer(PERFORMER_URL)
    assert performer["name"] == "Bastian Karim"
    assert calls[0][1]["site"] == "cruisingporn"

    monkeypatch.setattr(sys, "stdin", io.StringIO(
        json.dumps({"url": PERFORMER_URL})))
    assert module.main(["--stash", "performerByURL"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["name"] == "Bastian Karim"
    assert data["urls"] == [PERFORMER_URL]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

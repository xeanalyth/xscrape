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
    "pornopedia_scraper", ROOT / "pornopedia_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"
PERFORMER_URL = "https://en.pornopedia.com/wiki/Mia_Khalifa"


def test_parse_api_payload_fixture():
    payload = json.loads(
        (FIXTURES / "performer.json").read_text(encoding="utf-8"))
    performer = module.parse_api_payload(payload, PERFORMER_URL)
    assert performer["name"] == "Mia Khalifa"
    assert performer["urls"] == [PERFORMER_URL]
    assert performer["birthdate"] == "1993-02-10"
    assert performer["country"] == "Lebanon"
    assert performer["measurements"] == "86-66-102"
    assert performer["height"] == "157"
    assert performer["weight"] == "55"
    assert performer["hair_color"] == "Black"
    assert performer["ethnicity"] == "Lebanese"
    assert performer["gender"] == "Female"
    expected_image = (
        "https://pool.pornopedia.com/w/images/d/d6/"
        "Mia_Khalifa_%28film%29.jpg")
    assert performer["image"] == expected_image
    assert performer["images"] == [expected_image]


def test_parse_full_page_and_gender_inference():
    markup = """
    <html><head><link rel="canonical"
      href="https://en.pornopedia.com/wiki/Rocco_Siffredi"></head>
    <body><h1 id="firstHeading">Rocco Siffredi</h1>
    <table class="infobox biography vcard"><tr><th>Date of birth:</th>
    <td>May 4, 1964 (age: 62)</td></tr>
    <tr><th>Nationality:</th><td>Italy</td></tr></table></body></html>
    """
    performer = module.parse_performer(
        markup, "https://en.pornopedia.com/wiki/Rocco_Siffredi",
        categories=["Men", "Porn_actors"])
    assert performer["name"] == "Rocco Siffredi"
    assert performer["birthdate"] == "1964-05-04"
    assert performer["country"] == "Italy"
    assert performer["gender"] == "Male"
    assert module._infer_gender(["Women", "Porn_actresses"], {}) == "Female"
    explicit = """
    <h1 id="firstHeading">Test Performer</h1>
    <table class="infobox"><tr><th>Gender:</th><td>Transgender Female</td>
    </tr></table>
    """
    parsed = module.parse_performer(explicit)
    assert parsed["gender"] == "Transgender Female"


def test_url_routing_and_api_url():
    assert module.is_performer_url(PERFORMER_URL)
    assert module.is_performer_url(
        "https://www.pornopedia.com/wiki/Mia_Khalifa")
    assert module.canonical_url(
        "https://www.pornopedia.com/wiki/Mia_Khalifa") == PERFORMER_URL
    assert not module.is_performer_url("https://en.pornopedia.com/")
    assert not module.is_performer_url(
        "https://en.pornopedia.com/wiki/Special:Search")
    assert not module.is_performer_url("https://example.com/wiki/Mia_Khalifa")
    url = module.api_url(PERFORMER_URL)
    assert "action=parse" in url
    assert "page=Mia+Khalifa" in url
    assert "prop=text%7Ccategories" in url


def test_fetch_performer_and_fragments(monkeypatch):
    payload = json.loads(
        (FIXTURES / "performer.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(module, "get_json", lambda url, **kw: payload)
    performer = module.fetch_performer(PERFORMER_URL)
    assert performer["name"] == "Mia Khalifa"
    assert module.performer_fragment(
        {"url": "https://en.pornopedia.com/blog/post"}) == {}
    monkeypatch.setattr(
        module, "fetch_performer", lambda url: {"name": "Mia Khalifa"})
    assert module.performer_fragment({"url": PERFORMER_URL}) == {
        "name": "Mia Khalifa"}


def test_cli_performer_by_url(monkeypatch, capsys):
    payload = json.loads(
        (FIXTURES / "performer.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(module, "get_json", lambda url, **kw: payload)
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": PERFORMER_URL})))
    assert module.main(["--stash", "performerByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["name"] == "Mia Khalifa"
    assert result["gender"] == "Female"

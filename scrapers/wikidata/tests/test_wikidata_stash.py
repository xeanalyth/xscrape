import importlib.util
import json
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def _load_scraper():
    spec = importlib.util.spec_from_file_location(
        "wikidata_scraper", ROOT / "wikidata_scraper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixture_json(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _labels():
    data = _fixture_json("labels.json")
    return {
        qid: entity.get("labels", {}).get("en", {}).get("value")
        for qid, entity in data["entities"].items()
        if entity.get("labels", {}).get("en", {}).get("value")
    }


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: aggregator" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest


def test_yaml_declares_expected_script_actions():
    text = (ROOT / "wikidata.yml").read_text(encoding="utf-8")
    for action in ("performerByURL", "performerByName",
                   "performerByFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    assert "scrapeXPath" not in text
    assert "scrapeJson" not in text


def test_scraper_is_standalone_and_has_no_js():
    source = (ROOT / "wikidata_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert "SPEC" not in source
    assert "javascript" not in source.lower()


def test_qid_url_variants():
    module = _load_scraper()
    assert module.qid_from_url("https://www.wikidata.org/wiki/Q2709") == "Q2709"
    assert module.qid_from_url("wikidata.org/entity/Q2709") == "Q2709"
    assert module.qid_from_url(
        "https://www.wikidata.org/wiki/Special:EntityData/Q2709.json"
    ) == "Q2709"
    assert module.qid_from_url("https://www.wikidata.org/wiki/Property:P31") == ""
    assert module.qid_from_url("https://example.test/wiki/Q2709") == ""


def test_parse_entity_direct_json():
    module = _load_scraper()
    wiki = _fixture_json("wikipedia.json")
    extract = next(iter(wiki["query"]["pages"].values()))["extract"]
    result = module.parse_entity(
        _fixture_json("entity.json"), labels=_labels(), extract=extract)
    assert result["name"] == "Sasha Grey"
    assert result["aliases"] == "Anna Karina, Sascha Grey"
    assert result["birthdate"] == "1988-03-14"
    assert result["career_start"] == "2006"
    assert "career_end" not in result
    assert result["height"] == "168"
    assert result["weight"] == "50"
    assert result["gender"] == "Female"
    assert result["hair_color"] == "black hair"
    assert result["eye_color"] == "hazel"
    assert result["country"] == "United States"
    assert result["images"] and result["images"][0].startswith(
        "https://commons.wikimedia.org/wiki/Special:Redirect/file/")
    assert "%20" in result["images"][0]
    assert result["urls"] == [
        "https://www.wikidata.org/wiki/Q2709",
        "https://www.instagram.com/sashagrey",
        "https://twitter.com/sashagrey",
    ]
    assert result["details"].startswith("Marina Ann Hantzis")


def test_parse_entity_without_labels_or_entity():
    module = _load_scraper()
    assert module.parse_entity({}) == {}
    result = module.parse_entity(_fixture_json("entity.json"))
    assert result["name"] == "Sasha Grey"
    assert "gender" not in result
    assert "country" not in result


def test_resolve_labels_uses_single_batch_request(monkeypatch):
    module = _load_scraper()
    seen = {}

    def fake_get_json(url, **kwargs):
        seen["url"] = url
        seen["kwargs"] = kwargs
        return _fixture_json("labels.json")

    monkeypatch.setattr(module, "get_json", fake_get_json)
    labels = module.resolve_labels(["Q30", "Q6581072", "Q30"])
    assert labels["Q30"] == "United States"
    assert labels["Q6581072"] == "female"
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(seen["url"]).query)
    assert query["ids"] == ["Q30|Q6581072"]
    assert seen["kwargs"]["site"] == "wikidata"


def test_fetch_performer_url_routes_and_parses(monkeypatch):
    module = _load_scraper()
    calls = []

    def fake_get_json(url, **kwargs):
        calls.append(url)
        if "Special:EntityData/Q2709.json" in url:
            return _fixture_json("entity.json")
        if "wbgetentities" in url:
            return _fixture_json("labels.json")
        if "en.wikipedia.org" in url:
            return _fixture_json("wikipedia.json")
        raise AssertionError(url)

    monkeypatch.setattr(module, "get_json", fake_get_json)
    result = module.fetch_performer_url(
        "https://www.wikidata.org/wiki/Q2709")
    assert result["name"] == "Sasha Grey"
    assert result["country"] == "United States"
    assert result["details"].startswith("Marina Ann Hantzis")
    assert any("Special:EntityData/Q2709.json" in url for url in calls)
    assert module.fetch_performer_url(
        "https://www.wikidata.org/wiki/Q") == {}


def test_parse_search_results():
    module = _load_scraper()
    results = module.parse_search_results(_fixture_json("search.json"))
    assert results == [{
        "name": "Sasha Grey",
        "urls": ["https://www.wikidata.org/wiki/Q2709"],
    }]


def test_search_performers_builds_sparql(monkeypatch):
    module = _load_scraper()
    seen = {}

    def fake_get_json(url, **kwargs):
        seen["url"] = url
        seen["kwargs"] = kwargs
        return _fixture_json("search.json")

    monkeypatch.setattr(module, "get_json", fake_get_json)
    results = module.search_performers('Sasha "Grey"')
    assert results[0]["name"] == "Sasha Grey"
    parsed = urllib.parse.urlsplit(seen["url"])
    assert parsed.netloc == "query.wikidata.org"
    sparql = urllib.parse.parse_qs(parsed.query)["query"][0]
    assert 'lcase("Sasha \\"Grey\\"")' in sparql
    assert "wd:Q488111" in sparql
    assert seen["kwargs"]["headers"]["Accept"] == "application/sparql-results+json"
    assert module.search_performers("") == []


def test_fragment_routes_url_search_and_misses(monkeypatch):
    module = _load_scraper()
    assert module.performer_fragment({"name": ""}) == {}
    assert module.performer_fragment(
        {"url": "https://www.wikidata.org/wiki/Q"}) == {}

    performer = {"name": "Sasha Grey"}
    fetched = []

    def fake_fetch(url):
        fetched.append(url)
        return performer

    monkeypatch.setattr(module, "fetch_performer_url", fake_fetch)
    assert module.performer_fragment(
        {"url": "https://www.wikidata.org/wiki/Q2709"}) == performer
    assert fetched == ["https://www.wikidata.org/wiki/Q2709"]

    monkeypatch.setattr(
        module, "search_performers",
        lambda query: [{"name": "Sasha Grey",
                        "urls": ["https://www.wikidata.org/wiki/Q2709"]}])
    assert module.performer_fragment({"name": "Sasha Grey"}) == performer
    assert module.performer_fragment({"name": "Nobody At All"}) == {}


def test_stash_result_normalises_url():
    module = _load_scraper()
    assert module._stash_result(
        {"title": "x", "url": "https://example.test/x"})["urls"] == [
            "https://example.test/x"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

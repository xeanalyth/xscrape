import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def _load_scraper():
    spec = importlib.util.spec_from_file_location(
        "xxxbios_scraper", ROOT / "xxxbios_scraper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: aggregator" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest


def test_yaml_declares_expected_script_actions():
    text = (ROOT / "xxxbios.yml").read_text(encoding="utf-8")
    for action in ("performerByURL", "performerByFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    assert "scrapeXPath" not in text
    assert "scrapeJson" not in text


def test_scraper_is_standalone():
    source = (ROOT / "xxxbios_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert "SPEC" not in source


def test_performer_url_routing():
    module = _load_scraper()
    assert module.is_performer_url(
        "https://xxxbios.com/tori-black-biography/")
    assert module.is_performer_url("xxxbios.com/tori-black-biography/")
    assert not module.is_performer_url("https://xxxbios.com/")
    assert not module.is_performer_url(
        "https://xxxbios.com/category/female-pornstar/")
    assert not module.is_performer_url(
        "https://example.test/tori-black-biography/")


def test_parse_performer_profile():
    module = _load_scraper()
    result = module.parse_performer(
        _fixture("performer.html"),
        "https://xxxbios.com/tori-black-biography/",
    )
    assert result["name"] == "Tori Black"
    assert result["birthdate"] == "1988-08-26"
    assert result["country"] == "United States"
    assert result["gender"] == "Female"
    assert result["measurements"] == "34B–27–38"
    assert result["height"] == "175"
    assert result["hair_color"] == "Brunette"
    assert result["eye_color"] == "Hazel"
    assert result["career_start"] == "2007"
    assert "career_end" not in result
    assert result["urls"][0] == "https://xxxbios.com/tori-black-biography/"
    assert "https://twitter.com/misstoriblack" in result["urls"]
    assert result["images"] == [
        "https://xxxbios.com/wp-content/uploads/2016/07/"
        "Tori_Black_3_2010-1.jpg"]
    assert "Star of David" in result["tattoos"]
    assert "Navel" in result["piercings"]


def test_transgender_gender_from_category():
    module = _load_scraper()
    markup = """<html><head>
      <link rel="canonical" href="https://xxxbios.com/jade-venus-biography/">
      </head><body><article class="post category-ts-pornstar">
      <div class="entry-content"><h1>TS Jade Venus Biography</h1>
      <p><strong>Name : </strong>Jade Venus</p>
      <p><strong>Date of Birth : </strong>July 5th</p>
      <p><strong>Years Active : </strong>2020 – present</p>
      </div></article></body></html>"""
    result = module.parse_performer(
        markup, "https://xxxbios.com/jade-venus-biography/")
    assert result["name"] == "Jade Venus"
    assert result["gender"] == "Transgender Female"
    assert result["career_start"] == "2020"
    assert "birthdate" not in result


def test_parse_search_results():
    module = _load_scraper()
    results = module.parse_search_results(_fixture("search.html"))
    assert [item["name"] for item in results] == [
        "Jade Venus", "Armani Black", "Blondie Bombshell"]
    assert results[0]["urls"] == [
        "https://xxxbios.com/jade-venus-biography/"]


def test_search_performers_builds_query(monkeypatch):
    module = _load_scraper()
    seen = {}

    def fake_get_text(url, **kwargs):
        seen["url"] = url
        seen["site"] = kwargs.get("site")
        return _fixture("search.html")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    results = module.search_performers("Jade Venus")
    assert results[0]["name"] == "Jade Venus"
    assert seen["url"] == "https://xxxbios.com/?s=Jade+Venus"
    assert seen["site"] == "xxxbios"


def test_fetch_and_fragment(monkeypatch):
    module = _load_scraper()
    assert module.fetch_performer("https://example.test/x/") == {}
    assert module.performer_fragment({"name": ""}) == {}
    assert module.performer_fragment(
        {"url": "https://xxxbios.com/category/female-pornstar/"}) == {}

    calls = []

    def fake_get_text(url, **kwargs):
        calls.append((url, kwargs))
        return _fixture("performer.html")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    performer = module.fetch_performer(
        "https://xxxbios.com/tori-black-biography/")
    assert performer["name"] == "Tori Black"
    assert calls[0][1]["site"] == "xxxbios"

    monkeypatch.setattr(
        module, "search_performers",
        lambda query: module.parse_search_results(_fixture("search.html")))
    monkeypatch.setattr(
        module, "fetch_performer",
        lambda url: {"name": "Jade Venus", "urls": [url]})
    found = module.performer_fragment({"name": "Jade Venus"})
    assert found["name"] == "Jade Venus"
    assert module.performer_fragment({"name": "Nobody At All"}) == {}


def test_stash_result_normalises_url():
    module = _load_scraper()
    assert module._stash_result(
        {"title": "x", "url": "https://example.test/x"})["urls"] == [
            "https://example.test/x"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

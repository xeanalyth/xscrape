import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def _load_scraper():
    spec = importlib.util.spec_from_file_location(
        "vtubie_scraper", ROOT / "vtubie_scraper.py")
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
    text = (ROOT / "vtubie.yml").read_text(encoding="utf-8")
    for action in ("performerByURL", "performerByName",
                   "performerByFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    assert "scrapeXPath" not in text
    assert "scrapeJson" not in text


def test_scraper_is_standalone():
    source = (ROOT / "vtubie_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert "SPEC" not in source


def test_performer_url_routing():
    module = _load_scraper()
    assert module.is_performer_url("https://vtubie.com/leon-foxtales/")
    assert module.is_performer_url("vtubie.com/ironmouse")
    assert not module.is_performer_url("https://vtubie.com/")
    assert not module.is_performer_url("https://vtubie.com/allvtubers/")
    assert not module.is_performer_url("https://vtubie.com/tag/fox/")
    assert not module.is_performer_url("https://example.test/leon/")


def test_parse_performer_profile():
    module = _load_scraper()
    result = module.parse_performer(
        _fixture("performer.html"), "https://vtubie.com/leon-foxtales/")
    assert result["name"] == "Leon Foxtales"
    assert result["urls"] == [
        "https://vtubie.com/leon-foxtales/",
        "https://twitter.com/LeonFoxTales",
    ]
    assert result["gender"] == "Male"
    assert result["career_start"] == "2021"
    assert result["aliases"] == "Foxy, Leon, Leon Foxtales, Mister Fawkstales"
    assert result["images"] == [
        "https://vtubie.com/wp-content/uploads/2022/01/leona-pic.jpg"
    ]
    tag_names = [tag["name"] for tag in result["tags"]]
    assert "VTuber" in tag_names
    assert "Independent" in tag_names
    assert "Gaming" in tag_names
    assert "Dark Souls" in tag_names


def test_parse_search_nonce_and_results():
    module = _load_scraper()
    assert module.parse_search_nonce(_fixture("home.html")) == "89a05f5855"
    results = module.parse_search_results(_fixture("search.html"))
    assert len(results) == 1
    assert results[0]["name"] == "Leon Foxtales"
    assert results[0]["urls"] == ["https://vtubie.com/leon-foxtales/"]
    assert results[0]["images"] == [
        "https://vtubie.com/wp-content/uploads/2022/01/leona-pic-30x30.jpg"
    ]


def test_search_uses_nonce_ajax(monkeypatch):
    module = _load_scraper()
    calls = []

    def fake_get_text(url, **kwargs):
        calls.append((url, kwargs))
        if url == "https://vtubie.com/":
            return _fixture("home.html")
        assert "ma_s_nonce=89a05f5855" in url
        assert "s=leon+foxtales" in url
        assert kwargs["headers"]["X-Requested-With"] == "XMLHttpRequest"
        return _fixture("search.html")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    results = module.search_performers("leon foxtales")
    assert results[0]["name"] == "Leon Foxtales"
    assert len(calls) == 2
    assert calls[0][1]["site"] == "vtubie"


def test_fragment_and_search_miss_return_empty(monkeypatch):
    module = _load_scraper()
    assert module.performer_fragment({"name": ""}) == {}
    assert module.performer_fragment(
        {"url": "https://example.test/foo/"}) == {}
    monkeypatch.setattr(module, "search_performers", lambda query: [])
    assert module.performer_fragment({"name": "Nobody"}) == {}


def test_fragment_routes_url_and_name(monkeypatch):
    module = _load_scraper()
    performer = {"name": "Leon Foxtales",
                 "urls": ["https://vtubie.com/leon-foxtales/"]}
    fetched = []

    def fake_fetch(url):
        fetched.append(url)
        return performer

    monkeypatch.setattr(module, "fetch_performer", fake_fetch)
    assert module.performer_fragment(
        {"url": "https://vtubie.com/leon-foxtales/"}) == performer
    assert fetched == ["https://vtubie.com/leon-foxtales/"]

    monkeypatch.setattr(
        module, "search_performers",
        lambda query: [performer])
    assert module.performer_fragment({"name": "Leon Foxtales"}) == performer


def test_stash_result_normalises_url():
    module = _load_scraper()
    assert module._stash_result(
        {"name": "x", "url": "https://example.test/x"})["urls"] == [
            "https://example.test/x"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

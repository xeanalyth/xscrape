import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def _load_scraper():
    spec = importlib.util.spec_from_file_location(
        "tmdb_scraper", ROOT / "tmdb_scraper.py")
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
    text = (ROOT / "tmdb.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByFragment",
                   "sceneByQueryFragment", "groupByURL"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    assert "scrapeXPath" not in text
    assert "scrapeJson" not in text


def test_scraper_is_standalone():
    source = (ROOT / "tmdb_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert "SPEC" not in source


def test_parse_scene_from_movie_page():
    module = _load_scraper()
    result = module.parse_scene(
        _fixture("movie.html"),
        "https://www.themoviedb.org/movie/550-fight-club",
    )
    assert result["title"] == "Fight Club"
    assert result["date"] == "1999-10-15"
    assert result["director"] == "David Fincher"
    assert result["duration"] == 8340
    assert result["urls"] == ["https://www.themoviedb.org/movie/550-fight-club"]
    assert result["image"].startswith("https://media.themoviedb.org/t/p/w600_")
    assert "h900" in result["image"]
    assert result["studio"] == {"name": "20th Century Studios"}
    assert [p["name"] for p in result["performers"][:2]] == [
        "Edward Norton", "Brad Pitt"]
    assert result["performers"][0]["urls"] == [
        "https://www.themoviedb.org/person/819-edward-norton"]
    assert "insomniac" in result["details"]


def test_parse_group_from_movie_page():
    module = _load_scraper()
    result = module.parse_group(
        _fixture("movie.html"),
        "https://www.themoviedb.org/movie/550-fight-club",
    )
    assert result["name"] == "Fight Club"
    assert result["date"] == "1999-10-15"
    assert result["duration"] == "8340"
    assert result["director"] == "David Fincher"
    assert "fight clubs" in result["synopsis"]
    assert result["front_image"].startswith("https://media.themoviedb.org/")
    assert result["urls"] == ["https://www.themoviedb.org/movie/550-fight-club"]


def test_parse_search_results():
    module = _load_scraper()
    results = module.parse_search_results(_fixture("search.html"))
    assert len(results) == 2
    assert results[0]["title"] == "Fight Club"
    assert results[0]["urls"] == [
        "https://www.themoviedb.org/movie/550-fight-club"]
    assert results[0]["date"] == "1999-10-15"
    assert results[0]["image"].startswith("https://media.themoviedb.org/")


def test_parse_date_variants():
    module = _load_scraper()
    assert module._parse_date_text("10/15/1999 (US)") == "1999-10-15"
    assert module._parse_date_text("15/10/1999") == "1999-10-15"
    assert module._parse_date_text("October 15, 1999") == "1999-10-15"


def test_fetch_uses_preferences_cookie(monkeypatch):
    module = _load_scraper()
    seen = {}

    def fake_get_text(url, **kwargs):
        seen["url"] = url
        seen["kwargs"] = kwargs
        return _fixture("movie.html")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.fetch_scene(
        "https://www.themoviedb.org/movie/550-fight-club")
    assert scene["title"] == "Fight Club"
    assert seen["url"] == "https://www.themoviedb.org/movie/550-fight-club"
    assert seen["kwargs"]["cookies"] == module.COOKIES
    assert "preferences" in module.COOKIES
    assert seen["kwargs"]["site"] == "tmdb"


def test_fragment_routes_url_and_misses_return_empty(monkeypatch):
    module = _load_scraper()
    assert module.scene_fragment({"title": ""}) == {}
    assert module.fetch_scene("https://example.test/movie/1") == {}
    assert module.fetch_group("https://example.test/movie/1") == {}

    called = {}

    def fake_fetch_scene(url):
        called["url"] = url
        return {"title": "Fight Club", "urls": [url]}

    monkeypatch.setattr(module, "fetch_scene", fake_fetch_scene)
    result = module.scene_fragment(
        {"url": "https://www.themoviedb.org/movie/550-fight-club"})
    assert result["title"] == "Fight Club"
    assert called["url"] == "https://www.themoviedb.org/movie/550-fight-club"


def test_fragment_searches_movies_and_fetches_match(monkeypatch):
    module = _load_scraper()
    monkeypatch.setattr(
        module, "search_scenes",
        lambda query: module.parse_search_results(_fixture("search.html")))
    monkeypatch.setattr(
        module, "fetch_scene",
        lambda url: {"title": "Fight Club", "urls": [url],
                     "date": "1999-10-15"})
    result = module.scene_fragment({"title": "Fight Club"})
    assert result["title"] == "Fight Club"
    assert module.scene_fragment({"title": "Unrelated Query"}) == {}


def test_stash_result_normalises_url():
    module = _load_scraper()
    assert module._stash_result(
        {"title": "x", "url": "https://example.test/x"})["urls"] == [
            "https://example.test/x"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

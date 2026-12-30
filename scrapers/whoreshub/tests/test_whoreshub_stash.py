import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def _load_scraper():
    spec = importlib.util.spec_from_file_location(
        "whoreshub_scraper", ROOT / "whoreshub_scraper.py")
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
    text = (ROOT / "whoreshub.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByFragment",
                   "sceneByQueryFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    assert "scrapeXPath" not in text
    assert "scrapeJson" not in text


def test_scraper_is_standalone():
    source = (ROOT / "whoreshub_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert "SPEC" not in source


def test_scene_url_routing():
    module = _load_scraper()
    assert module.is_scene_url(
        "https://www.whoreshub.com/videos/576553/example-title/")
    assert not module.is_scene_url("https://www.whoreshub.com/")
    assert not module.is_scene_url(
        "https://www.whoreshub.com/search/example/")
    assert not module.is_scene_url("https://example.test/videos/1/x/")


def test_parse_scene_has_missing_fields():
    module = _load_scraper()
    result = module.parse_scene(
        _fixture("scene.html"),
        "https://www.whoreshub.com/videos/576553/"
        "making-him-cheat-again-violet-voss-hd/",
    )
    assert result["title"] == "Making Him Cheat Again Violet Voss HD"
    assert result["date"] == "2026-02-20"
    assert result["studio"] == {"name": "JoseLucasGodinho"}
    assert result["performers"] == [{"name": "Violet Voss"}]
    assert result["duration"] == 1637
    assert result["details"] == "Brazzers"
    assert [tag["name"] for tag in result["tags"]] == ["Anal", "MILF"]
    assert result["image"] == (
        "https://wh.cdntrex.com/contents/videos_screenshots/"
        "576000/576553/preview.jpg")
    assert result["urls"] == [
        "https://www.whoreshub.com/videos/576553/"
        "making-him-cheat-again-violet-voss-hd/"]


def test_parse_search_results():
    module = _load_scraper()
    results = module.parse_search_results(_fixture("search.html"))
    assert len(results) == 3
    assert results[0]["urls"] == [
        "https://www.whoreshub.com/videos/426478/"
        "miss-driada-the-neighbor-was-posing-as-a-professional-massage-"
        "therapist-miss-driad/"]
    assert results[0]["image"].startswith("https://wh.cdntrex.com/")
    assert "Miss Driada" in results[0]["title"]


def test_search_scenes_builds_encoded_url(monkeypatch):
    module = _load_scraper()
    seen = {}

    def fake_get_text(url, **kwargs):
        seen["url"] = url
        seen["site"] = kwargs.get("site")
        return _fixture("search.html")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    results = module.search_scenes("miss driada", limit=2)
    assert len(results) == 2
    assert seen["url"] == (
        "https://www.whoreshub.com/search/miss%20driada/")
    assert seen["site"] == "whoreshub"


def test_scene_fragment_misses_and_routes(monkeypatch):
    module = _load_scraper()
    assert module.scene_fragment({"title": ""}) == {}
    assert module.fetch_scene("https://example.test/videos/1/x/") == {}

    scene = {"title": "Example", "urls": ["https://www.whoreshub.com/videos/1/x/"]}
    monkeypatch.setattr(module, "fetch_scene", lambda url: scene)
    assert module.scene_fragment(
        {"url": "https://www.whoreshub.com/videos/1/x/"}) == scene

    monkeypatch.setattr(
        module, "search_scenes",
        lambda query: module.parse_search_results(_fixture("search.html")))
    result = module.scene_fragment({"title": "Miss Driada - The Neighbor"})
    assert result == scene


def test_stash_result_normalises_url():
    module = _load_scraper()
    assert module._stash_result(
        {"title": "x", "url": "https://example.test/x"})["urls"] == [
            "https://example.test/x"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

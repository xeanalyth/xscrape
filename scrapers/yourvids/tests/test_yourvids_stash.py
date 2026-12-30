import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def _load_scraper():
    spec = importlib.util.spec_from_file_location(
        "yourvids_scraper", ROOT / "yourvids_scraper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def _fixture_json(name):
    return json.loads(_fixture(name))


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: aggregator" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest


def test_yaml_declares_expected_script_actions():
    text = (ROOT / "yourvids.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment",
                   "performerByURL", "performerByFragment"):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    assert "scrapeXPath" not in text
    assert "scrapeJson" not in text


def test_scraper_is_standalone():
    source = (ROOT / "yourvids_scraper.py").read_text(encoding="utf-8")
    assert "community_scrape" not in source
    assert "run_site_cli" not in source
    assert "SPEC" not in source


def test_url_routing():
    module = _load_scraper()
    assert module.is_scene_url(
        "https://yourvids.com/vids/step-mom-wakes-you-up")
    assert module.is_performer_url(
        "https://yourvids.com/creators/annabelle-rogers")
    assert not module.is_scene_url("https://yourvids.com/vids/tag/milf")
    assert not module.is_scene_url("https://yourvids.com/vids/categories")
    assert not module.is_performer_url(
        "https://yourvids.com/creators/tag/red-hair")
    assert not module.is_scene_url("https://example.test/vids/x")


def test_parse_scene():
    module = _load_scraper()
    result = module.parse_scene(
        _fixture("scene.html"),
        "https://yourvids.com/vids/step-mom-wakes-you-up",
    )
    assert result["title"] == "step-Mom Wakes You Up"
    assert result["date"] == "2026-09-29"
    assert result["details"].startswith("I start the morning")
    assert result["performers"] == [{
        "name": "Annabelle Rogers",
        "urls": ["https://yourvids.com/creators/annabelle-rogers"],
    }]
    assert result["studio"] == {"name": "Annabelle Rogers"}
    assert result["urls"] == [
        "https://yourvids.com/vids/step-mom-wakes-you-up"]
    assert result["image"].startswith("https://cdn.yourvids.com/")
    tag_names = [tag["name"] for tag in result["tags"]]
    assert "Dirty Talk" in tag_names
    assert "MILF" in tag_names
    assert "POV" in tag_names


def test_parse_performer():
    module = _load_scraper()
    result = module.parse_performer(
        _fixture("creator.html"),
        "https://yourvids.com/creators/annabelle-rogers",
    )
    assert result["name"] == "Annabelle Rogers"
    assert result["disambiguation"] == (
        "Dirty Talker | Real Milf | Natural 38J")
    assert result["details"].startswith("Send me your custom video ideas")
    assert result["country"] == "United States"
    assert result["ethnicity"] == "White / Caucasian"
    assert "gender" not in result
    assert "birthdate" not in result
    assert result["urls"][0] == (
        "https://yourvids.com/creators/annabelle-rogers")
    assert any("instagram.com" in url for url in result["urls"])
    assert result["images"] == [
        "https://cdn.yourvids.com/profile_images/294/"
        "avatar_202128dd-ac45-41e3-b837-ef516d93a041_1783915960.webp"]
    tag_names = [tag["name"] for tag in result["tags"]]
    assert "Red Hair" in tag_names
    assert "MILF" in tag_names


def test_performer_gender_and_birthdate_when_present():
    module = _load_scraper()
    markup = """<html><head>
      <link rel="canonical" href="https://yourvids.com/creators/example/">
      </head><body><h1 id="creatorName">Example Creator</h1>
      <div id="content-bio">
        <div><p>Date of Birth</p><p>January 2, 1990</p></div>
        <div><p>Pronouns</p><p>She/Her</p></div>
      </div></body></html>"""
    result = module.parse_performer(
        markup, "https://yourvids.com/creators/example/")
    assert result["birthdate"] == "1990-01-02"
    assert result["gender"] == "Female"
    assert module._parse_birthdate("September 5th, 1991") == "1991-09-05"


def test_parse_search_results():
    module = _load_scraper()
    videos = module.parse_search_results(
        _fixture_json("search_videos.json"), kind="videos")
    assert len(videos) == 2
    assert videos[0]["title"].startswith("Step-Mom Siri")
    assert videos[0]["urls"] == [
        "https://yourvids.com/vids/"
        "step-mom-siri-gives-her-step-son-a-slippery-nuru-massage"]
    creators = module.parse_search_results(
        _fixture_json("search_creators.json"), kind="creators")
    assert creators[0]["name"] == "Annabelle Rogers"
    assert creators[0]["urls"] == [
        "https://yourvids.com/creators/annabelle-rogers"]
    assert creators[0]["images"][0].startswith("https://cdn.yourvids.com/")


def test_fetch_preserves_proxy_and_cookies(monkeypatch):
    module = _load_scraper()
    calls = []

    def fake_get_text(url, **kwargs):
        calls.append((url, kwargs))
        return _fixture("scene.html")

    monkeypatch.setattr(module, "get_text", fake_get_text)
    scene = module.fetch_scene(
        "https://yourvids.com/vids/step-mom-wakes-you-up")
    assert scene["title"] == "step-Mom Wakes You Up"
    assert calls[0][1]["site"] == "yourvids"
    assert calls[0][1]["cookies"] == {"ageVerified": "true"}
    assert calls[0][1]["headers"] == module.HEADERS
    assert module.fetch_scene("https://example.test/vids/x") == {}
    assert module.fetch_performer("https://example.test/creators/x") == {}


def test_search_api_uses_cookies_and_query(monkeypatch):
    module = _load_scraper()
    seen = {}

    def fake_get_json(url, **kwargs):
        seen["url"] = url
        seen["kwargs"] = kwargs
        return _fixture_json("search_creators.json")

    monkeypatch.setattr(module, "get_json", fake_get_json)
    results = module.search_performers("annabelle", limit=2)
    assert results[0]["name"] == "Annabelle Rogers"
    assert "q=annabelle" in seen["url"]
    assert "type=creators" in seen["url"]
    assert seen["kwargs"]["cookies"] == {"ageVerified": "true"}
    assert seen["kwargs"]["site"] == "yourvids"
    assert seen["kwargs"]["headers"]["Accept"] == "application/json"


def test_fragment_routing_and_misses(monkeypatch):
    module = _load_scraper()
    assert module.scene_fragment({"title": ""}) == {}
    assert module.performer_fragment({"name": ""}) == {}

    scene = {"title": "step-Mom Wakes You Up"}
    performer = {"name": "Annabelle Rogers"}
    fetched = []

    def fake_fetch_scene(url):
        fetched.append(("scene", url))
        return scene

    def fake_fetch_performer(url):
        fetched.append(("performer", url))
        return performer

    monkeypatch.setattr(module, "fetch_scene", fake_fetch_scene)
    monkeypatch.setattr(module, "fetch_performer", fake_fetch_performer)
    assert module.scene_fragment(
        {"url": "https://yourvids.com/vids/step-mom-wakes-you-up"}) == scene
    assert module.performer_fragment(
        {"url": "https://yourvids.com/creators/annabelle-rogers"}
    ) == performer

    monkeypatch.setattr(
        module, "search_scenes",
        lambda query: module.parse_search_results(
            _fixture_json("search_videos.json"), kind="videos"))
    monkeypatch.setattr(
        module, "search_performers",
        lambda query: module.parse_search_results(
            _fixture_json("search_creators.json"), kind="creators"))
    assert module.scene_fragment(
        {"title": "Step-Mom Siri Gives Her Step-son a Slippery Nuru Massage"}
    ) == scene
    assert module.performer_fragment(
        {"name": "Annabelle Rogers"}) == performer
    assert module.scene_fragment({"title": "Nobody At All"}) == {}
    assert module.performer_fragment({"name": "Nobody At All"}) == {}


def test_stash_result_normalises_url():
    module = _load_scraper()
    assert module._stash_result(
        {"title": "x", "url": "https://example.test/x"})["urls"] == [
            "https://example.test/x"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "cumeatingcuckolds_scraper.py"
SPEC = importlib.util.spec_from_file_location("cecumateatingcuckolds", SCRAPER)
cec = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cec)

FIXTURES = Path(__file__).parent / "fixtures"
LEGACY_URL = (
    "https://www.cumeatingcuckolds.com/fhgs/flash/"
    "nadia-ali/323/1902778")
UPDATE_URL = "https://www.cumeatingcuckolds.com/tour/updates/815"
PERFORMER_URL = "https://www.cumeatingcuckolds.com/tour/models/274"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8", errors="replace")


def test_parse_legacy_scene_extracts_all_metadata():
    scene = cec.parse_scene(fixture("scene_legacy.html"), LEGACY_URL)

    assert scene["title"] == (
        "Nadia Ali Gets Pounded By Cock and Makes Husband Eat Cum")
    assert scene["details"].startswith(
        "Nadia has anything she wants. This Middle Eastern princess")
    assert scene["url"] == LEGACY_URL
    assert scene["image"] == (
        "https://delivery-f.kickass.com/kickasspays/fhgs/flash/"
        "content/17/323/trailer.jpg")
    assert scene["date"] == "2015-09-01"
    assert scene["performers"] == [{"name": "Nadia Ali"}]
    assert scene["studio"] == {
        "name": "Cum Eating Cuckolds",
        "url": "https://www.cumeatingcuckolds.com",
    }


def test_parse_update_scene_uses_full_blurb_and_linked_performer():
    scene = cec.parse_scene(fixture("scene_update.html"), UPDATE_URL)

    assert scene["title"] == "Can You Handle It Remastered"
    assert scene["details"].endswith("*Original Premier 10/27/2013")
    assert scene["url"] == UPDATE_URL
    assert scene["date"] == "2026-12-21"
    assert scene["performers"] == [{
        "name": "Ashley Stone",
        "url": PERFORMER_URL,
    }]
    assert scene["studio"]["name"] == "Cum Eating Cuckolds"
    assert "cec_update_thumbs/815_b.jpg" in scene["image"]


def test_parse_performer_extracts_profile():
    performer = cec.parse_performer(fixture("performer.html"), PERFORMER_URL)

    assert performer["name"] == "Ashley Stone"
    assert performer["url"] == PERFORMER_URL
    assert performer["details"].startswith(
        "Ashley Stone is one of our exclusive models")
    assert "cec_stars/274_b.jpg" in performer["image"]


def test_parse_performer_list_reads_cards():
    performers = cec.parse_performer_list(fixture("models.html"), limit=5)

    assert [item["name"] for item in performers] == [
        "Lesly Clap", "Elise Swan", "Sophie Webber", "Mandy Moon", "Simona"]
    assert performers[0]["url"] == (
        "https://www.cumeatingcuckolds.com/tour/models/588")


def test_search_performers_filters_by_initial(monkeypatch):
    seen = []

    def fake_http(url):
        seen.append(url)
        return fixture("models.html")

    monkeypatch.setattr(cec, "http_text", fake_http)
    results = cec.search_performers("Ashley Stone", limit=5)

    assert seen == [
        "https://www.cumeatingcuckolds.com/tour/models?sort=alpha&k=A"]
    assert len(results) == 5


def test_performer_for_name_hydrates_best_match(monkeypatch):
    monkeypatch.setattr(
        cec, "search_performers",
        lambda name, limit=20, max_pages=4, stop_on_exact=False: [{
            "name": "Ashley Stone", "url": PERFORMER_URL}])
    monkeypatch.setattr(cec, "fetch_performer", lambda url: {
        "name": "Ashley Stone", "url": url})

    assert cec.performer_for_name("ashley stone") == {
        "name": "Ashley Stone", "url": PERFORMER_URL}


def test_performer_for_name_returns_none_on_unrelated_results(monkeypatch):
    monkeypatch.setattr(
        cec, "search_performers",
        lambda name, limit=20, max_pages=4, stop_on_exact=False: [{
            "name": "Alice Wu",
            "url": "https://www.cumeatingcuckolds.com/tour/models/579"}])

    assert cec.performer_for_name("Ashley Stone") is None


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        cec, "http_text", lambda url: fixture("scene_legacy.html"))

    fragment = cec.stash_action("sceneByURL", {"url": LEGACY_URL})

    assert fragment["title"] == (
        "Nadia Ali Gets Pounded By Cock and Makes Husband Eat Cum")
    assert fragment["performers"] == [{"name": "Nadia Ali"}]


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        cec, "http_text", lambda url: fixture("performer.html"))

    fragment = cec.stash_action(
        "performerByURL", {"url": PERFORMER_URL})

    assert fragment["name"] == "Ashley Stone"


def test_stash_performer_by_fragment_uses_url(monkeypatch):
    monkeypatch.setattr(
        cec, "http_text", lambda url: fixture("performer.html"))

    fragment = cec.stash_action(
        "performerByFragment", {"url": PERFORMER_URL})

    assert fragment["name"] == "Ashley Stone"


def test_stash_performer_by_fragment_searches_name(monkeypatch):
    monkeypatch.setattr(
        cec, "search_performers",
        lambda name, limit=20, max_pages=4, stop_on_exact=False: [{
            "name": "Ashley Stone", "url": PERFORMER_URL}])
    monkeypatch.setattr(
        cec, "http_text", lambda url: fixture("performer.html"))

    fragment = cec.stash_action(
        "performerByFragment", {"name": "ashley stone"})

    assert fragment["name"] == "Ashley Stone"


def test_stash_name_search_shape(monkeypatch):
    monkeypatch.setattr(
        cec, "search_performers",
        lambda name, limit=20, stop_on_exact=False: [{
            "name": "Ashley Stone", "url": PERFORMER_URL}])

    assert cec.stash_action("performerByName", {"name": "ash"}) == [{
        "name": "Ashley Stone", "url": PERFORMER_URL}]


def test_stash_result_renames_urls_and_normalises_tags():
    result = cec._stash_result({
        "title": "Scene",
        "url": "https://example.test/scene",
        "performers": [{"name": "One", "url": "https://example.test/one"}],
        "tags": [{"name": "anal play"}, {"name": "Anal Play"}],
    })

    assert result["urls"] == ["https://example.test/scene"]
    assert result["performers"][0]["urls"] == [
        "https://example.test/one"]
    assert result["tags"] == [{"name": "Anal Play"}]


def test_unsupported_scene_url_is_rejected():
    with pytest.raises(cec.ScraperError):
        cec.fetch_scene("https://www.cumeatingcuckolds.com/tour/models/274")

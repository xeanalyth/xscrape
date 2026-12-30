import copy
import hashlib
import importlib.util
import io
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://hcbdsm.com/video/21201/"
    "dominating-chanel-preston-with-james-deen-and-isis-love/"
)
EMBED_URL = "https://hcbdsm.com/embed/21201/"
PERFORMER_URL = "https://hcbdsm.com/models/isis-love/"
ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
)

SPEC = importlib.util.spec_from_file_location(
    "hcbdsm_scraper", ROOT / "hcbdsm_scraper.py")
hb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hb)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def fixture_json(name):
    return json.loads(fixture(name))


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert re.search(r"^id: hcbdsm$", manifest, re.M)
    assert 'name: "hcBDSM (XS)"' in manifest
    assert "  category: aggregator" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  trigger_words:" in manifest
    assert "  - hcBDSM" in manifest
    assert "  - hc BDSM" in manifest
    assert "  - hcbdsm.com/video/" in manifest
    assert "  - hcbdsm.com/embed/" in manifest
    assert "  - hcbdsm.com/models/" in manifest


def test_yaml_declares_expected_stash_actions():
    text = (ROOT / "hcbdsm.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert f"{action}:" in text
        assert f"- {action}" in text
    assert "--stash" in text
    assert "search_images_scraper.py" not in text


def test_scene_urls():
    for url in (
        SCENE_URL,
        "https://www.hcbdsm.com/video/21201/dominating-chanel-preston",
        "https://hcbdsm.com/video/21201/dominating-chanel-preston",
        "https://hcbdsm.com/video/21201",
        EMBED_URL,
        "https://hcbdsm.com/embed/21201",
    ):
        assert hb.is_scene_url(url), url
        assert hb.scene_id_from_url(url) == "21201"
    for url in (
        PERFORMER_URL,
        "https://hcbdsm.com/search/chanel/",
        "https://hcbdsm.com/api/videos/21201",
        "https://example.com/video/21201/test/",
    ):
        assert not hb.is_scene_url(url), url


def test_performer_urls():
    assert hb.is_performer_url(PERFORMER_URL)
    assert hb.performer_slug(PERFORMER_URL) == "isis-love"
    assert hb.is_performer_url("https://www.hcbdsm.com/models/Chanel-Preston")
    assert not hb.is_performer_url("https://hcbdsm.com/models/")
    assert not hb.is_performer_url("https://hcbdsm.com/models/2/")
    assert not hb.is_performer_url(SCENE_URL)
    assert not hb.is_performer_url("https://example.com/models/isis-love/")


def test_parse_video_payload_fixture():
    scene = hb.parse_video_payload(fixture_json("video.json"))
    assert scene["title"] == (
        "Dominating Chanel Preston with James Deen and Isis Love")
    assert scene["code"] == "21201"
    assert scene["urls"] == [SCENE_URL]
    assert scene["date"] == "2025-11-03"
    assert scene["duration"] == 5139
    assert scene["image"] == "https://hcbdsm.com/vthumbs/24889/default.jpg"
    assert scene["details"].startswith("Chanel Preston is handed over")
    assert scene["details"].endswith("to work with.")
    assert scene["performers"] == [
        {
            "name": "Isis Love",
            "urls": ["https://hcbdsm.com/models/isis-love/"],
        },
        {
            "name": "Chanel Preston",
            "urls": ["https://hcbdsm.com/models/chanel-preston/"],
        },
        {
            "name": "James Deen",
            "urls": ["https://hcbdsm.com/models/james-deen/"],
        },
    ]
    assert [tag["name"] for tag in scene["tags"]] == [
        "Maledom", "Threesome", "Long", "Love", "James", "Deen", "Chanel",
        "Preston",
    ]
    assert "studio" not in scene


def test_parse_video_payload_site_becomes_studio():
    payload = copy.deepcopy(fixture_json("video.json"))
    payload["data"]["site"] = {"name": "Theropedude", "url": "theropedude"}
    scene = hb.parse_video_payload(payload)
    assert scene["studio"] == {
        "name": "Theropedude",
        "urls": ["https://hcbdsm.com/sites/theropedude/"],
    }


def test_parse_video_payload_rejects_missing_title():
    payload = copy.deepcopy(fixture_json("video.json"))
    payload["data"]["title"] = ""
    assert hb.parse_video_payload(payload) == {}
    assert hb.parse_video_payload(None) == {}


def test_fetch_scene_uses_api_and_handles_miss(monkeypatch):
    requested = []

    def fake_json(url, **kwargs):
        requested.append(url)
        return fixture_json("video.json")

    monkeypatch.setattr(hb, "_http_json", fake_json)
    scene = hb.fetch_scene(SCENE_URL)
    assert scene["code"] == "21201"
    assert requested == ["https://hcbdsm.com/api/videos/21201"]

    requested.clear()
    assert hb.fetch_scene(EMBED_URL)["title"].startswith("Dominating Chanel")
    assert requested == ["https://hcbdsm.com/api/videos/21201"]

    def fail(url, **kwargs):
        raise hb.WebError("HTTP 404", status=404)

    monkeypatch.setattr(hb, "_http_json", fail)
    assert hb.fetch_scene(SCENE_URL) == {}
    requested.clear()
    monkeypatch.setattr(hb, "_http_json", fake_json)
    assert hb.fetch_scene("https://hcbdsm.com/models/isis-love/") == {}
    assert requested == []


def test_parse_search_row_exposes_thumbnail():
    rows = fixture_json("search.json")["data"]
    result = hb.parse_search_row(rows[0])
    assert result["title"] == (
        "Dominating Chanel Preston with James Deen and Isis Love")
    assert result["code"] == "21201"
    assert result["urls"] == [SCENE_URL]
    assert result["image"] == "https://hcbdsm.com/vthumbs/24889/default.jpg"
    assert result["duration"] == 5139
    assert result["date"] == "2025-11-03"


def test_scene_for_title_retries_without_stopwords(monkeypatch):
    queries = []
    rows = fixture_json("search.json")["data"]

    def fake_search(query, limit=20):
        queries.append(query)
        if "with" in query.casefold():
            return []
        return rows

    monkeypatch.setattr(hb, "_search_api", fake_search)
    monkeypatch.setattr(
        hb, "fetch_scene",
        lambda url: {"title": "matched", "urls": [SCENE_URL]})
    assert hb.scene_for_title(
        "Dominating Chanel Preston with James Deen and Isis Love"
    ) == {"title": "matched", "urls": [SCENE_URL]}
    assert queries[0].startswith("Dominating Chanel Preston with")
    assert any("with" not in query.casefold() for query in queries)


def test_scene_for_title_rejects_unrelated_results(monkeypatch):
    calls = []
    monkeypatch.setattr(
        hb, "_search_api",
        lambda query, limit=20: [{
            "id": 1, "title": "Totally Different Movie",
            "path": "/video/1/totally-different-movie/"}])
    monkeypatch.setattr(
        hb, "fetch_scene",
        lambda url: calls.append(url) or {"title": "wrong"})
    assert hb.scene_for_title("Dominating Chanel Preston") == {}
    assert calls == []


def test_clean_title_from_filename():
    assert hb.clean_title(
        "Dominating Chanel Preston with James Deen and Isis Love "
        "[1080p] - hcBDSM.mp4"
    ) == "Dominating Chanel Preston with James Deen and Isis Love"


def test_scene_fragment_uses_url_then_cleaned_filename(monkeypatch):
    marker = {"title": "marker"}
    monkeypatch.setattr(hb, "fetch_scene", lambda url: marker)
    assert hb._scene_from_fragment({"url": SCENE_URL}) is marker

    cleaned = []
    monkeypatch.setattr(hb, "is_scene_url", lambda url: False)
    monkeypatch.setattr(hb, "scene_for_title", lambda title: {
        "title": "search", "cleaned": cleaned.append(title) or title})
    result = hb._scene_from_fragment({
        "files": [{
            "path": "/downloads/"
                    "Dominating Chanel Preston with James Deen and Isis Love "
                    "[1080p] - hcBDSM.mp4"
        }]
    })
    assert result["title"] == "search"
    assert cleaned == [
        "Dominating Chanel Preston with James Deen and Isis Love"]
    assert hb._scene_from_fragment({}) == {}


def test_parse_performer_fixture_has_full_bio():
    performer = hb.parse_performer(fixture("model.html"), PERFORMER_URL)
    assert performer["name"] == "Isis Love"
    assert performer["urls"] == [PERFORMER_URL]
    assert performer["images"] == [
        "https://hcbdsm.com/media/models/3117/1.jpg"]
    assert performer["details"].startswith(
        "Isis Love is an American performer and dominatrix")
    assert "In 2015 she also founded her own talent agency, Skyn Talent." in \
        performer["details"]
    assert "Often seen with" not in performer["details"]
    assert performer["details"].count("Skyn Talent") == 1


def test_fetch_performer_and_miss(monkeypatch):
    requested = []

    def fake_text(url, **kwargs):
        requested.append(url)
        return fixture("model.html")

    monkeypatch.setattr(hb, "_http_text", fake_text)
    performer = hb.fetch_performer(
        "https://www.hcbdsm.com/models/isis-love/?ref=test")
    assert performer["name"] == "Isis Love"
    assert requested == ["https://hcbdsm.com/models/isis-love/"]

    def fail(url, **kwargs):
        raise hb.WebError("HTTP 404", status=404)

    monkeypatch.setattr(hb, "_http_text", fail)
    assert hb.fetch_performer(PERFORMER_URL) == {}
    requested.clear()
    monkeypatch.setattr(hb, "_http_text", fake_text)
    assert hb.fetch_performer("https://hcbdsm.com/models/") == {}
    assert requested == []


def test_parse_models_page_cards_and_pagination():
    cards, max_page = hb.parse_models_page(fixture("models.html"))
    assert max_page == 37
    assert len(cards) >= 40
    isis = [card for card in cards if card["name"] == "Isis Love"]
    assert isis == [{
        "name": "Isis Love",
        "urls": ["https://hcbdsm.com/models/isis-love/"],
        "images": ["https://hcbdsm.com/media/models/3117/1.jpg"],
    }]
    assert all(card["urls"][0].startswith("https://hcbdsm.com/models/")
               for card in cards)


def test_search_performers_direct_slug_exact(monkeypatch):
    full = hb.parse_performer(fixture("model.html"), PERFORMER_URL)
    requested = []

    def fake_fetch(url):
        requested.append(url)
        return full if url == PERFORMER_URL else {}

    monkeypatch.setattr(hb, "fetch_performer", fake_fetch)
    results = hb.search_performers("Isis Love")
    assert results == [{
        "name": "Isis Love",
        "urls": [PERFORMER_URL],
        "images": ["https://hcbdsm.com/media/models/3117/1.jpg"],
    }]
    assert requested == [PERFORMER_URL]


def test_search_performers_falls_back_to_models_index(monkeypatch):
    cards, _max_page = hb.parse_models_page(fixture("models.html"))
    monkeypatch.setattr(hb, "fetch_performer", lambda url: {})
    monkeypatch.setattr(
        hb, "_fetch_models_page", lambda page: (cards, 1))
    results = hb.search_performers("Isis")
    assert results
    assert results[0]["name"] == "Isis Love"
    assert results[0]["urls"] == [PERFORMER_URL]
    assert hb.search_performers("zzzz-no-such-model") == []


def test_performer_for_name_returns_full_profile(monkeypatch):
    full = hb.parse_performer(fixture("model.html"), PERFORMER_URL)
    monkeypatch.setattr(
        hb, "fetch_performer",
        lambda url: full if url == PERFORMER_URL else {})
    assert hb.performer_for_name("Isis Love") == full
    monkeypatch.setattr(hb, "fetch_performer", lambda url: {})
    monkeypatch.setattr(hb, "search_performers", lambda name: [{
        "name": "Isis Love", "urls": [PERFORMER_URL]}])
    monkeypatch.setattr(
        hb, "fetch_performer",
        lambda url: full if url == PERFORMER_URL else {})
    assert hb.performer_for_name("Isis") == full


def test_run_action_dispatch(monkeypatch):
    monkeypatch.setattr(hb, "fetch_scene", lambda url: {"title": url})
    assert hb.run_action("sceneByURL", {"url": SCENE_URL}) == {
        "title": SCENE_URL}
    monkeypatch.setattr(hb, "search_scenes", lambda name: [{"title": name}])
    assert hb.run_action("sceneByName", {"name": "chanel"}) == [
        {"title": "chanel"}]
    monkeypatch.setattr(hb, "fetch_performer", lambda url: {"name": url})
    assert hb.run_action("performerByURL", {"url": PERFORMER_URL}) == {
        "name": PERFORMER_URL}
    monkeypatch.setattr(
        hb, "search_performers", lambda name: [{"name": name}])
    assert hb.run_action("performerByName", {"name": "Isis Love"}) == [
        {"name": "Isis Love"}]
    with pytest.raises(ValueError):
        hb.run_action("unknown", {})


def test_index_entries(monkeypatch):
    rows = fixture_json("search.json")["data"]
    monkeypatch.setattr(
        hb, "_http_json",
        lambda url, **kwargs: {"data": rows})
    entries = hb._index_entries("", 20, None, "scene")
    assert entries[0] == {
        "url": SCENE_URL,
        "title": "Dominating Chanel Preston with James Deen and Isis Love",
    }
    cards, max_page = hb.parse_models_page(fixture("models.html"))
    monkeypatch.setattr(
        hb, "_fetch_models_page", lambda page: (cards, max_page))
    performers = hb._index_entries("", 20, 3, "performer")
    assert len(performers) == 3
    assert performers[2]["url"] == PERFORMER_URL


def test_stash_result_normalises_url_and_tags():
    result = hb._stash_result({
        "title": "Scene",
        "url": SCENE_URL,
        "tags": [{"name": "bdsm"}, {"name": "Anal BDSM"}],
    })
    assert result["urls"] == [SCENE_URL]
    assert "url" not in result
    assert result["tags"] == [{"name": "BDSM"}, {"name": "Anal BDSM"}]


def test_cli_protocol(monkeypatch, capsys):
    marker = {"title": "Scene", "urls": [SCENE_URL]}
    monkeypatch.setattr(hb, "fetch_scene", lambda url: marker)
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"url": SCENE_URL})))
    assert hb.main(["--stash", "sceneByURL"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output == marker

    monkeypatch.setattr(hb, "search_scenes", lambda name: [])
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(json.dumps({"name": "no match"})))
    assert hb.main(["--stash", "sceneByName"]) == 0
    assert json.loads(capsys.readouterr().out) == []

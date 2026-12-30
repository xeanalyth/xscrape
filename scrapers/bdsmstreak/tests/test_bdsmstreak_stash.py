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
SPEC = importlib.util.spec_from_file_location(
    "bdsmstreak_scraper", ROOT / "bdsmstreak_scraper.py")
bs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bs)
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://v3.bdsmstreak.com/video/24889/"
    "dominating-chanel-preston-with-james-deen-and-isis-love"
)
TAGGED_URL = (
    "https://v3.bdsmstreak.com/video/72150/chanel-preston-maledom")
PERFORMER_URL = "https://v3.bdsmstreak.com/performer/chanel-preston"
ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert re.search(r"^id: bdsmstreak$", manifest, re.M)
    assert 'name: "BDSMStreak (XS)"' in manifest
    assert "  category: aggregator" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  - BDSMStreak" in manifest
    assert "  - BDSM Streak" in manifest
    assert "gallery_urls" not in manifest


def test_yaml_declares_expected_stash_actions():
    text = (ROOT / "bdsmstreak.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert f"{action}:" in text
        assert f"- {action}" in text
    assert "--stash" in text
    assert "bdsmstreak.com/video/" in text
    assert "bdsmstreak.com/playertw/" in text
    assert "bdsmstreak.com/performer/" in text


def test_scene_urls():
    for url in (
        SCENE_URL,
        "https://v3.bdsmstreak.com/video/24889/",
        "https://v3.bdsmstreak.com/video/24889",
        "https://bdsmstreak.com/video/24889/dominating-chanel-preston",
        "https://v3.bdsmstreak.com/playertw/24889",
        "https://bdsmstreak.com/playertw/24889",
    ):
        assert bs.is_scene_url(url), url
    assert bs.is_embed_url("https://v3.bdsmstreak.com/playertw/24889")
    assert not bs.is_embed_url(SCENE_URL)
    for url in (
        PERFORMER_URL,
        "https://v3.bdsmstreak.com/search?q=chanel",
        "https://v3.bdsmstreak.com/c/long-videos",
        "https://v3.bdsmstreak.com/performers",
        "https://example.com/video/24889/test",
    ):
        assert not bs.is_scene_url(url), url


def test_performer_urls():
    assert bs.is_performer_url(PERFORMER_URL)
    assert bs.performer_slug(PERFORMER_URL) == "chanel-preston"
    assert bs.performer_slug("Chanel-Preston") == "chanel-preston"
    assert bs.performer_slug(
        "https://bdsmstreak.com/performer/james-deen") == "james-deen"
    for url in (
        SCENE_URL,
        "https://v3.bdsmstreak.com/performers",
        "https://v3.bdsmstreak.com/search?q=chanel",
    ):
        assert not bs.is_performer_url(url), url


def test_parse_scene_fixture():
    scene = bs.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == (
        "Dominating Chanel Preston with James Deen and Isis Love")
    assert scene["code"] == "24889"
    assert scene["urls"] == [SCENE_URL]
    assert scene["date"] == "2026-12-25"
    assert scene["duration"] == 5138
    assert scene["image"] == (
        "https://v3.bdsmstreak.com/media/videos/tmb/24889/1.jpg")
    assert scene["details"].startswith("Watch Dominating Chanel Preston")
    assert scene["performers"] == [
        {
            "name": "Isis Love",
            "urls": ["https://v3.bdsmstreak.com/performer/isis-love"],
        },
        {
            "name": "Chanel Preston",
            "urls": [PERFORMER_URL],
        },
        {
            "name": "James Deen",
            "urls": ["https://v3.bdsmstreak.com/performer/james-deen"],
        },
    ]
    tag_names = [tag["name"] for tag in scene["tags"]]
    assert tag_names == [
        "Long",
        "James Deen Chanel Preston Isis Love Long HD Threesome",
    ]
    assert "studio" not in scene


def test_parse_scene_tagged_and_category():
    scene = bs.parse_scene(fixture("scene_tagged.html"), TAGGED_URL)
    assert scene["title"] == "Chanel Preston - Maledom"
    assert scene["code"] == "72150"
    assert scene["duration"] == 2853
    assert scene["details"].startswith("Chanel Preston stars in this 48-minute")
    assert [tag["name"] for tag in scene["tags"]] == [
        "Maledom", "HD", "Long"]
    assert scene["performers"] == [{
        "name": "Chanel Preston",
        "urls": [PERFORMER_URL],
    }]


def test_fetch_scene_embeds_image(monkeypatch):
    monkeypatch.setattr(bs, "get_text", lambda *a, **k: fixture("scene.html"))
    monkeypatch.setattr(
        bs, "_embed_image", lambda url, referer=None: "data:image/jpeg;base64,AAAA")
    scene = bs.fetch_scene(SCENE_URL)
    assert scene["image"] == "data:image/jpeg;base64,AAAA"
    assert scene["code"] == "24889"


def test_fetch_scene_resolves_embed_canonical(monkeypatch):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        if "/playertw/" in url:
            return ('<html><head><link rel="canonical" href="'
                    + SCENE_URL + '"></head></html>')
        return fixture("scene.html")

    monkeypatch.setattr(bs, "get_text", fake_get)
    monkeypatch.setattr(bs, "_embed_image", lambda url, referer=None: None)
    scene = bs.fetch_scene("https://v3.bdsmstreak.com/playertw/24889")
    assert scene["title"] == (
        "Dominating Chanel Preston with James Deen and Isis Love")
    assert calls == [
        "https://v3.bdsmstreak.com/playertw/24889",
        SCENE_URL,
    ]


def test_fetch_scene_miss_returns_empty(monkeypatch):
    def fail(*args, **kwargs):
        raise bs.WebError("HTTP 404", status=404)

    monkeypatch.setattr(bs, "get_text", fail)
    assert bs.fetch_scene(SCENE_URL) == {}
    assert bs.fetch_scene(PERFORMER_URL) == {}


def test_parse_search_cards_includes_thumbnails():
    results = bs.parse_search_cards(fixture("search.html"))
    assert len(results) == 20
    assert results[0]["title"] == "Chanel Preston - Maledom"
    assert results[0]["urls"] == [TAGGED_URL]
    assert results[0]["image"] == (
        "https://v3.bdsmstreak.com/media/videos/tmb/72150/1.jpg")
    assert results[0]["duration"] == 2854
    assert results[1]["image"] == (
        "https://v3.bdsmstreak.com/media/videos/tmb/24889/1.jpg")


def test_search_scenes_keeps_remote_thumbnails(monkeypatch):
    requested = []

    def fake_get(url, **kwargs):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(bs, "get_text", fake_get)
    results = bs.search_scenes("Chanel Preston")
    assert requested == [
        "https://v3.bdsmstreak.com/search?q=Chanel+Preston"]
    assert len(results) == 20
    assert results[0]["image"].startswith(
        "https://v3.bdsmstreak.com/media/videos/tmb/")
    assert bs.run_action(
        "sceneByName", {"name": "Chanel Preston"})[0]["image"] == (
        "https://v3.bdsmstreak.com/media/videos/tmb/72150/1.jpg")


def test_scene_by_fragment_fetches_best_match(monkeypatch):
    def fake_get(url, **kwargs):
        if "/search" in url:
            return fixture("search.html")
        return fixture("scene_tagged.html")

    monkeypatch.setattr(bs, "get_text", fake_get)
    monkeypatch.setattr(
        bs, "_embed_image", lambda url, referer=None: "data:image/jpeg;base64,AAAA")
    scene = bs.run_action(
        "sceneByFragment", {"title": "Chanel Preston - Maledom.mp4"})
    assert scene["title"] == "Chanel Preston - Maledom"
    assert scene["code"] == "72150"


def test_parse_performer_fixture():
    performer = bs.parse_performer(fixture("performer.html"), PERFORMER_URL)
    assert performer["name"] == "Chanel Preston"
    assert performer["urls"] == [PERFORMER_URL]
    assert performer["images"] == [
        "https://v3.bdsmstreak.com/media/models/314.jpg"]
    assert performer["details"].startswith(
        "Performer, director and sex educator Chanel Preston")
    assert "Most watched" not in performer["details"]
    assert performer["details"].endswith("president.")


def test_fetch_performer_embeds_image(monkeypatch):
    monkeypatch.setattr(
        bs, "get_text", lambda *a, **k: fixture("performer.html"))
    monkeypatch.setattr(
        bs, "_embed_image", lambda url, referer=None: "data:image/webp;base64,AAAA")
    performer = bs.fetch_performer(PERFORMER_URL)
    assert performer["images"] == ["data:image/webp;base64,AAAA"]
    assert performer["name"] == "Chanel Preston"


def test_parse_performer_cards_and_search(monkeypatch):
    results = bs.parse_performer_cards(fixture("performers.html"))
    assert [item["name"] for item in results] == [
        "Chanel Preston", "Chanell Heart"]
    assert results[0]["urls"] == [PERFORMER_URL]
    assert results[0]["images"] == [
        "https://v3.bdsmstreak.com/media/models/314.jpg"]
    requested = []

    def fake_get(url, **kwargs):
        requested.append(url)
        return fixture("performers.html")

    monkeypatch.setattr(bs, "get_text", fake_get)
    assert bs.search_performers("Chanel")[0]["name"] == "Chanel Preston"
    assert requested == [
        "https://v3.bdsmstreak.com/performers?q=Chanel"]


def test_performer_by_name_and_fragment(monkeypatch):
    def fake_get(url, **kwargs):
        if "/performers?" in url:
            return fixture("performers.html")
        return fixture("performer.html")

    monkeypatch.setattr(bs, "get_text", fake_get)
    monkeypatch.setattr(bs, "_embed_image", lambda url, referer=None: None)
    results = bs.run_action("performerByName", {"name": "Chanel Preston"})
    assert results[0]["name"] == "Chanel Preston"
    assert results[0]["images"] == [
        "https://v3.bdsmstreak.com/media/models/314.jpg"]
    performer = bs.run_action(
        "performerByFragment", {"name": "Chanel Preston"})
    assert performer["name"] == "Chanel Preston"
    assert performer["details"].startswith("Performer, director")


def test_index_entries(monkeypatch):
    monkeypatch.setattr(bs, "get_text", lambda *a, **k: fixture("search.html"))
    entries = bs._index_entries("", 20, 2, "scene")
    assert entries == [
        {"url": TAGGED_URL, "title": "Chanel Preston - Maledom"},
        {
            "url": SCENE_URL,
            "title": (
                "Dominating Chanel Preston with James Deen and Isis Love"),
        },
    ]
    monkeypatch.setattr(bs, "get_text", lambda *a, **k: fixture("performers.html"))
    performers = bs._index_entries("", 20, 1, "performer")
    assert performers == [{"url": PERFORMER_URL, "title": "Chanel Preston"}]


def test_clean_title():
    assert bs.clean_title(
        "Chanel Preston - Maledom - BDSMStreak.com - 1080p.mp4") == (
        "Chanel Preston - Maledom")


def test_stash_cli_reads_json_and_writes_fragment(monkeypatch):
    monkeypatch.setattr(bs, "get_text", lambda *a, **k: fixture("scene.html"))
    monkeypatch.setattr(
        bs, "_embed_image", lambda url, referer=None: "data:image/jpeg;base64,AAAA")
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))
    output = io.StringIO()
    monkeypatch.setattr("sys.stdout", output)
    assert bs.main(["--stash", "sceneByURL"]) == 0
    data = json.loads(output.getvalue())
    assert data["title"] == (
        "Dominating Chanel Preston with James Deen and Isis Love")
    assert data["image"] == "data:image/jpeg;base64,AAAA"

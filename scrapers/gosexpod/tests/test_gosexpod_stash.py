import hashlib
import importlib.util
import io
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "gosexpod_scraper.py"
SPEC = importlib.util.spec_from_file_location("gosexpod_scraper", SCRAPER)
gs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gs)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.gosexpod.com/videos/"
    "Magical-feet-Emma-Mae-and-her-groovy-foot-rub--22784.html"
)
RECENT_URL = (
    "https://www.gosexpod.com/videos/"
    "Screwing-a-spicy-inked-slut-Emma-Mae--151067.html"
)
PERFORMER_URL = (
    "https://www.gosexpod.com/pornstars/"
    "indexpornstars.php?pornstar=Emma-Mae"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_url_helpers():
    assert gs.is_scene_url(SCENE_URL)
    assert gs.is_scene_url(
        "https://gosexpod.com/videos/Magical-feet-Emma-Mae--22784.html?x=1")
    assert not gs.is_scene_url(
        "https://www.gosexpod.com/search/?q=Magical+feet")
    assert not gs.is_scene_url(
        "https://www.gosexpod.com/pornstars/indexpornstars.php?pornstar=Emma-Mae")
    assert gs.is_performer_url(PERFORMER_URL)
    assert gs.is_performer_url(
        "https://www.gosexpod.com/pornstars/"
        "indexpornstars.php?pornstar=Emma%20Mae")
    assert not gs.is_performer_url(SCENE_URL)
    assert gs.performer_url_for_name("Emma Mae") == PERFORMER_URL


def test_parse_scene_target():
    scene = gs.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "Magical feet Emma Mae and her groovy foot rub"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2010-09-14"
    assert scene["duration"] == 199
    assert scene["image"] == (
        "https://www.gosexpod.com/thumbs/orignew/22784.orignew.jpg")
    assert scene["performers"] == [{
        "name": "Emma Mae",
        "url": PERFORMER_URL,
    }]
    assert scene["studio"] == {"name": "Magical Feet"}
    assert "Mohilto fucked her feet" in scene["details"]
    assert "more" not in scene["details"].lower()
    assert "tags" not in scene


def test_parse_scene_recent_categories_and_tags():
    scene = gs.parse_scene(fixture("scene_recent.html"), RECENT_URL)

    assert scene["title"] == "Screwing a spicy inked slut Emma Mae"
    assert scene["date"] == "2017-08-18"
    assert scene["duration"] == 479
    assert scene["studio"] == {"name": "Wicked"}
    assert scene["performers"] == [{
        "name": "Emma Mae",
        "url": PERFORMER_URL,
    }]
    names = [tag["name"] for tag in scene["tags"]]
    for expected in ("Hardcore", "Trimmed Pussy", "Tattoo", "Big Tits",
                     "Sideways Penetration", "white", "close up", "blonde"):
        assert expected in names
    assert "Emma Mae" not in names
    assert names.count("Tattoo") == 1


def test_parse_scene_list():
    scenes = gs.parse_scene_list(fixture("search.html"))

    assert len(scenes) == 2
    assert scenes[0]["title"] == (
        "Big dick ebony pov blowjob from Marie Luv and licking balls with feet")
    assert scenes[0]["duration"] == 300
    assert scenes[0]["image"].endswith("/58954.jpg")
    assert [t["name"] for t in scenes[0]["tags"]] == [
        "blowjob", "ebony", "pov", "natural tits", "feet", "petite",
        "footjob", "white cock"]
    target = scenes[1]
    assert target["title"] == (
        "Magical feet Emma Mae and her groovy foot rub")
    assert target["url"] == SCENE_URL
    assert target["duration"] == 199
    assert target["image"].endswith("/22784.jpg")
    assert "tags" not in target


def test_search_scenes_requests_search_url(monkeypatch):
    requested = []

    def fake_http(url, *args, **kwargs):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(gs, "http_text", fake_http)
    results = gs.search_scenes("Magical feet Emma Mae", limit=2)

    assert requested == [
        "https://www.gosexpod.com/search/videos.php"
        "?q=Magical+feet+Emma+Mae&righttab=&page=1"]
    assert len(results) == 2


def test_query_variants_use_significant_tail():
    variants = gs._query_variants(
        "Magical feet Emma Mae and her groovy foot rub")
    assert variants[0] == "Magical feet Emma Mae and her groovy foot rub"
    assert "groovy foot rub" in variants


def test_scene_for_title_retries_short_query(monkeypatch):
    requested = []
    full = (
        "<html><body>"
        '<a class="thumbs__item" href="/videos/Other--1.html">'
        '<p class="thumbs__info_text">Other scene</p></a>'
        "</body></html>"
    )

    def fake_http(url, *args, **kwargs):
        requested.append(url)
        if "?q=groovy+foot+rub&" in url:
            return fixture("search.html")
        if "/videos/" in url:
            return fixture("scene.html")
        return full

    monkeypatch.setattr(gs, "http_text", fake_http)
    scene = gs.scene_for_title(
        "Magical feet Emma Mae and her groovy foot rub")

    assert scene["url"] == SCENE_URL
    assert any("q=Magical+feet+Emma+Mae+and+her+groovy+foot+rub" in url
               for url in requested)
    assert any("q=groovy+foot+rub" in url for url in requested)


def test_parse_performer():
    performer = gs.parse_performer(
        fixture("performer.html"), PERFORMER_URL)

    assert performer == {
        "name": "Emma Mae",
        "url": PERFORMER_URL,
    }


def test_parse_performer_missing_page():
    html = (
        "<html><head><title>404 - PAGE NOT FOUND</title></head>"
        "<body><h1>POPULAR VIDEOS</h1></body></html>")
    with pytest.raises(gs.ScraperError):
        gs.parse_performer(html, PERFORMER_URL)


def test_search_performers_direct_lookup(monkeypatch):
    requested = []

    def fake_http(url, *args, **kwargs):
        requested.append(url)
        return fixture("performer.html")

    monkeypatch.setattr(gs, "http_text", fake_http)
    results = gs.search_performers("Emma Mae")

    assert requested == [PERFORMER_URL]
    assert results == [{"name": "Emma Mae", "url": PERFORMER_URL}]
    assert gs.performer_for_name("Emma Mae") == results[0]


def test_stash_actions(monkeypatch):
    monkeypatch.setattr(gs, "http_text", lambda url, *a, **k: (
        fixture("scene.html") if url == SCENE_URL
        else fixture("scene_recent.html") if url == RECENT_URL
        else fixture("performer.html") if url == PERFORMER_URL
        else fixture("search.html")))

    scene = gs.stash_action("sceneByURL", {"url": SCENE_URL})
    assert scene["title"] == "Magical feet Emma Mae and her groovy foot rub"

    results = gs.stash_action(
        "sceneByName", {"name": "Magical feet Emma Mae"})
    assert isinstance(results, list) and results
    assert results[1]["url"] == SCENE_URL

    fragment = gs.stash_action(
        "sceneByQueryFragment", {"url": SCENE_URL, "title": "ignored"})
    assert fragment["title"] == "Magical feet Emma Mae and her groovy foot rub"

    by_title = gs.stash_action(
        "sceneByFragment", {"title": "Magical feet Emma Mae and her groovy foot rub"})
    assert by_title["url"] == SCENE_URL

    performer = gs.stash_action("performerByURL", {"url": PERFORMER_URL})
    assert performer["name"] == "Emma Mae"

    models = gs.stash_action("performerByName", {"name": "Emma Mae"})
    assert models and models[0]["name"] == "Emma Mae"


def test_stash_action_fragment_miss_returns_empty(monkeypatch):
    monkeypatch.setattr(gs, "http_text", lambda url, *a, **k: (
        "<html><body></body></html>"))
    assert gs.stash_action(
        "sceneByFragment", {"title": "No such scene"}) == {}
    assert gs.stash_action(
        "performerByFragment", {"name": "No such performer"}) == {}


def test_stash_cli_normalises_urls_and_tags(monkeypatch, capsys):
    monkeypatch.setattr(gs, "run_index_cli", lambda argv, path: None)
    monkeypatch.setattr(
        gs, "http_text", lambda url, *a, **k: fixture("scene_recent.html"))
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": RECENT_URL})))

    assert gs.main(["--stash", "sceneByURL"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["urls"] == [RECENT_URL]
    assert result["performers"][0]["urls"] == [PERFORMER_URL]
    assert "url" not in result
    tag_names = [tag["name"] for tag in result["tags"]]
    assert "Hardcore" in tag_names
    assert "Close Up" in tag_names
    assert "Trimmed Pussy" in tag_names


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(gs, "_proxy_override", None)
    monkeypatch.setenv("GOSEXPOD_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert gs._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("GOSEXPOD_PROXY")
    assert gs._proxy() == "http://standard-proxy:3128"


def test_manifest_content_hash_matches_files():
    root = Path(__file__).parents[1]
    manifest = (root / "manifest").read_text(encoding="utf-8")
    files = ["gosexpod.yml", "gosexpod_scraper.py"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((root / name).read_bytes())
    assert "content_hash: " + digest.hexdigest() in manifest
    for name in files:
        assert "- " + name in manifest

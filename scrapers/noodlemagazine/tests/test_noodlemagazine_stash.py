import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "noodlemagazine_scraper.py"
SPEC = importlib.util.spec_from_file_location("noodlemagazine_scraper", SCRAPER)
nm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(nm)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://ukdevilz.com/watch/-192233167_456239022"
SEARCH_URL = "https://ukdevilz.com/video/anal"
ACTIONVIEW_SCENE_URL = (
    "https://actionviewphotography.com/watch/-183898876_456239456")
ACTIONVIEW_SEARCH_URL = "https://actionviewphotography.com/video/anal"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = nm.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == (
        "Misconduct legal counsel blonde with big tits pleads her case for "
        "deep anal [hardcore porn, with force, fucks the slut in the ass, "
        "anal]"
    )
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2020-02-23"
    assert scene["duration"] == 2428
    assert scene["image"].startswith(
        "https://img77-pr.pvvstream.pro/preview/")
    assert [tag["name"] for tag in scene["tags"]] == [
        "Slut", "Porno", "Fucks", "Anal", "Deep", "Legal", "Rough",
        "Ass", "Oral Sex", "Doggy Style", "Cowgirl",
    ]


def test_parse_actionview_scene():
    scene = nm.parse_scene(
        fixture("scene_actionview.html"), ACTIONVIEW_SCENE_URL)

    assert scene["title"] == "Bimancool 3threesomelove3"
    assert scene["url"] == ACTIONVIEW_SCENE_URL
    assert scene["date"] == "2019-10-15"
    assert scene["duration"] == 415
    assert scene["image"].startswith(
        "https://img77-pr.pvvstream.pro/preview/")
    assert [tag["name"] for tag in scene["tags"]] == ["Doggy Style"]


def test_scene_urls():
    assert nm.is_scene_url(SCENE_URL)
    assert nm.is_scene_url(SCENE_URL + "/")
    assert nm.is_scene_url("https://www.ukdevilz.com/watch/123_456?x=1")
    assert nm.is_scene_url("https://noodlemagazine.com/watch/123_456")
    assert nm.is_scene_url(
        "https://adult.noodlemagazine.com/watch/123_456")
    assert nm.is_scene_url("https://mat6tube.com/watch/123_456")
    assert nm.is_scene_url("https://tyler-brown.com/watch/123_456")
    assert nm.is_scene_url("https://18.tyler-brown.com/watch/123_456")
    assert nm.is_scene_url("https://exporntoons.net/watch/123_456")
    assert nm.is_scene_url("https://hot.exporntoons.net/watch/123_456")
    assert nm.is_scene_url("https://actionviewphotography.com/watch/123_456")
    assert nm.is_scene_url(
        "https://waterdamagesandiego.org/watch/123_456")
    assert not nm.is_scene_url("https://ukdevilz.com/video/anal")
    assert not nm.is_scene_url("https://example.com/watch/123_456")


def test_parse_scene_list():
    scenes = nm.parse_scene_list(fixture("search.html"), SEARCH_URL, limit=2)

    assert len(scenes) == 2
    assert scenes[0]["title"] == (
        "Korean hot movie bosomy mom [2020, porn movie with russian "
        "translation, anal sex, porno, janan, asia, retro, vintage, rus]"
    )
    assert scenes[0]["url"] == (
        "https://ukdevilz.com/watch/-200614178_456239061")
    assert scenes[0]["image"].endswith(
        "/-200614178/456239061/preview_320.jpg")
    assert scenes[0]["duration"] == 4150


def test_parse_actionview_scene_list():
    scenes = nm.parse_scene_list(
        fixture("search_actionview.html"), ACTIONVIEW_SEARCH_URL, limit=2)

    assert len(scenes) == 2
    assert scenes[0]["title"].startswith("Korean hot movie bosomy mom")
    assert scenes[0]["url"] == (
        "https://actionviewphotography.com/watch/-200614178_456239061")
    assert scenes[0]["image"].endswith(
        "/-200614178/456239061/preview_320.jpg")
    assert scenes[0]["duration"] == 4150
    assert scenes[1]["url"] == (
        "https://actionviewphotography.com/watch/-120583483_456239089")


def test_search_uses_video_route(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(nm, "http_text", fake_http_text)

    scenes = nm.search_scenes("Korean hot movie", limit=1)

    assert requested == ["https://noodlemagazine.com/video/Korean+hot+movie"]
    assert scenes[0]["url"].endswith("/watch/-200614178_456239061")


def test_search_404_is_a_miss(monkeypatch):
    def fake_http_text(url, proxy=None):
        raise nm.ScraperError(f"HTTP 404 for {url}", status=404)

    monkeypatch.setattr(nm, "http_text", fake_http_text)

    assert nm.search_scenes("no such scene") == []


def test_clean_title_removes_site_noise():
    assert nm.clean_title(
        "Some Scene Title - ukdevilz.com.mp4") == "Some Scene Title"
    assert nm.clean_title(
        "Another Scene - noodlemagazine.com.mp4") == "Another Scene"
    assert nm.clean_title(
        "Third Scene - actionviewphotography.com.mp4") == "Third Scene"


def test_scene_by_url_stash_action(monkeypatch):
    monkeypatch.setattr(
        nm, "http_text", lambda url, proxy=None: fixture("scene.html"))

    scene = nm.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"].startswith("Misconduct legal counsel")
    assert scene["url"] == SCENE_URL


def test_actionview_scene_by_url_stash_action(monkeypatch):
    monkeypatch.setattr(
        nm, "http_text",
        lambda url, proxy=None: fixture("scene_actionview.html"))

    scene = nm.stash_action(
        "sceneByURL", {"url": ACTIONVIEW_SCENE_URL})

    assert scene["title"] == "Bimancool 3threesomelove3"
    assert scene["url"] == ACTIONVIEW_SCENE_URL


def test_scene_from_fragment_searches_by_title(monkeypatch):
    def fake_http_text(url, proxy=None):
        if "/video/" in url:
            return fixture("search.html")
        if "-200614178_456239061" in url:
            return (
                '<html><head><link rel="canonical" href="https://ukdevilz.com/'
                'watch/-200614178_456239061"></head><body><h1><span '
                'data-video-title-base="Korean hot movie bosomy mom">'
                'Korean hot movie bosomy mom</span></h1></body></html>')
        return fixture("scene.html")

    monkeypatch.setattr(nm, "http_text", fake_http_text)

    scene = nm.stash_action("sceneByFragment", {
        "files": [{"path": "/media/Korean hot movie bosomy mom.mp4"}],
    })

    assert scene["title"].startswith("Korean hot movie bosomy mom")


def test_scene_by_name_returns_list(monkeypatch):
    monkeypatch.setattr(
        nm, "http_text", lambda url, proxy=None: fixture("search.html"))

    scenes = nm.stash_action("sceneByName", {"name": "Korean hot movie"})

    assert isinstance(scenes, list)
    assert scenes[0]["title"].startswith("Korean hot movie")


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(nm, "_proxy_override", None)
    monkeypatch.setenv("NOODLEMAGAZINE_PROXY", "http://site-proxy:8081")
    monkeypatch.setenv("UKDEVILZ_PROXY", "http://legacy-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert nm._proxy() == "http://site-proxy:8081"
    monkeypatch.delenv("NOODLEMAGAZINE_PROXY")
    assert nm._proxy() == "http://legacy-proxy:8080"
    monkeypatch.delenv("UKDEVILZ_PROXY")
    assert nm._proxy() == "http://standard-proxy:3128"

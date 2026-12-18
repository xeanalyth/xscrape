import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "ukdevilz_scraper.py"
SPEC = importlib.util.spec_from_file_location("ukdevilz_scraper", SCRAPER)
uk = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(uk)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://ukdevilz.com/watch/-192233167_456239022"
SEARCH_URL = "https://ukdevilz.com/video/anal"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = uk.parse_scene(fixture("scene.html"), SCENE_URL)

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


def test_scene_urls():
    assert uk.is_scene_url(SCENE_URL)
    assert uk.is_scene_url(SCENE_URL + "/")
    assert uk.is_scene_url("https://www.ukdevilz.com/watch/123_456?x=1")
    assert not uk.is_scene_url("https://ukdevilz.com/video/anal")
    assert not uk.is_scene_url("https://example.com/watch/123_456")


def test_parse_scene_list():
    scenes = uk.parse_scene_list(fixture("search.html"), SEARCH_URL, limit=2)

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


def test_search_uses_video_route(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(uk, "http_text", fake_http_text)

    scenes = uk.search_scenes("Korean hot movie", limit=1)

    assert requested == ["https://ukdevilz.com/video/Korean+hot+movie"]
    assert scenes[0]["url"].endswith("/watch/-200614178_456239061")


def test_search_404_is_a_miss(monkeypatch):
    def fake_http_text(url, proxy=None):
        raise uk.ScraperError(f"HTTP 404 for {url}", status=404)

    monkeypatch.setattr(uk, "http_text", fake_http_text)

    assert uk.search_scenes("no such scene") == []


def test_clean_title_removes_site_noise():
    assert uk.clean_title(
        "Some Scene Title - ukdevilz.com.mp4") == "Some Scene Title"


def test_scene_by_url_stash_action(monkeypatch):
    monkeypatch.setattr(
        uk, "http_text", lambda url, proxy=None: fixture("scene.html"))

    scene = uk.stash_action("sceneByURL", {"url": SCENE_URL})

    assert scene["title"].startswith("Misconduct legal counsel")
    assert scene["url"] == SCENE_URL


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

    monkeypatch.setattr(uk, "http_text", fake_http_text)

    scene = uk.stash_action("sceneByFragment", {
        "files": [{"path": "/media/Korean hot movie bosomy mom.mp4"}],
    })

    assert scene["title"].startswith("Korean hot movie bosomy mom")


def test_scene_by_name_returns_list(monkeypatch):
    monkeypatch.setattr(
        uk, "http_text", lambda url, proxy=None: fixture("search.html"))

    scenes = uk.stash_action("sceneByName", {"name": "Korean hot movie"})

    assert isinstance(scenes, list)
    assert scenes[0]["title"].startswith("Korean hot movie")


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(uk, "_proxy_override", None)
    monkeypatch.setenv("UKDEVILZ_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert uk._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("UKDEVILZ_PROXY")
    assert uk._proxy() == "http://standard-proxy:3128"

import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "hotntubes_scraper.py"
SPEC = importlib.util.spec_from_file_location("hotntubes_scraper", SCRAPER)
hnt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hnt)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://hotntubes.com/to/"
    "2918272-so_slutty_so_perfect_so_helpless.html"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = hnt.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "So Slutty So Perfect So Helpless"
    assert scene["url"] == SCENE_URL
    assert scene["image"].startswith(
        "https://pic3.hotntubes.com/imga/")
    assert scene["tags"] == [
        {"name": "Bondage"},
        {"name": "HD Porn"},
        {"name": "Teen"},
    ]


def test_scene_urls_accept_to_and_too():
    assert hnt.is_scene_url(SCENE_URL)
    assert hnt.is_scene_url(
        "https://hotntubes.com/too/2918272-so_slutty_so_perfect_so_helpless")
    assert not hnt.is_scene_url("https://hotntubes.com/top/Teen")
    assert not hnt.is_scene_url("https://example.com/to/2918272-x.html")


def test_parse_search_results():
    scenes = hnt.parse_scene_list(fixture("search.html"), limit=2)

    assert len(scenes) == 2
    assert scenes[0]["title"] == "So Slutty So Perfect So Helpless"
    assert scenes[0]["url"] == (
        "https://hotntubes.com/too/"
        "2918272-so_slutty_so_perfect_so_helpless")
    assert scenes[0]["image"].endswith("6_640_360.jpg?name=so_slutty_so_perfect_so_helpless&hs=token")


def test_search_uses_top_listing(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(hnt, "http_text", fake_http_text)

    scenes = hnt.search_scenes("So Slutty So Perfect So Helpless", limit=1)

    assert requested == [
        "https://hotntubes.com/top/so_slutty_so_perfect_so_helpless"]
    assert scenes[0]["url"].endswith("2918272-so_slutty_so_perfect_so_helpless")


def test_curl_text_keeps_http_status(monkeypatch):
    class Proc:
        returncode = 0
        stderr = ""
        stdout = "not found\n__HTTP_STATUS__404"

    monkeypatch.setattr(hnt.subprocess, "run", lambda *args, **kwargs: Proc())

    with pytest.raises(hnt.ScraperError) as excinfo:
        hnt._curl_text("https://hotntubes.com/top/nope", "http://proxy:3128")

    assert excinfo.value.status == 404


def test_search_404_is_a_miss(monkeypatch):
    def fake_http_text(url, proxy=None):
        raise hnt.ScraperError(f"HTTP 404 for {url}", status=404)

    monkeypatch.setattr(hnt, "http_text", fake_http_text)

    assert hnt.search_scenes("no such scene") == []


def test_clean_title_removes_site_noise():
    assert hnt.clean_title(
        "So Slutty So Perfect So Helpless - hotntubes.com.mp4") == (
            "So Slutty So Perfect So Helpless")


def test_scene_from_fragment_searches_by_title(monkeypatch):
    monkeypatch.setattr(
        hnt, "http_text", lambda url, proxy=None: fixture("scene.html"))

    scene = hnt.stash_action("sceneByFragment",
                             {"title": "So Slutty So Perfect So Helpless"})

    assert scene["title"] == "So Slutty So Perfect So Helpless"


def test_scene_by_name_returns_list(monkeypatch):
    monkeypatch.setattr(
        hnt, "http_text", lambda url, proxy=None: fixture("search.html"))

    scenes = hnt.stash_action("sceneByName", {"name": "So Slutty So Perfect"})

    assert isinstance(scenes, list)
    assert scenes[0]["title"] == "So Slutty So Perfect So Helpless"


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(hnt, "_proxy_override", None)
    monkeypatch.setenv("HOTNTUBES_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert hnt._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("HOTNTUBES_PROXY")
    assert hnt._proxy() == "http://standard-proxy:3128"

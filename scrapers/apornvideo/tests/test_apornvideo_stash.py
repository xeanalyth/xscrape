import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "apornvideo_scraper.py"
SPEC = importlib.util.spec_from_file_location("apornvideo_scraper", SCRAPER)
ap = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ap)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.apornvideo.com/video/"
    "11542c4a/lolly-luv-fingers-her-tight-asshole/"
)
EMBED_URL = "https://www.apornvideo.com/embed/11542c4a/"
PERFORMER_URL = "https://www.apornvideo.com/porn/loly33/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = ap.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "Lolly Luv Shows Off Her Tight Ass"
    assert scene["url"] == SCENE_URL
    assert scene["image"].endswith("/source-poster-960.jpg")
    assert scene["date"] == "2025-12-19"
    assert scene["duration"] == 221
    assert scene["details"].startswith("Slim brunette Lolly Luv strips naked")
    assert scene["performers"] == [{"name": "Lolly Luv"}]
    assert {"name": "Masturbation"} in scene["tags"]
    assert {"name": "Anal Fingering"} in scene["tags"]
    assert len(scene["tags"]) == 16


def test_parse_embed_canonicalizes_to_video_page():
    scene = ap.parse_scene(fixture("embed.html"), EMBED_URL)

    assert scene["title"] == "Lolly Luv Shows Off Her Tight Ass"
    assert scene["url"] == SCENE_URL


def test_scene_urls_accept_video_and_embed():
    assert ap.is_scene_url(SCENE_URL)
    assert ap.is_scene_url(EMBED_URL)
    assert not ap.is_scene_url("https://www.apornvideo.com/porn/loly33/")
    assert not ap.is_scene_url("https://example.com/video/11542c4a/x/")


def test_performer_urls_accept_porn_search_pages():
    assert ap.is_performer_url(PERFORMER_URL)
    assert ap.is_performer_url("https://www.apornvideo.com/porn/anal/")
    assert not ap.is_performer_url(SCENE_URL)
    assert not ap.is_performer_url("https://www.apornvideo.com/porn/")


def test_parse_search_results():
    scenes = ap.parse_search_results(fixture("search.html"), limit=3)

    assert len(scenes) == 3
    assert scenes[0]["title"] == "Lolly Luv Shows Off Her Tight Ass"
    assert scenes[0]["url"] == SCENE_URL
    assert scenes[0]["duration"] == 221
    assert scenes[0]["performers"] == [{"name": "Lolly Luv"}]
    assert scenes[1]["title"] == "BadAssLoly Rides Her Big Dildo From Behind"


def test_search_uses_porn_slug(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None):
        requested.append(url)
        return fixture("search.html")

    monkeypatch.setattr(ap, "http_text", fake_http_text)

    scenes = ap.search_scenes("Lolly Luv Shows Off Her Tight Ass", limit=1)

    assert requested == [
        "https://www.apornvideo.com/porn/lolly-luv-shows-off-her-tight-ass/"]
    assert scenes[0]["url"] == SCENE_URL


def test_slugify_matches_site_rule():
    assert ap.slugify("  Lolly Luv Shows Off #2 ") == "lolly-luv-shows-off-2"
    assert ap.slugify("Café Anal") == "cafe-anal"


def test_search_404_is_a_miss(monkeypatch):
    def fake_http_text(url, proxy=None):
        raise ap.ScraperError(f"HTTP 404 for {url}", status=404)

    monkeypatch.setattr(ap, "http_text", fake_http_text)

    assert ap.search_scenes("no such scene") == []


def test_clean_title_removes_site_noise():
    assert ap.clean_title(
        "Lolly Luv Shows Off Her Tight Ass - APornVideo.com.mp4") == (
            "Lolly Luv Shows Off Her Tight Ass")


def test_scene_from_fragment_searches_and_fetches_full_scene(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None):
        requested.append(url)
        if "/video/" in url:
            return fixture("scene.html")
        return fixture("search.html")

    monkeypatch.setattr(ap, "http_text", fake_http_text)

    scene = ap.stash_action("sceneByQueryFragment",
                            {"title": "Lolly Luv Shows Off Her Tight Ass"})

    assert scene["title"] == "Lolly Luv Shows Off Her Tight Ass"
    assert scene["details"].startswith("Slim brunette")
    assert requested[0].endswith("/porn/lolly-luv-shows-off-her-tight-ass/")
    assert requested[1] == SCENE_URL


def test_scene_by_name_returns_list(monkeypatch):
    monkeypatch.setattr(
        ap, "http_text", lambda url, proxy=None: fixture("search.html"))

    scenes = ap.stash_action("sceneByName", {"name": "Lolly Luv"})

    assert isinstance(scenes, list)
    assert scenes[0]["title"] == "Lolly Luv Shows Off Her Tight Ass"


def test_parse_performer_from_porn_page():
    performer = ap.parse_performer(fixture("search.html"), PERFORMER_URL)

    assert performer == {"name": "loly33", "url": PERFORMER_URL}
    result = ap._stash_result(performer)
    assert result == {"name": "loly33", "urls": [PERFORMER_URL]}


def test_performer_by_url(monkeypatch):
    monkeypatch.setattr(ap, "http_text", lambda url, proxy=None: fixture("search.html"))

    assert ap.stash_action("performerByURL", {"url": PERFORMER_URL}) == {
        "name": "loly33", "url": PERFORMER_URL}


def test_stash_result_normalises_tags():
    result = ap._stash_result({
        "title": "Scene",
        "url": SCENE_URL,
        "tags": [{"name": "anal_fingering", "url": "/porn/anal-fingering/"}],
    })

    assert result["urls"] == [SCENE_URL]
    assert result["tags"] == [{"name": "Anal Fingering"}]
    assert "url" not in result


def test_curl_text_keeps_http_status(monkeypatch):
    class Proc:
        returncode = 0
        stderr = ""
        stdout = "not found\n__HTTP_STATUS__404"

    monkeypatch.setattr(ap.subprocess, "run", lambda *args, **kwargs: Proc())

    with pytest.raises(ap.ScraperError) as excinfo:
        ap._curl_text("https://www.apornvideo.com/porn/nope/", "http://proxy:3128")

    assert excinfo.value.status == 404


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(ap, "_proxy_override", None)
    monkeypatch.setenv("APORNVIDEO_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert ap._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("APORNVIDEO_PROXY")
    assert ap._proxy() == "http://standard-proxy:3128"

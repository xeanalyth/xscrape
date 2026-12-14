import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "bang_scraper.py"
SPEC = importlib.util.spec_from_file_location("bang_scraper", SCRAPER)
bang = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bang)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.bang.com/video/VrVHwUWK3kBdi0WG/"
    "melania-is-a-russian-schoolgirl-who-loves-anal-sex")
PERFORMER_URL = "https://www.bang.com/pornstar/VrF44rrRn8NVi0Vo/melania"
GROUP_URL = (
    "https://www.bang.com/dvd/VrVHTkWK3kBdi0Vn/"
    "russian-schoolgirls-anal-lessons-2")
GALLERY_URL = (
    "https://www.bang.com/photos/avJFeN44IECbB_TD/"
    "rosie-redd-earns-her-couch-privileges-the-hard-way")


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene_extracts_all_metadata():
    scene = bang.parse_scene(fixture("scene.html"), SCENE_URL)
    assert scene["title"] == (
        "Melania is a Russian Schoolgirl who Loves Anal Sex")
    assert scene["details"] == (
        "Melania is a beautiful brunette with perfect tits and white skin.")
    assert scene["url"] == SCENE_URL
    assert scene["image"] == (
        "https://i.bang.com/screenshots/14352/movie/5/894723.jpg?v=1784307394")
    assert scene["date"] == "2012-12-28"
    assert scene["duration"] == 1363
    assert [tag["name"] for tag in scene["tags"]] == [
        "Anal", "One On One", "18+ Teen"]
    assert scene["performers"] == [{
        "name": "Melania",
        "url": PERFORMER_URL,
    }]
    assert scene["studio"]["name"] == "Lead Porn"
    assert scene["studio"]["url"].startswith(
        "https://www.bang.com/studio/412/lead-porn")
    assert scene["groups"] == [{
        "name": "Perfect Dirty Teens",
        "url": (
            "https://www.bang.com/dvd/Y6Ol7XLwHaV9BCbS/"
            "perfect-dirty-teens"),
    }]


def test_parse_scene_list_reads_cards():
    scenes = bang.parse_scene_list(fixture("search.html"))
    assert len(scenes) == 2
    assert scenes[0]["title"] == (
        "Melania is a Russian Schoolgirl who Loves Anal Sex")
    assert scenes[0]["url"] == SCENE_URL
    assert scenes[0]["date"] == "2012-12-28"
    assert scenes[0]["duration"] == 1363
    assert "details" not in scenes[0]
    assert "tags" not in scenes[0]


def test_search_scenes_uses_search_endpoint_and_hydrates(monkeypatch):
    seen = []

    def fake_http(url):
        seen.append(url)
        if "/search?" in url:
            return fixture("search.html")
        if url == SCENE_URL:
            return fixture("scene.html")
        raise bang.ScraperError("not found", status=404)

    monkeypatch.setattr(bang, "http_text", fake_http)
    results = bang.search_scenes(
        "Melania is a Russian Schoolgirl who Loves Anal Sex")
    assert len(results) == 2
    first, second = results
    assert first["title"] == (
        "Melania is a Russian Schoolgirl who Loves Anal Sex")
    assert first["details"].startswith("Melania is a beautiful brunette")
    assert [tag["name"] for tag in first["tags"]] == [
        "Anal", "One On One", "18+ Teen"]
    assert first["performers"][0]["name"] == "Melania"
    # The second page failed to hydrate, so its search card is kept.
    assert second["title"] == (
        "Liscia is a Russian Schoolgirl who Loves Anal Sex")
    assert "tags" not in second
    assert all("/videos?" not in url for url in seen)
    assert any("/search?term=" in url for url in seen)


def test_scene_for_title_returns_hydrated_match(monkeypatch):
    monkeypatch.setattr(
        bang, "search_scenes",
        lambda title, limit=20: [{
            "title": "Melania is a Russian Schoolgirl who Loves Anal Sex",
            "url": SCENE_URL,
            "details": "Synopsis",
        }])
    scene = bang.scene_for_title(
        "Melania is a Russian Schoolgirl who Loves Anal Sex")
    assert scene["details"] == "Synopsis"


def test_scene_fragment_fetches_url_or_searches(monkeypatch):
    monkeypatch.setattr(bang, "fetch_scene", lambda url: {"url": url})
    assert bang.stash_action(
        "sceneByQueryFragment", {"url": SCENE_URL}) == {"url": SCENE_URL}
    monkeypatch.setattr(
        bang, "scene_for_title", lambda title: {"title": title})
    result = bang.stash_action(
        "sceneByFragment", {"title": "Some Title"})
    assert result["title"] == "Some Title"


def test_parse_performer_profile():
    performer = bang.parse_performer(
        fixture("performer.html"), PERFORMER_URL)
    assert performer["name"] == "Melania"
    assert performer["url"] == PERFORMER_URL
    assert performer["image"] == "https://i.bang.com/pornstars/20205.jpg"
    assert performer["ethnicity"] == "Caucasian"
    assert performer["hair_color"] == "brown"


def test_parse_performer_list_and_search_endpoint(monkeypatch):
    performers = bang.parse_performer_list(fixture("performers.html"))
    assert performers[0] == {"name": "Melania", "url": PERFORMER_URL}
    assert performers[1]["name"] == "Melania Dark"
    seen = []

    def fake_http(url):
        seen.append(url)
        return fixture("performers.html")

    monkeypatch.setattr(bang, "http_text", fake_http)
    assert bang.search_performers("melania")[0]["name"] == "Melania"
    assert seen == ["https://www.bang.com/pornstars?term=melania"]


def test_parse_group_movie():
    group = bang.parse_group(fixture("group.html"), GROUP_URL)
    assert group["name"] == "Russian Schoolgirls Anal Lessons 2"
    assert group["synopsis"].startswith("The Evil Playgrounds Studio")
    assert group["url"] == GROUP_URL
    assert group["date"] == "2012-12-28"
    assert group["duration"] == "7128"
    assert [tag["name"] for tag in group["tags"]] == [
        "Anal", "One On One", "18+ Teen"]
    assert group["studio"]["name"] == "Evil Playgrounds"
    assert group["front_image"] == "https://i.bang.com/covers/14352/front.jpg"
    assert group["back_image"] == "https://i.bang.com/covers/14352/back.jpg"


def test_parse_gallery():
    gallery = bang.parse_gallery(fixture("gallery.html"), GALLERY_URL)
    assert gallery["title"] == (
        "Rosie Redd Earns Her Couch Privileges The Hard Way")
    assert gallery["details"] == (
        "Rosie Redd may look small and innocent, but this petite brunette "
        "likes it rough.")
    assert gallery["url"] == GALLERY_URL
    assert [tag["name"] for tag in gallery["tags"]] == ["One On One", "Red Head"]
    assert [p["name"] for p in gallery["performers"]] == [
        "Rosie Redd", "Chris Sterling"]
    assert gallery["studio"] == {"name": "YNGR"}


def test_parse_gallery_list_and_title_lookup(monkeypatch):
    galleries = bang.parse_gallery_list(fixture("galleries.html"))
    assert len(galleries) == 2
    assert galleries[1]["title"] == (
        "Rosie redd earns her couch privileges the hard way")

    def fake_http(url):
        if "/photos?" in url:
            return fixture("galleries.html")
        if url == GALLERY_URL:
            return fixture("gallery.html")
        raise bang.ScraperError("not found", status=404)

    monkeypatch.setattr(bang, "http_text", fake_http)
    gallery = bang.stash_action(
        "galleryByFragment",
        {"title": "Rosie Redd Earns Her Couch Privileges The Hard Way"})
    assert gallery["title"] == (
        "Rosie Redd Earns Her Couch Privileges The Hard Way")


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(bang, "_proxy_override", None)
    for name in bang.PROXY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BANG_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert bang._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("BANG_PROXY")
    assert bang._proxy() == "http://standard-proxy:3128"


def test_stash_result_normalizes_urls_and_tags():
    result = bang._stash_result({
        "title": "Scene",
        "url": SCENE_URL,
        "tags": [{"name": "one on one"}],
        "performers": [{"name": "Melania", "url": PERFORMER_URL}],
    })
    assert result["urls"] == [SCENE_URL]
    assert result["tags"] == [{"name": "One On One"}]
    assert result["performers"][0]["urls"] == [PERFORMER_URL]
    assert "url" not in str(result).replace("urls", "")


def test_stash_errors_emit_empty_results(monkeypatch):
    import io
    import json

    def fail(url):
        raise bang.ScraperError("blocked")

    monkeypatch.setattr(bang, "http_text", fail)
    monkeypatch.setattr(bang, "search_scenes", lambda *a, **k: fail("x"))
    for action, payload, expected in (
            ("sceneByName", {"name": "x"}, []),
            ("sceneByURL", {"url": SCENE_URL}, {})):
        monkeypatch.setattr(
            bang.sys, "stdin",
            io.StringIO(json.dumps(payload)))
        output = io.StringIO()
        monkeypatch.setattr(bang.sys, "stdout", output)
        assert bang.main(["--stash", action]) == 0
        assert json.loads(output.getvalue()) == expected

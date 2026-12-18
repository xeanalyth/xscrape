import datetime as dt
import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "2beeg_scraper.py"
SPEC = importlib.util.spec_from_file_location("twobeeg_scraper", SCRAPER)
twobeeg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(twobeeg)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://2beeg.me/video/260864/"
    "my-dirty-hobby-dirtytina-extremste-schwanzsucht.html"
)
MOBI_URL = (
    "https://2beeg.mobi/video/260864/"
    "my-dirty-hobby-dirtytina-extremste-schwanzsucht.html"
)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_manifest_and_urls():
    manifest = (PACKAGE / "manifest").read_text(encoding="utf-8")
    assert re.search(r"^id: 2beeg$", manifest, re.M)
    assert "2beeg.yml" in manifest
    assert "2beeg_scraper.py" in manifest
    assert twobeeg.scene_url_from(SCENE_URL) == SCENE_URL
    assert twobeeg.scene_url_from(MOBI_URL) == SCENE_URL


def test_parse_scene():
    scene = twobeeg.parse_scene(
        fixture("scene.html"), SCENE_URL, today=dt.date(2026, 12, 19))

    assert scene["title"] == (
        "My Dirty Hobby DirtyTina Extremste Schwanzsucht")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2016-12-21"
    assert scene["duration"] == 367
    assert scene["code"] == "260864"
    assert scene["image"] == (
        "https://cdn.2beeg.me/pcz/7c/8a/ce/"
        "7c8acecb8abdde49f9307d2ce0b44f96.jpg")
    assert [tag["name"] for tag in scene["tags"]] == [
        "Tattoo", "Threesome", "Group Sex"]
    assert "details" not in scene


def test_parse_search_list():
    scenes = twobeeg.parse_scene_list(fixture("search.html"), limit=10)

    assert [scene["title"] for scene in scenes] == [
        "Dare Dorm Teen Amateurs",
        "Now casting Desperate Amateurs full figure Squirting Devine great "
        "tits first time chubby mom wife need money",
    ]
    assert scenes[0]["url"] == (
        "https://2beeg.me/video/15785/dare-dorm-teen-amateurs.html")
    assert scenes[0]["duration"] == 369
    assert scenes[0]["image"].endswith(
        "/pcz/37/ac/b9/37acb94e140ea33c184d0b41351bf38f.jpg")


def test_stash_scene_by_url_normalises_tags(monkeypatch):
    monkeypatch.setattr(
        twobeeg, "http_text", lambda url, proxy=None: fixture("scene.html"))
    result = twobeeg._stash_result(
        twobeeg.stash_action("sceneByURL", {"url": SCENE_URL}))
    assert result["urls"] == [SCENE_URL]
    assert result["code"] == "260864"
    assert [tag["name"] for tag in result["tags"]] == [
        "Tattoo", "Threesome", "Group Sex"]


def test_scene_by_fragment_uses_tag_search(monkeypatch):
    scene_html = fixture("scene.html")
    search_html = fixture("search.html")

    def fake_http(url, proxy=None):
        if "/tube/" in url:
            return search_html
        return scene_html

    monkeypatch.setattr(twobeeg, "http_text", fake_http)
    requested = []

    def fake_fetch_scene(url):
        requested.append(url)
        return {"title": "Dare Dorm Teen Amateurs", "code": "15785",
                "url": twobeeg.scene_url_from(url)}

    monkeypatch.setattr(twobeeg, "fetch_scene", fake_fetch_scene)
    scene = twobeeg.stash_action("sceneByFragment", {
        "files": [{"path": "/media/Dare Dorm Teen Amateurs.mp4"}],
    })

    assert scene["code"] == "15785"
    assert scene["title"] == "Dare Dorm Teen Amateurs"
    assert requested == [
        "https://2beeg.me/video/15785/dare-dorm-teen-amateurs.html"]


def test_clean_title():
    assert twobeeg.clean_title(
        "Dare.Dorm.Teen.Amateurs [2beeg.me] 720p.mp4") == (
            "Dare Dorm Teen Amateurs")

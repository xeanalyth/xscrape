import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "hgf_network_scraper", ROOT / "hgf_network_scraper.py")
hgf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hgf)

MODEL = {
    "profileName": "Adrian Monroe",
    "squareAvatar": "https://cdn.example/adrian.webp",
    "aboutMe": "A model bio.",
    "physic": {
        "heightData": {"feet": 6, "inches": 0},
        "weight": 180,
        "sexString": "male",
    },
    "location": "Texas, USA",
}


def test_performer_from_model():
    performer = hgf._performer_from_model(
        MODEL, "https://www.biguysfuck.com/model/adrian-monroe")
    assert performer["name"] == "Adrian Monroe"
    assert performer["height"] == "183"
    assert performer["weight"] == "82"
    assert performer["country"] == "US"


def test_search_performers(monkeypatch):
    monkeypatch.setattr(hgf, "http_json", lambda url, site: {
        "videos": {"data": [{
            "name": "Adrian Monroe",
            "slug": "adrian-monroe",
            "avatar": "https://cdn.example/adrian.webp",
        }]}
    })
    assert hgf.search_performers("Adrian", "biguysfuck") == [{
        "name": "Adrian Monroe",
        "url": "https://www.biguysfuck.com/model/adrian-monroe",
        "image": "https://cdn.example/adrian.webp",
    }]


def test_fetch_performer_site_from_url(monkeypatch):
    page = (
        '<script id="__NEXT_DATA__" type="application/json">'
        + json.dumps({"props": {"pageProps": {"dehydratedState": {
            "queries": [{"state": {"data": MODEL}}]}}}})
        + "</script>")
    seen = {}

    def fake_text(url, site, accept="application/json"):
        seen["url"] = url
        seen["site"] = site
        return page

    monkeypatch.setattr(hgf, "http_text", fake_text)
    performer = hgf.fetch_performer(
        "https://www.sugardaddyporn.com/model/adrian-monroe", "biguysfuck")
    assert performer["name"] == "Adrian Monroe"
    assert seen["site"] == "sugardaddyporn"


def test_performer_from_fragment_uses_name(monkeypatch):
    monkeypatch.setattr(hgf, "search_performers", lambda name, site, limit=1: [{
        "name": "Adrian Monroe",
        "url": "https://www.biguysfuck.com/model/adrian-monroe",
    }])
    monkeypatch.setattr(hgf, "fetch_performer",
                        lambda url, site: {"name": "Adrian Monroe"})
    assert hgf.performer_from_fragment(
        {"name": "Adrian Monroe"}, "biguysfuck")["name"] == "Adrian Monroe"


SCENE = {
    "id": 1234,
    "title": "  A <em>Scene</em> &amp; More  ",
    "slug": "a-scene-and-more",
    "duration": "12:34",
    "dateRelease": "2024-05-06",
    "description": "<p>Line one<br>line two</p>",
    "mainPhoto": "https://cdn.example/main.jpg",
    "models": [
        {"name": "Alex Doe", "slug": "alex-doe"},
        {"name": "Alex Doe", "slug": "alex-doe"},
        {"name": "Sam Roe", "slug": "sam-roe"},
    ],
}


def test_scene_from_video():
    scene = hgf._scene_from_video(
        SCENE, "biguysfuck", [{"name": "bi"}, {"name": "Bi"}, {"name": "outdoor"}])
    assert scene["title"] == "A Scene & More"
    assert scene["code"] == "1234"
    assert scene["date"] == "2024-05-06"
    assert scene["details"] == "Line one line two"
    assert scene["duration"] == 754
    assert scene["url"] == (
        "https://www.biguysfuck.com/video/a-scene-and-more")
    assert scene["studio"] == {"name": "Bi Guys Fuck"}
    assert [tag["name"] for tag in scene["tags"]] == ["Bi", "Outdoor"]
    assert scene["performers"] == [
        {"name": "Alex Doe"}, {"name": "Sam Roe"}]


def test_search_scenes_omits_dates(monkeypatch):
    monkeypatch.setattr(hgf, "http_json", lambda url, site: {
        "videos": {"data": [{
            "title": "A Scene",
            "slug": "a-scene",
            "mainPhoto": "https://cdn.example/main.jpg",
            "dateRelease": "2024-05-06",
        }]}
    })
    results = hgf.search_scenes("A Scene", "biguysfuck")
    assert results == [{
        "title": "A Scene",
        "url": "https://www.biguysfuck.com/video/a-scene",
        "image": "https://cdn.example/main.jpg",
    }]


def test_scene_from_fragment_fetches_search_hit(monkeypatch):
    monkeypatch.setattr(hgf, "search_scenes", lambda title, site, limit=1: [{
        "title": "A Scene",
        "url": "https://www.biguysfuck.com/video/a-scene",
    }])
    monkeypatch.setattr(hgf, "fetch_scene",
                        lambda url, site: {"title": "A Scene"})
    assert hgf.scene_from_fragment(
        {"title": "A Scene.mp4"}, "biguysfuck")["title"] == "A Scene"


def test_index_cli_resolves_the_selected_package():
    assert hgf._selected_site(["--site", "sugardaddyporn", "--index"]) == (
        "sugardaddyporn")
    assert hgf._selected_site(["--site=biguysfuck", "--index"]) == (
        "biguysfuck")
    package = hgf._package_dir_for_site("biguysfuck")
    assert package is not None and package.name == "biguysfuck"
    assert (package / "manifest").is_file()



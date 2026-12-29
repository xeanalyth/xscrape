import importlib.util
import json
from pathlib import Path

import pytest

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


@pytest.mark.parametrize("site,site_id,host,studio", [
    ("hotguysfuck", "2", "www.hotguysfuck.com", "Hot Guys Fuck"),
    ("gayhoopla", "1", "www.gayhoopla.com", "Gay Hoopla"),
    ("sugardaddyporn", "4", "www.sugardaddyporn.com", "Sugar Daddy Porn"),
    ("biguysfuck", "5", "www.biguysfuck.com", "Bi Guys Fuck"),
    ("hotguyshouse", "9", "www.hotguyshouse.com", "Hot Guys House"),
])
def test_blurred_media_brand_metadata(site, site_id, host, studio):
    assert hgf.SITES[site] == (f"https://{host}", site_id)
    assert hgf.STUDIO_NAMES[site] == studio
    assert hgf._site_for_url(f"https://{host}/video/a-scene", "biguysfuck") == site
    assert hgf._site_for_url(
        f"https://{host.removeprefix('www.')}/model/a-model",
        "biguysfuck") == site
    assert hgf._headers(site)["SITE"] == site_id


@pytest.mark.parametrize("site", [
    "hotguysfuck", "gayhoopla", "sugardaddyporn", "biguysfuck",
    "hotguyshouse",
])
def test_scene_from_video_uses_brand_site_and_studio(site):
    scene = hgf._scene_from_video(SCENE, site, [])
    host = hgf.SITES[site][0]
    assert scene["url"] == f"{host}/video/a-scene-and-more"
    assert scene["studio"] == {"name": hgf.STUDIO_NAMES[site]}


@pytest.mark.parametrize("name,expected", [
    ("GayHoopla - A Scene", "A Scene"),
    ("Hot Guys House - A Scene", "A Scene"),
    ("HotGuysHouse - A Scene", "A Scene"),
])
def test_clean_title_strips_blurred_media_brand_names(name, expected):
    assert hgf.clean_title(name) == expected


def test_fetch_scene_selects_site_from_new_brand_url(monkeypatch):
    seen = {}

    def fake_json(url, site):
        seen["url"] = url
        seen["site"] = site
        return {"video": SCENE, "tags": []}

    monkeypatch.setattr(hgf, "http_json", fake_json)
    scene = hgf.fetch_scene(
        "https://www.hotguyshouse.com/video/a-scene-and-more",
        "biguysfuck")
    assert seen["site"] == "hotguyshouse"
    assert seen["url"] == (
        "https://api.hotguysfuck.com/api/video?slug=a-scene-and-more")
    assert scene["studio"] == {"name": "Hot Guys House"}



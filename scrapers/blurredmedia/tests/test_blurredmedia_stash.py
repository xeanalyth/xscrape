import hashlib
import importlib.util
import io
import json
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "blurredmedia_scraper", ROOT / "blurredmedia_scraper.py")
bm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bm)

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

MODEL_PAGE = (
    '<script id="__NEXT_DATA__" type="application/json">'
    + json.dumps({"props": {"pageProps": {"dehydratedState": {
        "queries": [{"state": {"data": MODEL}}]}}}})
    + "</script>"
)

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

BRANDS = [
    ("hotguysfuck", "2", "www.hotguysfuck.com", "Hot Guys Fuck"),
    ("gayhoopla", "1", "www.gayhoopla.com", "Gay Hoopla"),
    ("sugardaddyporn", "4", "www.sugardaddyporn.com", "Sugar Daddy Porn"),
    ("biguysfuck", "5", "www.biguysfuck.com", "Bi Guys Fuck"),
    ("hotguyshouse", "9", "www.hotguyshouse.com", "Hot Guys House"),
]


def load_definition():
    return yaml.safe_load((ROOT / "blurredmedia.yml").read_text(encoding="utf-8"))


def test_all_actions_are_scripts_and_cover_all_brands():
    definition = load_definition()
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment",
                   "sceneByFragment", "performerByURL", "performerByName",
                   "performerByFragment"):
        assert action in definition
    text = (ROOT / "blurredmedia.yml").read_text(encoding="utf-8")
    assert "scrapeJson" not in text
    assert "jsonScrapers" not in text
    assert "blurredmedia_scraper.py" in text
    assert "action: script" in text
    scene_urls = definition["sceneByURL"][0]["url"]
    performer_urls = definition["performerByURL"][0]["url"]
    for brand in ("hotguysfuck", "gayhoopla", "sugardaddyporn",
                  "biguysfuck", "hotguyshouse"):
        assert f"{brand}.com/video/" in scene_urls
        assert f"{brand}.com/model/" in performer_urls


def test_manifest_metadata_and_no_ytdlp_extractor():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "id: blurredmedia" in manifest
    assert 'name: "Blurred Media (XS)"' in manifest
    assert "  category: network" in manifest
    assert "  preferred_phase: 2" in manifest
    for word in ("BlurredMedia", "Blurred Media", "HotGuysFuck",
                 "Hot Guys Fuck", "GayHoopla", "Gay Hoopla",
                 "SugarDaddyPorn", "Sugar Daddy Porn", "BiGuysFuck",
                 "Bi Guys Fuck", "HotGuysHouse", "Hot Guys House"):
        assert f"  - {word}" in manifest
    assert not (ROOT / "yt_dlp_plugins").exists()


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_network_index_urls_cover_all_brands():
    assert set(bm.INDEX_URLS) == set(bm.SITES)
    assert bm.INDEX_URLS["hotguyshouse"].endswith("/videos")
    assert bm._site_option(["--site", "gayhoopla", "--index"]) == "gayhoopla"
    assert bm._site_option(["--index", "--site=gayhoopla"]) == "gayhoopla"
    rewritten = bm._index_arguments(["--site", "gayhoopla", "--index"])
    assert rewritten[-2:] == ["--index", "https://www.gayhoopla.com/"]
    assert bm._index_arguments(["--index", "https://example.test/"]) == [
        "--index", "https://example.test/"]


@pytest.mark.parametrize("site,site_id,host,studio", BRANDS)
def test_blurred_media_brand_metadata(site, site_id, host, studio):
    assert bm.SITES[site] == (f"https://{host}", site_id)
    assert bm.STUDIO_NAMES[site] == studio
    assert bm._site_for_url(
        f"https://{host}/video/a-scene", "hotguysfuck") == site
    assert bm._site_for_url(
        f"https://{host.removeprefix('www.')}/model/a-model",
        "hotguysfuck") == site
    assert bm._headers(site)["SITE"] == site_id


def test_performer_from_model():
    performer = bm._performer_from_model(
        MODEL, "https://www.biguysfuck.com/model/adrian-monroe")
    assert performer["name"] == "Adrian Monroe"
    assert performer["height"] == "183"
    assert performer["weight"] == "82"
    assert performer["country"] == "US"


def test_search_performers_single_site(monkeypatch):
    seen = {}

    def fake_json(url, site):
        seen["site"] = site
        return {
            "videos": {"data": [{
                "name": "Adrian Monroe",
                "slug": "adrian-monroe",
                "avatar": "https://cdn.example/adrian.webp",
            }]}
        }

    monkeypatch.setattr(bm, "http_json", fake_json)
    assert bm.search_performers("Adrian", site="biguysfuck") == [{
        "name": "Adrian Monroe",
        "url": "https://www.biguysfuck.com/model/adrian-monroe",
        "image": "https://cdn.example/adrian.webp",
    }]
    assert seen["site"] == "biguysfuck"


def test_search_performers_network_interleaves_brands(monkeypatch):
    calls = []

    def fake_json(url, site):
        calls.append(site)
        if site == "gayhoopla":
            return {"videos": {"data": [{
                "name": "Adrian Monroe",
                "slug": "adrian-monroe",
            }]}}
        if site == "biguysfuck":
            return {"videos": {"data": [{
                "name": "Adrian Monroe",
                "slug": "adrian-monroe",
            }]}}
        return {"videos": {"data": []}}

    monkeypatch.setattr(bm, "http_json", fake_json)
    results = bm.search_performers("Adrian")
    assert calls == list(bm.SITES)
    assert [item["url"] for item in results] == [
        "https://www.gayhoopla.com/model/adrian-monroe",
        "https://www.biguysfuck.com/model/adrian-monroe",
    ]


def test_fetch_performer_site_from_url(monkeypatch):
    seen = {}

    def fake_text(url, site, accept="application/json"):
        seen["url"] = url
        seen["site"] = site
        return MODEL_PAGE

    monkeypatch.setattr(bm, "http_text", fake_text)
    performer = bm.fetch_performer(
        "https://www.sugardaddyporn.com/model/adrian-monroe",
        "biguysfuck")
    assert performer["name"] == "Adrian Monroe"
    assert seen["site"] == "sugardaddyporn"
    assert seen["url"] == (
        "https://www.sugardaddyporn.com/model/adrian-monroe")


def test_performer_from_fragment_uses_name(monkeypatch):
    monkeypatch.setattr(bm, "search_performers",
                        lambda name, site=None, limit=20: [{
        "name": "Adrian Monroe",
        "url": "https://www.biguysfuck.com/model/adrian-monroe",
    }])
    monkeypatch.setattr(bm, "fetch_performer",
                        lambda url, site="hotguysfuck": {
                            "name": "Adrian Monroe"})
    assert bm.performer_from_fragment(
        {"name": "Adrian Monroe"})["name"] == "Adrian Monroe"


def test_scene_from_video():
    scene = bm._scene_from_video(
        SCENE, "biguysfuck",
        [{"name": "bi"}, {"name": "Bi"}, {"name": "outdoor"}])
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


@pytest.mark.parametrize("site", [brand[0] for brand in BRANDS])
def test_scene_from_video_uses_brand_site_and_studio(site):
    scene = bm._scene_from_video(SCENE, site, [])
    host = bm.SITES[site][0]
    assert scene["url"] == f"{host}/video/a-scene-and-more"
    assert scene["studio"] == {"name": bm.STUDIO_NAMES[site]}


def test_search_scenes_omits_dates(monkeypatch):
    monkeypatch.setattr(bm, "http_json", lambda url, site: {
        "videos": {"data": [{
            "title": "A Scene",
            "slug": "a-scene",
            "mainPhoto": "https://cdn.example/main.jpg",
            "dateRelease": "2024-05-06",
        }]}
    })
    results = bm.search_scenes("A Scene", site="biguysfuck")
    assert results == [{
        "title": "A Scene",
        "url": "https://www.biguysfuck.com/video/a-scene",
        "image": "https://cdn.example/main.jpg",
    }]


def test_search_scenes_network_interleaves_brands(monkeypatch):
    def fake_json(url, site):
        if site == "hotguysfuck":
            return {"videos": {"data": [{
                "title": "A Scene", "slug": "a-scene"}]}}
        if site == "hotguyshouse":
            return {"videos": {"data": [{
                "title": "House Scene", "slug": "house-scene"}]}}
        return {"videos": {"data": []}}

    monkeypatch.setattr(bm, "http_json", fake_json)
    results = bm.search_scenes("Scene")
    assert [item["title"] for item in results] == [
        "A Scene", "House Scene"]


@pytest.mark.parametrize("name,expected", [
    ("GayHoopla - A Scene", "A Scene"),
    ("Hot Guys House - A Scene", "A Scene"),
    ("HotGuysHouse - A Scene", "A Scene"),
    ("BiGuysFuck.com - A Scene", "A Scene"),
])
def test_clean_title_strips_blurred_media_brand_names(name, expected):
    assert bm.clean_title(name) == expected


def test_scene_from_fragment_fetches_search_hit(monkeypatch):
    monkeypatch.setattr(bm, "search_scenes",
                        lambda query, site=None, limit=20: [{
        "title": "A Scene",
        "url": "https://www.gayhoopla.com/video/a-scene",
    }])
    monkeypatch.setattr(bm, "fetch_scene",
                        lambda url, site="hotguysfuck": {"title": "A Scene"})
    assert bm.scene_from_fragment(
        {"title": "GayHoopla - A Scene.mp4"})["title"] == "A Scene"


def test_scene_from_fragment_prefers_title_match_and_brand_hint(monkeypatch):
    seen = {}

    def fake_search(query, site=None, limit=20):
        seen["site"] = site
        return [
            {"title": "Unrelated scene", "url": (
                "https://www.hotguyshouse.com/video/unrelated-scene")},
            {"title": "A Scene", "url": (
                "https://www.hotguyshouse.com/video/a-scene")},
        ]

    def fake_fetch(url, site="hotguysfuck"):
        return {"title": "A Scene", "url": url}

    monkeypatch.setattr(bm, "search_scenes", fake_search)
    monkeypatch.setattr(bm, "fetch_scene", fake_fetch)
    scene = bm.scene_from_fragment(
        {"title": "HotGuysHouse - A Scene.mp4"})
    assert seen["site"] == "hotguyshouse"
    assert scene["title"] == "A Scene"
    assert scene["url"].endswith("/video/a-scene")


def test_fetch_scene_selects_site_from_new_brand_url(monkeypatch):
    seen = {}

    def fake_json(url, site):
        seen["url"] = url
        seen["site"] = site
        return {"video": SCENE, "tags": []}

    monkeypatch.setattr(bm, "http_json", fake_json)
    scene = bm.fetch_scene(
        "https://www.hotguyshouse.com/video/a-scene-and-more")
    assert seen["site"] == "hotguyshouse"
    assert seen["url"] == (
        "https://api.hotguysfuck.com/api/video?slug=a-scene-and-more")
    assert scene["studio"] == {"name": "Hot Guys House"}


def test_stash_protocol_error_returns_empty(monkeypatch, capsys):
    def fail(url, site="hotguysfuck"):
        raise bm.ScraperError("no api")

    monkeypatch.setattr(bm, "fetch_scene", fail)
    monkeypatch.setattr(
        sys, "stdin",
        io.StringIO(json.dumps({"url": (
            "https://www.hotguysfuck.com/video/a-scene-and-more")})))
    assert bm.main(["--stash", "sceneByURL"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {}
    assert "no api" in captured.err


def test_stash_result_uses_urls_and_normalises_tags():
    result = bm._stash_result({
        "title": "A Scene",
        "url": "https://www.biguysfuck.com/video/a-scene",
        "studio": {"url": "https://www.biguysfuck.com/", "name": "Bi Guys Fuck"},
        "tags": [{"name": "bi"}, {"name": "Bi"}, {"name": "outdoor"}],
    })
    assert result["urls"] == [
        "https://www.biguysfuck.com/video/a-scene"]
    assert result["studio"]["urls"] == ["https://www.biguysfuck.com/"]
    assert [tag["name"] for tag in result["tags"]] == ["Bi", "Outdoor"]
    assert "url" not in str(result).replace("urls", "")

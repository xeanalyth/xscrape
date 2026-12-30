import copy
import hashlib
import importlib.util
import io
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://sweet-pornstars.com/vanessa-vega/"
    "vanessa-vega-kink-bound-gang-bangs-67528/"
)
PERFORMER_URL = "https://sweet-pornstars.com/vanessa-vega/"
ACTOR_URL = "https://sweet-pornstars.com/actors/donny-sins/"

SPEC = importlib.util.spec_from_file_location(
    "sweet_pornstars_scraper", ROOT / "sweet-pornstars_scraper.py")
sp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sp)

ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "galleryByURL",
    "galleryByFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
)


def fixture_json(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert re.search(r"^id: sweet-pornstars$", manifest, re.M)
    assert 'name: "Sweet Pornstars (XS)"' in manifest
    assert "  category: aggregator" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  trigger_words:" in manifest
    assert "  - Sweet Pornstars" in manifest
    assert "  - SweetPornstars" in manifest


def test_yaml_declares_expected_stash_actions():
    text = (ROOT / "sweet-pornstars.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert f"{action}:" in text
        assert f"- {action}" in text
    assert "--stash" in text
    assert "search_images_scraper.py" not in text


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()


def test_scene_urls():
    assert sp.is_scene_url(SCENE_URL)
    assert sp.is_scene_url(
        "https://www.sweet-pornstars.com/vanessa-vega/some-scene")
    assert sp.is_scene_url(
        "https://sweet-pornstars.com/vanessa-vega/SOME-SCENE/")
    for url in (
        PERFORMER_URL,
        ACTOR_URL,
        "https://sweet-pornstars.com/scenes/",
        "https://sweet-pornstars.com/pornstars/",
        "https://sweet-pornstars.com/vanessa-vega/vanessa-vega/cat/anal/",
        "https://example.com/vanessa-vega/some-scene/",
    ):
        assert not sp.is_scene_url(url), url


def test_performer_urls():
    assert sp.is_performer_url(PERFORMER_URL)
    assert sp.performer_url_parts(PERFORMER_URL) == ("model", "vanessa-vega")
    assert sp.is_performer_url(ACTOR_URL)
    assert sp.performer_url_parts(ACTOR_URL) == ("actor", "donny-sins")
    for url in (
        SCENE_URL,
        "https://sweet-pornstars.com/scenes/",
        "https://sweet-pornstars.com/pornstars/",
        "https://sweet-pornstars.com/actors/",
        "https://example.com/vanessa-vega/",
    ):
        assert not sp.is_performer_url(url), url


def test_parse_scene():
    scene = sp.parse_scene(fixture_json("scene.json"), SCENE_URL)
    assert scene["title"] == (
        "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP")
    assert scene["code"] == "147247"
    assert scene["urls"] == [SCENE_URL]
    assert scene["date"] == "2020-02-18"
    assert scene["image"] == (
        "https://sweet-pornstars.com/assets/images/resources/67528/14.jpg")
    assert scene["studio"] == {
        "name": "KINK",
        "urls": ["https://sweet-pornstars.com/porn-sites/kink/"],
    }
    assert scene["performers"][0] == {
        "name": "Vanessa Vega",
        "urls": [PERFORMER_URL],
    }
    assert {"name": "Donny Sins", "urls": [ACTOR_URL]} in scene["performers"]
    assert len(scene["performers"]) == 6
    assert [tag["name"] for tag in scene["tags"]] == [
        "Anal", "Double Penetration", "Group", "Hardcore", "Blowjob", "BDSM",
    ]
    assert "details" not in scene


def test_parse_scene_prefers_longtitle_details_and_subsite_studio():
    payload = copy.deepcopy(fixture_json("scene.json"))
    payload["longtitle"] = "Long Scene Title"
    payload["scene_title"] = "Original Shoot Name"
    payload["studio_subsite"] = {
        "id": 3048,
        "site_name": "Bound Gang Bangs",
        "slug": "bound-gang-bangs",
        "has_own_page": True,
    }
    scene = sp.parse_scene(payload, SCENE_URL)
    assert scene["title"] == "Long Scene Title"
    assert scene["details"] == "Original title: Original Shoot Name"
    assert scene["studio"] == {
        "name": "Bound Gang Bangs",
        "urls": [
            "https://sweet-pornstars.com/porn-sites/kink/"
            "bound-gang-bangs/",
        ],
    }


def test_parse_gallery_omits_scene_image():
    gallery = sp.parse_gallery(fixture_json("scene.json"), SCENE_URL)
    assert gallery["title"] == (
        "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP")
    assert gallery["urls"] == [SCENE_URL]
    assert gallery["studio"]["name"] == "KINK"
    assert gallery["performers"][0]["name"] == "Vanessa Vega"
    assert "image" not in gallery


def test_parse_search_scene_exposes_thumbnail():
    item = fixture_json("search_scenes.json")[0]
    result = sp.parse_search_scene(item)
    assert result["title"] == (
        "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP")
    assert result["urls"] == [SCENE_URL]
    assert result["image"] == (
        "https://sweet-pornstars.com/assets/images/cache/35/54/"
        "3554ed68edbd8464cadbdd9bed315cce.jpg")
    assert result["studio"]["name"] == "KINK"
    assert result["performers"] == [{
        "name": "Vanessa Vega",
        "urls": [PERFORMER_URL],
    }]


def test_search_scenes_uses_api_and_keeps_thumbnails(monkeypatch):
    requested = []

    def fake_api(path):
        requested.append(path)
        return fixture_json("search_scenes.json")

    monkeypatch.setattr(sp, "_api_json", fake_api)
    results = sp.search_scenes(
        "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP.mp4")
    assert requested == [
        "/api/search/scenes/?q=Vanessa+Vega+-+Bound+Gang+Bangs+-+Kink+-+"
        "Anal+%26+DP",
    ]
    assert len(results) == 1
    assert results[0]["image"].startswith(
        "https://sweet-pornstars.com/assets/images/cache/")


def test_stash_scene_by_name_returns_thumbnail(monkeypatch):
    monkeypatch.setattr(
        sp, "_api_json", lambda path: fixture_json("search_scenes.json"))
    results = sp.run_action(
        "sceneByName",
        {"name": "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP"})
    assert results[0]["image"] == (
        "https://sweet-pornstars.com/assets/images/cache/35/54/"
        "3554ed68edbd8464cadbdd9bed315cce.jpg")


def test_fetch_scene_embeds_image(monkeypatch):
    monkeypatch.setattr(
        sp, "_api_json", lambda path: fixture_json("scene.json"))
    monkeypatch.setattr(
        sp, "_embed_image", lambda url, referer=None: "data:image/jpeg;base64,AAAA")
    scene = sp.fetch_scene(SCENE_URL)
    assert scene["image"] == "data:image/jpeg;base64,AAAA"
    assert scene["title"] == (
        "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP")


def test_fetch_scene_miss_returns_empty(monkeypatch):
    def fail(path):
        raise sp.WebError("HTTP 404", status=404)

    monkeypatch.setattr(sp, "_api_json", fail)
    assert sp.fetch_scene(SCENE_URL) == {}
    assert sp.fetch_scene(PERFORMER_URL) == {}


def test_scene_by_fragment_fetches_best_title_match(monkeypatch):
    def fake_api(path):
        if path.startswith("/api/search/scenes/"):
            return fixture_json("search_scenes.json")
        return fixture_json("scene.json")

    monkeypatch.setattr(sp, "_api_json", fake_api)
    monkeypatch.setattr(
        sp, "_embed_image", lambda url, referer=None: "data:image/jpeg;base64,AAAA")
    scene = sp.run_action("sceneByFragment", {
        "title": "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP",
        "files": [],
    })
    assert scene["title"] == (
        "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP")
    assert scene["code"] == "147247"


def test_parse_performer_model():
    performer = sp.parse_performer(
        fixture_json("model.json"), PERFORMER_URL)
    assert performer["name"] == "Vanessa Vega"
    assert performer["gender"] == "Female"
    assert performer["remote_site_id"] == "24374"
    assert performer["urls"] == [
        PERFORMER_URL, "https://twitter.com/Vanessavegax",
    ]
    assert performer["country"] == "United States"
    assert performer["ethnicity"] == "Latin"
    assert performer["images"] == [
        "https://sweet-pornstars.com/assets/images/imgpornstars/"
        "vanessa-vega.jpg",
    ]
    assert "aliases" not in performer


def test_parse_performer_actor():
    performer = sp.parse_performer(fixture_json("actor.json"), ACTOR_URL)
    assert performer["name"] == "Donny Sins"
    assert performer["gender"] == "Male"
    assert performer["urls"] == [
        ACTOR_URL, "https://twitter.com/DonnySinsxx",
    ]
    assert "images" not in performer
    assert "country" not in performer


def test_fetch_performer_embeds_image(monkeypatch):
    monkeypatch.setattr(
        sp, "_api_json", lambda path: fixture_json("model.json"))
    monkeypatch.setattr(
        sp, "_embed_image", lambda url, referer=None: "data:image/jpeg;base64,AAAA")
    performer = sp.fetch_performer(PERFORMER_URL)
    assert performer["images"] == ["data:image/jpeg;base64,AAAA"]
    assert performer["name"] == "Vanessa Vega"


def test_search_performers_combines_models_and_actors(monkeypatch):
    def fake_api(path):
        if path.startswith("/api/search/models/"):
            if "q=donny" in path:
                return []
            return fixture_json("search_models.json")
        if path.startswith("/api/filter/actors/"):
            if "q=donny" in path:
                return {"results": [fixture_json("actor.json")]}
            return {"results": []}
        raise AssertionError(path)

    monkeypatch.setattr(sp, "_api_json", fake_api)
    results = sp.search_performers("vanessa")
    assert results[0]["name"] == "Vanessa"
    assert results[0]["gender"] == "Female"
    assert results[0]["images"] == [
        "https://sweet-pornstars.com/assets/images/imgpornstars/"
        "vanessa-ecg.jpg",
    ]
    results = sp.search_performers("donny")
    assert results[0]["name"] == "Donny Sins"
    assert results[0]["urls"][0] == ACTOR_URL


def test_performer_by_name_fetches_profile(monkeypatch):
    def fake_api(path):
        if path.startswith("/api/search/models/"):
            return [fixture_json("model.json")]
        if path.startswith("/api/filter/actors/"):
            return {"results": []}
        if path.startswith("/api/model/"):
            return fixture_json("model.json")
        raise AssertionError(path)

    monkeypatch.setattr(sp, "_api_json", fake_api)
    monkeypatch.setattr(sp, "_embed_image", lambda url, referer=None: None)
    performer = sp.run_action("performerByName", {"name": "Vanessa Vega"})
    assert performer[0]["name"] == "Vanessa Vega"
    assert performer[0]["urls"][0] == PERFORMER_URL
    performer = sp.run_action("performerByFragment", {"name": "Vanessa Vega"})
    assert performer["name"] == "Vanessa Vega"
    assert performer["country"] == "United States"


def test_gallery_actions_use_scene_api(monkeypatch):
    monkeypatch.setattr(
        sp, "_api_json", lambda path: fixture_json("scene.json"))
    gallery = sp.run_action("galleryByURL", {"url": SCENE_URL})
    assert gallery["title"] == (
        "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP")
    assert "image" not in gallery
    gallery = sp.run_action(
        "galleryByFragment", {"title": "No Such Scene"})
    assert gallery == {}


def test_index_entries(monkeypatch):
    def fake_api(path):
        if path.startswith("/api/filter/scenes/"):
            return fixture_json("latest_scenes.json")
        if path.startswith("/api/filter/models/"):
            return {"results": [fixture_json("model.json")]}
        raise AssertionError(path)

    monkeypatch.setattr(sp, "_api_json", fake_api)
    scenes = sp._index_entries("", 20, 2, "scene")
    assert len(scenes) == 2
    assert scenes[0]["url"].startswith("https://sweet-pornstars.com/")
    assert scenes[0]["title"]
    performers = sp._index_entries("", 20, 1, "performer")
    assert performers == [{
        "url": PERFORMER_URL,
        "title": "Vanessa Vega",
    }]


def test_clean_title():
    assert sp.clean_title(
        "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP - "
        "Sweet-Pornstars.com - 1080p.mp4") == (
        "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP")


def test_stash_cli_reads_json_and_writes_fragment(monkeypatch):
    monkeypatch.setattr(
        sp, "_api_json", lambda path: fixture_json("scene.json"))
    monkeypatch.setattr(
        sp, "_embed_image", lambda url, referer=None: "data:image/jpeg;base64,AAAA")
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"url": SCENE_URL})))
    output = io.StringIO()
    monkeypatch.setattr("sys.stdout", output)
    assert sp.main(["--stash", "sceneByURL"]) == 0
    data = json.loads(output.getvalue())
    assert data["title"] == (
        "Vanessa Vega - Bound Gang Bangs - Kink - Anal & DP")
    assert data["image"] == "data:image/jpeg;base64,AAAA"

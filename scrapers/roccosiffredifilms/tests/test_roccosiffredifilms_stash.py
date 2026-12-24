import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "roccosiffredifilms_scraper.py"
SPEC = importlib.util.spec_from_file_location(
    "roccosiffredifilms_scraper", SCRAPER)
rsf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rsf)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://www.roccosiffredifilms.com/watch/292641"
ACTOR_URL = "https://www.roccosiffredifilms.com/actor/Kelly-Stafford"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = rsf.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"] == "Rocco and Kelly's Budapest Adventure"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-11-11"
    assert scene["duration"] == 2616
    assert scene["code"] == "292641"
    assert scene["director"] == "Rocco Siffredi"
    assert scene["image"].endswith("165741_01/previews/2/123/top_1_1920x1080/165741_01_01.jpg")
    assert scene["details"].startswith("Intense hardcore adult content")
    assert scene["studio"] == {
        "name": "Rocco Siffredi",
        "url": "https://www.roccosiffredifilms.com/",
    }
    assert [p["name"] for p in scene["performers"]] == [
        "Rocco Siffredi", "Kelly Stafford", "Victoria Nova", "Alleggra"]
    assert scene["performers"][1]["url"] == ACTOR_URL
    assert scene["performers"][1]["gender"] == "Female"
    assert {"name": "Anal"} in scene["tags"]
    assert {"name": "Blonde"} in scene["tags"]


def test_parse_performer():
    performer = rsf.parse_performer(fixture("actor.html"), ACTOR_URL)

    assert performer["name"] == "Kelly Stafford"
    assert performer["url"] == ACTOR_URL
    assert performer["gender"] == "Female"
    assert performer["image"].endswith("6881/6881_500x750.jpg")
    assert performer["details"].startswith("Meet Kelly Stafford")


def test_parse_action_response():
    result = rsf._parse_action_response(fixture("search.rsc"))

    assert len(result["scenes"]) == 5
    assert len(result["actors"]) == 1
    assert result["actors"][0]["name"] == "Sophie"


def test_parse_scene_list():
    scenes = rsf.parse_scene_list(
        rsf._parse_action_response(fixture("search.rsc"))["scenes"])

    assert len(scenes) == 5
    assert scenes[0]["title"] == "Rocco and Kelly's Budapest Adventure"
    assert scenes[0]["url"] == (
        "https://www.roccosiffredifilms.com/watch/292646")
    assert scenes[0]["image"].endswith("165741_06/previews/2/123/top_1_1920x1080/165741_06_01.jpg")
    assert scenes[0]["performers"][1]["name"] == "Kelly Stafford"


def test_scene_url_from_localised_path():
    assert rsf._scene_url_from(
        "https://www.roccosiffredifilms.com/it/watch/292641") == SCENE_URL
    assert rsf._scene_url_from("292641") == SCENE_URL


def test_clean_title_removes_site_noise():
    assert rsf.clean_title(
        "Rocco and Kelly's Budapest Adventure - Rocco Siffredi Films.mp4"
    ) == "Rocco and Kelly's Budapest Adventure"


def test_pick_best_prefers_exact_title():
    items = [
        {"title": "Rocco and Kelly's Budapest Adventure 2"},
        {"title": "Rocco and Kelly's Budapest Adventure"},
    ]
    assert rsf.pick_best(items, "Rocco and Kelly's Budapest Adventure") is items[1]


def test_proxy_env_priority(monkeypatch):
    monkeypatch.setattr(rsf, "_proxy_override", None)
    monkeypatch.setenv("ROCCOSIFFREDIFILMS_PROXY", "http://site-proxy:8080")
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    assert rsf._proxy() == "http://site-proxy:8080"
    monkeypatch.delenv("ROCCOSIFFREDIFILMS_PROXY")
    assert rsf._proxy() == "http://standard-proxy:3128"


def test_http_text_uses_standard_proxy(monkeypatch):
    monkeypatch.setattr(rsf, "_proxy_override", None)
    monkeypatch.delenv("ROCCOSIFFREDIFILMS_PROXY", raising=False)
    monkeypatch.delenv("ROCCO_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    monkeypatch.setattr(rsf.shutil, "which", lambda name: "/usr/bin/curl")
    captured = {}

    def fake_curl(url, proxy):
        captured["url"] = url
        captured["proxy"] = proxy
        return "<html></html>"

    monkeypatch.setattr(rsf, "_curl_text", fake_curl)
    assert rsf.http_text(SCENE_URL) == "<html></html>"
    assert captured["proxy"] == "http://standard-proxy:3128"


def test_http_text_honours_no_proxy(monkeypatch):
    monkeypatch.setattr(rsf, "_proxy_override", None)
    monkeypatch.delenv("ROCCOSIFFREDIFILMS_PROXY", raising=False)
    monkeypatch.delenv("ROCCO_PROXY", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://standard-proxy:3128")
    monkeypatch.setattr(rsf, "_bypass_proxy", lambda url: True)
    captured = {}

    def fake_urllib(url, proxy):
        captured["proxy"] = proxy
        return "<html></html>"

    monkeypatch.setattr(rsf, "_urllib_text", fake_urllib)
    assert rsf.http_text(SCENE_URL) == "<html></html>"
    assert captured["proxy"] is None


def test_old_site_scene_and_performer_parsing():
    hit = {
        "clip_id": 292652,
        "title": "Rocco's Sex Experience: Italian Studs",
        "description": "<p>Old site description.</p>",
        "release_date": "2027-01-13",
        "length": 1784,
        "sitename": "roccosiffredi",
        "availableOnSite": ["roccosiffredi"],
        "url_title": "Roccos-Sex-Experience-Italian-Studs",
        "studio_name": "Rocco Siffredi",
        "actors": [{"actor_id": "116524", "name": "Ada Paradiso",
                    "gender": "female", "url_name": "Ada-Paradiso"}],
        "categories": [{"name": "Anal"}],
    }
    scene = rsf._old_parse_scene(
        hit,
        "https://www.roccosiffredi.com/en/video/roccosiffredi/"
        "Roccos-Sex-Experience-Italian-Studs/292652")
    assert scene["title"] == "Rocco's Sex Experience: Italian Studs"
    assert scene["code"] == "292652"
    assert scene["date"] == "2027-01-13"
    assert scene["duration"] == 1784
    assert scene["studio"] == {"name": "Rocco Siffredi"}
    assert scene["performers"][0]["url"] == (
        "https://www.roccosiffredi.com/en/pornstar/view/Ada-Paradiso/116524")

    performer = rsf._old_parse_performer({
        "actor_id": "116524",
        "name": "Ada Paradiso",
        "gender": "female",
        "url_name": "Ada-Paradiso",
        "availableOnSite": ["roccosiffredi"],
        "attributes": {"height": "5' 5\"", "weight": "120 lbs"},
    })
    assert performer["name"] == "Ada Paradiso"
    assert performer["height"] == "165"
    assert performer["weight"] == "54"


def test_old_site_routing_and_ids():
    assert rsf._is_old_site(
        "https://www.roccosiffredi.com/en/video/roccosiffredi/slug/292652")
    assert not rsf._is_old_site(
        "https://www.roccosiffredifilms.com/watch/292641")
    assert rsf._old_id(
        "https://www.roccosiffredi.com/en/photo/slug/152724",
        rsf.OLD_GALLERY_RE) == "152724"
    assert rsf._old_id(
        "https://www.roccosiffredi.com/en/dvd/slug/165741",
        rsf.OLD_GROUP_RE) == "165741"

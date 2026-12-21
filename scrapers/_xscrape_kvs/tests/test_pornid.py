import importlib.util
import re
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1]
SCRAPER = PACKAGE / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_pornid", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.pornid.xxx/"
    "rebecca-sonya-sweet-in-a-steamy-ffm-threesome-scene.html"
)
MODEL_URL = "https://www.pornid.xxx/pornstars/anita-sparkle/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_site_detection():
    assert kvs.site_from_url(SCENE_URL) == "pornid"
    assert kvs.site_from_url(MODEL_URL) == "pornid"
    assert kvs.site_from_url(
        "https://www.pornid.tv/pornstars/anita-sparkle/") == "pornid"
    assert kvs.is_scene_url("pornid", SCENE_URL)
    assert kvs.is_scene_url(
        "pornid",
        "https://www.pornid.tv/"
        "rebecca-sonya-sweet-in-a-steamy-ffm-threesome-scene.html",
    )
    assert not kvs.is_scene_url("pornid", MODEL_URL)
    assert kvs.is_model_url("pornid", MODEL_URL)
    assert not kvs.is_model_url("pornid", "https://www.pornid.xxx/pornstars/")


def test_parse_scene():
    scene = kvs.parse_scene(fixture("pornid_scene.html"), SCENE_URL)

    assert scene["title"] == (
        "Rebecca & Sonya Sweet in a steamy FFM threesome scene")
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2022-06-16"
    assert scene["duration"] == 481
    assert scene["image"] == (
        "https://cdn.pornid.xxx/contents/videos_screenshots/60000/60629/"
        "preview.jpg")
    assert scene["details"].startswith("These chicks are roommates")
    assert scene["studio"] == {
        "name": "The Art Porn",
        "url": "https://www.pornid.xxx/channels/the-art-porn/",
    }
    assert scene["performers"] == [
        {"name": "Anita Sparkle",
         "url": "https://www.pornid.xxx/pornstars/anita-sparkle/"},
        {"name": "Sonya Sweet",
         "url": "https://www.pornid.xxx/pornstars/sonya-sweet/"},
    ]
    assert [tag["name"] for tag in scene["tags"]] == [
        "Blowjob", "Pussy Licking", "Russian", "Teen (18+)", "Threesome"]


def test_parse_scene_list():
    scenes = kvs.parse_scene_list(fixture("pornid_search.html"), "pornid")

    assert scenes[0]["title"] == (
        "Rebecca & Sonya Sweet in a steamy FFM threesome scene")
    assert scenes[0]["url"] == SCENE_URL
    assert scenes[0]["duration"] == 481
    assert scenes[0]["image"].endswith(
        "/contents/videos_screenshots/60000/60629/274x154/10.jpg")


def test_parse_performer_and_model_index():
    performer = kvs.parse_performer(fixture("pornid_model.html"), MODEL_URL)

    assert performer["name"] == "Anita Sparkle"
    assert performer["url"] == MODEL_URL
    assert performer["image"].endswith("/s2_Anita%20Sparkle.jpg")
    assert performer["aliases"] == "Rebecca"
    assert performer["birthdate"] == "1989-10-25"
    assert performer["country"] == "UA"

    entries = kvs._parse_model_index(fixture("pornid_pornstars.html"), "pornid")
    assert entries[0] == {
        "name": "Abella Danger",
        "url": "https://www.pornid.xxx/pornstars/abella-danger/",
    }
    assert len(entries) > 20


def test_yt_dlp_extractor():
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        PACKAGE / "yt_dlp_plugins" / "extractor" / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("kvs_pornid_yt", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    assert re.match(plugin.PornIdIE._VALID_URL, SCENE_URL)
    ie = plugin.PornIdIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: fixture("pornid_scene.html")
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "60629"
    assert info["title"] == (
        "Rebecca & Sonya Sweet in a steamy FFM threesome scene")
    assert info["duration"] == 481
    assert info["upload_date"] == "20220616"
    assert info["uploader"] == "The Art Porn"
    assert info["categories"] == [
        "Blowjob", "Russian", "Teen (18+)", "Threesome", "Pussy Licking"]
    assert info["cast"] == ["Anita Sparkle", "Sonya Sweet"]
    assert [fmt["format_id"] for fmt in info["formats"]] == ["720p", "480p"]

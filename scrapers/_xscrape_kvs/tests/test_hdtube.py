import importlib.util
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_hdtube", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.hdtube.porn/videos/"
    "too-many-black-cocks-to-count-fuck-this-petite-redhead/"
)
MODEL_URL = "https://www.hdtube.porn/pornstars/madi-collins/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = kvs.parse_scene(fixture("hdtube_scene.html"), SCENE_URL)
    assert scene["title"] == (
        "Too many black cocks to count fuck this petite redhead")
    assert scene["date"] == "2026-10-16"
    assert scene["duration"] == 602
    assert scene["image"].endswith("/preview.mp4.jpg")
    assert scene["studio"] == {
        "name": "Blacked Raw",
        "url": "https://www.hdtube.porn/channels/blacked-raw/",
    }
    assert [p["name"] for p in scene["performers"]] == [
        "Darwin Slimpoke", "Hollywood Cash", "Madi Collins",
        "Prince Yahshua"]
    assert [t["name"] for t in scene["tags"]] == [
        "Big Cock", "Gangbang", "Interracial", "Petite", "Redhead"]


def test_parse_scene_list():
    scenes = kvs.parse_scene_list(fixture("hdtube_search.html"), "hdtube")
    assert scenes[0]["title"] == (
        "Juicy blonde chick Madi Collins gives a great POV blowjob")
    assert scenes[0]["duration"] == 480
    assert scenes[1]["duration"] == 485


def test_parse_performer():
    performer = kvs.parse_performer(fixture("hdtube_model.html"), MODEL_URL)
    assert performer["name"] == "Madi Collins"
    assert performer["birthdate"] == "1998-05-07"
    assert performer["country"] == "US"
    assert performer["image"].endswith("/s2_Madi-Collins.jpg")


def test_parse_model_index():
    entries = kvs._parse_model_index(
        fixture("hdtube_pornstars.html"), "hdtube")
    assert [entry["name"] for entry in entries] == [
        "Cathy Heaven", "Abella Danger"]


def test_url_helpers():
    assert kvs.site_from_url(SCENE_URL) == "hdtube"
    assert kvs.is_scene_url("hdtube", SCENE_URL)
    assert kvs.is_model_url("hdtube", MODEL_URL)


def test_yt_dlp_extractor():
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("kvs_hdtube_yt", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    ie = plugin.HdtubeIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: fixture("hdtube_scene.html")
    info = ie._real_extract(SCENE_URL)
    assert info["id"] == "77184"
    assert info["duration"] == 602
    assert info["upload_date"] == "20261016"
    assert info["uploader"] == "Blacked Raw"
    assert info["cast"] == [
        "Prince Yahshua", "Darwin Slimpoke", "Madi Collins",
        "Hollywood Cash"]
    assert [fmt["format_id"] for fmt in info["formats"]] == ["720p", "480p"]

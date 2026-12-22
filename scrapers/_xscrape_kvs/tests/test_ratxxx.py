import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_ratxxx", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.rat.xxx/videos/52557/"
    "this-recording-of-indian-couple-fucking-spreads-online/"
)
MODEL_URL = "https://www.rat.xxx/models/abigaiil-morris/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = kvs.parse_scene(fixture("ratxxx_scene.html"), SCENE_URL)
    assert scene["title"] == (
        "This recording of Indian couple fucking spreads online")
    assert scene["date"] == "2026-09-01"
    assert scene["duration"] == 296
    assert scene["details"].startswith(
        "Caught footage goes viral as we see a leggy Indian GF")
    assert scene["studio"] == {
        "name": "FilmyFantasy",
        "url": "https://www.rat.xxx/sites/filmyfantasy/",
    }
    assert [t["name"] for t in scene["tags"]] == [
        "Blowjob", "Hardcore", "Indian", "Small Tits"]


def test_parse_scene_list():
    scenes = kvs.parse_scene_list(fixture("ratxxx_search.html"), "ratxxx")
    assert scenes[0]["title"] == (
        "Spanish lecher drills holes of long-haired Latina with big tits")
    assert scenes[0]["duration"] == 420


def test_parse_performer():
    performer = kvs.parse_performer(fixture("ratxxx_model.html"), MODEL_URL)
    assert performer["name"] == "Abigaiil Morris"
    assert performer["aliases"] == "Abigail Morris"
    assert performer["birthdate"] == "2000-06-07"
    assert performer["country"] == "US"
    assert performer["image"].endswith("/s2_Abigaiil-Morris.jpg")


def test_parse_performer_birthplace_country_name():
    html = fixture("ratxxx_model.html").replace(
        "Ohio, United States", "Saint Petersburg, Russian Federation")
    performer = kvs.parse_performer(html, MODEL_URL)
    assert performer["country"] == "RU"


def test_yt_dlp_extractor():
    import pytest
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("kvs_ratxxx_yt", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    ie = plugin.RatXxxIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: fixture("ratxxx_scene.html")
    info = ie._real_extract(SCENE_URL)
    assert info["id"] == "52557"
    assert info["duration"] == 296
    assert [fmt["format_id"] for fmt in info["formats"]] == [
        "360p", "480p", "720p"]

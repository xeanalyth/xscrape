import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_bdsmhole", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.bdsmhole.com/video/sisters-in-sexual-slavehood/"
)
MODEL_URL = "https://www.bdsmhole.com/pornstar/cadence-lux/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_site_detection():
    assert kvs.site_from_url(SCENE_URL) == "bdsmhole"
    assert kvs.site_from_url(MODEL_URL) == "bdsmhole"
    assert kvs.is_scene_url("bdsmhole", SCENE_URL)
    assert kvs.is_scene_url(
        "bdsmhole", "https://www.bdsmhole.com/embed/11121")
    assert kvs.is_model_url("bdsmhole", MODEL_URL)


def test_parse_scene():
    scene = kvs.parse_scene(fixture("bdsmhole_scene.html"), SCENE_URL)

    assert scene["title"] == "Sisters in Sexual Slavehood"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2025-11-18"
    assert scene["duration"] == 4643
    assert scene["image"] == (
        "https://www.bdsmhole.com/images/thumb/11121.webp")
    assert scene["details"].startswith(
        "Cadence is living the submissive dream")
    assert scene["studio"] == {
        "name": "Families Tied",
        "url": "https://www.bdsmhole.com/studio/families-tied/",
    }
    assert [p["name"] for p in scene["performers"]] == [
        "Cadence Lux", "Ramon Nomar", "Riley Reyes"]
    tags = [tag["name"] for tag in scene["tags"]]
    assert tags[:5] == [
        "Anal", "BDSM", "Bondage", "Corporal Punishment", "Feet"]
    assert "Nipple Clamps" in tags


def test_parse_search_results():
    scenes = kvs.parse_scene_list(
        fixture("bdsmhole_search.html"), "bdsmhole", limit=3)

    assert len(scenes) == 3
    assert scenes[0]["title"] == (
        "Step Sisters Ivy and Krissy Fall For Ramon's Manipulative Whims")
    assert scenes[0]["url"].startswith(
        "https://www.bdsmhole.com/video/")
    assert scenes[0]["duration"] == 4803
    assert scenes[0]["image"].startswith(
        "https://www.bdsmhole.com/images/thumb/")


def test_parse_performer():
    performer = kvs.parse_performer(
        fixture("bdsmhole_model.html"), MODEL_URL)

    assert performer["name"] == "Cadence Lux"
    assert performer["url"] == MODEL_URL


def test_model_index():
    entries = kvs._parse_model_index(
        fixture("bdsmhole_pornstars.html"), "bdsmhole")
    assert entries[0] == {
        "name": "Lorelei Lee",
        "url": "https://www.bdsmhole.com/pornstar/lorelei-lee/",
    }


def test_yt_dlp_extractor():
    import pytest
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("kvs_bdsmhole_yt", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    ie = plugin.BDSMholeIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: fixture(
        "bdsmhole_scene.html")
    info = ie._real_extract(SCENE_URL)

    assert info["id"] == "11121"
    assert info["title"] == "Sisters in Sexual Slavehood"
    assert info["duration"] == 4643
    assert info["upload_date"] == "20251118"
    assert info["uploader"] == "Families Tied"
    assert info["cast"] == ["Cadence Lux", "Ramon Nomar", "Riley Reyes"]
    assert "BDSM" in info["categories"]
    assert "Nipple Clamps" in info["tags"]
    assert [fmt["format_id"] for fmt in info["formats"]] == [
        "360p", "480p", "720p"]

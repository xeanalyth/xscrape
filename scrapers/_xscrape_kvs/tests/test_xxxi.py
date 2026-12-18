import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_xxxi", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = "https://xxxi.porn/video/216141"
EMBED_URL = "https://xxxi.porn/embed/216141"
MODEL_URL = "https://xxxi.porn/model/ravyn-alexa"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_site_detection():
    assert kvs.site_from_url(SCENE_URL) == "xxxi"
    assert kvs.site_from_url(EMBED_URL) == "xxxi"
    assert kvs.site_from_url(MODEL_URL) == "xxxi"
    assert kvs.site_from_url("https://zh.xxxi.porn/video/216141") == "xxxi"
    assert kvs.is_scene_url("xxxi", SCENE_URL)
    assert kvs.is_scene_url("xxxi", EMBED_URL)
    assert kvs.is_model_url("xxxi", MODEL_URL)


def test_parse_scene():
    scene = kvs.parse_scene(fixture("xxxi_scene.html"), SCENE_URL)
    assert scene["title"] == "The End of Anal Events"
    assert scene["url"] == SCENE_URL
    assert scene["date"] == "2026-11-20"
    assert scene["duration"] == 1941
    assert scene["image"].endswith("/216141/preview.jpg")
    assert scene["performers"] == [
        {"name": "Ravyn Alexa",
         "url": "https://xxxi.porn/model/ravyn-alexa"},
        {"name": "Nade Nasty",
         "url": "https://xxxi.porn/model/nade-nasty"},
    ]
    assert [tag["name"] for tag in scene["tags"]] == [
        "HD", "Anal", "POV", "Brunette", "Tattoo", "cowgirl", "2026"]
    assert "details" not in scene


def test_parse_embed_scene():
    scene = kvs.parse_scene(fixture("xxxi_embed.html"), EMBED_URL)
    assert scene["title"] == "The End of Anal Events"
    assert scene["url"] == SCENE_URL
    assert [p["name"] for p in scene["performers"]] == [
        "Ravyn Alexa", "Nade Nasty"]
    assert [tag["name"] for tag in scene["tags"]] == [
        "HD", "Anal", "POV", "Brunette", "Tattoo", "cowgirl", "2026"]


def test_parse_search_results():
    scenes = kvs.parse_scene_list(fixture("xxxi_search.html"), "xxxi")
    assert [scene["title"] for scene in scenes] == [
        "Loly33 First Scene", "Loly33 Second Scene"]
    assert scenes[0]["url"] == "https://xxxi.porn/video/216893"
    assert scenes[0]["duration"] == 1941
    assert scenes[0]["image"].endswith("/216893/640x360/1.jpg")
    assert scenes[1]["duration"] == 3723


def test_parse_performer():
    performer = kvs.parse_performer(fixture("xxxi_model.html"), MODEL_URL)
    assert performer["name"] == "Ravyn Alexa"
    assert performer["url"] == MODEL_URL
    assert performer["country"] == "US"
    assert performer["height"] == "172"
    assert performer["weight"] == "54"
    assert performer["image"].endswith("/17597/s2_Ravyn Alexa.jpg")


def test_model_index():
    entries = kvs._parse_model_index(fixture("xxxi_models.html"), "xxxi")
    assert entries == [
        {"name": "Luxury Mur",
         "url": "https://xxxi.porn/model/luxurymur-porn"},
        {"name": "Ravyn Alexa",
         "url": "https://xxxi.porn/model/ravyn-alexa"},
    ]


def test_yt_dlp_extractor():
    import pytest
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("kvs_xxxi_yt", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    ie = plugin.XxxiIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: fixture("xxxi_scene.html")
    info = ie._real_extract(SCENE_URL)
    assert info["id"] == "216141"
    assert info["title"] == "The End of Anal Events"
    assert info["duration"] == 1941
    assert info["upload_date"] == "20261120"
    assert info["cast"] == ["Ravyn Alexa", "Nade Nasty"]
    assert "HD" in info["categories"]
    assert "cowgirl" in info["tags"]
    assert "description" not in info
    assert [fmt["format_id"] for fmt in info["formats"]] == [
        "360p", "720p", "1080p"]

    embed = plugin.XxxiIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    embed._download_webpage = lambda *args, **kwargs: fixture(
        "xxxi_embed.html")
    embed_info = embed._real_extract(EMBED_URL)
    assert embed_info["id"] == "216141"
    assert embed_info["webpage_url"] == SCENE_URL
    assert [fmt["format_id"] for fmt in embed_info["formats"]] == ["360p"]

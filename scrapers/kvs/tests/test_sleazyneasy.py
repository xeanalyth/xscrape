import importlib.util
from pathlib import Path

SCRAPER = Path(__file__).parents[1] / "kvs_scraper.py"
SPEC = importlib.util.spec_from_file_location("kvs_sleazy", SCRAPER)
kvs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvs)

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.sleazyneasy.com/videos/3287196/"
    "18-yo-red-headed-pervy-nurse-treats-her-elderly-patient-"
    "with-her-mouth-and-ass/"
)
MODEL_URL = "https://www.sleazyneasy.com/pornstars/britni-kitten/"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene():
    scene = kvs.parse_scene(fixture("sleazyneasy_scene.html"), SCENE_URL)
    assert scene["title"] == (
        "18-yo Red-headed Pervy Nurse treats her Elderly Patient "
        "with her Mouth and Ass")
    assert scene["date"] == "2026-10-23"
    assert scene["duration"] == 392
    assert scene["image"].endswith("/3287196/preview.jpg")
    assert "details" not in scene
    tags = [tag["name"] for tag in scene["tags"]]
    assert tags[:3] == ["Anal", "Anime", "Big Cock"]
    assert "3D Anal" in tags


def test_parse_performer():
    performer = kvs.parse_performer(
        fixture("sleazyneasy_model.html"), MODEL_URL)
    assert performer["name"] == "Britni kitten"
    assert performer["birthdate"] == "2002-03-17"
    assert performer["country"] == "US"
    assert performer["image"].startswith(
        "https://www.sleazyneasy.com/contents/models/")


def test_yt_dlp_extractor():
    import pytest
    pytest.importorskip("yt_dlp")
    from yt_dlp import YoutubeDL

    plugin_path = (
        Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kvs.py"
    )
    spec = importlib.util.spec_from_file_location("kvs_sleazy_yt", plugin_path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)

    ie = plugin.SleazyneasyIE(
        YoutubeDL({"quiet": True, "no_warnings": True}))
    ie._download_webpage = lambda *args, **kwargs: fixture(
        "sleazyneasy_scene.html")
    info = ie._real_extract(SCENE_URL)
    assert info["id"] == "3287196"
    assert info["duration"] == 392
    assert info["upload_date"] == "20261023"
    assert [fmt["format_id"] for fmt in info["formats"]] == ["720p", "1080p"]

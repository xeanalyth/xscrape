import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "aussieass_scraper", ROOT / "aussieass_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://aussieass.com/video/123-aussie-scene"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Aussie Scene"
    assert scene["date"] == "2024-05-06"
    assert scene["code"] == "123"
    assert scene["details"] == "A long scene description about the aussie update."
    assert scene["image"] == "https://aussieass.com/content/2024/scene.jpg"
    assert scene["performers"] == [{
        "name": "Jane Doe",
        "urls": ["https://aussieass.com/models/jane"],
    }]
    assert [tag["name"] for tag in scene["tags"]] == ["Rough", "Outdoor"]
    assert scene["studio"] == {"name": "AussieAss"}
    assert scene["urls"] == [url]


def test_image_url_rewrites_archive_paths():
    assert module._image_url("/web/2020/scene.jpg") == (
        "https://web.archive.org/web/2020/scene.jpg")
    assert module._image_url("content/scene.jpg") == (
        "https://aussieass.com/content/scene.jpg")
    assert module._image_url("//cdn.aussieass.com/x.jpg") == (
        "https://cdn.aussieass.com/x.jpg")


def test_routing_and_fragment_miss():
    assert module.is_scene_url("https://aussieass.com/video/123-aussie-scene")
    assert module.is_scene_url("https://www.aussieass.com/content/123")
    assert not module.is_scene_url("https://aussieass.com/")
    assert not module.is_scene_url("https://aussieass.com/join")
    assert not module.is_scene_url("https://example.com/video/1")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.scene_fragment({"title": ""}) == {}


def test_normalises_urls_for_stash():
    assert module._stash_result(
        {"title": "x", "url": "https://aussieass.com/video/1"})["urls"] == [
        "https://aussieass.com/video/1"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

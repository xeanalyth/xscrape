import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "nubiles_scraper", ROOT / "nubiles_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://nubiles-porn.com/video/watch/249784/example-scene-s6e12"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Example Scene - S6:E12"
    assert scene["code"] == "249784"
    assert scene["date"] == "2026-12-25"
    assert scene["studio"] == {"name": "Younger Mommy"}
    assert scene["urls"] == [url]
    assert scene["performers"][0]["name"] == "Della Cate"
    assert "Blonde" in {t["name"] for t in scene["tags"]}
    assert scene["image"].endswith("/cover.jpg")


def test_parse_gallery_fixture():
    url = "https://nubiles-porn.com/photo/gallery/1234/example-gallery-s1e2"
    gallery = module.parse_gallery(
        (FIXTURES / "gallery.html").read_text(encoding="utf-8"), url)
    assert gallery["title"] == "Example Gallery"
    assert gallery["code"] == "1234"
    assert gallery["studio"] == {"name": "Step Siblings Caught"}
    assert "image" not in gallery


def test_parse_performer_fixture():
    url = "https://nubiles-porn.com/model/profile/jane-doe"
    performer = module.parse_performer(
        (FIXTURES / "performer.html").read_text(encoding="utf-8"), url)
    assert performer["name"] == "Jane Doe"
    assert performer["gender"] == "Female"
    assert performer["measurements"] == "34B-24-34"
    assert performer["country"] == "United States"
    assert performer["height"] == "165"
    assert performer["images"][0].endswith("/jane.jpg")


def test_challenge_routing_and_fragment_miss():
    assert module.is_scene_url(
        "https://nubiles-porn.com/video/watch/249784/example-s6e12")
    assert module.is_gallery_url(
        "https://nubiles.net/photo/gallery/1234/example")
    assert module.is_performer_url(
        "https://nubiles.net/model/profile/jane-doe")
    assert module._is_challenge("<title>Security Check</title>")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}

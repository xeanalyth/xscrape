import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "clubseventeen_scraper", ROOT / "clubseventeen_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://clubsweethearts.com/video-page.php?slug=poolside_scene"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Poolside Scene"
    assert scene["date"] == "2026-12-29"
    assert scene["studio"] == {"name": "Club Sweethearts"}
    assert scene["performers"][0]["name"] == "Amelia Ost"
    assert "Pool" in {t["name"] for t in scene["tags"]}
    assert scene["image"] == "https://cdn.example/poster.jpg"
    assert scene["details"] == "A sunny pool scene."


def test_parse_gallery_fixture():
    url = "https://clubsweethearts.com/photo-page.php?slug=poolside_photos"
    gallery = module.parse_gallery(
        (FIXTURES / "gallery.html").read_text(encoding="utf-8"), url)
    assert gallery["title"] == "Poolside Photos"
    assert "code" not in gallery


def test_routing_and_fragment_miss():
    assert module.is_scene_url(
        "https://clubsweethearts.com/video-page.php?slug=poolside_scene")
    assert module.is_gallery_url(
        "https://clubsweethearts.com/photo-page.php?slug=poolside_photos")
    assert not module.is_scene_url("https://example.com/video-page.php")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}

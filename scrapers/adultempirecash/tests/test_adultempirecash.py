import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "adultempirecash_scraper", ROOT / "adultempirecash_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://18lust.com/1810752/18-lust-noa-petite-dp-streaming-scene-video.html"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Noa Petite DP"
    assert scene["code"] == "1810752"
    assert scene["date"] == "2026-12-30"
    assert scene["duration"] == 1500
    assert scene["studio"] == {"name": "18Lust"}
    assert scene["details"].startswith("Noa Petite is a hot")
    assert scene["image"].startswith("https://imgs4cdn.adultempire.com/frame/5159641")
    assert scene["performers"] == [{
        "name": "Nola",
        "urls": ["https://18lust.com/scenes/828803/nola-streaming-pornstar-videos.html"],
    }]
    assert {tag["name"] for tag in scene["tags"]} == {
        "Brunette", "Teen", "POV", "Threesome"}
    assert scene["urls"][0] == url
    assert url in scene["urls"]


def test_parse_group_fixture():
    url = "https://store.evilangel.com/2758955/i-love-anal-4-porn-videos.html"
    group = module.parse_group(
        (FIXTURES / "group.html").read_text(encoding="utf-8"), url)
    assert group["name"] == "I Love Anal 4"
    assert group["date"] == "2026-12-08"
    assert group["duration"] == "2:52:00"
    assert group["director"] == "Jonni Darkko"
    assert group["synopsis"].startswith("Master pornographer")
    assert group["studio"] == {"name": "Evil Angel"}
    assert group["front_image"] == (
        "https://imgs4cdn.adultempire.com/movie/2758955?w=500&h=700&fit=cover")
    assert group["back_image"] == (
        "https://imgs4cdn.adultempire.com/movie/2758955?w=500&v=back")
    assert url in group["urls"]
    assert "https://www.hotmovies.com/5044275" in group["urls"]


def test_routing_and_fragment_miss():
    assert module.is_scene_url(
        "https://18lust.com/1810752/18-lust-noa-petite-dp-streaming-scene-video.html")
    assert module.is_scene_url(
        "https://store.evilangel.com/2758955/i-love-anal-4-porn-videos.html")
    assert module.is_scene_url(
        "https://www.helixstudios.com/video/5507/teen-orgy")
    assert not module.is_scene_url("https://18lust.com/")
    assert not module.is_scene_url("https://18lust.com/join")
    assert not module.is_scene_url("https://example.com/123/scene.html")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}
    assert module.group_fragment({"url": "https://example.com/x"}) == {}


def test_normalises_urls_for_stash():
    assert module._stash_result(
        {"title": "x", "url": "https://18lust.com/x.html"})["urls"] == [
        "https://18lust.com/x.html"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

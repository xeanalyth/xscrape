import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "abbywinters_scraper", ROOT / "abbywinters_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_scene_fixture():
    url = "https://www.abbywinters.com/video_masturbation/eye_contact/sandra_s_2"
    scene = module.parse_scene(
        (FIXTURES / "scene.html").read_text(encoding="utf-8"), url)
    assert scene["title"] == "Video Masturbation Eye contact Sandra S"
    assert scene["date"] == "2023-01-09"
    assert scene["studio"] == {"name": "AbbyWinters"}
    assert [p["name"] for p in scene["performers"]] == ["Sandra S"]
    assert scene["image"].startswith("https://cdn.abbywinters.com/")
    assert scene["details"].startswith("Sandra relaxes")
    assert scene["urls"] == [url]


def test_routing_and_fragment_miss():
    assert module.is_scene_url(
        "https://www.abbywinters.com/video_masturbation/eye_contact/sandra_s_2")
    assert not module.is_scene_url("https://www.abbywinters.com/amateurs/models")
    assert not module.is_scene_url("https://example.com/video/x/y")
    assert module.scene_fragment({"url": "https://example.com/x"}) == {}

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT.parent / "_xscrape_shared"
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))
SPEC = importlib.util.spec_from_file_location(
    "adultfilmdatabase_scraper", ROOT / "adultfilmdatabase_scraper.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_group_fixture():
    url = "https://www.adultfilmdatabase.com/video/145527/anal-desires-5/"
    group = module.parse_group(
        (FIXTURES / "group.html").read_text(encoding="utf-8"), url)
    assert group["name"] == "Anal Desires 5"
    assert group["duration"] == "2:32:00"
    assert group["date"] == "2026"
    assert group["synopsis"].startswith("Alexis and Owen reconnect")
    assert group["studio"] == {
        "name": "Deep Lush",
        "urls": ["https://www.adultfilmdatabase.com/studio/deep-lush-2007/"],
    }
    assert "director" not in group
    assert [tag["name"] for tag in group["tags"]] == ["Anal"]
    assert group["front_image"] == (
        "https://www.adultfilmdatabase.com/Graphics/Boxes/200/Front/145527.jpg")
    assert group["back_image"] == (
        "https://www.adultfilmdatabase.com/Graphics/Boxes/200/Back/145527.jpg")
    assert group["urls"] == [url]


def test_routing_and_fragment_miss():
    assert module.is_group_url(
        "https://www.adultfilmdatabase.com/video/145527/anal-desires-5/")
    assert module.is_group_url(
        "https://adultfilmdatabase.com/video/1/test/")
    assert not module.is_group_url("https://www.adultfilmdatabase.com/")
    assert not module.is_group_url(
        "https://www.adultfilmdatabase.com/actor/alexis-tae-80295/")
    assert not module.is_group_url("https://example.com/video/1/test/")
    assert module.group_fragment({"url": "https://example.com/x"}) == {}


def test_normalises_urls_for_stash():
    assert module._stash_result(
        {"name": "x", "url": "https://www.adultfilmdatabase.com/video/1/x/"})[
        "urls"] == ["https://www.adultfilmdatabase.com/video/1/x/"]


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

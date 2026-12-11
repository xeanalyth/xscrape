import importlib.util
from pathlib import Path

import pytest

lxml_html = pytest.importorskip("lxml.html")

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
SPEC = importlib.util.spec_from_file_location(
    "gayhdporno_scraper", ROOT / "gayhdporno_scraper.py")
scraper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scraper)


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_scene_metadata():
    scene = scraper.parse_scene(fixture("scene.html"))
    assert scene["title"] == "Bisex guys cum swapping HD+"
    assert scene["date"] == "2025-04-27"
    assert scene["image"].startswith("https://cdn.gayhdporno.com/thumbs_240/")
    assert scene["duration"] == 375
    assert scene["code"] == "157764848"
    assert scene["url"].endswith(
        "/videos/bisex-guys-cum-swapping-6438313537373634383438.html")
    assert scene["studio"] == {"name": "GayHDPorno"}
    assert [tag["name"] for tag in scene["tags"]] == [
        "Gay", "HD", "Cum Swapping", "Cum Swap"]


def test_parse_search_results():
    results = scraper.parse_search_results(fixture("search.html"))
    assert results
    first = results[0]
    assert first["title"]
    assert first["url"].startswith("https://gayhdporno.com/videos/")
    assert first["image"].startswith("https://")


def test_yaml_declares_script_actions():
    text = (ROOT / "gayhdporno.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment",
                   "sceneByFragment"):
        assert f"{action}:" in text
    assert "gayhdporno_scraper.py" in text
    assert "action: script" in text
    assert "scrapeXPath" not in text

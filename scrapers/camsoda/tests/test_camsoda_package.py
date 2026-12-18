"""Package wiring for the xscrape CamSoda package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
WRAPPER = PACKAGE / "camsoda_scraper.py"
ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByQueryFragment",
    "sceneByFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
)


def manifest_text():
    return (PACKAGE / "manifest").read_text(encoding="utf-8")


def manifest_files():
    text = manifest_text().split("files:", 1)[1]
    return re.findall(r"^- (.+)$", text, re.M)


def test_manifest_id_matches_directory():
    assert re.search(r"^id: camsoda$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    assert manifest_files() == ["camsoda.yml", "camsoda_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "camsoda.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert "camsoda_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_scraper_imports():
    spec = importlib.util.spec_from_file_location("camsoda_package", WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.camsoda.com"
    assert module.is_scene_url(
        "https://www.camsoda.com/jessiemegan/media/flash-tits-in-public/6179272")
    assert module.is_scene_url(
        "https://www.camsoda.com/porn/video/"
        "kyler_quinn_loves_big_black_cock")
    assert module.is_performer_url("https://www.camsoda.com/jessiemegan")
    assert module.is_performer_url(
        "https://www.camsoda.com/porn/pornstar/kyler-quinn")
    assert not module.is_performer_url(
        "https://www.camsoda.com/search/video/loly33")

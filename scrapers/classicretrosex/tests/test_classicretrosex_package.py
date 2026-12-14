"""Package wiring for the xscrape Classic Retro Sex package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
WRAPPER = PACKAGE / "classicretrosex_scraper.py"
ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByQueryFragment",
    "sceneByFragment",
)


def manifest_text():
    return (PACKAGE / "manifest").read_text(encoding="utf-8")


def manifest_files():
    text = manifest_text().split("files:", 1)[1]
    return re.findall(r"^- (.+)$", text, re.M)


def test_manifest_id_matches_directory():
    assert re.search(r"^id: classicretrosex$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    assert manifest_files() == [
        "classicretrosex.yml", "classicretrosex_scraper.py"]


def test_yml_declares_every_scene_action():
    text = (PACKAGE / "classicretrosex.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert action in text
    assert "classicretrosex_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_yml_accepts_scene_query_urls():
    text = (PACKAGE / "classicretrosex.yml").read_text(encoding="utf-8")
    assert "classicretrosex.com/?v=" in text
    assert "classicretrosex.com/c/?" in text


def test_scraper_imports():
    spec = importlib.util.spec_from_file_location(
        "classicretrosex_package", WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.classicretrosex.com"
    assert module.is_scene_url(
        "https://www.classicretrosex.com/?v=CYSGQxpWVEG&cat=babes")

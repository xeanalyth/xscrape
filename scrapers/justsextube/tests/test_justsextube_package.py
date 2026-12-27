"""Package wiring for the xscrape JustSexTube package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
WRAPPER = PACKAGE / "justsextube_scraper.py"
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
    assert re.search(r"^id: justsextube$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    assert manifest_files() == ["justsextube.yml", "justsextube_scraper.py"]


def test_yml_declares_every_scene_action():
    text = (PACKAGE / "justsextube.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert action in text
    assert "justsextube_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_yml_accepts_scene_query_urls():
    text = (PACKAGE / "justsextube.yml").read_text(encoding="utf-8")
    assert "justsextube.com/?video=" in text
    assert "justsextube.com/c/?" in text


def test_scraper_imports():
    spec = importlib.util.spec_from_file_location(
        "justsextube_package", WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.justsextube.com"
    assert module.is_scene_url(
        "https://www.justsextube.com/?video=pYEQLRpJFzo&c=bisexual")

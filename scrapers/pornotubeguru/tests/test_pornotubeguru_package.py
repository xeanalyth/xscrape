"""Package wiring for the xscrape PornoTubeguru package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
WRAPPER = PACKAGE / "pornotubeguru_scraper.py"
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
    assert re.search(r"^id: pornotubeguru$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    assert manifest_files() == ["pornotubeguru.yml", "pornotubeguru_scraper.py"]


def test_yml_declares_every_scene_action():
    text = (PACKAGE / "pornotubeguru.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert action in text
    assert "pornotubeguru_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_yml_accepts_scene_urls():
    text = (PACKAGE / "pornotubeguru.yml").read_text(encoding="utf-8")
    assert "pornotubeguru.com/?v=" in text
    assert "pornotubeguru.com/c/?" in text


def test_scraper_imports():
    spec = importlib.util.spec_from_file_location(
        "pornotubeguru_package", WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.pornotubeguru.com"
    assert module.is_scene_url(
        "https://www.pornotubeguru.com/?v=OxNG97jD7Ns&c=bisexual")

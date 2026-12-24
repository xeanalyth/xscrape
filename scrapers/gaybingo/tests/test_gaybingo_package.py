"""Package wiring for the xscrape Gay.Bingo package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "gaybingo_scraper.py"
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


def test_manifest_id_matches_directory():
    assert re.search(r"^id: gaybingo$", manifest_text(), re.M)
    assert re.search(r'^name: "Gay\.Bingo \(XS\)"$', manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    text = manifest_text().split("files:", 1)[1]
    files = re.findall(r"^- (.+)$", text, re.M)
    assert files == ["gaybingo.yml", "gaybingo_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "gaybingo.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert "gaybingo_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_yml_accepts_scene_and_model_paths():
    text = (PACKAGE / "gaybingo.yml").read_text(encoding="utf-8")
    for path in (
        "gay.bingo/video/",
        "gay.bingo/embed/",
        "gay.bingo/model/",
    ):
        assert path in text


def test_scraper_imports_and_url_helpers():
    spec = importlib.util.spec_from_file_location("gaybingo_package", SCRAPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://gay.bingo"
    assert module.is_scene_url("https://gay.bingo/video/2834755")
    assert module.is_scene_url("https://de.gay.bingo/embed/2834755")
    assert not module.is_scene_url("https://gay.bingo/model/Alex%20Adams")
    assert module.is_performer_url("https://gay.bingo/model/Alex%20Adams")
    assert not module.is_performer_url("https://gay.bingo/models/search/Alex")

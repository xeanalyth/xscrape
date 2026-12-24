"""Package wiring for the xscrape Sinx package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "sinx_scraper.py"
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
    assert re.search(r"^id: sinx$", manifest_text(), re.M)
    assert re.search(r'^name: "Sinx \(XS\)"$', manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    text = manifest_text().split("files:", 1)[1]
    files = re.findall(r"^- (.+)$", text, re.M)
    assert files == ["sinx.yml", "sinx_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "sinx.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert "sinx_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_yml_accepts_scene_and_performer_paths():
    text = (PACKAGE / "sinx.yml").read_text(encoding="utf-8")
    assert "sinx.com/" in text
    assert "sinx.com/girls/" in text


def test_scraper_imports_and_url_helpers():
    spec = importlib.util.spec_from_file_location("sinx_package", SCRAPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.sinx.com"
    assert module.is_scene_url(
        "https://www.sinx.com/Bimaxx-Vol-6/movie/6586/"
        "painting-up-a-bi-masterpiece")
    assert module.is_scene_url(
        "https://sinx.com/Bimaxx-Vol-6/movie/6586")
    assert not module.is_scene_url("https://www.sinx.com/girls/329-Adel-Sunshine")
    assert module.is_performer_url(
        "https://www.sinx.com/girls/329-Adel-Sunshine")
    assert not module.is_performer_url("https://www.sinx.com/videos/all")

"""Package wiring for the xscrape Gosexpod package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "gosexpod_scraper.py"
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
    assert re.search(r"^id: gosexpod$", manifest_text(), re.M)
    assert re.search(r'^name: "Gosexpod \(XS\)"$', manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    assert manifest_files() == ["gosexpod.yml", "gosexpod_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "gosexpod.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert "gosexpod_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_scraper_imports():
    spec = importlib.util.spec_from_file_location("gosexpod_package", SCRAPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.gosexpod.com"
    assert module.is_scene_url(
        "https://www.gosexpod.com/videos/"
        "Magical-feet-Emma-Mae-and-her-groovy-foot-rub--22784.html")
    assert module.is_performer_url(
        "https://www.gosexpod.com/pornstars/"
        "indexpornstars.php?pornstar=Emma-Mae")

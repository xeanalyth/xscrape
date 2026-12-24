"""Package wiring for the xscrape King Twinks package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "kingtwinks_scraper.py"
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
    assert re.search(r"^id: kingtwinks$", manifest_text(), re.M)
    assert re.search(r'^name: "King Twinks \(XS\)"$', manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    text = manifest_text().split("files:", 1)[1]
    files = re.findall(r"^- (.+)$", text, re.M)
    assert files == ["kingtwinks.yml", "kingtwinks_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "kingtwinks.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert "kingtwinks_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_yml_accepts_scene_and_performer_paths():
    text = (PACKAGE / "kingtwinks.yml").read_text(encoding="utf-8")
    assert "kingtwinks.com/view/gallery-" in text
    assert "kingtwinks.com/pornstar/" in text


def test_scraper_imports_and_url_helpers():
    spec = importlib.util.spec_from_file_location("kingtwinks_package", SCRAPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.kingtwinks.com"
    assert module.is_scene_url(
        "https://www.kingtwinks.com/view/gallery-1741021-slug.html")
    assert module.is_performer_url(
        "https://www.kingtwinks.com/pornstar/alexa-bold")

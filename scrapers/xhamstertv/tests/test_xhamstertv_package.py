"""Package wiring tests for the xHamster TV package."""

import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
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
    assert re.search(r"^id: xhamstertv$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_entry_point():
    assert manifest_files() == ["xhamstertv.yml", "xhamstertv_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "xhamstertv.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert action in text
    assert "xhamstertv_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text

"""Package wiring for the xscrape WAYBIG package."""

import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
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
    assert re.search(r"^id: waybig$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    text = manifest_text().split("files:", 1)[1]
    files = re.findall(r"^- (.+)$", text, re.M)
    assert files == ["waybig.yml", "waybig_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "waybig.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert "waybig_scraper.py" in text
    assert "search_images_scraper.py" in text


def test_yml_and_manifest_accept_all_content_paths():
    yml = (PACKAGE / "waybig.yml").read_text(encoding="utf-8")
    manifest = manifest_text()
    for path in (
        "waybig.com/video/",
        "waybig.com/embed/",
        "waybig.com/blog/20",
        "waybig.com/pornstars/",
    ):
        assert path in yml
        assert path in manifest

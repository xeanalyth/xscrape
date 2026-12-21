"""Package wiring for the xscrape NicePorn package."""

import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByQueryFragment",
    "sceneByFragment",
)


def manifest_text():
    return (PACKAGE / "manifest").read_text(encoding="utf-8")


def test_manifest_id_matches_directory():
    assert re.search(r"^id: niceporn$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    text = manifest_text().split("files:", 1)[1]
    files = re.findall(r"^- (.+)$", text, re.M)
    assert files == ["niceporn.yml", "niceporn_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "niceporn.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert "niceporn_scraper.py" in text
    assert "search_images_scraper.py" in text


def test_yml_accepts_all_scene_paths():
    text = (PACKAGE / "niceporn.yml").read_text(encoding="utf-8")
    for path in (
        "niceporn.tv/mov/",
        "niceporn.tv/xid/",
        "niceporn.tv/embed/",
        "niceporn.tv/embedx/",
    ):
        assert path in text


def test_manifest_declares_scene_urls():
    text = manifest_text()
    for path in (
        "niceporn.tv/mov/",
        "niceporn.tv/xid/",
        "niceporn.tv/embed/",
        "niceporn.tv/embedx/",
    ):
        assert path in text

"""Tests for the shared sceneByName image-stripping wrapper."""

import importlib.util
from pathlib import Path

HELPER = Path(__file__).resolve().parents[1] / "search_images_scraper.py"
SPEC = importlib.util.spec_from_file_location("search_images_scraper", HELPER)
helper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(helper)


def test_stash_operation_ignores_trailing_site_option():
    args = [
        "inxxx_scraper.py", "--stash", "sceneByName", "--site", "inxxx",
    ]
    assert helper.stash_operation(args) == "sceneByName"


def test_stash_operation_reads_action_after_stash():
    args = ["inxxx_scraper.py", "--stash", "sceneByURL"]
    assert helper.stash_operation(args) == "sceneByURL"


def test_stash_operation_missing():
    assert helper.stash_operation(["inxxx_scraper.py"]) is None


def test_strip_images_removes_scene_and_performer_images():
    result = helper.strip_images([{
        "title": "Scene",
        "image": "https://example/thumb.jpg",
        "images": ["https://example/1.jpg"],
        "performers": [{"name": "Model", "image": "https://example/model.jpg"}],
    }])
    assert result == [{
        "title": "Scene",
        "performers": [{"name": "Model"}],
    }]

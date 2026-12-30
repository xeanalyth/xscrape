"""Package wiring for the xscrape PlayVids package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
WRAPPER = PACKAGE / "playvids_scraper.py"
PLUGIN = PACKAGE / "yt_dlp_plugins" / "extractor" / "playvids.py"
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
    assert re.search(r"^id: playvids$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    assert manifest_files() == ["playvids.yml", "playvids_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "playvids.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert f"{action}:" in text
        assert f"- {action}" in text
    assert "playvids_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" not in text
    assert "playvids.com/" in text


def test_ytdlp_plugin_is_present():
    assert PLUGIN.is_file()
    assert "class PlayVidsIE" in PLUGIN.read_text(encoding="utf-8")


def test_scraper_imports():
    spec = importlib.util.spec_from_file_location(
        "playvids_package", WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.playvids.com"
    assert module.is_scene_url(
        "https://www.playvids.com/de/SampleVid01/sample-scene-title")

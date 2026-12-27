"""Package wiring for the xscrape EMPFlix package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
WRAPPER = PACKAGE / "empflix_scraper.py"
PLUGIN = PACKAGE / "yt_dlp_plugins" / "extractor" / "empflix.py"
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
    assert re.search(r"^id: empflix$", manifest_text(), re.M)
    assert re.search(r'^name: "EMPFlix \(XS\)"$', manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    assert manifest_files() == ["empflix.yml", "empflix_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "empflix.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert f"{action}:" in text
        assert f"- {action}" in text
    assert "empflix_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text
    assert "empflix.com/" in text
    assert "empflix.com/profile/" in text
    assert "empflix.com/fr/profile/" in text


def test_ytdlp_plugin_is_present():
    assert PLUGIN.is_file()
    assert "class EMPFlixIE" in PLUGIN.read_text(encoding="utf-8")


def test_scraper_imports():
    spec = importlib.util.spec_from_file_location(
        "empflix_package", WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.empflix.com"
    assert module.is_scene_url(
        "https://www.empflix.com/fr/bigcock-porn/slug/video1840439")

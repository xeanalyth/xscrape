"""Package wiring for the xscrape PornLUX package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "pornlux_scraper.py"
PLUGIN = PACKAGE / "yt_dlp_plugins" / "extractor" / "pornlux.py"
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
    assert re.search(r"^id: pornlux$", manifest_text(), re.M)
    assert re.search(r'^name: "PornLUX \(XS\)"$', manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    assert manifest_files() == ["pornlux.yml", "pornlux_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "pornlux.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert f"{action}:" in text
        assert f"- {action}" in text
    assert "pornlux_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text
    assert "pornlux.com/video/" in text
    assert "pornlux.com/pornstar/" in text


def test_ytdlp_plugin_is_present():
    assert PLUGIN.is_file()
    text = PLUGIN.read_text(encoding="utf-8")
    assert "class PornLuxIE" in text
    assert '__all__ = ["PornLuxIE"]' in text


def test_scraper_imports():
    spec = importlib.util.spec_from_file_location(
        "pornlux_package", SCRAPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://pornlux.com"
    assert module.is_scene_url(
        "https://pornlux.com/video/phph5eb399e1e6b91")
    assert module.is_performer_url(
        "https://pornlux.com/pornstar/nycbisexcouple")

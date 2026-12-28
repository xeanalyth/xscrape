"""Package wiring tests for the Noa Porn package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "noaporn_scraper.py"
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


def test_manifest_identity_and_files():
    text = manifest_text()
    assert re.search(r"^id: noaporn$", text, re.M)
    assert re.search(r'^name: "Noa Porn \(XS\)"$', text, re.M)
    files = re.findall(r"^- (.+)$", text.split("files:", 1)[1], re.M)
    assert files == ["noaporn.yml", "noaporn_scraper.py"]
    assert "noaporn.com/video/" in text
    assert "noaporn.com/pornstar/" in text


def test_yml_declares_every_action_and_search_wrapper():
    text = (PACKAGE / "noaporn.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert 'name: "Noa Porn (XS)"' in text
    assert "noaporn_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text
    assert "noaporn.com/video/" in text
    assert "noaporn.com/pornstar/" in text


def test_scraper_is_standalone():
    text = SCRAPER.read_text(encoding="utf-8")
    assert "def main(" in text
    assert 'def _stash_result(' in text
    assert "def run_index_cli" not in text


def test_ytdlp_plugin_is_present():
    plugin = PACKAGE / "yt_dlp_plugins" / "extractor" / "noaporn.py"
    assert plugin.is_file()
    assert "class NoaPornIE" in plugin.read_text(encoding="utf-8")

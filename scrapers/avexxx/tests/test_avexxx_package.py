"""Package wiring for the xscrape AveXXX (gtube) package."""

import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
WRAPPER = PACKAGE / "avexxx_scraper.py"
ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByQueryFragment",
    "sceneByFragment",
    "performerByURL",
)


def manifest_text():
    return (PACKAGE / "manifest").read_text(encoding="utf-8")


def manifest_files():
    text = manifest_text().split("files:", 1)[1]
    return re.findall(r"^- (.+)$", text, re.M)


def test_manifest_id_matches_directory():
    assert re.search(r"^id: avexxx$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_entry_point():
    assert manifest_files() == ["avexxx.yml", "avexxx_scraper.py"]


def test_manifest_no_longer_requires_kvs_family():
    text = manifest_text()
    assert "requires: []" in text
    assert "_xscrape_kvs" not in text
    assert "avexxx.com/watch/" in text
    assert "avexxx.com/members/" in text
    assert "avexxx.com/video/" not in text


def test_yml_declares_supported_actions_only():
    text = (PACKAGE / "avexxx.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert action in text
    assert "performerByName" not in text
    assert "performerByFragment" not in text
    assert "avexxx_scraper.py" in text


def test_entry_point_is_standalone():
    text = WRAPPER.read_text(encoding="utf-8")
    assert "def main(" in text
    assert "main_for(" not in text

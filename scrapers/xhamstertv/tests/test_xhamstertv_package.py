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


def test_trigger_words_function_and_cli(tmp_path):
    import importlib.util
    import json
    import subprocess
    import sys

    spec = importlib.util.spec_from_file_location(
        "xhamstertv_scraper", PACKAGE / "xhamstertv_scraper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    expected = ["xHamster TV", "xHamsterTV", "xHamster.tv"]
    assert module.trigger_words() == expected
    result = subprocess.run(
        [sys.executable, str(PACKAGE / "xhamstertv_scraper.py"),
         "--trigger-words"],
        capture_output=True, text=True, check=True, cwd=tmp_path)
    assert json.loads(result.stdout) == expected

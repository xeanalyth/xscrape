"""Package wiring for the xscrape xCafe (KVS) package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
FAMILY = PACKAGE.parent / "_xscrape_kvs" / "kvs_scraper.py"
WRAPPER = PACKAGE / "xcafe_scraper.py"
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
    assert re.search(r"^id: xcafe$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_entry_point():
    assert manifest_files() == ["xcafe.yml", "xcafe_scraper.py"]


def test_manifest_requires_the_kvs_family():
    assert re.search(r"^requires:\n- _xscrape_kvs$", manifest_text(), re.M)


def test_yml_declares_every_kvs_action():
    text = (PACKAGE / "xcafe.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert action in text
    assert "xcafe_scraper.py" in text
    assert "--site" in text


def test_entry_point_dispatches_the_site():
    assert 'main_for("xcafe"' in WRAPPER.read_text(encoding="utf-8")


def test_site_key_is_registered_in_the_family():
    spec = importlib.util.spec_from_file_location("xcafe_family_check", FAMILY)
    family = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(family)

    assert "xcafe" in family.SITES

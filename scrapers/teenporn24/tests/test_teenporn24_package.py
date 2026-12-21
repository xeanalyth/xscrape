"""Package wiring for the xscrape TeenPorn24 (KVS) package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
FAMILY = PACKAGE.parent / "_xscrape_kvs" / "kvs_scraper.py"
WRAPPER = PACKAGE / "teenporn24_scraper.py"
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
    assert re.search(r"^id: teenporn24$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_entry_point():
    assert manifest_files() == ["teenporn24.yml", "teenporn24_scraper.py"]


def test_yml_declares_every_kvs_action():
    text = (PACKAGE / "teenporn24.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert action in text
    assert "teenporn24_scraper.py" in text
    assert "--site" in text


def test_entry_point_dispatches_the_site():
    assert 'main_for("teenporn24"' in WRAPPER.read_text(encoding="utf-8")


def test_site_key_is_registered_in_the_family():
    spec = importlib.util.spec_from_file_location(
        "teenporn24_family_check", FAMILY)
    family = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(family)

    assert "teenporn24" in family.SITES
    for url in (
        "https://teenporn24.net/videos/4942/slug/",
        "https://mac.teenporn24.net/videos/4942/slug/",
    ):
        assert family.site_from_url(url) == "teenporn24"
        assert family.is_scene_url("teenporn24", url)

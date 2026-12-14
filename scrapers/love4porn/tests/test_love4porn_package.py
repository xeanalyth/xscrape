"""Package wiring for the xscrape Love4Porn (KVS) package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
FAMILY = PACKAGE.parent / "_xscrape_kvs" / "kvs_scraper.py"
WRAPPER = PACKAGE / "love4porn_scraper.py"
SCENE_ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByQueryFragment",
    "sceneByFragment",
)


def manifest_text():
    return (PACKAGE / "manifest").read_text(encoding="utf-8")


def manifest_files():
    text = manifest_text().split("files:", 1)[1]
    return re.findall(r"^- (.+)$", text, re.M)


def test_manifest_id_matches_directory():
    assert re.search(r"^id: love4porn$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_entry_point():
    assert manifest_files() == ["love4porn.yml", "love4porn_scraper.py"]


def test_yml_declares_every_scene_action():
    text = (PACKAGE / "love4porn.yml").read_text(encoding="utf-8")

    for action in SCENE_ACTIONS:
        assert action in text
    # The site has no real performer data, so no performer actions are wired.
    assert "performerBy" not in text
    assert "love4porn_scraper.py" in text
    assert "--site" in text


def test_entry_point_dispatches_the_site():
    assert 'main_for("love4porn"' in WRAPPER.read_text(encoding="utf-8")


def test_site_key_is_registered_in_the_family():
    spec = importlib.util.spec_from_file_location("love4porn_family_check", FAMILY)
    family = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(family)

    assert "love4porn" in family.SITES
    assert family.SITES["love4porn"].get("solver") is True

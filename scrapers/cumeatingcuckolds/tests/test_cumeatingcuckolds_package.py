"""Package wiring for the xscrape Cum Eating Cuckolds package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "cumeatingcuckolds_scraper.py"
ACTIONS = (
    "sceneByURL",
    "performerByURL",
    "performerByName",
    "performerByFragment",
)


def manifest_text():
    return (PACKAGE / "manifest").read_text(encoding="utf-8")


def test_manifest_id_matches_directory():
    assert re.search(r"^id: cumeatingcuckolds$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    text = manifest_text().split("files:", 1)[1]
    files = re.findall(r"^- (.+)$", text, re.M)
    assert files == ["cumeatingcuckolds.yml", "cumeatingcuckolds_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "cumeatingcuckolds.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert "cumeatingcuckolds_scraper.py" in text


def test_yml_accepts_all_scene_and_performer_paths():
    text = (PACKAGE / "cumeatingcuckolds.yml").read_text(encoding="utf-8")
    for path in (
        "cumeatingcuckolds.com/fhgs/flash/",
        "cumeatingcuckolds.com/fhgs/movies/",
        "cumeatingcuckolds.com/tour/updates/",
        "cumeatingcuckolds.com/tour/models/",
    ):
        assert path in text


def test_scraper_imports_and_url_helpers():
    spec = importlib.util.spec_from_file_location("cec_package", SCRAPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.cumeatingcuckolds.com"
    assert module.is_scene_url(
        "https://www.cumeatingcuckolds.com/fhgs/flash/"
        "nadia-ali/323/1902778")
    assert module.is_scene_url(
        "https://www.cumeatingcuckolds.com/fhgs/movies/"
        "alice-wu/3036")
    assert module.is_scene_url(
        "https://www.cumeatingcuckolds.com/tour/updates/815")
    assert module.is_performer_url(
        "https://www.cumeatingcuckolds.com/tour/models/274")
    assert not module.is_scene_url(
        "https://www.cumeatingcuckolds.com/tour/models/274")
    assert not module.is_performer_url(
        "https://www.cumeatingcuckolds.com/tour/updates/815")

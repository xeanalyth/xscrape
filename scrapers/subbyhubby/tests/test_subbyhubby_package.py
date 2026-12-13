"""Package wiring for the xscrape Subby Hubby package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
WRAPPER = PACKAGE / "subbyhubby_scraper.py"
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
    assert re.search(r"^id: subbyhubby$", manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    assert manifest_files() == ["subbyhubby.yml", "subbyhubby_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "subbyhubby.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert action in text
    assert "subbyhubby_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_yml_accepts_trailer_and_update_urls():
    text = (PACKAGE / "subbyhubby.yml").read_text(encoding="utf-8")
    assert "subbyhubby.com/tour/trailers/" in text
    assert "subbyhubby.com/tour/updates/" in text


def test_scraper_imports():
    spec = importlib.util.spec_from_file_location("subbyhubby_package", WRAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.subbyhubby.com"
    assert module.SCENE_PATH_RE.search(
        "https://www.subbyhubby.com/tour/trailers/Scene.html")
    assert module.MODEL_PATH_RE.search(
        "https://www.subbyhubby.com/tour/models/Name.html")

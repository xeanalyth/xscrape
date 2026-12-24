"""Package wiring for the xscrape JizzBunker package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "jizzbunker_scraper.py"
ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByQueryFragment",
    "sceneByFragment",
)


def manifest_text():
    return (PACKAGE / "manifest").read_text(encoding="utf-8")


def test_manifest_id_matches_directory():
    assert re.search(r"^id: jizzbunker$", manifest_text(), re.M)
    assert re.search(r'^name: "JizzBunker \(XS\)"$', manifest_text(), re.M)


def test_manifest_lists_the_yaml_and_scraper():
    text = manifest_text().split("files:", 1)[1]
    files = re.findall(r"^- (.+)$", text, re.M)
    assert files == ["jizzbunker.yml", "jizzbunker_scraper.py"]


def test_yml_declares_every_action():
    text = (PACKAGE / "jizzbunker.yml").read_text(encoding="utf-8")
    for action in ACTIONS:
        assert action in text
    assert "jizzbunker_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text


def test_yml_accepts_scene_and_embed_paths():
    text = (PACKAGE / "jizzbunker.yml").read_text(encoding="utf-8")
    assert "jizzbunker.com/embed/" in text
    assert "jizzbunker.com/" in text


def test_scraper_imports_and_url_helpers():
    spec = importlib.util.spec_from_file_location("jizzbunker_package", SCRAPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://jizzbunker.com"
    assert module.is_scene_url(
        "https://jizzbunker.com/2014445/slug.html")
    assert module.is_scene_url(
        "https://jizzbunker.com/embed/2014445")
    assert not module.is_scene_url(
        "https://jizzbunker.com/search?query=test")

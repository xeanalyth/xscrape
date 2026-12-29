"""Package wiring for the merged xscrape Youngtek package."""

import importlib.util
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
SCRAPER = PACKAGE / "youngtek_scraper.py"
EMP_PLUGIN = PACKAGE / "yt_dlp_plugins" / "extractor" / "empflix.py"
TNA_PLUGIN = PACKAGE / "yt_dlp_plugins" / "extractor" / "tnaflix.py"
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


def test_manifest_id_and_metadata():
    text = manifest_text()
    assert re.search(r"^id: youngtek$", text, re.M)
    assert re.search(r'^name: "Youngtek \(XS\)"$', text, re.M)
    assert "  category: aggregator\n" in text
    assert "  preferred_phase: 3\n" in text
    for word in ("Youngtek", "EMPFlix", "TNAFlix"):
        assert f"  - {word}\n" in text


def test_manifest_lists_the_yaml_and_scraper():
    assert manifest_files() == ["youngtek.yml", "youngtek_scraper.py"]


def test_yml_declares_every_action_for_both_sites():
    text = (PACKAGE / "youngtek.yml").read_text(encoding="utf-8")

    for action in ACTIONS:
        assert f"{action}:" in text
        assert f"- {action}" in text
    assert "youngtek_scraper.py" in text
    assert "../_xscrape_shared/search_images_scraper.py" in text
    assert "empflix.com/" in text
    assert "tnaflix.com/" in text
    assert "empflix.com/profile/" in text
    assert "empflix.com/fr/profile/" in text
    assert "tnaflix.com/profile/" in text


def test_ytdlp_plugins_are_present():
    assert EMP_PLUGIN.is_file()
    assert TNA_PLUGIN.is_file()
    assert "class EMPFlixIE" in EMP_PLUGIN.read_text(encoding="utf-8")
    assert "class TNAFlixIE" in TNA_PLUGIN.read_text(encoding="utf-8")


def test_scraper_routes_both_sites():
    spec = importlib.util.spec_from_file_location("youngtek_package", SCRAPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BASE == "https://www.empflix.com"
    assert module.SITES["empflix"]["base"] == "https://www.empflix.com"
    assert module.SITES["tnaflix"]["base"] == "https://www.tnaflix.com"
    assert module.is_scene_url(
        "https://www.empflix.com/fr/bigcock-porn/slug/video1840439")
    assert module.is_scene_url(
        "https://www.tnaflix.com/anal-porn/slug/video7555021")
    assert module.is_performer_url(
        "https://www.empflix.com/profile/Amber_Rayne")
    assert module.is_performer_url(
        "https://www.tnaflix.com/profile/lacey-starr")

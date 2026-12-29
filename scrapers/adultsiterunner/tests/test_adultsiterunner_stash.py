import hashlib
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_scraper():
    spec = importlib.util.spec_from_file_location(
        "adultsiterunner_scraper", ROOT / "adultsiterunner_scraper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: network" in manifest
    assert "  preferred_phase: 2" in manifest
    assert "  trigger_words:" in manifest
    assert "supersedes:" in manifest
    assert "- " in manifest


def test_yaml_declares_expected_script_actions():
    text = (ROOT / "adultsiterunner.yml").read_text(encoding="utf-8")
    for action in ('sceneByURL', 'sceneByFragment', 'sceneByQueryFragment', 'performerByURL', 'performerByFragment',):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "action: script" in text
    assert "scrapeXPath" not in text
    assert "scrapeJson" not in text


def test_spec_and_cli_are_present():
    module = _load_scraper()
    assert module.SPEC["name"] == 'AdultSiteRunner'
    for action in ('sceneByURL', 'sceneByFragment', 'sceneByQueryFragment', 'performerByURL', 'performerByFragment',):
        assert action in module.SPEC["actions"]
    assert module._stash_result({"title": "x", "url": "https://example.test/x"})["urls"] == [
        "https://example.test/x"
    ]


def test_fragment_misses_return_empty():
    module = _load_scraper()
    if "sceneByFragment" in module.SPEC["actions"]:
        assert module.run_site_cli is not None
        from xscrape_common import community_scrape
        assert community_scrape.run_action(
            module.SPEC, "sceneByFragment", {"title": ""}, site="adultsiterunner") == {}
    if "performerByFragment" in module.SPEC["actions"]:
        from xscrape_common import community_scrape
        assert community_scrape.run_action(
            module.SPEC, "performerByFragment", {"name": ""}, site="adultsiterunner") == {}


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()

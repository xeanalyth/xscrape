import hashlib
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]


def load_definition():
    return yaml.safe_load((ROOT / "manyvids.yml").read_text(encoding="utf-8"))


def test_scene_search_does_not_return_images():
    definition = load_definition()
    assert "Image" not in definition["jsonScrapers"]["sceneSearch"]["scene"]


def test_scene_scraper_still_returns_images():
    definition = load_definition()
    assert definition["jsonScrapers"]["sceneScraper"]["scene"]["Image"]


def test_scene_actions_are_present():
    definition = load_definition()
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment",
                   "sceneByFragment"):
        assert action in definition


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    assert files == ["manyvids.yml"]
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

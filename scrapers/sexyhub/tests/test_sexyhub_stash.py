"""Tests for the SexyHub package and its shared family wiring."""

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


def test_yaml_declares_expected_stash_actions():
    text = (ROOT / "sexyhub.yml").read_text(encoding="utf-8")
    for action in (
        "galleryByURL",
        "galleryByFragment",
        "sceneByURL",
        "sceneByFragment",
        "sceneByQueryFragment",
        "sceneByName",
        "performerByURL",
        "performerByName",
        "performerByFragment",
    ):
        assert f"{action}:" in text
    assert "--stash" in text
    assert "AyloAPI" not in text
    assert "py_common" not in text


def test_wrapper_selects_the_site_config():
    text = (ROOT / "sexyhub_scraper.py").read_text(encoding="utf-8")
    assert 'main_for("sexyhub")' in text
    assert "AyloAPI" not in text
    assert "py_common" not in text

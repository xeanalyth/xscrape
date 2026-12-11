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
    text = (ROOT / "mypervyfamily.yml").read_text(encoding="utf-8")
    for action in (
        "galleryByURL",
        "galleryByFragment",
        "sceneByURL",
        "sceneByFragment",
        "sceneByName",
        "sceneByQueryFragment",
        "performerByURL",
        "performerByName",
        "performerByFragment",
    ):
        assert f"{action}:" in text
    assert "--stash" in text


def test_wrapper_selects_the_site_config():
    text = (ROOT / "mypervyfamily_scraper.py").read_text(encoding="utf-8")
    assert 'main_for("mypervyfamily")' in text

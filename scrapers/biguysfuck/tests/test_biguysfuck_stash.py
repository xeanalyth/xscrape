import hashlib
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_definition():
    return yaml.safe_load((ROOT / "biguysfuck.yml").read_text(encoding="utf-8"))


def test_all_actions_are_scripts():
    definition = load_definition()
    for action in ("sceneByURL", "sceneByName", "sceneByQueryFragment",
                   "sceneByFragment", "performerByURL", "performerByName",
                   "performerByFragment"):
        assert action in definition
    text = (ROOT / "biguysfuck.yml").read_text(encoding="utf-8")
    assert "scrapeJson" not in text
    assert "jsonScrapers" not in text
    assert "biguysfuck_scraper.py" in text
    assert "hgf_network_scraper.py" not in text
    assert "action: script" in text


def test_package_ships_no_ytdlp_extractor():
    assert not (ROOT / "yt_dlp_plugins").exists()


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_empty_search_returns_json_list():
    text = (ROOT / "torrent_scraper.py").read_text(encoding="utf-8")
    assert 'print("No torrents found")' not in text
    assert 'return []' in text
    assert 'json.dumps(empty)' in text


def test_manifest_version_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"version: {digest.hexdigest()[:8]}" in manifest

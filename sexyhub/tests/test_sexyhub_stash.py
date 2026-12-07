import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_search_does_not_use_sexyhub_token_domain():
    text = (ROOT / "sexyhub_scraper.py").read_text(encoding="utf-8")
    block = text.split("domains = [", 1)[1].split("]", 1)[0]
    assert '"danejones"' in block
    assert '"lesbea"' in block
    assert '"sexyhub"' not in block
    assert "aylo_domains.site_name = _site_name" in text


def test_manifest_version_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"version: {digest.hexdigest()[:8]}" in manifest

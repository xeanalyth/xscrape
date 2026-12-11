import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_search_has_no_yearless_date_parse():
    text = (ROOT / "sugardaddyporn.yml").read_text(encoding="utf-8")
    search = text.split("sceneSearch:", 1)[1].split("sceneFirst:", 1)[0]
    assert "parseDate: Jan 02 2006" not in search
    assert "dateRelease" not in search


def test_query_fragment_searches_by_title():
    text = (ROOT / "sugardaddyporn.yml").read_text(encoding="utf-8")
    block = text.split("sceneByQueryFragment:", 1)[1].split("jsonScrapers:", 1)[0]
    assert "s={title}" in block
    assert 'slug={url}' not in block


def test_filename_search_is_present():
    text = (ROOT / "sugardaddyporn.yml").read_text(encoding="utf-8")
    block = text.split("sceneByFragment:", 1)[1].split("jsonScrapers:", 1)[0]
    assert "search-all" in block
    assert "s={filename}" in block
    assert "sceneFirst" in block


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

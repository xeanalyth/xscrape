import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_query_fragment_uses_title_search():
    text = (ROOT / "pornhub.yml").read_text(encoding="utf-8")
    block = text.split("sceneByQueryFragment:", 1)[1].split("performerByName:", 1)[0]
    assert "pornhub_scraper.py" in block
    assert "scene-by-query-fragment" in block
    assert 'queryURL: "{url}"' not in block


def test_scene_name_cleanup_strips_ids_resolution_and_studio():
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    assert ph.clean_search_query(
        "5184404 PornPros - Two teens play with each other 720p"
    ) == "Two teens play with each other"
    assert ph.clean_search_query("7267835 TEENFIDELITY Lily Adams 1080p") == (
        "Lily Adams"
    )
    assert ph.clean_search_query("1172400") == "1172400"


def test_query_variants_try_helpful_tokens_first():
    import sys

    import pytest

    sys.path.insert(0, str(ROOT))
    pytest.importorskip("py_common")
    import pornhub_scraper as ph

    variants = ph.search_query_variants(
        "5184404 PornPros - Two teens play 720p")
    assert variants[0] == "5184404 PornPros Two teens play 720p"
    assert "PornPros Two teens play" in variants
    assert variants[-1] == "Two teens play"


def test_manifest_version_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"version: {digest.hexdigest()[:8]}" in manifest

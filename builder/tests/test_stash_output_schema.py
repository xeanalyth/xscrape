"""Guards the Stash script-response schema.

Stash logs ``json: unknown field "url"`` for the deprecated singular URL key.
Every script scraper must normalise its final result to ``urls`` (including
nested performers and studios) before writing JSON to Stash.
"""

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
PACKAGES = ROOT / "scrapers"
SKIP_PACKAGES = {"disabled", "_xscrape_shared"}


def _scraper_files():
    for path in sorted(PACKAGES.glob("*/[a-z]*_scraper.py")):
        if path.parent.name in SKIP_PACKAGES:
            continue
        yield path


def test_every_script_normalizes_stash_output():
    missing = []
    for path in _scraper_files():
        text = path.read_text(encoding="utf-8")
        # Family packages keep the normaliser in the shared runtime; their
        # site entry points are thin delegators to main_for()/main().
        if ("from xscrape_aylo import main_for" in text
                or "from kvs_scraper import main_for" in text
                or "from hgf_network_scraper import main" in text):
            continue
        if "def _stash_result(" not in text:
            missing.append(path)
            continue
        body = text.replace("def _stash_result(", "def _normalizer(", 1)
        if "_stash_result(" not in body:
            missing.append(path)
    assert not missing, (
        "script scrapers must pass their Stash result through _stash_result: "
        + ", ".join(str(path) for path in missing))


def test_normalizer_renames_url_recursively():
    spec = importlib.util.spec_from_file_location(
        "xhamster_schema", PACKAGES / "xhamster" / "xhamster_scraper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    result = module._stash_result({
        "title": "Scene",
        "url": "https://example.test/scene",
        "studio": {"name": "Studio", "url": "https://example.test/studio"},
        "performers": [
            {"name": "One", "url": "https://example.test/one"},
            {"name": "Two", "urls": ["https://example.test/two"]},
        ],
        "tags": [
            {"name": "Tag", "url": "https://example.test/tag"},
            {"name": "Other", "urls": ["https://example.test/other"]},
        ],
    })

    assert result["urls"] == ["https://example.test/scene"]
    assert result["studio"]["urls"] == ["https://example.test/studio"]
    assert result["performers"][0]["urls"] == ["https://example.test/one"]
    assert result["performers"][1]["urls"] == ["https://example.test/two"]
    # ScrapedTag has no URL field in Stash.
    assert result["tags"] == [{"name": "Tag"}, {"name": "Other"}]
    assert "url" not in str(result).replace("urls", "")

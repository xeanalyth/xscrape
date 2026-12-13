import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "builder"))

import build_release  # noqa: E402


def test_site_build_writes_feature_page(tmp_path, monkeypatch):
    packages = build_release.discover_packages(build_release.load_config())
    monkeypatch.setattr(
        build_release, "discover_packages",
        lambda _config: {"pornhub": packages["pornhub"]})
    assert build_release.main([
        "--all", "--site", "--output", str(tmp_path),
    ]) == 0
    page = (tmp_path / "index.html").read_text()
    assert 'id="search"' in page
    assert "fetch('scrapers.json'" in page
    entries = json.loads((tmp_path / "scrapers.json").read_text())
    assert any(entry["id"] == "pornhub" for entry in entries)
    assert (tmp_path / "main" / "index.yml").is_file()


def test_full_build_includes_all_packages_and_xscrape_all(tmp_path):
    assert build_release.main([
        "--all", "--output", str(tmp_path), "--local",
    ]) == 0
    catalog = json.loads((tmp_path / "catalog.json").read_text())
    assert "_xscrape_shared" in catalog
    assert "tporn" in catalog
    assert "iporntv" in catalog
    assert "xscrape-all" not in catalog
    index_text = (tmp_path / "index.yml").read_text()
    assert "tporn" in index_text
    assert "xscrape-all" not in index_text
    assert (tmp_path / "release-version.txt").read_text().strip()

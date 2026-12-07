import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import build_release  # noqa: E402


def test_full_build_includes_all_packages_and_xscrape_all(tmp_path):
    assert build_release.main([
        "--all", "--output", str(tmp_path), "--local",
    ]) == 0
    catalog = json.loads((tmp_path / "catalog.json").read_text())
    assert "_xscrape_shared" in catalog
    assert "tporn" in catalog
    assert "torrent" not in catalog
    assert "iporntv" not in catalog
    assert "xscrape-all" not in catalog
    index_text = (tmp_path / "index.yml").read_text()
    assert "tporn" in index_text
    assert "xscrape-all" not in index_text
    assert (tmp_path / "release-version.txt").read_text().strip()

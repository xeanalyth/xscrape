"""Tests for the generated feature matrix and feature page."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "builder"))

import build_feature_matrix  # noqa: E402


def test_parse_manifest_reads_metadata_lists(tmp_path):
    package = tmp_path / "example"
    package.mkdir()
    (package / "manifest").write_text(
        "id: example\n"
        'name: "Example (XS)"\n'
        "metadata:\n"
        "  description: Example site.\n"
        "  scene_urls:\n"
        "  - example.com/video/\n"
        "  performer_urls:\n"
        "  - example.com/model/\n"
        "  scrapes:\n"
        "  - Example Network\n"
        "  category: studio\n"
        "  trigger_words:\n"
        "  - ExampleSite\n"
        "  - Example Site\n"
        "  preferred_phase: 2\n"
        'version: "20260101.000000"\n'
        'date: "2026-01-01 00:00:00"\n',
        encoding="utf-8")
    (package / "example.yml").write_text(
        "name: \"Example (XS)\"\n"
        "sceneByURL:\n"
        "  - action: script\n"
        "    url:\n"
        "      - example.com/video/\n"
        "performerByName:\n"
        "  action: script\n",
        encoding="utf-8")

    manifest = build_feature_matrix.parse_manifest(package)
    assert manifest["metadata"]["scene_urls"] == ["example.com/video/"]
    assert manifest["metadata"]["scrapes"] == ["Example Network"]
    assert manifest["metadata"]["category"] == "studio"
    assert manifest["metadata"]["trigger_words"] == ["ExampleSite", "Example Site"]
    assert manifest["metadata"]["preferred_phase"] == "2"

    name, data = build_feature_matrix.package_rows(package)
    assert name == "Example"
    assert data["sites"] == ["example.com/video/", "example.com/model/"]
    assert data["category"] == "studio"
    assert data["preferredPhase"] == 2
    assert data["triggerWords"] == ["ExampleSite", "Example Site"]
    assert data["actions"]["sceneByURL"] is True
    assert data["actions"]["performerByName"] is True
    assert data["python"] is True
    assert data["lastUpdate"] == "2026-01-01T00:00:00.000Z"


def test_package_sites_fall_back_to_yaml_urls(tmp_path):
    package = tmp_path / "example"
    package.mkdir()
    (package / "manifest").write_text(
        "id: example\n"
        'name: "Example (XS)"\n'
        "metadata:\n"
        "  description: Example site.\n"
        'date: "2026-01-01 00:00:00"\n',
        encoding="utf-8")
    (package / "example.yml").write_text(
        "sceneByURL:\n"
        "  - action: script\n"
        "    url:\n"
        "      - example.com/video/\n"
        "      - example.net/watch/\n"
        "    script:\n"
        "      - python3\n",
        encoding="utf-8")

    _name, data = build_feature_matrix.package_rows(package)
    assert data["sites"] == ["example.com/video/", "example.net/watch/"]


def test_page_data_groups_actions_and_writes_data_file(tmp_path):
    rows, disabled = build_feature_matrix.collect()
    entries = build_feature_matrix.page_data(rows, disabled)
    by_id = {entry["id"]: entry for entry in entries}
    assert by_id["pornhub"]["searchTypes"]["scene"] == {
        "url": True, "name": True, "fragment": True, "queryFragment": True,
    }
    assert by_id["adultfilmindex"]["searchTypes"]["group"]["url"] is True
    assert by_id["adultfilmindex"]["searchTypes"]["scene"]["url"] is False
    assert by_id["pornhub"]["partialTitle"] == "yes"
    assert by_id["pornhub"]["category"] == "aggregator"
    assert by_id["pornhub"]["preferredPhase"] == 3
    assert by_id["kink"]["category"] == "network"
    assert by_id["kink"]["preferredPhase"] == 2
    assert "KinkMen" in by_id["kink"]["triggerWords"]
    assert by_id["adultfilmindex"]["partialTitle"] == "none"

    page = build_feature_matrix.HTML_PAGE.read_text()
    assert 'id="search"' in page
    assert "fetch('scrapers.json'" in page
    assert "scraper-data" not in page
    assert "https://cdn.jsdelivr.net" not in page
    assert "createElement('details')" in page
    assert "<th>Phase</th>" not in page
    assert "preferredPhase" not in page
    assert "aggregator: 'tube'" in page
    assert "marketplace: 'market'" in page
    assert "Tube</strong> — a multi-studio tube site" in page
    assert "Market</strong> — a storefront or clip marketplace" in page
    assert "<th>Wrapper</th>" not in page
    assert "python.textContent = '🧩'" in page
    assert "boolCell(python, item.requires.python, '🐍', '—')" in page
    assert by_id["whoreshub"]["wrapper"] is True
    assert by_id["pornhub"]["wrapper"] is False

    build_feature_matrix.write_site(tmp_path, entries)
    assert json.loads((tmp_path / "scrapers.json").read_text()) == entries
    assert (tmp_path / "index.html").read_text() == page


def test_shared_libraries_are_not_listed():
    rows, disabled = build_feature_matrix.collect()
    entries = build_feature_matrix.page_data(rows, disabled)
    for entry in entries:
        assert not entry["id"].startswith("_"), entry["id"]
    markdown = build_feature_matrix.render_markdown(rows, disabled)
    assert "Shared Library" not in markdown


def test_markdown_uses_the_flat_supported_features_layout():
    rows, disabled = build_feature_matrix.collect()
    markdown = build_feature_matrix.render_markdown(rows, disabled)
    assert ("| Platform | Category | Phase | Python | Stash | "
            "Scene URL | Scene name | Scene fragment | Scene query fragment | "
            "Performer URL | Performer name | Performer fragment | Images URL | "
            "Images fragment | Gallery URL | Gallery fragment | Groups URL | "
            "Partial title | YT-DLP | Notes |" in markdown)
    assert "🧩" in markdown
    assert "🐍" in markdown
    assert "| WhoresHub | tube | 3 | 🧩 | ✓ |" in markdown
    assert "| Pornhub | tube | 3 | 🐍 | ✓ |" in markdown
    assert "| Adult Empire | market | 3 | 🐍 | ✓ |" in markdown
    assert "`marketplace`" not in markdown
    assert "`aggregator`" not in markdown
    header = next(line for line in markdown.splitlines()
                  if line.startswith("| Platform"))
    width = header.count("|")
    for line in markdown.splitlines():
        if line.startswith("| ") and not line.startswith("| Platform"):
            assert line.count("|") == width, line
    assert "Disabled packages" in markdown

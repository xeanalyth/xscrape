"""Tests for the new/adopted scraper workflow tools."""

import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "builder"))

import check_package  # noqa: E402
import community_check  # noqa: E402
import scaffold_package  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_community_roots(monkeypatch):
    monkeypatch.delenv("XSCRAPE_COMMUNITY_SCRAPERS", raising=False)


def _write_community_package(root: Path, name: str, yaml_name: str,
                             patterns: list[str], *, extra_yaml: bool = False):
    package = root / name
    package.mkdir(parents=True, exist_ok=True)
    urls = "\n".join(f"      - {pattern}" for pattern in patterns)
    (package / f"{name}.yml").write_text(
        f'name: "{yaml_name}"\n'
        "sceneByURL:\n"
        "  - action: script\n"
        "    url:\n"
        f"{urls}\n"
        "    script:\n"
        "      - python3\n"
        "      - scraper.py\n",
        encoding="utf-8")
    if extra_yaml:
        (package / "Other.yml").write_text(
            'name: "Other Site"\n'
            "sceneByURL:\n"
            "  - action: script\n"
            "    url:\n"
            "      - other.test/video/\n"
            "    script:\n"
            "      - python3\n"
            "      - Other.py\n",
            encoding="utf-8")
    return package


def test_community_check_matches_name_and_domain(tmp_path):
    root = tmp_path / "community"
    _write_community_package(root, "GoodSiteCommunity", "Good Site",
                             ["goodsite.com/video/"])
    _write_community_package(root, "Unrelated", "Unrelated",
                             ["elsewhere.test/video/"])

    matches = community_check.find_matches(
        names=["GoodSite"], hosts=["goodsite.com"], roots=[root])

    assert len(matches) == 1
    match = matches[0]
    assert match.candidate.path == root / "GoodSiteCommunity" / "GoodSiteCommunity.yml"
    assert any(reason.startswith("name:") for reason in match.reasons)
    assert any(reason.startswith("domain:") for reason in match.reasons)


def test_community_check_cli_json_and_fail_on_match(tmp_path, capsys):
    root = tmp_path / "community"
    _write_community_package(root, "ExampleCommunity", "Example",
                             ["example.test/video/"])
    result = community_check.main([
        "--name", "Example", "--host", "example.test",
        "--root", str(root), "--json", "--fail-on-match",
    ])
    assert result == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["reasons"]


def test_community_check_disable_moves_matching_package(tmp_path, capsys):
    root = tmp_path / "community"
    package = _write_community_package(
        root, "GoodSiteCommunity", "Good Site", ["goodsite.com/video/"])
    keep = _write_community_package(
        root, "Unrelated", "Unrelated", ["elsewhere.test/video/"])
    backup = tmp_path / "backup"
    matches = community_check.find_matches(
        names=["goodsite"], hosts=["goodsite.com"], roots=[root])

    moved = community_check.disable_matches(matches, backup)

    assert moved
    assert not package.exists()
    assert (backup / "GoodSiteCommunity" / "GoodSiteCommunity.yml").is_file()
    assert keep.is_dir()


def test_community_check_disable_moves_only_matched_yaml_in_multi_yaml_package(
        tmp_path):
    root = tmp_path / "community"
    package = _write_community_package(
        root, "Network", "Network One", ["one.test/video/"], extra_yaml=True)
    backup = tmp_path / "backup"
    matches = community_check.find_matches(
        hosts=["one.test"], roots=[root])

    community_check.disable_matches(matches, backup)

    assert (package / "Other.yml").is_file()
    assert not (package / "Network.yml").exists()
    assert (backup / "Network" / "Network.yml").is_file()


def _make_scaffold_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "scrapers").mkdir(parents=True)
    (repo / "builder").mkdir()
    (repo / "docs").mkdir()
    (repo / "scrapers" / "_xscrape_shared").symlink_to(
        ROOT / "scrapers" / "_xscrape_shared", target_is_directory=True)
    (repo / "scrapers" / "_xscrape_kvs").mkdir()
    (repo / "builder" / "packages.toml").write_text(
        "[families]\n"
        'kvs = "_xscrape_kvs"\n'
        'shared = "_xscrape_shared"\n'
        "\n[site_family]\n",
        encoding="utf-8")
    (repo / "builder" / "live_targets.toml").write_text("", encoding="utf-8")
    (repo / "CHANGELOG.md").write_text(
        "## 2026-12-29\n\n"
        "- **NEW SCRAPER: Example Site.** Test.\n",
        encoding="utf-8")
    (repo / "docs" / "SCRAPER-FEATURES.md").write_text(
        "| Example Site |\n", encoding="utf-8")
    return repo


def test_scaffold_creates_valid_package_and_check_passes(tmp_path, capsys):
    repo = _make_scaffold_repo(tmp_path)
    result = scaffold_package.main([
        "--repo-root", str(repo),
        "--id", "example",
        "--name", "Example Site",
        "--host", "example.com",
        "--metadata-only",
        "--live-scene-url", "https://example.com/scene/1/example",
        "--live-search-query", "Example",
    ])
    assert result == 0
    package = repo / "scrapers" / "example"
    manifest = (package / "manifest").read_text(encoding="utf-8")
    assert 'name: "Example Site (XS)"' in manifest
    assert "Metadata-only" in manifest
    assert "  category: aggregator" in manifest
    assert "  preferred_phase: 3" in manifest
    assert "  trigger_words:" in manifest
    assert "  - ExampleSite" in manifest
    assert "  - Example Site" in manifest
    yaml_text = (package / "example.yml").read_text(encoding="utf-8")
    for action in ("sceneByURL", "sceneByName", "sceneByFragment",
                   "sceneByQueryFragment", "galleryByURL",
                   "galleryByFragment", "performerByURL",
                   "performerByName", "performerByFragment"):
        assert f"{action}:" in yaml_text
        assert yaml_text.count(f"--stash\n") >= 1
    assert 'name: "Example Site (XS)"' in yaml_text
    assert (package / "README.md").is_file()

    live = tomllib.loads(
        (repo / "builder" / "live_targets.toml").read_text(encoding="utf-8"))
    target = live["packages"]["example"]
    assert target["scene_url"] == "https://example.com/scene/1/example"
    assert target["search_query"] == "Example"
    assert target["skip_ytdlp"] is True

    report = check_package.check_package(package, repo_root=repo)
    assert report.ok, report.errors + report.warnings


def test_scaffold_records_community_match_and_adoption(tmp_path, capsys):
    repo = _make_scaffold_repo(tmp_path)
    community = tmp_path / "community"
    found = _write_community_package(
        community, "ExampleCommunity", "Example Site",
        ["example.com/video/"])
    result = scaffold_package.main([
        "--repo-root", str(repo),
        "--id", "example",
        "--name", "Example Site",
        "--host", "example.com",
        "--metadata-only",
        "--community-root", str(community),
        "--adopt-from", str(found),
        "--live-scene-url", "https://example.com/video/1/example",
    ])
    assert result == 0
    readme = (repo / "scrapers" / "example" / "README.md").read_text(
        encoding="utf-8")
    assert "Community check" in readme
    assert str(found) in readme
    assert "disabled" in readme.lower()
    report = check_package.check_package(
        repo / "scrapers" / "example", repo_root=repo)
    assert report.ok, report.errors


def test_scaffold_updates_family_mapping_and_ytdlp_stub(tmp_path):
    repo = _make_scaffold_repo(tmp_path)
    result = scaffold_package.main([
        "--repo-root", str(repo),
        "--id", "example",
        "--name", "Example",
        "--host", "example.com",
        "--family", "kvs",
        "--category", "studio",
        "--ytdlp",
        "--live-scene-url", "https://example.com/scene/1/x",
    ])
    assert result == 0
    config = (repo / "builder" / "packages.toml").read_text(encoding="utf-8")
    assert '"example" = "kvs"' in config
    assert (repo / "scrapers" / "example" / "yt_dlp_plugins" /
            "extractor" / "example.py").is_file()
    # Plugin files are not listed in the manifest; the installer merges them
    # from the package tree.
    manifest = (repo / "scrapers" / "example" / "manifest").read_text(
        encoding="utf-8")
    assert "yt_dlp_plugins" not in manifest
    assert "  category: studio" in manifest
    assert "  preferred_phase: 2" in manifest
    report = check_package.check_package(
        repo / "scrapers" / "example", repo_root=repo)
    assert report.ok, report.errors


def test_scaffold_refuses_existing_package_without_force(tmp_path):
    repo = _make_scaffold_repo(tmp_path)
    args = [
        "--repo-root", str(repo), "--id", "example", "--name", "Example",
        "--host", "example.com",
    ]
    assert scaffold_package.main(args) == 0
    assert scaffold_package.main(args) == 2


def test_check_package_reports_missing_readme_and_bad_stash_operation(tmp_path):
    repo = _make_scaffold_repo(tmp_path)
    assert scaffold_package.main([
        "--repo-root", str(repo),
        "--id", "example",
        "--name", "Example Site",
        "--host", "example.com",
        "--metadata-only",
        "--live-scene-url", "https://example.com/scene/1/example",
    ]) == 0
    package = repo / "scrapers" / "example"
    (package / "README.md").unlink()
    yaml_path = package / "example.yml"
    text = yaml_path.read_text(encoding="utf-8")
    yaml_path.write_text(text.replace("      - sceneByURL", "      - scene-by-url", 1),
                         encoding="utf-8")
    report = check_package.check_package(package, repo_root=repo)
    assert not report.ok
    joined = "\n".join(report.errors)
    assert "README.md" in joined
    assert "expected sceneByURL" in joined


def test_check_package_validates_manifest_metadata(tmp_path):
    repo = _make_scaffold_repo(tmp_path)
    assert scaffold_package.main([
        "--repo-root", str(repo),
        "--id", "example",
        "--name", "Example Site",
        "--host", "example.com",
        "--metadata-only",
        "--live-scene-url", "https://example.com/scene/1/example",
    ]) == 0
    package = repo / "scrapers" / "example"
    manifest_path = package / "manifest"
    text = manifest_path.read_text(encoding="utf-8")
    text = text.replace("  category: aggregator", "  category: aggregator")
    text = text.replace("  preferred_phase: 3", "  preferred_phase: 2")
    text = text.replace("  - Example Site", "  - ExampleSite")
    manifest_path.write_text(text, encoding="utf-8")
    report = check_package.check_package(package, repo_root=repo)
    joined = "\n".join(report.errors)
    assert "preferred_phase for category aggregator must be 3" in joined
    assert "duplicate keywords" in joined


def test_check_package_validates_supersedes_manifest(tmp_path):
    repo = _make_scaffold_repo(tmp_path)
    assert scaffold_package.main([
        "--repo-root", str(repo),
        "--id", "example",
        "--name", "Example Site",
        "--host", "example.com",
        "--metadata-only",
        "--live-scene-url", "https://example.com/scene/1/example",
    ]) == 0
    manifest_path = repo / "scrapers" / "example" / "manifest"
    text = manifest_path.read_text(encoding="utf-8")
    valid = text.replace(
        "files:\n",
        "supersedes:\n"
        "  xscrape:\n"
        "    - old-example\n"
        "  community:\n"
        "    - ExampleCommunity\n"
        "files:\n",
        1)
    manifest_path.write_text(valid, encoding="utf-8")
    report = check_package.check_package(
        repo / "scrapers" / "example", repo_root=repo)
    assert report.ok, report.errors

    invalid = text.replace(
        "files:\n",
        "supersedes:\n"
        "  other:\n"
        "    - ExampleCommunity\n"
        "  community: []\n"
        "files:\n",
        1)
    manifest_path.write_text(invalid, encoding="utf-8")
    report = check_package.check_package(
        repo / "scrapers" / "example", repo_root=repo)
    joined = "\n".join(report.errors)
    assert "unknown key 'other'" in joined
    assert "supersedes.community must be a non-empty list" in joined


def test_scaffold_rejects_inconsistent_preferred_phase(tmp_path):
    repo = _make_scaffold_repo(tmp_path)
    result = scaffold_package.main([
        "--repo-root", str(repo),
        "--id", "example",
        "--name", "Example Site",
        "--host", "example.com",
        "--category", "studio",
        "--preferred-phase", "3",
    ])
    assert result == 2


def test_scaffold_accepts_network_category_in_phase_two(tmp_path):
    repo = _make_scaffold_repo(tmp_path)
    assert scaffold_package.main([
        "--repo-root", str(repo),
        "--id", "example",
        "--name", "Example Network",
        "--host", "example.com",
        "--category", "network",
        "--metadata-only",
        "--live-scene-url", "https://example.com/scene/1/example",
    ]) == 0
    package = repo / "scrapers" / "example"
    manifest = (package / "manifest").read_text(encoding="utf-8")
    assert "  category: network" in manifest
    assert "  preferred_phase: 2" in manifest
    report = check_package.check_package(package, repo_root=repo)
    assert report.ok, report.errors
    assert scaffold_package.main([
        "--repo-root", str(repo),
        "--id", "example",
        "--name", "Example Network",
        "--host", "example.com",
        "--category", "network",
        "--preferred-phase", "3",
        "--force",
    ]) == 2


def test_check_package_accepts_driver_yaml_metadata(tmp_path):
    repo = _make_scaffold_repo(tmp_path)
    assert scaffold_package.main([
        "--repo-root", str(repo),
        "--id", "example",
        "--name", "Example Site",
        "--host", "example.com",
        "--metadata-only",
        "--live-scene-url", "https://example.com/scene/1/example",
    ]) == 0
    package = repo / "scrapers" / "example"
    yaml_path = package / "example.yml"
    yaml_path.write_text(
        yaml_path.read_text(encoding="utf-8")
        + "driver:\n"
        "  headers:\n"
        "    - Key: User-Agent\n"
        "      Value: test\n",
        encoding="utf-8")
    manifest_path = package / "manifest"
    manifest_text = manifest_path.read_text(encoding="utf-8")
    digest = hashlib.sha256()
    for name in re.findall(r"^- (\S+)$", manifest_text, re.M):
        digest.update((package / name).read_bytes())
    manifest_path.write_text(
        re.sub(r"^content_hash: .*$",
               f"content_hash: {digest.hexdigest()}",
               manifest_text, count=1, flags=re.M),
        encoding="utf-8")
    report = check_package.check_package(package, repo_root=repo)
    assert report.ok, report.errors


def test_check_package_rejects_wrong_action_shapes(tmp_path):
    repo = _make_scaffold_repo(tmp_path)
    assert scaffold_package.main([
        "--repo-root", str(repo),
        "--id", "example",
        "--name", "Example Site",
        "--host", "example.com",
        "--metadata-only",
        "--live-scene-url", "https://example.com/scene/1/example",
    ]) == 0
    package = repo / "scrapers" / "example"
    yaml_path = package / "example.yml"
    text = yaml_path.read_text(encoding="utf-8")
    text = text.replace("sceneByName:\n  action: script\n  script:\n",
                        "sceneByName:\n  - action: script\n    script:\n")
    text = text.replace("  - action: script\n    url:\n      - example.com/",
                        "  - action: script\n    script:\n      - python3\n      - x\n    unused_url:\n      - example.com/", 1)
    yaml_path.write_text(text, encoding="utf-8")
    report = check_package.check_package(package, repo_root=repo)
    joined = "\n".join(report.errors)
    assert "sceneByName must be a single mapping, not a sequence" in joined
    assert "sceneByURL must declare a url filter" in joined

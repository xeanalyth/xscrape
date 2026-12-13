"""Tests for tools/select_packages.py."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import select_packages  # noqa: E402


def test_all_includes_shared_and_every_site():
    names = select_packages.resolve(None)

    assert names[0] == "_xscrape_shared"
    assert "pornhub" in names
    assert "kvs" in names
    assert not any(name.endswith("-legacy") for name in names)


def test_subset_adds_shared_and_family():
    names = select_packages.resolve(["pornhub"])

    assert names[:2] == ["_xscrape_shared", "_xscrape_aylo"]
    assert "pornhub" in names
    assert "kvs" not in names


def test_name_matching_is_case_insensitive_and_accepts_ids():
    by_directory = select_packages.resolve(["PORNHUB"])
    by_id = select_packages.resolve(["BangBros"])

    assert "pornhub" in by_directory
    assert "bangbros" in by_id
    assert "_xscrape_aylo" in by_id


def test_unknown_package_is_an_error():
    with pytest.raises(select_packages.SelectionError):
        select_packages.resolve(["not-a-site"])


def test_manifest_files_lists_yaml_and_scripts():
    files = select_packages.manifest_files(ROOT / "scrapers" / "kvs")

    assert "kvs_scraper.py" in files
    assert sum(path.endswith(".yml") for path in files) > 1


def test_manifest_files_for_single_yaml_package():
    files = select_packages.manifest_files(ROOT / "scrapers" / "pornhub")

    assert files == ["pornhub.yml", "pornhub_scraper.py"]


def test_manifest_id_cli_resolves_directory_or_id():
    import subprocess

    tool = ROOT / "tools" / "select_packages.py"
    for name in ("pornhub", "Pornhub"):
        result = subprocess.run(
            [sys.executable, str(tool), "--id", name],
            capture_output=True, text=True, check=False)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "pornhub"


def test_family_map_reads_site_mappings():
    mapping = select_packages.family_map()

    assert mapping["pornhub"] == "aylo"
    assert mapping["01tube"] == "spa"


def test_has_extractors_matches_package_layout():
    assert select_packages.has_extractors(ROOT / "scrapers" / "pornhub")
    assert not select_packages.has_extractors(
        ROOT / "scrapers" / "adultfilmindex")


def test_manifest_ids_are_lowercase_package_directories():
    """A manifest id is the lowercase repository and install directory."""
    for directory in select_packages.package_directories(ROOT / "scrapers"):
        pid = select_packages.manifest_id(directory)
        assert pid == directory.name, (
            f"{directory}: manifest id {pid!r} must equal the directory name")
        assert pid == pid.lower(), f"{directory}: manifest id must be lowercase"

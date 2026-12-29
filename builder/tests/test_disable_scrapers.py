"""Tests for tools/disable_scrapers.py and manifest supersedes data."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import disable_scrapers  # noqa: E402
import select_packages  # noqa: E402


def _write_package(directory: Path, package_id: str, name: str,
                   yaml_name: str = "") -> None:
    directory.mkdir(parents=True)
    (directory / "manifest").write_text(
        f"id: {package_id}\nname: {name}\nfiles:\n- {package_id}.yml\n",
        encoding="utf-8")
    (directory / f"{package_id}.yml").write_text(
        f"name: {yaml_name or name}\n", encoding="utf-8")


def test_disable_community_moves_whole_package(tmp_path):
    scrapers = tmp_path / "scrapers"
    disabled = tmp_path / "scrapers-disabled"
    community = scrapers / "community" / "FreeonesCommunity"
    _write_package(community, "FreeonesCommunity", "FreeonesCommunity")
    keep = scrapers / "community" / "Unrelated"
    _write_package(keep, "Unrelated", "Unrelated")

    disable_scrapers.disable_scrapers(
        scrapers, disabled, community=["freeonescommunity"])

    assert not community.exists()
    assert (disabled / "community" / "FreeonesCommunity" /
            "FreeonesCommunity.yml").is_file()
    assert keep.is_dir()


def test_disable_community_moves_only_matched_yaml_in_multi_yaml_package(
        tmp_path):
    scrapers = tmp_path / "scrapers"
    disabled = tmp_path / "scrapers-disabled"
    package = scrapers / "community" / "Network"
    package.mkdir(parents=True)
    (package / "manifest").write_text(
        "id: Network\nname: Network\n", encoding="utf-8")
    (package / "One.yml").write_text('name: "One"\n', encoding="utf-8")
    (package / "Other.yml").write_text('name: "Other"\n', encoding="utf-8")

    disable_scrapers.disable_scrapers(
        scrapers, disabled, community=["One"])

    assert not (package / "One.yml").exists()
    assert (package / "Other.yml").is_file()
    assert (disabled / "community" / "Network" / "One.yml").is_file()


def test_disable_xscrape_moves_superseded_package_directory(tmp_path):
    scrapers = tmp_path / "scrapers"
    disabled = tmp_path / "scrapers-disabled"
    old = scrapers / "xscrape" / "hotguysfuck"
    _write_package(old, "hotguysfuck", "Hot Guys Fuck")
    keep = scrapers / "xscrape" / "pornhub"
    _write_package(keep, "pornhub", "Pornhub")

    disable_scrapers.disable_scrapers(
        scrapers, disabled, xscrape=["HotGuysFuck"])

    assert not old.exists()
    assert (disabled / "xscrape" / "hotguysfuck" / "manifest").is_file()
    assert keep.is_dir()


def test_disable_dry_run_changes_nothing(tmp_path, capsys):
    scrapers = tmp_path / "scrapers"
    disabled = tmp_path / "scrapers-disabled"
    package = scrapers / "community" / "Pornbox"
    _write_package(package, "Pornbox", "Pornbox")

    disable_scrapers.disable_scrapers(
        scrapers, disabled, community=["Pornbox"], dry_run=True)

    assert package.is_dir()
    assert not disabled.exists()
    assert "would disable community scraper" in capsys.readouterr().out


def test_disable_uses_unique_destination_name(tmp_path):
    scrapers = tmp_path / "scrapers"
    disabled = tmp_path / "scrapers-disabled"
    package = scrapers / "community" / "Pornbox"
    _write_package(package, "Pornbox", "Pornbox")
    existing = disabled / "community" / "Pornbox"
    _write_package(existing, "Pornbox", "Pornbox")

    disable_scrapers.disable_scrapers(
        scrapers, disabled, community=["Pornbox"])

    assert not package.exists()
    assert existing.is_dir()
    assert (disabled / "community" / "Pornbox.1" / "manifest").is_file()


def test_repository_manifests_declare_expected_supersedes():
    adulttime = select_packages.manifest_supersedes(
        ROOT / "scrapers" / "adulttime")
    assert set(adulttime["xscrape"]) >= {
        "21sextury", "burningangel", "femalesubmission"}
    assert set(adulttime["community"]) >= {
        "AdultTime", "EvilAngel", "GenderXFilms", "TabooHeat"}

    blurredmedia = select_packages.manifest_supersedes(
        ROOT / "scrapers" / "blurredmedia")
    assert set(blurredmedia["xscrape"]) == {
        "biguysfuck", "gayhoopla", "hotguysfuck", "hotguyshouse",
        "sugardaddyporn"}
    assert set(blurredmedia["community"]) == {
        "BiGuysFuck", "HotGuysFuck", "SugarDaddyPorn"}

    reptyle = select_packages.manifest_supersedes(
        ROOT / "scrapers" / "reptyle")
    assert set(reptyle["xscrape"]) == {"familystrokes", "teamskeet"}
    assert reptyle["community"] == ["Reptyle"]

    youngtek = select_packages.manifest_supersedes(
        ROOT / "scrapers" / "youngtek")
    assert set(youngtek["xscrape"]) == {"empflix", "tnaflix"}

    for directory in select_packages.package_directories(ROOT / "scrapers"):
        supersedes = select_packages.manifest_supersedes(directory)
        for kind, names in supersedes.items():
            assert len(names) == len(set(name.casefold() for name in names)), (
                f"{directory.name}: duplicate supersedes.{kind} entry")

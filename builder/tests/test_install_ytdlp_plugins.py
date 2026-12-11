import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import install_ytdlp_plugins as installer  # noqa: E402


def _package(root: Path, name: str, files: dict[str, str]) -> None:
    for relative, text in files.items():
        path = root / name / "yt_dlp_plugins" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def test_install_merges_every_package_into_one_bundle(tmp_path):
    packages = tmp_path / "scrapers"
    _package(packages, "alpha", {"extractor/alpha.py": "class AlphaIE: pass\n"})
    _package(packages, "beta", {
        "extractor/beta.py": "class BetaIE: pass\n",
        "extractor/_shared.py": "VALUE = 1\n",
    })

    target = tmp_path / "plugins"
    # Per-site directories written by earlier versions of the installer.
    (target / "alpha" / "yt_dlp_plugins").mkdir(parents=True)
    (target / "beta" / "yt_dlp_plugins").mkdir(parents=True)
    unrelated = target / "someone-else" / "yt_dlp_plugins"
    unrelated.mkdir(parents=True)

    sources = installer.plugin_sources(packages)
    modules = installer.plugin_modules(sources)
    count, removed = installer.install(sources, modules, target, dry_run=False)

    assert count == 3
    assert removed == 2
    merged = target / "xscrape" / "yt_dlp_plugins"
    assert (merged / "extractor" / "alpha.py").is_file()
    assert (merged / "extractor" / "beta.py").is_file()
    assert (merged / "extractor" / "_shared.py").is_file()
    assert not (target / "alpha").exists()
    assert not (target / "beta").exists()
    assert unrelated.is_dir(), "unrelated plugin packages must be left alone"
    # The staging directory is gone, not left beside the bundle.
    assert sorted(p.name for p in target.iterdir()) == ["someone-else", "xscrape"]


def test_install_dry_run_changes_nothing(tmp_path):
    packages = tmp_path / "scrapers"
    _package(packages, "alpha", {"extractor/alpha.py": "class AlphaIE: pass\n"})
    target = tmp_path / "plugins"
    (target / "alpha" / "yt_dlp_plugins").mkdir(parents=True)

    sources = installer.plugin_sources(packages)
    modules = installer.plugin_modules(sources)
    count, removed = installer.install(sources, modules, target, dry_run=True)

    assert count == 1
    assert removed == 1
    assert not (target / "xscrape").exists()
    assert (target / "alpha" / "yt_dlp_plugins").is_dir()


def test_install_rejects_shadowed_plugin_files(tmp_path):
    packages = tmp_path / "scrapers"
    _package(packages, "alpha", {"extractor/same.py": "class AlphaIE: pass\n"})
    _package(packages, "beta", {"extractor/same.py": "class BetaIE: pass\n"})

    sources = installer.plugin_sources(packages)
    with pytest.raises(ValueError, match="shadow"):
        installer.plugin_modules(sources)


def test_install_replaces_previous_bundle_without_stale_modules(tmp_path):
    packages = tmp_path / "scrapers"
    _package(packages, "alpha", {"extractor/alpha.py": "class AlphaIE: pass\n"})
    target = tmp_path / "plugins"
    target.mkdir()
    stale = target / "xscrape" / "yt_dlp_plugins" / "extractor" / "gone.py"
    stale.parent.mkdir(parents=True)
    stale.write_text("class GoneIE: pass\n", encoding="utf-8")

    sources = installer.plugin_sources(packages)
    installer.install(sources, installer.plugin_modules(sources), target,
                      dry_run=False)

    assert (target / "xscrape" / "yt_dlp_plugins" / "extractor" / "alpha.py").is_file()
    assert not stale.exists()


def test_ignores_build_artifacts(tmp_path):
    packages = tmp_path / "scrapers"
    _package(packages, "alpha", {
        "extractor/alpha.py": "class AlphaIE: pass\n",
        "extractor/__pycache__/alpha.cpython-313.pyc": "junk",
        "extractor/alpha.pyc": "junk",
    })
    modules = installer.plugin_modules(installer.plugin_sources(packages))
    assert list(modules) == ["extractor/alpha.py"]

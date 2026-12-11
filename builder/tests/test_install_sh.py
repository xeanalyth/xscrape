"""End-to-end checks for the unified installer's local mode."""

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "install.sh"


def run(*args, env=None):
    return subprocess.run(
        [str(INSTALLER), *args],
        capture_output=True, text=True, check=False,
        env={**os.environ, **(env or {})},
    )


def test_no_arguments_prints_usage_and_fails():
    result = run()

    assert result.returncode == 2
    assert "--stash-local PATH" in result.stderr
    assert "--stash-container NAME" in result.stderr


def test_help_succeeds():
    result = run("--help")

    assert result.returncode == 0
    assert "--stash-plugins DIR" in result.stdout
    assert "--scrapers LIST" in result.stdout


def test_local_install_copies_selected_package_and_families(tmp_path):
    result = run(
        "--stash-local", str(tmp_path),
        "--scrapers", "pornhub",
        "--no-ytdlp", "--no-reload", "--skip-deps",
    )

    assert result.returncode == 0, result.stderr
    installed = tmp_path / "scrapers" / "xscrape"
    assert (installed / "pornhub" / "pornhub.yml").is_file()
    assert (installed / "pornhub" / "pornhub_scraper.py").is_file()
    assert (installed / "pornhub" / "manifest").is_file()
    assert (installed / "_xscrape_shared" / "xscrape_common").is_dir()
    assert (installed / "_xscrape_aylo" / "xscrape_aylo.py").is_file()
    # Nothing outside the selection is installed.
    assert not (installed / "kvs").exists()
    assert (installed / "pornhub" / "README.md").is_file()
    assert not (tmp_path / "plugins").exists()


def test_local_install_replaces_stale_yaml_variant(tmp_path):
    package = tmp_path / "scrapers" / "xscrape" / "pornhub"
    package.mkdir(parents=True)
    (package / "pornhub-script.yml").write_text("old: true\n", encoding="utf-8")

    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "pornhub",
        "--no-ytdlp", "--no-reload", "--skip-deps",
    )

    assert result.returncode == 0, result.stderr
    assert not (package / "pornhub-script.yml").exists()
    assert (package / "pornhub.yml").is_file()


def test_local_install_removes_case_variant_directory(tmp_path):
    duplicate = tmp_path / "scrapers" / "xscrape" / "Pornhub"
    duplicate.mkdir(parents=True)
    (duplicate / "stale.yml").write_text("old: true\n", encoding="utf-8")

    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "pornhub",
        "--no-ytdlp", "--no-reload", "--skip-deps",
    )

    assert result.returncode == 0, result.stderr
    assert not duplicate.exists()
    assert (tmp_path / "scrapers" / "xscrape" / "pornhub").is_dir()


def test_unknown_package_fails_before_writing(tmp_path):
    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "not-a-site",
        "--no-ytdlp", "--no-reload", "--skip-deps",
    )

    assert result.returncode == 2
    assert "unknown scraper package" in result.stderr
    assert not (tmp_path / "scrapers").exists()


def test_stash_plugin_install(tmp_path):
    source = tmp_path / "plugin-source"
    plugin = source / "sample"
    plugin.mkdir(parents=True)
    (plugin / "plugin.yml").write_text("id: sample\n", encoding="utf-8")
    (plugin / "sample.py").write_text("print('sample')\n", encoding="utf-8")

    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "none",
        "--no-ytdlp", "--no-reload", "--skip-deps",
        "--stash-plugins", str(source),
    )

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "plugins" / "sample" / "plugin.yml").is_file()
    assert (tmp_path / "plugins" / "sample" / "sample.py").is_file()


def test_extractor_install_into_explicit_directory(tmp_path):
    extractors = tmp_path / "ytdlp"

    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "none",
        "--ytdlp-dir", str(extractors), "--no-reload", "--skip-deps",
    )

    assert result.returncode == 0, result.stderr
    bundle = extractors / "xscrape" / "yt_dlp_plugins"
    assert bundle.is_dir()
    assert any(bundle.rglob("*.py"))

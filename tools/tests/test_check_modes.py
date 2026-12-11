"""Tests for the manifest and documentation --check modes."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import build_feature_matrix  # noqa: E402
import build_release  # noqa: E402


def test_release_check_passes_on_repository():
    assert build_release.main(["--check"]) == 0


def test_release_check_reports_every_stale_manifest(tmp_path, monkeypatch):
    for name in ("one", "two"):
        package = tmp_path / name
        package.mkdir()
        (package / "payload.txt").write_text(name, encoding="utf-8")
        (package / "manifest").write_text(
            f"id: {name}\nname: {name}\nversion: deadbeef\n"
            "files:\n- payload.txt\n",
            encoding="utf-8")
    monkeypatch.setattr(build_release, "PACKAGES", tmp_path)

    with pytest.raises(build_release.BuildError) as excinfo:
        build_release.discover_packages({})

    message = str(excinfo.value)
    assert "one: manifest version" in message
    assert "two: manifest version" in message


def test_feature_matrix_check_passes_on_repository():
    assert build_feature_matrix.main(check=True) == 0


def test_feature_matrix_check_detects_stale_file(tmp_path, monkeypatch):
    output = tmp_path / "SUPPORTED-FEATURES.md"
    output.write_text("stale\n", encoding="utf-8")
    monkeypatch.setattr(build_feature_matrix, "OUTPUT", output)
    assert build_feature_matrix.main(check=True) == 1

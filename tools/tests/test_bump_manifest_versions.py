"""Tests for tools/bump_manifest_versions.py."""

import datetime as dt
import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import bump_manifest_versions as bump  # noqa: E402


def _write_package(root, name="demo", version="00000000", payload=b"one"):
    directory = root / name
    directory.mkdir()
    (directory / "demo.yml").write_bytes(payload)
    manifest = directory / "manifest"
    manifest.write_text(
        "id: demo\n"
        "name: Demo\n"
        f"version: {version}\n"
        'date: "2026-01-01 00:00:00"\n'
        "files:\n"
        "- demo.yml\n",
        encoding="utf-8")
    return directory, manifest


def _hash(payload):
    return hashlib.sha256(payload).hexdigest()[:8]


def test_bump_updates_stale_version_and_date(tmp_path):
    directory, manifest = _write_package(tmp_path, payload=b"new payload")
    expected = _hash(b"new payload")

    changed = bump.bump(tmp_path, write=True, now=dt.datetime(2026, 12, 10, 1, 2, 3))

    assert [(item.directory.name, item.expected) for item in changed] == [("demo", expected)]
    text = manifest.read_text(encoding="utf-8")
    assert f"version: {expected}" in text
    assert 'date: "2026-12-10 01:02:03"' in text
    assert bump.bump(tmp_path, write=True) == []


def test_default_date_is_utc(tmp_path):
    from datetime import timedelta, timezone

    _, manifest = _write_package(tmp_path, payload=b"new payload")
    before = dt.datetime.now(timezone.utc).replace(tzinfo=None)
    bump.bump(tmp_path, write=True)
    after = dt.datetime.now(timezone.utc).replace(tzinfo=None)

    text = manifest.read_text(encoding="utf-8")
    import re
    stamp = re.search(r'^date: "(.+?)"$', text, re.M).group(1)
    parsed = dt.datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
    assert before - timedelta(seconds=5) <= parsed <= after + timedelta(seconds=5)


def test_matching_version_is_untouched(tmp_path):
    payload = b"same"
    _, manifest = _write_package(
        tmp_path, version=_hash(payload), payload=payload)
    before = manifest.read_text(encoding="utf-8")

    assert bump.bump(tmp_path, write=True) == []
    assert manifest.read_text(encoding="utf-8") == before


def test_check_mode_reports_without_writing(tmp_path):
    _, manifest = _write_package(tmp_path, payload=b"changed")
    before = manifest.read_text(encoding="utf-8")

    changed = bump.bump(tmp_path, write=False)

    assert len(changed) == 1
    assert manifest.read_text(encoding="utf-8") == before


def test_legacy_and_non_hash_versions_are_skipped(tmp_path):
    _write_package(tmp_path, name="demo-legacy", payload=b"x")
    _write_package(tmp_path, name="semver", version="1.2.3", payload=b"y")

    assert bump.bump(tmp_path, write=False) == []

"""Tests for builder/bump_manifest_versions.py."""

import datetime as dt
import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "builder"))

import bump_manifest_versions as bump  # noqa: E402


def _hash(payload):
    return hashlib.sha256(payload).hexdigest()


def _write_package(root, name="demo", version="a1332547",
                   date="2026-01-01 00:00:00", content_hash=None,
                   payload=b"one"):
    directory = root / name
    directory.mkdir()
    (directory / "demo.yml").write_bytes(payload)
    manifest = directory / "manifest"
    lines = [
        "id: demo",
        "name: Demo",
        f'version: "{version}"',
        f'date: "{date}"',
    ]
    if content_hash is not None:
        lines.append(f"content_hash: {content_hash}")
    lines.extend(["files:", "- demo.yml"])
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return directory, manifest


def test_bump_updates_changed_package_and_date(tmp_path):
    old_hash = _hash(b"old payload")
    _, manifest = _write_package(
        tmp_path, content_hash=old_hash, payload=b"new payload")
    now = dt.datetime(2026, 12, 10, 1, 2, 3)

    changed = bump.bump(tmp_path, write=True, now=now)

    assert len(changed) == 1
    assert changed[0].expected_version == "20261210.010203"
    text = manifest.read_text(encoding="utf-8")
    assert 'version: "20261210.010203"' in text
    assert 'date: "2026-12-10 01:02:03"' in text
    assert f"content_hash: {_hash(b'new payload')}" in text
    assert bump.bump(tmp_path, write=True) == []


def test_matching_hash_is_untouched(tmp_path):
    payload = b"same"
    _, manifest = _write_package(
        tmp_path, content_hash=_hash(payload), payload=payload)
    before = manifest.read_text(encoding="utf-8")

    assert bump.bump(tmp_path, write=True) == []
    assert manifest.read_text(encoding="utf-8") == before


def test_migration_derives_version_from_existing_date(tmp_path):
    _, manifest = _write_package(
        tmp_path, version="deadbeef", date="2026-03-04 05:06:07",
        payload=b"new payload")

    changed = bump.bump(
        tmp_path, write=True, now=dt.datetime(2026, 12, 10, 1, 2, 3))

    assert len(changed) == 1
    text = manifest.read_text(encoding="utf-8")
    assert 'version: "20260304.050607"' in text
    assert 'date: "2026-03-04 05:06:07"' in text
    assert f"content_hash: {_hash(b'new payload')}" in text


def test_same_second_bump_moves_date_forward(tmp_path):
    _, manifest = _write_package(
        tmp_path, date="2026-12-10 01:02:03",
        content_hash=_hash(b"old payload"), payload=b"new payload")

    bump.bump(tmp_path, write=True,
              now=dt.datetime(2026, 12, 10, 1, 2, 3))

    text = manifest.read_text(encoding="utf-8")
    assert 'version: "20261210.010204"' in text
    assert 'date: "2026-12-10 01:02:04"' in text


def test_check_mode_reports_without_writing(tmp_path):
    _, manifest = _write_package(
        tmp_path, content_hash=_hash(b"old payload"), payload=b"changed")
    before = manifest.read_text(encoding="utf-8")

    changed = bump.bump(tmp_path, write=False)

    assert len(changed) == 1
    assert manifest.read_text(encoding="utf-8") == before


def test_legacy_and_missing_files_are_skipped(tmp_path):
    _write_package(tmp_path, name="demo-legacy", payload=b"x")
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "manifest").write_text(
        "id: empty\nname: Empty\nversion: \"20260101.000000\"\n"
        'date: "2026-01-01 00:00:00"\nfiles: []\n',
        encoding="utf-8")

    assert bump.bump(tmp_path, write=False) == []

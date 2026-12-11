#!/usr/bin/env python3
"""Recompute date-based package versions and their content hashes.

Each manifest declares:

    version: 20261211.183000          # UTC date+time, ``YYYYMMDD.HHMMSS``
    date: "2026-12-11 18:30:00"       # same instant, Stash's format
    content_hash: <sha256>            # hash over the manifest ``files``

Stash decides whether an installed package is upgradable by comparing ``date``
(strictly newer wins), so ``version`` and ``date`` always describe the same
instant. ``content_hash`` is what this tool uses to detect a real change; a
matching hash leaves the manifest untouched, so a routine run does not bump
every package.

When a package changes, both ``version`` and ``date`` move to the current UTC
time. The new timestamp is forced to be at least one second after the previous
``date`` so two bumps in the same second still produce a newer package. A
manifest that predates this scheme is migrated in place: its existing date is
kept and the version is derived from it, avoiding a mass re-download.

Usage:
    python3 builder/bump_manifest_versions.py            # write changed versions
    python3 builder/bump_manifest_versions.py --check    # fail if any are stale
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import pathlib
import re
import sys
from typing import Iterator, List, NamedTuple, Optional

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a test dependency
    yaml = None

ROOT = pathlib.Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "scrapers"
SKIP_NAMES = {"disabled", "__pycache__"}
VERSION_RE = re.compile(r"^version:\s*(\S+)\s*$", re.M)
DATE_RE = re.compile(r"^date:.*$", re.M)
HASH_RE = re.compile(r"^content_hash:\s*(\S+)\s*$", re.M)
VERSION_FORMAT = "%Y%m%d.%H%M%S"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
VERSION_PATTERN = re.compile(r"^\d{8}\.\d{6}$")


class PackageVersion(NamedTuple):
    directory: pathlib.Path
    current_version: str
    expected_version: str
    expected_date: str
    current_hash: str
    expected_hash: str


def read_manifest(path: pathlib.Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        # BaseLoader keeps every scalar as a string; safe_load turns a
        # numeric value such as 20261211.183000 into a float.
        data = yaml.load(text, Loader=yaml.BaseLoader)
        if isinstance(data, dict):
            return data
    data = {}
    for line in text.splitlines():
        if line.startswith(("id:", "version:", "date:", "content_hash:")):
            key, value = line.split(":", 1)
            data[key] = value.strip().strip("\"'")
    return data


def content_hash(directory: pathlib.Path, files: List[str]) -> str:
    digest = hashlib.sha256()
    for name in files:
        digest.update((directory / str(name)).read_bytes())
    return digest.hexdigest()


def parse_date(value: str) -> Optional[dt.datetime]:
    text = value.strip().strip("\"'")
    try:
        return dt.datetime.strptime(text, DATE_FORMAT)
    except ValueError:
        return None


def compact(stamp: dt.datetime) -> str:
    return stamp.strftime(VERSION_FORMAT)


def next_stamp(now: dt.datetime, previous: Optional[dt.datetime]) -> dt.datetime:
    """Return ``now`` (to the second), forced forward of ``previous``."""
    stamp = now.replace(microsecond=0)
    if previous is not None and stamp <= previous:
        stamp = previous + dt.timedelta(seconds=1)
    return stamp


def package_versions(root: pathlib.Path,
                     now: Optional[dt.datetime] = None
                     ) -> Iterator[PackageVersion]:
    current_now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    for directory in sorted(root.iterdir()):
        if not directory.is_dir() or directory.name.startswith("."):
            continue
        if directory.name in SKIP_NAMES or directory.name.endswith("-legacy"):
            continue
        manifest = directory / "manifest"
        if not manifest.is_file():
            continue
        data = read_manifest(manifest)
        files = data.get("files") or []
        if not files:
            continue
        version = str(data.get("version") or "")
        stored_hash = str(data.get("content_hash") or "")
        expected_hash = content_hash(directory, [str(name) for name in files])
        previous = parse_date(str(data.get("date") or ""))

        if stored_hash == expected_hash:
            expected_version = version
            expected_date = str(data.get("date") or "").strip("\"'")
        elif not stored_hash and previous is not None:
            # Migration from the old hash-version scheme: keep the existing
            # date so installed packages are not forced to re-download.
            expected_version = compact(previous)
            expected_date = previous.strftime(DATE_FORMAT)
        else:
            stamp = next_stamp(current_now, previous)
            expected_version = compact(stamp)
            expected_date = stamp.strftime(DATE_FORMAT)

        yield PackageVersion(
            directory=directory,
            current_version=version,
            expected_version=expected_version,
            expected_date=expected_date,
            current_hash=stored_hash,
            expected_hash=expected_hash,
        )


def apply_version(item: PackageVersion) -> None:
    manifest = item.directory / "manifest"
    text = manifest.read_text(encoding="utf-8")

    text = VERSION_RE.sub(
        f'version: "{item.expected_version}"', text, count=1)
    replacement = f'date: "{item.expected_date}"'
    if HASH_RE.search(text):
        text = DATE_RE.sub(replacement, text, count=1)
        text = HASH_RE.sub(f"content_hash: {item.expected_hash}", text, count=1)
    else:
        text = DATE_RE.sub(
            f"{replacement}\ncontent_hash: {item.expected_hash}",
            text, count=1)
    manifest.write_text(text, encoding="utf-8")


def bump(root: pathlib.Path, write: bool,
         now: Optional[dt.datetime] = None) -> List[PackageVersion]:
    current_now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    changed = []
    for item in package_versions(root, current_now):
        if item.current_hash == item.expected_hash:
            continue
        changed.append(item)
        if write:
            apply_version(item)
    return changed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Recompute date-based package versions and content hashes.")
    parser.add_argument(
        "--root", type=pathlib.Path, default=PACKAGES,
        help="package directory to scan (default: scrapers/ in this checkout)")
    parser.add_argument(
        "--check", action="store_true",
        help="report stale versions and exit 1 instead of writing them")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.root.resolve()
    changed = bump(root, write=not args.check)
    if not changed:
        print(f"checked package manifests under {root}; all versions match")
        return 0
    for item in changed:
        action = "stale" if args.check else "bumped"
        print(f"{action}: {item.directory.name} "
              f"{item.current_version} -> {item.expected_version}")
    if args.check:
        print("run python3 builder/bump_manifest_versions.py to update them")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

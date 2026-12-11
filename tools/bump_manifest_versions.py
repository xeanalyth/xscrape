#!/usr/bin/env python3
"""Recompute package manifest versions from their listed files.

Each manifest declares a ``version`` that must equal the first eight hex
characters of the SHA-256 over its ``files`` (in manifest order). A packaged
file change used to require editing the version by hand. This tool recomputes
them, updates ``date`` when the hash changes, and mirrors
``build_release.py --check`` when run with ``--check``.

Usage:
    python3 tools/bump_manifest_versions.py            # write changed versions
    python3 tools/bump_manifest_versions.py --check    # fail if any are stale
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
HASH_VERSION_RE = re.compile(r"^[0-9a-f]{8}$")


class PackageVersion(NamedTuple):
    directory: pathlib.Path
    current: str
    expected: str


def read_manifest(path: pathlib.Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        # BaseLoader keeps every scalar as a string; safe_load turns an
        # all-digit short hash such as 00000000 into an int.
        data = yaml.load(text, Loader=yaml.BaseLoader)
        if isinstance(data, dict):
            return data
    data = {}
    for line in text.splitlines():
        if line.startswith(("id:", "version:")):
            key, value = line.split(":", 1)
            data[key] = value.strip().strip("\"'")
    return data


def expected_version(directory: pathlib.Path, files: List[str]) -> str:
    digest = hashlib.sha256()
    for name in files:
        digest.update((directory / str(name)).read_bytes())
    return digest.hexdigest()[:8]


def package_versions(root: pathlib.Path) -> Iterator[PackageVersion]:
    for directory in sorted(root.iterdir()):
        if not directory.is_dir() or directory.name.startswith("."):
            continue
        if directory.name in SKIP_NAMES or directory.name.endswith("-legacy"):
            continue
        manifest = directory / "manifest"
        if not manifest.is_file():
            continue
        data = read_manifest(manifest)
        version = str(data.get("version") or "")
        files = data.get("files") or []
        if not HASH_VERSION_RE.match(version) or not files:
            continue
        yield PackageVersion(
            directory=directory,
            current=version,
            expected=expected_version(directory, files),
        )


def bump(root: pathlib.Path, write: bool,
         now: Optional[dt.datetime] = None) -> List[PackageVersion]:
    changed = []
    stamp = (now or dt.datetime.now(dt.timezone.utc)).strftime(
        "%Y-%m-%d %H:%M:%S")
    for item in package_versions(root):
        if item.current == item.expected:
            continue
        changed.append(item)
        if not write:
            continue
        manifest = item.directory / "manifest"
        text = manifest.read_text(encoding="utf-8")
        text = VERSION_RE.sub(f"version: {item.expected}", text, count=1)
        if DATE_RE.search(text):
            text = DATE_RE.sub(f'date: "{stamp}"', text, count=1)
        manifest.write_text(text, encoding="utf-8")
    return changed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Recompute package manifest versions from file hashes.")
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
        print(f"{action}: {item.directory.name} {item.current} -> {item.expected}")
    if args.check:
        print("run python3 tools/bump_manifest_versions.py to update them")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

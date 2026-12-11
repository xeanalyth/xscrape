#!/usr/bin/env python3
"""Publish one xscrape GitHub Release containing every package zip.

Release tag: <tag_prefix><collection-version>, e.g. v0.1.20261208-abcdef12.
The collection version comes from dist/release-version.txt.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "builder"
sys.path.insert(0, str(TOOLS))

import build_release  # noqa: E402


def gh(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(
        ["gh", *args], capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"gh {' '.join(args)} failed: {detail}")
    return result


def release_exists(repo: str, tag: str) -> bool:
    result = gh(["release", "view", tag, "--repo", repo, "--json", "tagName"],
                check=False)
    return result.returncode == 0


def main(argv: Optional[list[str]] = None) -> int:
    config = build_release.load_config()
    release_config = config.get("release") or {}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=release_config.get(
        "repository", "xeanalyth/xscrape"))
    parser.add_argument("--catalog", default=str(ROOT / "dist" / "catalog.json"))
    parser.add_argument("--packages-dir", default=str(ROOT / "dist" / "packages"))
    parser.add_argument("--release-version-file",
                        default=str(ROOT / "dist" / "release-version.txt"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    catalog_path = Path(args.catalog)
    if not catalog_path.is_file():
        print(f"error: catalog not found: {catalog_path}", file=sys.stderr)
        return 1
    catalog: Dict[str, Any] = json.loads(
        catalog_path.read_text(encoding="utf-8"))
    version_path = Path(args.release_version_file)
    if not version_path.is_file():
        print(f"error: release version file not found: {version_path}",
              file=sys.stderr)
        return 1
    version = version_path.read_text(encoding="utf-8").strip()
    if not version:
        print("error: release version file is empty", file=sys.stderr)
        return 1
    tag = f"{release_config.get('tag_prefix', 'v')}{version}"
    packages_dir = Path(args.packages_dir)
    zips = []
    for pid in sorted(catalog):
        zip_path = packages_dir / f"{pid}.zip"
        if not zip_path.is_file():
            print(f"error: missing zip for {pid}: {zip_path}", file=sys.stderr)
            return 1
        zips.append(zip_path)

    exists = False if args.dry_run else release_exists(args.repo, tag)
    print(f"{'would create' if args.dry_run or not exists else 'using'} "
          f"release {tag} with {len(zips)} package zip(s)")
    if args.dry_run:
        return 0
    if not exists:
        gh([
            "release", "create", tag, "--repo", args.repo,
            "--title", tag,
            "--notes", f"xscrape collection {version}",
        ])
    failed = 0
    for zip_path in zips:
        result = gh([
            "release", "upload", tag, str(zip_path),
            "--repo", args.repo, "--clobber",
        ], check=False)
        if result.returncode != 0:
            failed += 1
            print(f"error uploading {zip_path.name}: "
                  f"{result.stderr.strip() or result.stdout.strip()}",
                  file=sys.stderr)
    if failed:
        print(f"{failed} upload(s) failed", file=sys.stderr)
        return 1
    print(f"published {len(zips)} asset(s) to {tag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

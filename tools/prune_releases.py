#!/usr/bin/env python3
"""Prune old xscrape GitHub releases with the gh CLI.

Keeps the latest N releases per package and never deletes a release referenced
by the current catalog. Requires `gh auth login` or GH_TOKEN/GITHUB_TOKEN.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))

import build_release  # noqa: E402


def gh(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(
        ["gh", *args], capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"gh {' '.join(args)} failed: {detail}")
    return result


def list_releases(repo: str) -> List[Dict[str, Any]]:
    result = gh([
        "release", "list", "--repo", repo, "--limit", "10000",
        "--json", "tagName,createdAt",
    ])
    try:
        return json.loads(result.stdout) or []
    except ValueError as exc:
        raise RuntimeError("could not parse gh release list output") from exc


def package_for_tag(tag: str, package_ids: List[str]) -> Optional[str]:
    matches = [pid for pid in package_ids if tag.startswith(pid + "-")]
    if not matches:
        return None
    return max(matches, key=len)


def catalog_protected_tags(catalog_path: Path) -> set[str]:
    if not catalog_path.is_file():
        return set()
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except ValueError:
        return set()
    return {
        f"{pid}-{str((entry or {}).get('version') or '')}"
        for pid, entry in (catalog or {}).items()
        if (entry or {}).get("version")
    }


def main(argv: Optional[List[str]] = None) -> int:
    config = build_release.load_config()
    release_config = config.get("release") or {}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=release_config.get(
        "repository", "xeanalyth/xscrape"))
    parser.add_argument("--keep", type=int, default=5)
    parser.add_argument("--catalog", default=str(ROOT / "dist" / "catalog.json"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.keep < 1:
        print("error: --keep must be at least 1", file=sys.stderr)
        return 1

    packages = build_release.discover_packages(config)
    package_ids = sorted([*packages, "xscrape-all"], key=len, reverse=True)
    protected = catalog_protected_tags(Path(args.catalog))
    releases = list_releases(args.repo)
    by_package: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    unknown = []
    for release in releases:
        tag = str(release.get("tagName") or "")
        pid = package_for_tag(tag, package_ids)
        if not pid:
            unknown.append(tag)
            continue
        by_package[pid].append(release)
    if unknown:
        print("ignoring unrecognised tags:", ", ".join(sorted(unknown)[:20]),
              file=sys.stderr)

    to_delete = []
    for pid, items in sorted(by_package.items()):
        items.sort(key=lambda value: str(value.get("createdAt") or ""),
                   reverse=True)
        for release in items[args.keep:]:
            tag = str(release.get("tagName") or "")
            if tag in protected:
                print(f"keeping protected catalog release {tag}")
                continue
            to_delete.append((pid, tag))

    if not to_delete:
        print("nothing to prune")
        return 0

    for pid, tag in to_delete:
        print(f"{'would delete' if args.dry_run else 'deleting'} {tag}")
        if args.dry_run:
            continue
        gh([
            "release", "delete", tag, "--repo", args.repo,
            "--yes", "--cleanup-tag",
        ])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Prune old xscrape collection releases.

Keeps the latest N collection releases and never deletes the release
referenced by the current catalog. Requires gh authentication.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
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


def current_tag(catalog_path: Path, prefix: str) -> Optional[str]:
    if not catalog_path.is_file():
        return None
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    version = str((catalog.get("xscrape-all") or {}).get("version") or "")
    return f"{prefix}{version}" if version else None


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

    prefix = str(release_config.get("tag_prefix", "v"))
    protected = current_tag(Path(args.catalog), prefix)
    releases = [
        release for release in list_releases(args.repo)
        if str(release.get("tagName") or "").startswith(prefix)
    ]
    releases.sort(key=lambda value: str(value.get("createdAt") or ""),
                  reverse=True)
    to_delete = []
    for release in releases[args.keep:]:
        tag = str(release.get("tagName") or "")
        if tag == protected:
            print(f"keeping protected catalog release {tag}")
            continue
        to_delete.append(tag)
    if not to_delete:
        print("nothing to prune")
        return 0
    for tag in to_delete:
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

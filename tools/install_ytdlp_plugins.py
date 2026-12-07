#!/usr/bin/env python3
"""Install xscrape yt-dlp extractor plugins.

Copies each package's yt_dlp_plugins directory into the getdown plugin
directory and/or the standard user yt-dlp plugin directory.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GETDOWN = Path.home() / "getdown" / "plugins"
DEFAULT_USER = Path.home() / ".config" / "yt-dlp" / "plugins"
EXCLUDE = {"disabled", "torrent", "iporntv", "search-helper"}


def plugin_sources(root: Path) -> list[tuple[str, Path]]:
    sources = []
    for directory in sorted(root.iterdir()):
        if not directory.is_dir() or directory.name.startswith("."):
            continue
        if directory.name in EXCLUDE or directory.name.endswith("-legacy"):
            continue
        source = directory / "yt_dlp_plugins"
        if source.is_dir():
            sources.append((directory.name, source))
    return sources


def install(sources: list[tuple[str, Path]], target: Path,
            dry_run: bool) -> int:
    count = 0
    for name, source in sources:
        destination = target / name / "yt_dlp_plugins"
        print(f"{'would copy' if dry_run else 'copying'} {name} -> {destination}")
        if dry_run:
            count += 1
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, destination, dirs_exist_ok=True)
        count += 1
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(ROOT),
                        help="Repository root (default: this repo)")
    parser.add_argument("--getdown", default=str(DEFAULT_GETDOWN),
                        help="getdown plugins directory")
    parser.add_argument("--user", default=str(DEFAULT_USER),
                        help="user yt-dlp plugins directory")
    parser.add_argument("--no-getdown", action="store_true")
    parser.add_argument("--no-user", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    sources = plugin_sources(Path(args.source))
    if not sources:
        print("no yt_dlp_plugins directories found", file=sys.stderr)
        return 1
    total = 0
    if not args.no_getdown:
        total += install(sources, Path(args.getdown).expanduser(), args.dry_run)
    if not args.no_user:
        total += install(sources, Path(args.user).expanduser(), args.dry_run)
    print(f"{'would install' if args.dry_run else 'installed'} "
          f"{len(sources)} plugin package(s) ({total} target copies)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

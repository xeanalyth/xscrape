#!/usr/bin/env python3
"""Install xscrape yt-dlp extractor plugins.

Copies each package's yt_dlp_plugins directory into the getdown plugin
directory and/or the standard user yt-dlp plugin directory.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "scrapers"
DEFAULT_GETDOWN = Path.home() / "getdown" / "plugins"
DEFAULT_USER = Path.home() / ".config" / "yt-dlp" / "plugins"
GETDOWN_RELOAD_URL = "http://127.0.0.1:7093/api/reload-plugins"
EXCLUDE = {"disabled", "torrent"}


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
        shutil.copytree(
            source, destination, dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", "*.pyo", "*.swp"),
        )
        count += 1
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(PACKAGES),
                        help="Package directory (default: scrapers/ in this repo)")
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
    if not args.no_getdown and not args.dry_run and _getdown_active():
        # getdown caches imported plugin modules for the life of the process.
        if _reload_getdown():
            print("getdown: plugin reload requested; active downloads will be "
                  "requeued.")
        else:
            print("note: reload getdown (POST " + GETDOWN_RELOAD_URL +
                  " or sudo systemctl restart getdown) so the daemon picks up "
                  "the new plugins", file=sys.stderr)
    return 0


def _getdown_active() -> bool:
    """Return True when the getdown systemd service is running."""
    if not shutil.which("systemctl"):
        return False
    try:
        result = subprocess.run(
            ["systemctl", "is-active", "getdown"],
            capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.stdout.strip() == "active"


def _reload_getdown() -> bool:
    """Ask getdown to re-exec and reload its yt-dlp plugins."""
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("GETDOWN_INGEST_TOKEN")
    if token:
        headers["X-API-Key"] = token
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    # An in-place re-exec can leave stale inherited listener sockets, so a
    # request may time out even though the endpoint is up.
    for attempt in range(3):
        request = urllib.request.Request(
            GETDOWN_RELOAD_URL, method="POST", data=b"{}", headers=headers)
        try:
            with opener.open(request, timeout=5) as response:
                if 200 <= response.status < 300:
                    return True
        except (OSError, urllib.error.URLError):
            pass
        if attempt < 2:
            time.sleep(1)
    return False


if __name__ == "__main__":
    raise SystemExit(main())

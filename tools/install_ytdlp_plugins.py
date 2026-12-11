#!/usr/bin/env python3
"""Install xscrape yt-dlp extractor plugins.

Every package's ``yt_dlp_plugins`` tree is merged into a single yt-dlp plugin
package, ``<target>/xscrape/yt_dlp_plugins``. yt-dlp treats each entry in a
plugin directory as a plugin root, so one merged package is equivalent to the
per-site directories earlier versions created, without cluttering the plugin
directory with one entry per site. The per-site directories left by those older
installs are pruned after a successful merge.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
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
BUNDLE = "xscrape"
IGNORED_SUFFIXES = {".pyc", ".pyo", ".swp"}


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


def plugin_modules(sources: list[tuple[str, Path]]) -> dict[str, tuple[str, Path]]:
    """Map each merged relative path to the package that provides it.

    yt-dlp imports modules by name from the merged namespace package, so two
    packages providing the same path would silently shadow each other. Refuse
    to install rather than pick one at random.
    """
    modules: dict[str, tuple[str, Path]] = {}
    collisions = []
    for name, source in sources:
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(source)
            if "__pycache__" in relative.parts:
                continue
            if path.suffix in IGNORED_SUFFIXES:
                continue
            key = relative.as_posix()
            if key in modules:
                collisions.append(f"yt_dlp_plugins/{key}: "
                                  f"{modules[key][0]} and {name}")
                continue
            modules[key] = (name, path)
    if collisions:
        raise ValueError(
            "packages provide the same plugin file and would shadow each "
            "other when merged:\n  " + "\n  ".join(collisions))
    return modules


def stale_directories(sources: list[tuple[str, Path]],
                      target: Path) -> list[Path]:
    """Per-site plugin directories created by earlier installs."""
    names = {name for name, _ in sources}
    if not target.is_dir():
        return []
    return [entry for entry in sorted(target.iterdir())
            if entry.name in names and entry.name != BUNDLE
            and (entry.is_dir() or entry.is_symlink())]


def install(sources: list[tuple[str, Path]],
            modules: dict[str, tuple[str, Path]], target: Path,
            dry_run: bool) -> tuple[int, int]:
    destination = target / BUNDLE
    stale = stale_directories(sources, target)
    print(f"{'would merge' if dry_run else 'merging'} {len(modules)} module(s) "
          f"into {destination}")
    for entry in stale:
        print(f"{'would remove' if dry_run else 'removing'} stale plugin "
              f"directory {entry}")
    if dry_run:
        return len(modules), len(stale)

    target.mkdir(parents=True, exist_ok=True)
    # Build the merged tree beside the destination so the final rename stays on
    # one filesystem and never leaves a half-written plugin package behind.
    staging = Path(tempfile.mkdtemp(prefix=".xscrape-plugins-", dir=target))
    try:
        for key, (_, path) in modules.items():
            copy = staging / "yt_dlp_plugins" / key
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy)
        if destination.is_symlink() or destination.is_file():
            destination.unlink()
        elif destination.exists():
            shutil.rmtree(destination)
        os.replace(staging, destination)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)

    for entry in stale:
        if entry.is_symlink() or entry.is_file():
            try:
                entry.unlink()
            except OSError as exc:
                print(f"warning: could not remove {entry}: {exc}",
                      file=sys.stderr)
        else:
            try:
                shutil.rmtree(entry)
            except OSError as exc:
                # The daemon or an earlier root run can leave root-owned
                # __pycache__ entries behind. Remove what we can and report the
                # rest rather than aborting the whole install.
                shutil.rmtree(entry, ignore_errors=True)
                print(f"warning: could not fully remove {entry}: {exc} "
                      "(run as root to clear the remaining files)",
                      file=sys.stderr)
    return len(modules), len(stale)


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
    parser.add_argument("--no-reload", action="store_true",
                        help="do not ask getdown to reload its plugins")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    sources = plugin_sources(Path(args.source))
    if not sources:
        print("no yt_dlp_plugins directories found", file=sys.stderr)
        return 1
    try:
        modules = plugin_modules(sources)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    targets = []
    if not args.no_getdown:
        targets.append(Path(args.getdown).expanduser())
    if not args.no_user:
        targets.append(Path(args.user).expanduser())
    try:
        for target in targets:
            install(sources, modules, target, args.dry_run)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"{'would install' if args.dry_run else 'installed'} "
          f"{len(modules)} yt-dlp extractor module(s) from "
          f"{len(sources)} package(s)")
    if (not args.no_getdown and not args.no_reload and not args.dry_run
            and _getdown_active()):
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

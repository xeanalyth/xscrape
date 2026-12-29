#!/usr/bin/env python3
"""Move superseded scraper packages out of a Stash scrapers tree.

The installer reads each package manifest's ``supersedes`` lists and passes
their entries here.  Matching community scraper packages/YAMLs and older
xscrape packages are moved under ``<config>/scrapers-disabled`` so Stash does
not load duplicates for the same site.

The module uses only the Python standard library so the installer can run it
inside a Stash container through ``python3 -``.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

NAME_SPLIT_RE = re.compile(r"[^a-z0-9]+")
IGNORED_NAMES = {"__pycache__", ".git"}
YAML_SUFFIXES = {".yml", ".yaml"}


def normalize_name(value: object) -> str:
    return NAME_SPLIT_RE.sub("", str(value or "").casefold())


def _manifest_fields(path: Path) -> Set[str]:
    """Read the simple scalar identity fields from a package or YAML file."""
    values: Set[str] = set()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return values
    for line in text.splitlines()[:120]:
        match = re.match(r"^(id|name):\s*(.*?)\s*$", line)
        if not match:
            continue
        value = match.group(2).strip().strip("\"'")
        if value and not value.startswith(("|", ">")):
            values.add(normalize_name(value))
    return values


def _yaml_files(directory: Path) -> List[Path]:
    if not directory.is_dir():
        return []
    return sorted(
        path for path in directory.rglob("*")
        if path.is_file()
        and path.suffix.lower() in YAML_SUFFIXES
        and not any(part in IGNORED_NAMES for part in path.parts)
    )


def _identity(path: Path, include_children: bool = False) -> Set[str]:
    values = {normalize_name(path.stem if path.is_file() else path.name)}
    if path.is_file():
        values |= _manifest_fields(path)
        values.discard("")
        return values
    manifest = path / "manifest"
    if manifest.is_file():
        values |= _manifest_fields(manifest)
    if include_children:
        for yml in _yaml_files(path):
            values.add(normalize_name(yml.stem))
            values |= _manifest_fields(yml)
    values.discard("")
    return values


def _unique_destination(destination: Path) -> Path:
    if not destination.exists():
        return destination
    for index in range(1, 10000):
        candidate = destination.with_name(
            "{}.{}".format(destination.name, index))
        if not candidate.exists():
            return candidate
    raise RuntimeError(
        "could not find a free destination for {}".format(destination))


def _move(source: Path, destination: Path, dry_run: bool, label: str) -> None:
    destination = _unique_destination(destination)
    if dry_run:
        print("would disable {} scraper: {} -> {}".format(
            label, source, destination))
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(destination))
    print("disabled {} scraper: {} -> {}".format(
        label, source, destination))


def _community_candidates(scrapers_root: Path) -> Iterable[Tuple[Path, str]]:
    """Yield community entries from the community tree and legacy layout."""
    community_root = scrapers_root / "community"
    if community_root.is_dir():
        for entry in sorted(community_root.iterdir()):
            if entry.name.startswith(".") or entry.name in IGNORED_NAMES:
                continue
            if entry.is_dir() or entry.suffix.lower() in YAML_SUFFIXES:
                yield entry, str(entry.relative_to(community_root))
    if not scrapers_root.is_dir():
        return
    for entry in sorted(scrapers_root.iterdir()):
        if entry.name.startswith(".") or entry.name in IGNORED_NAMES:
            continue
        if entry.name in {"community", "xscrape"}:
            continue
        if entry.is_dir() or entry.suffix.lower() in YAML_SUFFIXES:
            yield entry, entry.name


def _disable_community(scrapers_root: Path, disabled_root: Path,
                       wanted: Set[str], dry_run: bool) -> List[Path]:
    disabled_dir = disabled_root / "community"
    handled: List[Path] = []
    if not wanted:
        return handled
    for entry, relative in _community_candidates(scrapers_root):
        if not entry.exists():
            continue
        resolved = entry.resolve()
        if disabled_root.resolve() in {resolved, *resolved.parents}:
            continue
        if entry.is_file():
            if _identity(entry) & wanted:
                _move(entry, disabled_dir / relative, dry_run, "community")
                handled.append(entry)
            continue

        directory_identity = _identity(entry)
        if directory_identity & wanted:
            _move(entry, disabled_dir / relative, dry_run, "community")
            handled.append(entry)
            continue

        yaml_files = _yaml_files(entry)
        matched = [yml for yml in yaml_files if _identity(yml) & wanted]
        if not matched:
            continue
        if len(matched) == len(yaml_files):
            _move(entry, disabled_dir / relative, dry_run, "community")
            handled.append(entry)
            continue
        for yml in matched:
            subpath = yml.relative_to(entry)
            _move(yml, disabled_dir / relative / subpath, dry_run,
                  "community")
            handled.append(yml)
    return handled


def _disable_xscrape(scrapers_root: Path, disabled_root: Path,
                     wanted: Set[str], dry_run: bool) -> List[Path]:
    disabled_dir = disabled_root / "xscrape"
    handled: List[Path] = []
    if not wanted:
        return handled
    xscrape_dir = scrapers_root / "xscrape"
    if not xscrape_dir.is_dir():
        return handled
    for entry in sorted(xscrape_dir.iterdir()):
        if entry.name.startswith(".") or entry.name in IGNORED_NAMES:
            continue
        if not entry.is_dir():
            continue
        identity = {normalize_name(entry.name)}
        manifest = entry / "manifest"
        if manifest.is_file():
            identity |= _manifest_fields(manifest)
        if not identity & wanted:
            continue
        _move(entry, disabled_dir / entry.name, dry_run, "xscrape")
        handled.append(entry)
    return handled


def disable_scrapers(scrapers_root: Path, disabled_root: Path,
                     community: Sequence[str] = (),
                     xscrape: Sequence[str] = (),
                     dry_run: bool = False) -> List[Path]:
    community_wanted = {
        normalize_name(name) for name in community if normalize_name(name)}
    xscrape_wanted = {
        normalize_name(name) for name in xscrape if normalize_name(name)}
    handled = _disable_community(
        Path(scrapers_root), Path(disabled_root), community_wanted, dry_run)
    handled.extend(_disable_xscrape(
        Path(scrapers_root), Path(disabled_root), xscrape_wanted, dry_run))
    return handled


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Disable superseded community and xscrape scrapers.")
    parser.add_argument("--scrapers-root", type=Path, required=True,
                        help="Stash scrapers directory (contains xscrape/ "
                             "and community/)")
    parser.add_argument("--disabled-dir", type=Path, required=True,
                        help="destination for disabled scraper trees")
    parser.add_argument("--community", action="append", default=[],
                        help="community scraper package name to disable")
    parser.add_argument("--xscrape", action="append", default=[],
                        help="old xscrape package id to disable")
    parser.add_argument("--dry-run", action="store_true",
                        help="print planned moves without changing files")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    disable_scrapers(
        args.scrapers_root.expanduser(),
        args.disabled_dir.expanduser(),
        community=args.community,
        xscrape=args.xscrape,
        dry_run=args.dry_run,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

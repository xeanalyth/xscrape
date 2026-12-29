#!/usr/bin/env python3
"""Resolve scraper packages for the unified installer.

Reads the package manifests and ``builder/packages.toml`` so ``install.sh``
can install a subset of the collection while still pulling in the shared
runtime and the family package a site depends on.

Usage::

    python3 tools/select_packages.py --all
    python3 tools/select_packages.py pornhub kvs
    python3 tools/select_packages.py --files pornhub
    python3 tools/select_packages.py --id pornhub
    python3 tools/select_packages.py --list

Package names may be directory names or manifest ``id`` values; matching is
case-insensitive. Output is one package directory name per line, shared and
family packages first.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "scrapers"
PACKAGES_TOML = ROOT / "builder" / "packages.toml"
SHARED = "_xscrape_shared"

_ID_RE = re.compile(r"^id:\s*(.+?)\s*$", re.M)
_FILES_SECTION_RE = re.compile(r"^files:\s*$", re.M)


def package_directories(root: Path = PACKAGES) -> List[Path]:
    """Return directories that contain a manifest and are installable."""
    directories = []
    for entry in sorted(root.iterdir()):
        if not entry.is_dir():
            continue
        if entry.name.startswith(".") or entry.name == "__pycache__":
            continue
        if entry.name.endswith("-legacy"):
            continue
        if not (entry / "manifest").is_file():
            continue
        directories.append(entry)
    return directories


def has_extractors(directory: Path) -> bool:
    """True when the package ships yt-dlp extractors."""
    return (directory / "yt_dlp_plugins").is_dir()


def manifest_id(directory: Path) -> str:
    text = (directory / "manifest").read_text(encoding="utf-8")
    match = _ID_RE.search(text)
    return match.group(1).strip("\"'") if match else directory.name


def manifest_files(directory: Path) -> List[str]:
    """Return the paths listed under ``files:`` in a manifest."""
    lines = (directory / "manifest").read_text(encoding="utf-8").splitlines()
    files: List[str] = []
    in_files = False
    for line in lines:
        stripped = line.strip()
        if not in_files:
            if stripped == "files:":
                in_files = True
            continue
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- "):
            files.append(stripped[2:].strip().strip("\"'"))
            continue
        break
    return files


def manifest_supersedes(directory: Path) -> Dict[str, List[str]]:
    """Return ``supersedes`` entries grouped by ``xscrape``/``community``."""
    result: Dict[str, List[str]] = {"xscrape": [], "community": []}
    path = directory / "manifest"
    if not path.is_file():
        return result
    lines = path.read_text(encoding="utf-8").splitlines()
    in_supersedes = False
    list_key: Optional[str] = None
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indented = raw[:1].isspace()
        if not indented:
            in_supersedes = stripped == "supersedes:"
            list_key = None
            continue
        if not in_supersedes:
            continue
        indent = len(raw) - len(raw.lstrip())
        if stripped.startswith("- "):
            if list_key is not None:
                value = stripped[2:].strip().strip("\"'")
                if value:
                    result[list_key].append(value)
            continue
        if indent <= 2 and ":" in stripped:
            key, value = stripped.split(":", 1)
            key = key.strip().strip("\"'")
            if key not in result:
                list_key = None
                continue
            list_key = key
            value = value.strip()
            if value.startswith("[") and value.endswith("]"):
                for item in value[1:-1].split(","):
                    item = item.strip().strip("\"'")
                    if item:
                        result[list_key].append(item)
    return result


def family_map(path: Path = PACKAGES_TOML) -> Dict[str, str]:
    """Parse the ``[site_family]`` table without requiring tomllib (3.11+)."""
    if not path.is_file():
        return {}
    mapping: Dict[str, str] = {}
    in_section = False
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            in_section = line == "[site_family]"
            continue
        if not in_section or not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().strip("\"'")
        value = value.split("#", 1)[0].strip().strip("\"'")
        if key and value:
            mapping[key.lower()] = value
    return mapping


class SelectionError(ValueError):
    pass


def resolve(requested: Optional[Sequence[str]],
            root: Path = PACKAGES) -> List[str]:
    """Resolve requested package names to installable directory names."""
    directories = package_directories(root)
    by_name = {entry.name.lower(): entry for entry in directories}
    by_id = {manifest_id(entry).lower(): entry for entry in directories}
    if len(by_id) != len(directories):
        # Duplicate manifest ids would make name matching ambiguous.
        seen: Dict[str, Path] = {}
        for entry in directories:
            key = manifest_id(entry).lower()
            if key in seen and seen[key] != entry:
                raise SelectionError(
                    f"duplicate manifest id {key!r}: "
                    f"{seen[key].name} and {entry.name}")
            seen[key] = entry
        by_id = seen

    if requested is None:
        chosen = {entry.name: entry for entry in directories}
    else:
        chosen = {}
        for name in requested:
            key = name.lower()
            entry = by_name.get(key) or by_id.get(key)
            if entry is None:
                raise SelectionError(f"unknown scraper package: {name}")
            chosen[entry.name] = entry

    families = family_map()
    selected: Set[str] = set(chosen)
    for name, entry in chosen.items():
        family = families.get(name.lower())
        if family is None:
            family = families.get(manifest_id(entry).lower())
        if not family:
            continue
        directory = f"_xscrape_{family}"
        if (root / directory).is_dir():
            selected.add(directory)

    if selected:
        selected.add(SHARED)
    # Shared runtime first, then families, then site packages.
    def sort_key(name: str) -> tuple:
        if name == SHARED:
            return (0, name)
        if name.startswith("_xscrape_"):
            return (1, name)
        return (2, name)

    return sorted(selected, key=sort_key)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", nargs="*",
                        help="package names or manifest ids")
    parser.add_argument("--all", action="store_true",
                        help="select every installable package")
    parser.add_argument("--files", metavar="PACKAGE",
                        help="print the manifest file list for one package")
    parser.add_argument("--id", metavar="PACKAGE",
                        help="print the manifest id for one package")
    parser.add_argument("--disable-targets", metavar="PACKAGE",
                        help="print supersedes entries for one package as "
                             "<kind>\\t<name> lines")
    parser.add_argument("--list", action="store_true",
                        help="list every package and whether it has "
                             "yt-dlp extractors")
    args = parser.parse_args(argv)

    if args.list:
        for entry in package_directories():
            flag = "yes" if has_extractors(entry) else "-"
            print(f"{entry.name}\t{flag}")
        return 0

    if args.files or args.id or args.disable_targets:
        requested = args.files or args.id or args.disable_targets
        entry = (PACKAGES / requested)
        if not entry.is_dir():
            matches = [p for p in package_directories()
                       if p.name.lower() == requested.lower()
                       or manifest_id(p).lower() == requested.lower()]
            if not matches:
                print(f"unknown scraper package: {requested}", file=sys.stderr)
                return 2
            entry = matches[0]
        if args.id:
            print(manifest_id(entry))
            return 0
        if args.disable_targets:
            supersedes = manifest_supersedes(entry)
            for kind in ("xscrape", "community"):
                for name in supersedes.get(kind, []):
                    print(f"{kind}\t{name}")
            return 0
        for path in manifest_files(entry):
            print(path)
        return 0

    if args.all and args.packages:
        parser.error("--all cannot be combined with package names")
    if not args.all and not args.packages:
        parser.error("give one or more package names, or --all")
    try:
        names = resolve(None if args.all else args.packages)
    except SelectionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for name in names:
        print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

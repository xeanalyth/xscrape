#!/usr/bin/env python3
"""Build xscrape Stash packages, catalog and package index.

This tool works from manifests and package directories only. It does not talk
to Stash or GitHub. Uploading zips to GitHub Releases is the CI workflow's job.

Outputs (under dist/):
    packages/<id>-<version>.zip
    packages/xscrape-all-<version>.zip
    catalog.json
    index.yml
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
import tomllib
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

try:
    import yaml
except ImportError:  # pragma: no cover - build environment
    yaml = None

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "tools" / "packages.toml"
DIST = ROOT / "dist"
LICENSE_PATH = ROOT / "LICENSE"


class BuildError(RuntimeError):
    pass


@dataclass
class Package:
    directory: Path
    manifest: Dict[str, Any]
    pid: str
    name: str
    version: str
    files: List[Path] = field(default_factory=list)
    requires: List[str] = field(default_factory=list)
    is_generated: bool = False

    @property
    def zip_name(self) -> str:
        return f"{self.pid}-{self.version}.zip"


def load_config() -> Dict[str, Any]:
    with CONFIG_PATH.open("rb") as handle:
        return tomllib.load(handle)


def git_short() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short=8", "HEAD"],
            cwd=ROOT, capture_output=True, text=True, check=False)
        if result.returncode == 0:
            return result.stdout.strip() or "nogit"
    except OSError:
        pass
    return "nogit"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_manifest(directory: Path) -> Dict[str, Any]:
    path = directory / "manifest"
    if not path.is_file():
        raise BuildError(f"{directory.name}: missing manifest")
    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        data = yaml.safe_load(text)
    else:
        # Minimal fallback for the manifest fields used by this tool.
        data = {}
        for line in text.splitlines():
            if line.startswith(("id:", "name:", "version:")):
                key, value = line.split(":", 1)
                data[key] = value.strip().strip('"\'')
    if not isinstance(data, dict):
        raise BuildError(f"{directory.name}: manifest is not a mapping")
    return data


def excluded(directory: str, pid: str, config: Dict[str, Any]) -> bool:
    exclude = config.get("exclude") or {}
    dirs = {str(value) for value in exclude.get("directories") or []}
    ids = {str(value) for value in exclude.get("ids") or []}
    return directory in dirs or pid in ids or directory.endswith("-legacy")


def discover_packages(config: Dict[str, Any]) -> Dict[str, Package]:
    packages: Dict[str, Package] = {}
    for directory in sorted(ROOT.iterdir()):
        if not directory.is_dir() or directory.name.startswith("."):
            continue
        if not (directory / "manifest").is_file():
            continue
        manifest = read_manifest(directory)
        pid = str(manifest.get("id") or "").strip()
        if not pid:
            raise BuildError(f"{directory.name}: manifest has no id")
        if excluded(directory.name, pid, config):
            continue
        if pid in packages:
            raise BuildError(
                f"duplicate package id {pid!r}: "
                f"{packages[pid].directory.name} and {directory.name}")
        files = []
        for name in manifest.get("files") or []:
            path = directory / str(name)
            if not path.exists():
                raise BuildError(
                    f"{pid}: manifest file does not exist: {name}")
            files.append(path)
        if not files:
            raise BuildError(f"{pid}: manifest has no files")
        version = str(manifest.get("version") or "")
        if (len(version) == 8
                and all(char in "0123456789abcdef" for char in version)):
            digest = hashlib.sha256()
            for path in files:
                digest.update(path.read_bytes())
            expected = digest.hexdigest()[:8]
            if expected != version:
                raise BuildError(
                    f"{pid}: manifest version {version} does not match "
                    f"files hash {expected}")
        packages[pid] = Package(
            directory=directory,
            manifest=manifest,
            pid=pid,
            name=str(manifest.get("name") or pid),
            version=str(manifest.get("version") or ""),
            files=files,
            requires=[str(value) for value in manifest.get("requires") or []],
        )
    return packages


def resolve_requires(
        pkg: Package, packages: Dict[str, Package],
        config: Dict[str, Any]) -> List[str]:
    requires = list(pkg.requires)
    families = config.get("families") or {}
    family_key = (config.get("site_family") or {}).get(pkg.pid)
    family_id = families.get(family_key) if family_key else None
    shared_id = families.get("shared")
    if family_id and family_id in packages and family_id != pkg.pid:
        if family_id not in requires:
            requires.append(family_id)
    if shared_id and shared_id in packages and shared_id != pkg.pid:
        if shared_id not in requires:
            requires.append(shared_id)
    return requires


def runtime_files(pkg: Package, config: Dict[str, Any]) -> List[Path]:
    build = config.get("build") or {}
    files = list(pkg.files)
    if build.get("include_license", True) and LICENSE_PATH.is_file():
        if LICENSE_PATH not in files:
            files.append(LICENSE_PATH)
    req = pkg.directory / "requirements.txt"
    if build.get("include_requirements", True) and req.is_file() and req not in files:
        files.append(req)
    return sorted(set(files), key=lambda path: str(path.relative_to(
        ROOT if path.is_relative_to(ROOT) else path.parent)))


def zip_entry_name(pkg: Package, path: Path) -> str:
    if path == LICENSE_PATH:
        return "LICENSE"
    try:
        return str(path.relative_to(pkg.directory))
    except ValueError:
        return path.name


def build_zip(pkg: Package, config: Dict[str, Any], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    zip_path = output_dir / pkg.zip_name
    with zipfile.ZipFile(
            zip_path, "w",
            compression=zipfile.ZIP_DEFLATED) as archive:
        for path in runtime_files(pkg, config):
            name = zip_entry_name(pkg, path)
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
    return zip_path


def collection_version(packages: Dict[str, Package]) -> str:
    digest = hashlib.sha256()
    for pid in sorted(packages):
        digest.update(f"{pid}:{packages[pid].version}\n".encode())
    date = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d")
    return f"0.1.{date}-{digest.hexdigest()[:8]}"


def build_xscrape_all(packages: Dict[str, Package], config: Dict[str, Any],
                      output_dir: Path,
                      version: str = "") -> Package:
    requires = [
        pid for pid in sorted(packages)
        if pid != "xscrape-all"
    ]
    version = version or collection_version(packages)
    manifest = {
        "id": "xscrape-all",
        "name": "xscrape complete collection",
        "metadata": {
            "description": "Installs every published xscrape Stash scraper package.",
        },
        "version": version,
        "date": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "requires": requires,
        "source_repository": "",
        "files": ["manifest"],
    }
    directory = DIST / "_generated" / "xscrape-all"
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / "manifest"
    if yaml is not None:
        manifest_path.write_text(
            yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    else:
        manifest_path.write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    pkg = Package(
        directory=directory,
        manifest=manifest,
        pid="xscrape-all",
        name=str(manifest["name"]),
        version=version,
        files=[manifest_path],
        requires=requires,
        is_generated=True,
    )
    build_zip(pkg, {**config, "build": {"include_license": True,
                                        "include_requirements": False}},
              output_dir)
    return pkg


def release_url(config: Dict[str, Any], pkg: Package,
                release_tag: str) -> str:
    release = config.get("release") or {}
    repo = release.get("repository") or "xeanalyth/xscrape"
    return (
        f"https://github.com/{repo}/releases/download/"
        f"{release_tag}/{pkg.pid}.zip")


def catalog_entry(config: Dict[str, Any], pkg: Package,
                  zip_path: Path, local: bool = False,
                  release_tag: str = "") -> Dict[str, Any]:
    manifest = pkg.manifest
    metadata = manifest.get("metadata") or {}
    entry: Dict[str, Any] = {
        "id": pkg.pid,
        "name": pkg.name,
        "version": pkg.version,
        "date": manifest.get("date") or "",
        "path": (
            f"packages/{zip_path.name}" if local
            else release_url(config, pkg, release_tag)),
        "sha256": sha256_file(zip_path),
        "requires": pkg.requires,
        "metadata": metadata,
        "files": [zip_entry_name(pkg, path) for path in runtime_files(
            pkg, config)],
    }
    return entry


def write_index(catalog: Dict[str, Any], path: Path) -> None:
    items = [catalog[pid] for pid in sorted(catalog)]
    if yaml is not None:
        path.write_text(
            yaml.safe_dump(items, sort_keys=False, allow_unicode=True),
            encoding="utf-8")
    else:
        path.write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")


def changed_packages(from_rev: str, packages: Dict[str, Package]) -> set[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", from_rev],
        cwd=ROOT, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise BuildError(f"git diff failed: {result.stderr.strip()}")
    dirs = {line.split("/", 1)[0] for line in result.stdout.splitlines()
            if line.strip()}
    selected = {
        pid for pid, pkg in packages.items() if pkg.directory.name in dirs
    }
    if dirs & {"xscrape_common", "tools", "LICENSE"} or any(
            name.startswith("_xscrape") for name in dirs):
        return set(packages)
    return selected


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true",
                        help="Build every published package")
    parser.add_argument("--package", action="append", default=[],
                        help="Build a specific package id (repeatable)")
    parser.add_argument("--changed-from", help="Build packages changed since a git revision")
    parser.add_argument("--index-only", action="store_true",
                        help="Regenerate catalog/index without rebuilding zips")
    parser.add_argument("--local", action="store_true",
                        help="Use relative package paths in index/catalog")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output", default=str(DIST),
                        help="Output directory (default: dist)")
    args = parser.parse_args(argv)

    config = load_config()
    packages = discover_packages(config)
    if not packages:
        raise BuildError("no packages discovered")

    for pkg in packages.values():
        pkg.requires = resolve_requires(pkg, packages, config)

    if args.changed_from:
        selected = changed_packages(args.changed_from, packages)
    elif args.package:
        selected = set(args.package)
    else:
        selected = set(packages)
    unknown = selected - set(packages)
    if unknown:
        raise BuildError(f"unknown package id(s): {', '.join(sorted(unknown))}")

    output = Path(args.output)
    package_dir = output / "packages"
    catalog: Dict[str, Any] = {}
    existing_catalog_path = output / "catalog.json"
    if existing_catalog_path.is_file():
        try:
            existing = json.loads(existing_catalog_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                catalog.update(existing)
        except ValueError:
            pass
    generated_all: Optional[Package] = None
    collection = collection_version(packages)
    if args.index_only:
        existing_catalog_path = output / "catalog.json"
        if existing_catalog_path.is_file():
            try:
                existing_all = json.loads(
                    existing_catalog_path.read_text(encoding="utf-8"))
                old = (existing_all.get("xscrape-all") or {}).get("version")
                if old:
                    collection = str(old)
            except ValueError:
                pass
    release_config = config.get("release") or {}
    release_tag = f"{release_config.get('tag_prefix', 'v')}{collection}"

    if not args.index_only:
        for pid in sorted(selected):
            pkg = packages[pid]
            if args.dry_run:
                print(f"would build {pid} {pkg.version}")
                continue
            zip_path = build_zip(pkg, config, package_dir)
            shown = (zip_path.relative_to(ROOT)
                     if zip_path.is_relative_to(ROOT) else zip_path)
            print(f"built {shown}")
        if not args.dry_run:
            generated_all = build_xscrape_all(
                packages, config, package_dir, collection)
            print(f"built {generated_all.zip_name}")

    if args.dry_run:
        return 0

    # Build the catalog from the current zips, retaining entries for packages
    # not rebuilt in this run. --index-only expects the zips to already exist.
    all_packages = dict(packages)
    if generated_all is not None:
        all_packages["xscrape-all"] = generated_all
    elif (output / "_generated" / "xscrape-all" / "manifest").is_file():
        manifest = read_manifest(output / "_generated" / "xscrape-all")
        all_packages["xscrape-all"] = Package(
            directory=output / "_generated" / "xscrape-all",
            manifest=manifest,
            pid="xscrape-all",
            name=str(manifest.get("name") or "xscrape complete collection"),
            version=str(manifest.get("version") or ""),
            files=[],
            requires=[str(value) for value in manifest.get("requires") or []])
    for pid, pkg in sorted(all_packages.items()):
        wanted = package_dir / f"{pid}-{pkg.version}.zip"
        if wanted.is_file():
            zip_path = wanted
        else:
            candidates = sorted(
                package_dir.glob(f"{pid}-*.zip"),
                key=lambda path: path.stat().st_mtime)
            if not candidates:
                if pid in catalog:
                    continue
                if args.index_only:
                    continue
                raise BuildError(f"no zip built for {pid}")
            zip_path = candidates[-1]
        # Final version is embedded in the zip name.
        version = zip_path.name[len(pid) + 1:-4]
        pkg.version = version
        catalog[pid] = catalog_entry(
            config, pkg, zip_path, args.local, release_tag)

    # xscrape-all must always include every published package, even when this
    # run only rebuilt a subset.
    if "xscrape-all" in catalog:
        catalog["xscrape-all"]["requires"] = [
            pid for pid in sorted(packages) if pid != "xscrape-all"]

    output.mkdir(parents=True, exist_ok=True)
    (output / "catalog.json").write_text(
        json.dumps(catalog, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    write_index(catalog, output / "index.yml")
    print(f"wrote {output / 'catalog.json'}")
    print(f"wrote {output / 'index.yml'} ({len(catalog)} packages)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)

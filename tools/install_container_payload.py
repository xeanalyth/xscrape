#!/usr/bin/env python3
"""Stage scraper packages on the host and apply them inside a container.

``install.sh --stash-container`` uses this helper in two steps so a deploy of
many packages does not issue several ``docker`` calls per package:

* ``prepare`` builds a temporary payload containing only the manifest-listed
  files, ``manifest`` and ``README.md`` for the selected packages, plus a JSON
  plan describing the packages and superseded names.
* ``apply`` runs inside the container from the copied payload and installs the
  packages into the target scrapers tree, matching the local installer's
  manifest-id, stale-YAML and duplicate-directory cleanup rules.  Superseded
  scrapers are then moved with the staged ``disable_scrapers.py`` helper.

Only the Python standard library is used so the container does not need bash.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


def _remove_path(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def prepare(root: Path, stage: Path, selected_file: Path) -> int:
    """Populate *stage* with the packages named in *selected_file*."""
    tools = Path(__file__).resolve().parent
    if str(tools) not in sys.path:
        sys.path.insert(0, str(tools))
    import select_packages  # noqa: E402

    selected = [
        line.strip()
        for line in selected_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not selected:
        print("no scraper packages selected", file=sys.stderr)
        return 2

    stage.mkdir(parents=True, exist_ok=True)
    stage.chmod(0o755)
    packages_root = stage / "packages"
    packages_root.mkdir(mode=0o755, exist_ok=True)
    tools_dst = stage / "tools"
    tools_dst.mkdir(mode=0o755, exist_ok=True)
    for name in ("disable_scrapers.py", "install_container_payload.py"):
        shutil.copy2(tools / name, tools_dst / name)
        (tools_dst / name).chmod(0o644)

    packages: List[Dict[str, Any]] = []
    disable_community: List[str] = []
    disable_xscrape: List[str] = []

    for site in selected:
        src = root / "scrapers" / site
        if not (src / "manifest").is_file():
            print(f"{site}: missing package manifest", file=sys.stderr)
            return 2
        package_id = select_packages.manifest_id(src)
        files = select_packages.manifest_files(src)
        if not files:
            print(f"{site}: manifest lists no files", file=sys.stderr)
            return 2

        dst = packages_root / site
        dst.mkdir(mode=0o755, exist_ok=True)
        for rel in files:
            source = src / rel
            if not source.is_file():
                print(f"{site}: missing packaged file {rel}", file=sys.stderr)
                return 2
            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            target.chmod(0o755 if rel.endswith("_scraper.py") else 0o644)
        shutil.copy2(src / "manifest", dst / "manifest")
        (dst / "manifest").chmod(0o644)
        if (src / "README.md").is_file():
            shutil.copy2(src / "README.md", dst / "README.md")
            (dst / "README.md").chmod(0o644)

        wanted_yml = [
            Path(rel).name
            for rel in files
            if rel.endswith((".yml", ".yaml"))
        ]
        packages.append({
            "site": site,
            "id": package_id,
            "yml": wanted_yml,
        })
        supersedes = select_packages.manifest_supersedes(src)
        disable_community.extend(supersedes.get("community") or [])
        disable_xscrape.extend(supersedes.get("xscrape") or [])

    plan = {
        "packages": packages,
        "disable": {
            "community": disable_community,
            "xscrape": disable_xscrape,
        },
    }
    (stage / "plan.json").write_text(
        json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    (stage / "plan.json").chmod(0o644)
    return 0


def _copy_overlay(source: Path, destination: Path) -> None:
    shutil.copytree(
        source, destination, dirs_exist_ok=True, copy_function=shutil.copy2)


def _install_package(stage: Path, package: Dict[str, Any],
                     scrapers_dir: Path) -> None:
    site = str(package["site"])
    package_id = str(package["id"])
    wanted_yml = [str(name) for name in package.get("yml") or []]
    src = stage / "packages" / site
    dst = scrapers_dir / package_id

    if site != package_id and (scrapers_dir / site).exists():
        _remove_path(scrapers_dir / site)
        print(f"  removed renamed directory: {site}", file=sys.stderr)

    dst.mkdir(parents=True, exist_ok=True)
    _copy_overlay(src, dst)
    try:
        dst.chmod(0o755)
    except OSError:
        pass

    if dst.is_dir():
        for path in sorted(dst.glob("*.yml")):
            if path.name not in wanted_yml:
                _remove_path(path)

    try:
        children = sorted(scrapers_dir.iterdir(), key=lambda item: item.name)
    except OSError:
        children = []
    for child in children:
        if (child.is_dir() and child.name != package_id
                and child.name.lower() == package_id.lower()):
            _remove_path(child)
            print(
                f"  removed case-variant directory: {child.name}",
                file=sys.stderr)

    for child in children:
        if not child.is_dir() or child.name == package_id:
            continue
        if any((child / wanted).exists() for wanted in wanted_yml):
            _remove_path(child)
            print(
                f"  removed stale directory: {child.name}",
                file=sys.stderr)

    print(f"stash:   {site}")


def apply(stage: Path, scrapers_dir: Path,
          disabled_dir: Optional[Path]) -> int:
    """Apply the staged payload to *scrapers_dir* inside the container."""
    plan_path = stage / "plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    scrapers_dir.mkdir(parents=True, exist_ok=True)

    for package in plan.get("packages") or []:
        _install_package(stage, package, scrapers_dir)

    disable = plan.get("disable") or {}
    community = list(disable.get("community") or [])
    xscrape = list(disable.get("xscrape") or [])
    if community or xscrape:
        scrapers_root = scrapers_dir.parent
        if disabled_dir is None:
            disabled_dir = scrapers_root.parent / "scrapers-disabled"
        args = [
            sys.executable,
            str(stage / "tools" / "disable_scrapers.py"),
            "--scrapers-root", str(scrapers_root),
            "--disabled-dir", str(disabled_dir),
        ]
        for name in community:
            args.extend(["--community", name])
        for name in xscrape:
            args.extend(["--xscrape", name])
        subprocess.run(args, check=True)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    prep = sub.add_parser("prepare", help="stage packages on the host")
    prep.add_argument("--root", type=Path, required=True)
    prep.add_argument("--stage", type=Path, required=True)
    prep.add_argument("--selected", type=Path, required=True)

    run = sub.add_parser("apply", help="install staged packages in container")
    run.add_argument("--stage", type=Path, required=True)
    run.add_argument("--scrapers-dir", type=Path, required=True)
    run.add_argument("--disabled-dir", type=Path)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "prepare":
        return prepare(args.root, args.stage, args.selected)
    return apply(args.stage, args.scrapers_dir, args.disabled_dir)


if __name__ == "__main__":
    raise SystemExit(main())

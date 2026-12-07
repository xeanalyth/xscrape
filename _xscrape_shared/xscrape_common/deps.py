# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dependency discovery for xscrape Stash scripts.

Primary source: the PythonToolsInstaller virtualenv.
Fallback: an xscrape-owned virtualenv next to the shared package.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
import sysconfig
import venv
from pathlib import Path
from typing import Iterable, List, Optional

PYTHON_TOOLS_ENV = "XSCRAPE_PYTHON_TOOLS_VENV"
INTERNAL_VENV_ENV = "XSCRAPE_VENV"
NO_AUTO_INSTALL_ENV = "XSCRAPE_NO_AUTO_INSTALL"

DEFAULT_PYTHON_TOOLS_VENV = Path(
    "/root/.stash/plugins/community/PythonToolsInstaller/venv")


def _python_tag() -> str:
    return f"python{sys.version_info.major}.{sys.version_info.minor}"


def _site_packages(venv_path: Path) -> Optional[Path]:
    for candidate in venv_path.glob(f"lib/python*/site-packages"):
        if candidate.is_dir():
            return candidate
    for candidate in venv_path.glob("Lib/site-packages"):
        if candidate.is_dir():
            return candidate
    return None


def _compatible_venv(venv_path: Path) -> bool:
    cfg = venv_path / "pyvenv.cfg"
    if not cfg.is_file():
        return False
    text = cfg.read_text(encoding="utf-8", errors="ignore")
    wanted = f"version = {sys.version_info.major}.{sys.version_info.minor}"
    return wanted in text


def _internal_venv() -> Path:
    configured = os.environ.get(INTERNAL_VENV_ENV)
    if configured:
        return Path(configured).expanduser()
    # xscrape_common/ is installed inside _xscrape_shared/.
    package_root = Path(__file__).resolve().parents[1]
    return package_root / "venv"


def dependency_paths() -> List[Path]:
    """Return site-packages paths to add to sys.path, best first."""
    paths: List[Path] = []
    configured = os.environ.get(PYTHON_TOOLS_ENV)
    candidates = [Path(configured).expanduser()] if configured else []
    candidates.append(DEFAULT_PYTHON_TOOLS_VENV)
    candidates.append(_internal_venv())
    for candidate in candidates:
        if not candidate.is_dir():
            continue
        if not _compatible_venv(candidate):
            continue
        site = _site_packages(candidate)
        if site and site not in paths:
            paths.append(site)
    return paths


def activate_dependency_paths() -> List[Path]:
    paths = dependency_paths()
    for path in reversed(paths):
        text = str(path)
        if text not in sys.path:
            sys.path.insert(0, text)
    return paths


def _module_name(requirement: str) -> str:
    name = requirement.split(";", 1)[0].strip()
    for separator in ("==", ">=", "<=", "~=", "!=", ">", "<", "[", " "):
        name = name.split(separator, 1)[0]
    return name.strip()


def missing_requirements(requirements: Iterable[str]) -> List[str]:
    missing = []
    for requirement in requirements:
        module = _module_name(requirement)
        if not module:
            continue
        if importlib.util.find_spec(module) is None:
            missing.append(requirement)
    return missing


def _ensure_internal_venv() -> Path:
    venv_path = _internal_venv()
    if not (venv_path / "bin" / "python").is_file():
        venv_path.parent.mkdir(parents=True, exist_ok=True)
        venv.EnvBuilder(with_pip=True, clear=False).create(str(venv_path))
    return venv_path


def _install_into_internal_venv(requirements: Iterable[str]) -> None:
    venv_path = _ensure_internal_venv()
    python = venv_path / "bin" / "python"
    command = [str(python), "-m", "pip", "install", *requirements]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(
            "could not install xscrape dependencies: " + detail)


def ensure_requirements(*requirements: str) -> List[str]:
    """Activate dependency paths and install missing packages if allowed."""
    activate_dependency_paths()
    missing = missing_requirements(requirements)
    if not missing:
        return []
    if os.environ.get(NO_AUTO_INSTALL_ENV, "").strip().casefold() in (
            "1", "true", "yes"):
        raise RuntimeError(
            "missing xscrape dependencies: " + ", ".join(missing)
            + " (auto-install disabled)")
    _install_into_internal_venv(missing)
    activate_dependency_paths()
    still_missing = missing_requirements(missing)
    if still_missing:
        raise RuntimeError(
            "missing xscrape dependencies after install: "
            + ", ".join(still_missing))
    return missing


def check() -> int:
    paths = activate_dependency_paths()
    print("xscrape dependency check")
    print(f"python: {sys.version.split()[0]}")
    print(f"python tag: {_python_tag()}")
    print(f"python-tools venv: {DEFAULT_PYTHON_TOOLS_VENV}")
    print(f"internal venv: {_internal_venv()}")
    print("active site-packages:")
    for path in paths:
        print(f"  {path}")
    if not paths:
        print("  (none)")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="Show dependency paths and versions")
    parser.add_argument("requirements", nargs="*",
                        help="Requirements to ensure")
    args = parser.parse_args(argv)
    if args.check or not args.requirements:
        return check()
    try:
        installed = ensure_requirements(*args.requirements)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if installed:
        print("installed: " + ", ".join(installed))
    else:
        print("all requirements available")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

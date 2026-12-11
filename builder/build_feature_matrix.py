#!/usr/bin/env python3
"""Generate docs/SUPPORTED-FEATURES.md from the repository packages."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "scrapers"
OUTPUT = ROOT / "docs" / "SUPPORTED-FEATURES.md"
ACTION_COLUMNS = [
    ("sceneByURL", "Scene URL"),
    ("sceneByName", "Scene name"),
    ("sceneByFragment", "Scene fragment"),
    ("sceneByQueryFragment", "Scene query fragment"),
    ("performerByURL", "Performer URL"),
    ("performerByName", "Performer name"),
    ("performerByFragment", "Performer fragment"),
]
SKIP = {"docs", "logs", "builder", "tools", ".local", "__pycache__", ".git",
        ".community-backup", "disabled"}

# Notes that cannot be inferred from the manifest.
EXTRA_NOTES: Dict[str, str] = {
    "12milf": "Stash: optional curl_cffi impersonation fallback.",
    "drtuber": "Stash: optional curl_cffi impersonation fallback.",
    "faphouse": "Stash: curl_cffi impersonation used; YT-DLP: impersonation used.",
    "iceporn": "Stash: optional curl_cffi impersonation fallback.",
    "ixxx": "Stash: curl_cffi impersonation used; YT-DLP: impersonation used.",
    "kink": "Stash: script scraper with optional curl_cffi impersonation fallback.",
    "pimpbunny": "Stash: curl_cffi impersonation required; YT-DLP: impersonation required.",
    "porndoe": "Stash: curl_cffi impersonation used; YT-DLP: impersonation used.",
    "pornflip": "Stash: optional curl_cffi challenge fallback.",
    "qorno": "Stash: curl_cffi impersonation required behind Cloudflare.",
    "stiefmutter": "Stash: optional curl_cffi impersonation fallback.",
    "xhamster": "YT-DLP: impersonation via curl_cffi.",
    "SpankBang": "Stash/YT-DLP: curl_cffi impersonation required; optional FlareSolverr fallback. Disabled package.",
    "_xscrape_shared": "Shared runtime and dependency discovery package; no scraper actions.",
    "iporntv": "Stash script scraper (JSON-LD + data-setup models); YT-DLP: JW Player HLS.",
}


def parse_manifest(directory: Path) -> Dict[str, Any]:
    path = directory / "manifest"
    data: Dict[str, Any] = {}
    if not path.is_file():
        return data
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith(("id:", "name:")):
            key, value = line.split(":", 1)
            data[key] = value.strip().strip("\"'")
        elif re.match(r"^\s+description:", line):
            text = line.split(":", 1)[1].strip().strip("\"'")
            data["description"] = text
    return data


def parse_actions(directory: Path) -> Dict[str, bool]:
    actions = {key: False for key, _ in ACTION_COLUMNS}
    for path in directory.glob("*.yml"):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for key in actions:
            if re.search(r"^" + re.escape(key) + r"\s*:", text, re.M):
                actions[key] = True
    return actions


def has_ytdlp(directory: Path) -> bool:
    root = directory / "yt_dlp_plugins"
    if not root.is_dir():
        return False
    return any(
        path.suffix == ".py" and "__pycache__" not in path.parts
        for path in root.rglob("*") if path.is_file())


def package_rows(directory: Path, disabled: bool = False) -> Tuple[str, Dict[str, Any]]:
    manifest = parse_manifest(directory)
    name = str(manifest.get("name") or directory.name)
    pid = str(manifest.get("id") or directory.name)
    actions = parse_actions(directory)
    notes = str(manifest.get("description") or "").strip()
    if not notes:
        readme = directory / "README.md"
        if readme.is_file():
            for line in readme.read_text(encoding="utf-8", errors="ignore").splitlines():
                text = line.strip()
                if text and not text.startswith(("#", "|", "```")):
                    notes = text
                    break
    extra = EXTRA_NOTES.get(directory.name) or EXTRA_NOTES.get(pid)
    if extra:
        notes = (notes + " " + extra).strip()
    if disabled:
        notes = (notes + " Disabled package.").strip()
    return name, {
        "directory": directory.name,
        "id": pid,
        "ytdlp": has_ytdlp(directory),
        "stash": any(actions.values()),
        "actions": actions,
        "notes": notes,
    }


def tick(value: bool) -> str:
    return "✓" if value else "—"


def row(name: str, data: Dict[str, Any]) -> str:
    fields = [name, tick(data["ytdlp"]), tick(data["stash"])]
    fields.extend(tick(data["actions"][key]) for key, _ in ACTION_COLUMNS)
    fields.append(data["notes"])
    return "| " + " | ".join(fields) + " |"


def flaresolverr_names() -> List[str]:
    """Packages whose runtime code references FlareSolverr."""
    names: List[str] = []
    for directory in sorted(PACKAGES.iterdir()):
        if not directory.is_dir() or directory.name.startswith((".", "_")):
            continue
        if directory.name in SKIP or not (directory / "manifest").exists():
            continue
        if any("FLARESOLVERR" in path.read_text(
                encoding="utf-8", errors="ignore").upper()
               for path in directory.rglob("*.py")):
            manifest = parse_manifest(directory)
            names.append(str(manifest.get("name") or directory.name))
    return names


def main(check: bool = False) -> int:
    rows: List[Tuple[str, Dict[str, Any]]] = []
    disabled_rows: List[Tuple[str, Dict[str, Any]]] = []
    for directory in sorted(PACKAGES.iterdir()):
        if not directory.is_dir() or directory.name.startswith("."):
            continue
        if directory.name in SKIP:
            continue
        if not (directory / "manifest").exists():
            continue
        rows.append(package_rows(directory))
    disabled_dir = ROOT / "disabled"
    if disabled_dir.is_dir():
        for directory in sorted(disabled_dir.iterdir()):
            if directory.is_dir() and (directory / "manifest").exists():
                disabled_rows.append(package_rows(directory, disabled=True))
    rows.sort(key=lambda item: item[0].lower())
    disabled_rows.sort(key=lambda item: item[0].lower())

    header = (
        "| Platform | YT-DLP | Stash | Scene URL | Scene name | "
        "Scene fragment | Scene query fragment | Performer URL | "
        "Performer name | Performer fragment | Notes |")
    separator = (
        "| --- | :---: | :---: | :---: | :---: | :---: | :---: | "
        ":---: | :---: | :---: | --- |")
    lines = [
        "# Supported platform features",
        "",
        "Generated from the packages and manifests in this repository.",
        "`✓` means supported; `—` means not provided.",
        "",
        header,
        separator,
    ]
    lines.extend(row(name, data) for name, data in rows)
    if disabled_rows:
        lines.extend(["", "## Disabled packages", "", header, separator])
        lines.extend(row(name, data) for name, data in disabled_rows)
    lines.extend([
        "",
        "## Legend",
        "",
    ])
    for key, label in ACTION_COLUMNS:
        lines.append(f"- **{label}** — `{key}`")
    lines.extend([
        "- **YT-DLP** — a local extractor plugin exists in `yt_dlp_plugins/extractor/`.",
        "- **Stash** — at least one Stash YAML scraper action exists.",
        "",
        "## Network requirements",
        "",
        "- **FlareSolverr:** optional fallback in " +
        ", ".join(flaresolverr_names()) +
        ". Configure it with the package-specific variable "
        "(for example `HQPORNER_FLARESOLVERR_URL`) or the shared "
        "`FLARESOLVERR_URL`; the disabled SpankBang package also supports it.",
        "- **TLS impersonation (`curl_cffi`):** noted per package above. Stash",
        "  scripts use it when available and fall back to stdlib/system `curl`;",
        "  yt-dlp plugins use the host yt-dlp impersonation support.",
        "",
    ])
    rendered = "\n".join(lines) + "\n"
    if check:
        try:
            current = OUTPUT.read_text(encoding="utf-8")
        except OSError:
            current = None
        if current != rendered:
            print(f"{OUTPUT} is stale; run python3 builder/build_feature_matrix.py",
                  file=sys.stderr)
            return 1
        print(f"{OUTPUT} is up to date")
        return 0

    OUTPUT.write_text(rendered, encoding="utf-8")
    print(f"wrote {OUTPUT} ({len(rows)} enabled, {len(disabled_rows)} disabled)")
    print(f"yt-dlp: {sum(1 for _, d in rows if d['ytdlp'])}")
    print(f"stash: {sum(1 for _, d in rows if d['stash'])}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="Fail if docs/SUPPORTED-FEATURES.md is out of date")
    args = parser.parse_args()
    raise SystemExit(main(check=args.check))

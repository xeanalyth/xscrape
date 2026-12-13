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
# Partial-title search results from the 2026-12-13 audit of all 115 installed
# scene scrapers. True means every tested head/middle/tail fragment resolved to
# the expected scene; False means at least one fragment returned another scene
# or no result; None means the title was too short to split, no target was
# available, or the package was added after the audit. Refresh the raw data with
# the partial-title audit described in docs/BACKLOG.md.
PARTIAL_TITLE_AUDIT: Dict[str, Any] = {
    # Supported: every tested partial resolved to the expected scene.
    "alohatube": True, "analvids": True, "bigvideo": True,
    "darknessporn": True, "drtuber": True, "fakings": True,
    "familystrokes": True, "faplane": True, "fapnado": True,
    "gaywire": True, "iafd": True, "iceporn": True, "inporn": True,
    "iporntv": True, "ixxx": True, "keporn": True, "letsdoeit": True,
    "mofos": True, "nastyclub": True, "pornbaker": True, "porndoe": True,
    "pornflip": True, "pornhub": True, "pornone": True, "pornslash": True,
    "porntry": True, "privatehomeclips": True, "prnvids": True,
    "punishworld": True, "redtube": True, "sexyhub": True, "someporn": True,
    "stiefmutter": True, "sugardaddyporn": True, "teen21": True,
    "thumbzilla": True, "tnaflix": True, "touchmywife": True, "tporn": True,
    "tubebdsm": True, "uanal": True, "vidzx": True, "vip4k": True,
    "vxxx": True, "whynotbi": True, "xnxx": True,
    # Not reliable: the expected scene was in the results but another scene was
    # selected, or the site's own search did not return it for partial phrases.
    "01tube": False, "12milf": False, "aznude": False, "beeg": False,
    "biguysfuck": False, "burningangel": False, "definebabe": False,
    "eastboys": False, "eporner": False, "faphouse": False,
    "fetishshrine": False, "fuxxx": False, "gayhdporno": False,
    "hotguysfuck": False, "kink": False, "kinkytom": False,
    "manyvids": False, "mypervyfamily": False, "myvidster": False,
    "nuvid": False, "pimpbunny": False, "pornhat": False,
    "pornmegaload": False, "pornzog": False, "roccosiffredifilms": False,
    "steproleplay": False, "teentuber": False, "thefantazy": False,
    "wapbold": False, "xfeed": False, "xhamster": False, "xvideos": False,
    "xxxbunker": False, "youjizz": False, "youporn": False, "yousex": False,
    "zenporn": False,
    # Not assessed: title too short to split, no target, or added later.
    "bangbros": None, "bdsmx": None, "boyfriendtv": None, "brazzers": None,
    "czechhunter": None, "hqporner": None, "loyalfans": None,
    "manporn": None, "pornolab": None, "qorno": None, "realitykings": None,
    "realitylovers": None, "rule34video": None, "txxx": None,
    "xcavy": None, "xredwap": None,
}
TITLE_ACTIONS = ("sceneByName", "sceneByFragment", "sceneByQueryFragment")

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
    requires: List[str] = []
    in_requires = False
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith(("id:", "name:")):
            key, value = line.split(":", 1)
            data[key] = value.strip().strip("\"'")
            continue
        elif re.match(r"^\s+description:", line):
            text = line.split(":", 1)[1].strip().strip("\"'")
            data["description"] = text
            continue
        if in_requires:
            stripped = line.strip()
            if stripped.startswith("- "):
                requires.append(stripped[2:].strip().strip("\"'"))
                continue
            if stripped and not stripped.startswith("#"):
                in_requires = False
        if re.match(r"^requires:\s*$", line):
            in_requires = True
    if requires:
        data["requires"] = requires
    return data


def display_name(manifest: Dict[str, Any], directory: Path) -> str:
    """Manifest name without the xscrape "XS: " prefix Stash uses for grouping."""
    name = str(manifest.get("name") or directory.name).strip()
    if name.startswith("XS: "):
        name = name[len("XS: "):].strip()
    return name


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
    name = display_name(manifest, directory)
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
    ytdlp = has_ytdlp(directory)
    if not ytdlp:
        for required in manifest.get("requires") or []:
            if has_ytdlp(PACKAGES / str(required)):
                ytdlp = True
                break
    return name, {
        "directory": directory.name,
        "id": pid,
        "ytdlp": ytdlp,
        "stash": any(actions.values()),
        "actions": actions,
        "notes": notes,
    }


def tick(value: bool) -> str:
    return "✓" if value else "—"


def partial_title_tick(data: Dict[str, Any]) -> str:
    """Indicate whether partial titles resolve reliably for this package."""
    if not any(data["actions"][key] for key in TITLE_ACTIONS):
        return "—"
    status = PARTIAL_TITLE_AUDIT.get(data["directory"])
    if status is None:
        return "?"
    return "✓" if status else "✗"


def row(name: str, data: Dict[str, Any]) -> str:
    fields = [name, tick(data["ytdlp"]), tick(data["stash"])]
    fields.extend(tick(data["actions"][key]) for key, _ in ACTION_COLUMNS)
    fields.insert(7, partial_title_tick(data))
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
            names.append(display_name(manifest, directory))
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
        "Scene fragment | Scene query fragment | Partial title | "
        "Performer URL | Performer name | Performer fragment | Notes |")
    separator = (
        "| --- | :---: | :---: | :---: | :---: | :---: | :---: | "
        ":---: | :---: | :---: | :---: | --- |")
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
        "- **Partial title** — `✓` head/middle/tail fragments of a known scene"
        " title resolved to that scene in the 2026-12-13 audit; `✗` at least one"
        " tested fragment returned another scene or no result; `?` not assessed"
        " (title too short to split, no target, or package added later); `—` no"
        " scene title action.",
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

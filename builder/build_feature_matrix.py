#!/usr/bin/env python3
"""Generate the xscrape feature matrix and searchable feature page.

Outputs:
    docs/SCRAPER-FEATURES.md      Markdown matrix (checked in CI)
    builder/scrapers.json         Feature data for the published page

The static searchable page lives at ``builder/matrix.html``; both files are
copied into the GitHub Pages artifact unchanged except for the data.

The published page is also written to the GitHub Pages artifact by
``builder/build_release.py --site`` (as ``index.html`` plus
``scrapers.json``), mirroring the layout of the community scraper list.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "scrapers"
OUTPUT = ROOT / "docs" / "SCRAPER-FEATURES.md"
HTML_PAGE = ROOT / "builder" / "matrix.html"
DATA_OUTPUT = ROOT / "builder" / "scrapers.json"
CONFIG_PATH = ROOT / "builder" / "packages.toml"
SKIP = {"docs", "logs", "builder", "tools", ".local", "__pycache__", ".git",
        ".community-backup", "disabled"}

# Stash action groups, in the order the community scraper list uses them.
ACTION_GROUPS: List[Tuple[str, str, List[Tuple[str, str]]]] = [
    ("scene", "Scene", [
        ("sceneByURL", "url"),
        ("sceneByName", "name"),
        ("sceneByFragment", "fragment"),
        ("sceneByQueryFragment", "queryFragment"),
    ]),
    ("gallery", "Gallery", [
        ("galleryByURL", "url"),
        ("galleryByFragment", "fragment"),
    ]),
    ("image", "Images", [
        ("imageByURL", "url"),
        ("imageByFragment", "fragment"),
    ]),
    ("group", "Groups", [
        ("groupByURL", "url"),
    ]),
    ("performer", "Performer", [
        ("performerByURL", "url"),
        ("performerByName", "name"),
        ("performerByFragment", "fragment"),
    ]),
]
ACTION_COLUMNS = [
    (action, label)
    for _key, label, actions in ACTION_GROUPS
    for action, _kind in actions
]
# Columns used by the Markdown matrix. The HTML page groups these by content
# type, while the Markdown document keeps the original flat layout. Groups run
# scene, performer, images, gallery then groups, matching the HTML columns.
MARKDOWN_COLUMNS = [
    ("sceneByURL", "Scene URL"),
    ("sceneByName", "Scene name"),
    ("sceneByFragment", "Scene fragment"),
    ("sceneByQueryFragment", "Scene query fragment"),
    ("performerByURL", "Performer URL"),
    ("performerByName", "Performer name"),
    ("performerByFragment", "Performer fragment"),
    ("imageByURL", "Images URL"),
    ("imageByFragment", "Images fragment"),
    ("galleryByURL", "Gallery URL"),
    ("galleryByFragment", "Gallery fragment"),
    ("groupByURL", "Groups URL"),
]

# Notes that cannot be inferred from the manifest.
# Partial-title search results from the 2026-12-29 audit of all 181 installed
# scene scrapers with a scene name or fragment action. True means every tested
# head/middle/tail/short-head fragment resolved to the expected scene; False
# means at least one fragment returned another scene or no result; None means
# the title was too short to split, no target was available, or the package was
# not assessable. Refresh the raw data with builder/partial_title_audit.py.
PARTIAL_TITLE_AUDIT: Dict[str, Any] = {
    # Supported: every tested partial resolved to the expected scene.
    "01tube": True, "2beeg": True, "adultempire": True, "adulttime": True,
    "alohatube": True, "analdin": True, "analvids": True, "apornvideo": True,
    "bang": True, "bdsmx": True, "bigfuck": True, "bigvideo": True,
    "boyfriendtv": True, "brazzers": True, "camsoda": True,
    "classicretrosex": True, "darknessporn": True, "drtuber": True,
    "eporner": True, "extrememoviepass": True, "fakings": True,
    "familytherapyxxx": True, "faplane": True, "fetishshrine": True,
    "freeones": True, "fuxxx": True, "gay0day": True, "gaywire": True,
    "hdtube": True, "hdzog": True, "hegre": True, "hobbyporn": True,
    "hotntubes": True, "iafd": True, "iceporn": True, "inxxx": True,
    "iporntv": True, "ixxx": True, "justsextube": True, "keporn": True,
    "kingtwinks": True, "letsdoeit": True, "littlecapricedreams": True,
    "manporn": True, "mofos": True, "mydirtyhobby": True, "nastyclub": True,
    "niceporn": True, "nuvid": True, "oopsfamily": True, "pornflip": True,
    "pornhub": True, "pornid": True, "pornlux": True, "pornone": True,
    "pornslash": True, "porntry": True, "prnvids": True, "punishworld": True,
    "qorno": True, "ratxxx": True, "redtube": True, "reptyle": True,
    "roccosiffredifilms": True, "rule34video": True, "sexcom": True,
    "sexvid": True, "sexyhub": True, "stiefmutter": True,
    "subspaceland": True, "teen21": True, "teenporn24": True,
    "thegay": True, "thumbzilla": True, "touchmywife": True,
    "trahkino": True, "tubebdsm": True, "tubeon": True, "txxx": True,
    "ukdevilz": True, "vidzx": True, "vikiporn": True, "vip4k": True,
    "whynotbi": True, "worldphq": True, "xcafe": True, "xgroovy": True,
    "xnxx": True, "xozilla": True, "xvideos": True, "xxxi": True,
    "youngtek": True,
    # Not reliable: the expected scene was in the results but another scene was
    # selected, or the site's own search did not return it for partial phrases.
    "12milf": False, "3movs": False, "4kporn": False, "abbywinters": False,
    "anyporn": False, "assylum": False, "avexxx": False, "aznude": False,
    "babestube": False, "bangbros": False, "bdsmhole": False, "beeg": False,
    "blurredmedia": False, "crazyporn": False, "czechav": False,
    "definebabe": False, "eastboys": False, "eros": False,
    "exploitedteens": False, "faphouse": False, "fapnado": False,
    "gaybingo": False, "gayxnow": False, "gosexpod": False,
    "heavyfetish": False, "hotmovies": False, "inporn": False,
    "jizzbunker": False, "kink": False, "kinkytom": False,
    "love4porn": False, "manyvids": False, "maxporn": False,
    "megatube": False, "mypervyfamily": False, "myvidster": False,
    "noaporn": False, "okxxx": False, "peekvids": False,
    "pimpbunny": False, "playvids": False, "pornbaker": False,
    "pornbimbo": False, "pornbox": False, "porndoe": False,
    "porngem": False, "pornhat": False, "pornicom": False,
    "pornkut": False, "pornmegaload": False, "pornoreino": False,
    "pornotubeguru": False, "porntrex": False, "pornzog": False,
    "privatehomeclips": False, "realitykings": False,
    "realitylovers": False, "sinx": False, "sleazyneasy": False,
    "someporn": False, "steproleplay": False, "subbyhubby": False,
    "teentuber": False, "thefantazy": False, "tporn": False,
    "tuboff": False, "uanal": False, "upornia": False, "vxxx": False,
    "wapbold": False, "waybig": False, "xcavy": False, "xfeed": False,
    "xhamster": False, "xhamstertv": False, "xxxbunker": False,
    "youjizz": False, "youporn": False, "yousex": False, "zenporn": False,
    # Not assessed: title too short to split, no target, or blocked target.
    "clubseventeen": None, "corbinfisher": None, "czechhunter": None,
    "gayhdporno": None, "hqporner": None, "loyalfans": None,
    "nubiles": None, "pornolab": None, "xredwap": None,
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
    "heavyfetish": "Stash: curl_cffi impersonation required; YT-DLP: impersonation required.",
    "porndoe": "Stash: curl_cffi impersonation used; YT-DLP: impersonation used.",
    "pornflip": "Stash: optional curl_cffi challenge fallback.",
    "qorno": "Stash: curl_cffi impersonation required behind Cloudflare.",
    "stiefmutter": "Stash: optional curl_cffi impersonation fallback.",
    "xhamster": "YT-DLP: impersonation via curl_cffi.",
    "SpankBang": "Stash/YT-DLP: curl_cffi impersonation required; optional FlareSolverr fallback. Disabled package.",
    "_xscrape_shared": "Shared runtime and dependency discovery package; no scraper actions.",
    "iporntv": "Stash script scraper (JSON-LD + data-setup models); YT-DLP: JW Player HLS.",
}


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def parse_manifest(directory: Path) -> Dict[str, Any]:
    """Read the handful of manifest fields the feature matrix needs.

    The parser is deliberately dependency free so the check runs in minimal
    environments. Lists may be inline (``[]``) or block style.
    """
    path = directory / "manifest"
    data: Dict[str, Any] = {}
    metadata: Dict[str, Any] = {}
    requires: List[str] = []
    if not path.is_file():
        return data
    section = ""
    list_key: Optional[str] = None
    in_requires = False
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indented = raw[:1].isspace()
        if not indented:
            section = ""
            list_key = None
            in_requires = False
            if stripped == "metadata:":
                section = "metadata"
                continue
            if re.match(r"^requires:\s*$", stripped):
                in_requires = True
                continue
            match = re.match(r"^(id|name|version|date|content_hash):\s*(.*)$",
                             stripped)
            if match:
                data[match.group(1)] = _unquote(match.group(2))
            continue
        if in_requires:
            if stripped.startswith("- "):
                requires.append(_unquote(stripped[2:]))
            continue
        if section != "metadata":
            continue
        if stripped.startswith("- "):
            if list_key:
                metadata.setdefault(list_key, []).append(_unquote(stripped[2:]))
            continue
        match = re.match(r"^([A-Za-z0-9_]+):\s*(.*)$", stripped)
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        list_key = None
        if value in ("", "[]"):
            metadata[key] = []
            if value == "":
                list_key = key
        elif value.startswith("[") and value.endswith("]"):
            metadata[key] = [
                _unquote(item) for item in value[1:-1].split(",")
                if item.strip()
            ]
        else:
            metadata[key] = _unquote(value)
    if requires:
        data["requires"] = requires
    if metadata:
        data["metadata"] = metadata
    return data


def display_name(manifest: Dict[str, Any], directory: Path) -> str:
    """Manifest name without the xscrape " (XS)" suffix Stash uses for grouping."""
    name = str(manifest.get("name") or directory.name).strip()
    suffix = " (XS)"
    if name.endswith(suffix):
        name = name[:-len(suffix)].strip()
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


def uses_script(directory: Path) -> bool:
    for path in directory.glob("*.yml"):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if re.search(r"^\s*(?:-\s*)?action:\s*script\s*$", text, re.M):
            return True
    return False


def uses_community_wrapper(directory: Path) -> bool:
    """True for packages wrapping the shared community XPath/JSON runtime."""
    for path in sorted(directory.glob("*_scraper.py")):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if ("xscrape_common.community_scrape" in text
                or "run_site_cli" in text):
            return True
    return False


def has_ytdlp(directory: Path) -> bool:
    root = directory / "yt_dlp_plugins"
    if not root.is_dir():
        return False
    return any(
        path.suffix == ".py" and "__pycache__" not in path.parts
        for path in root.rglob("*") if path.is_file())


def yaml_urls(directory: Path) -> List[str]:
    """Collect URL patterns from a YAML's ``url:`` blocks as a fallback."""
    urls: List[str] = []
    for path in sorted(directory.glob("*.yml")):
        in_url = False
        for line in path.read_text(
                encoding="utf-8", errors="ignore").splitlines():
            if re.match(r"^\s*url:\s*$", line):
                in_url = True
                continue
            if in_url:
                match = re.match(r"^\s*-\s+(.+)$", line)
                if match:
                    urls.append(_unquote(match.group(1)))
                else:
                    in_url = False
    return urls


def package_sites(manifest: Dict[str, Any], directory: Path) -> List[str]:
    metadata = manifest.get("metadata") or {}
    urls: List[str] = []
    for key in ("scene_urls", "performer_urls", "gallery_urls",
                "group_urls", "image_urls", "index_urls"):
        value = metadata.get(key)
        if isinstance(value, list):
            urls.extend(str(item) for item in value if item)
        elif value:
            urls.append(str(value))
    index_url = metadata.get("index_url")
    if index_url:
        urls.append(str(index_url))
    if not urls:
        urls = yaml_urls(directory)
    seen = set()
    sites: List[str] = []
    for url in urls:
        url = re.sub(r"^https?://", "", url.strip())
        url = re.sub(r"^www\.", "", url)
        if url and url not in seen:
            seen.add(url)
            sites.append(url)
    return sites


def package_scrapes(manifest: Dict[str, Any]) -> List[str]:
    value = (manifest.get("metadata") or {}).get("scrapes") or []
    if isinstance(value, list):
        return [str(item) for item in value if item]
    return [str(value)]


def package_category(manifest: Dict[str, Any]) -> str:
    value = str((manifest.get("metadata") or {}).get("category") or "").strip()
    return value if value in ("studio", "network", "marketplace",
                              "aggregator") else ""


def package_preferred_phase(manifest: Dict[str, Any]) -> Optional[int]:
    raw = (manifest.get("metadata") or {}).get("preferred_phase")
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value in (2, 3) else None


def package_trigger_words(manifest: Dict[str, Any]) -> List[str]:
    value = (manifest.get("metadata") or {}).get("trigger_words") or []
    if isinstance(value, list):
        return [str(item) for item in value if item]
    return [str(value)]


def last_update(manifest: Dict[str, Any]) -> str:
    text = str(manifest.get("date") or "").strip()
    if not text:
        return ""
    try:
        parsed = dt.datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return text
    return parsed.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def package_rows(directory: Path, disabled: bool = False) -> Tuple[str, Dict[str, Any]]:
    manifest = parse_manifest(directory)
    name = display_name(manifest, directory)
    pid = str(manifest.get("id") or directory.name)
    actions = parse_actions(directory)
    notes = str((manifest.get("metadata") or {}).get("description") or "").strip()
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
    yml_files = sorted(path.name for path in directory.glob("*.yml"))
    filename = f"{directory.name}/{yml_files[0]}" if yml_files else ""
    return name, {
        "directory": directory.name,
        "id": pid,
        "filename": filename,
        "sites": package_sites(manifest, directory),
        "scrapes": package_scrapes(manifest),
        "category": package_category(manifest),
        "preferredPhase": package_preferred_phase(manifest),
        "triggerWords": package_trigger_words(manifest),
        "ytdlp": ytdlp,
        "stash": any(actions.values()),
        "python": uses_script(directory),
        "wrapper": uses_community_wrapper(directory),
        "cdp": False,
        "actions": actions,
        "notes": notes,
        "lastUpdate": last_update(manifest),
        "disabled": disabled,
    }


def collect() -> Tuple[List[Tuple[str, Dict[str, Any]]],
                       List[Tuple[str, Dict[str, Any]]]]:
    rows: List[Tuple[str, Dict[str, Any]]] = []
    disabled_rows: List[Tuple[str, Dict[str, Any]]] = []
    for directory in sorted(PACKAGES.iterdir()):
        # Underscore directories hold shared libraries, not site packages.
        if not directory.is_dir() or directory.name.startswith((".", "_")):
            continue
        if directory.name in SKIP:
            continue
        if not (directory / "manifest").exists():
            continue
        rows.append(package_rows(directory))
    disabled_dir = ROOT / "disabled"
    if disabled_dir.is_dir():
        for directory in sorted(disabled_dir.iterdir()):
            if (directory.is_dir()
                    and not directory.name.startswith("_")
                    and (directory / "manifest").exists()):
                disabled_rows.append(package_rows(directory, disabled=True))
    rows.sort(key=lambda item: item[0].lower())
    disabled_rows.sort(key=lambda item: item[0].lower())
    return rows, disabled_rows


def tick(value: bool) -> str:
    return "✓" if value else "—"


CATEGORY_LABELS = {"aggregator": "tube", "marketplace": "market"}


def category_label(value: Any) -> str:
    text = str(value or "")
    return CATEGORY_LABELS.get(text, text)


def python_tick(data: Dict[str, Any]) -> str:
    """Pure Python script icon or wrapper-runtime icon."""
    if data.get("wrapper"):
        return "🧩"
    if data.get("python"):
        return "🐍"
    return "—"


def partial_title_tick(data: Dict[str, Any]) -> str:
    """Indicate whether partial titles resolve reliably for this package."""
    if not any(data["actions"][key] for key in TITLE_ACTIONS):
        return "—"
    status = PARTIAL_TITLE_AUDIT.get(data["directory"])
    if status is None:
        return "?"
    return "✓" if status else "✗"


def row(name: str, data: Dict[str, Any]) -> str:
    phase = data.get("preferredPhase")
    fields = [name, category_label(data.get("category")) or "—",
              str(phase) if phase is not None else "—",
              python_tick(data), tick(data["stash"])]
    fields.extend(tick(data["actions"][key]) for key, _ in MARKDOWN_COLUMNS)
    fields.append(partial_title_tick(data))
    fields.append(tick(data["ytdlp"]))
    fields.append(data["notes"])
    return "| " + " | ".join(fields) + " |"


def table_header() -> List[str]:
    columns = ["Platform", "Category", "Phase", "Python", "Stash"]
    columns.extend(label for _, label in MARKDOWN_COLUMNS)
    columns.extend(["Partial title", "YT-DLP", "Notes"])
    aligns = ["---", ":---:", ":---:", ":---:", ":---:"]
    aligns.extend(":---:" for _ in MARKDOWN_COLUMNS)
    aligns.extend([":---:", ":---:", "---"])
    return [
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join(aligns) + " |",
    ]


def pages_url() -> str:
    try:
        config = tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return str(config.get("release", {}).get("pages_url") or "").rstrip("/")
    except (OSError, tomllib.TOMLDecodeError, AttributeError):
        return ""


def render_markdown(rows: List[Tuple[str, Dict[str, Any]]],
                    disabled_rows: List[Tuple[str, Dict[str, Any]]]) -> str:
    header = table_header()
    lines = [
        "# Supported platform features",
        "",
        "Generated from the packages and manifests in this repository.",
        "`✓` means supported; `—` means not provided. The same data is published",
        "as a searchable page at "
        + (f"<{pages_url()}>." if pages_url() else "the GitHub Pages site."),
        "",
    ]
    lines.extend(header)
    lines.extend(row(name, data) for name, data in rows)
    if disabled_rows:
        lines.extend(["", "## Disabled packages", ""])
        lines.extend(header)
        lines.extend(row(name, data) for name, data in disabled_rows)
    lines.extend([
        "",
        "## Legend",
        "",
    ])
    for key, label in MARKDOWN_COLUMNS:
        lines.append(f"- **{label}** — `{key}`")
    lines.extend([
        "- **Category** — `studio` for a specific studio or brand, `network` for a scraper covering more than two studios, `market` for a storefront/clip marketplace, or `tube` for a multi-studio tube or index.",
        "- **Phase** — preferred Scrape Orchestrator phase from `metadata.preferred_phase`: `2` for studio and network scrapers, `3` for market and tube scrapers.",
        "- **YT-DLP** — a local extractor plugin exists in `yt_dlp_plugins/extractor/`.",
        "- **Stash** — at least one Stash YAML scraper action exists.",
        "- **Python** — `🐍` pure Python script scraper; `🧩` wrapper around the shared community XPath/JSON parser runtime for now so it can run through Scrape Orchestrator's external script-scraper queue; `—` no script scraper.",
        "- **Partial title** — `✓` head/middle/tail/short-head fragments of a"
        " known scene title resolved to that scene in the 2026-12-29 audit;"
        " `✗` at least one tested fragment returned another scene or no result;"
        " `?` not assessed (title too short to split, no target, or package"
        " added later); `—` no scene title action.",
        "",
        "## Network requirements",
        "",
        "- **Solver (FlareSolverr or Byparr):** optional fallback in " +
        ", ".join(flaresolverr_names()) +
        ". Configure it with the package-specific variable "
        "(for example `HQPORNER_FLARESOLVERR_URL`) or the shared "
        "`FLARESOLVERR_URL`; select Byparr with `USE_SOLVER=byparr`. "
        "The disabled SpankBang package also supports the solver.",
        "- **TLS impersonation (`curl_cffi`):** noted per package above. Stash",
        "  scripts use it when available and fall back to stdlib/system `curl`;",
        "  yt-dlp plugins use the host yt-dlp impersonation support.",
        "",
    ])
    return "\n".join(lines) + "\n"


def search_types(data: Dict[str, Any]) -> Dict[str, Dict[str, bool]]:
    types: Dict[str, Dict[str, bool]] = {}
    for _key, _label, actions in ACTION_GROUPS:
        entry = {kind: bool(data["actions"].get(action))
                 for action, kind in actions}
        types[_key] = entry
    return types


def page_entry(name: str, data: Dict[str, Any]) -> Dict[str, Any]:
    if not any(data["actions"].get(action) for action in TITLE_ACTIONS):
        partial = "none"
    else:
        status = PARTIAL_TITLE_AUDIT.get(data["directory"])
        partial = "unknown" if status is None else ("yes" if status else "no")
    return {
        "name": name,
        "id": data["id"],
        "filename": data["filename"],
        "sites": data["sites"],
        "scrapes": data["scrapes"],
        "category": data["category"],
        "preferredPhase": data["preferredPhase"],
        "triggerWords": data["triggerWords"],
        "searchTypes": search_types(data),
        "requires": {
            "python": bool(data["python"]),
            "cdp": bool(data["cdp"]),
        },
        "wrapper": bool(data["wrapper"]),
        "ytdlp": bool(data["ytdlp"]),
        "partialTitle": partial,
        "lastUpdate": data["lastUpdate"],
        "notes": data["notes"],
        "disabled": bool(data["disabled"]),
    }


def page_data(rows: List[Tuple[str, Dict[str, Any]]],
              disabled_rows: List[Tuple[str, Dict[str, Any]]]) -> List[Dict[str, Any]]:
    return [page_entry(name, data) for name, data in rows + disabled_rows]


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


def render_data(entries: List[Dict[str, Any]]) -> str:
    return json.dumps(entries, indent=2, ensure_ascii=False) + "\n"


def write_site(output: Path,
               entries: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Publish the static feature page and its generated data file."""
    if entries is None:
        rows, disabled_rows = collect()
        entries = page_data(rows, disabled_rows)
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_text(
        HTML_PAGE.read_text(encoding="utf-8"), encoding="utf-8")
    (output / "scrapers.json").write_text(
        render_data(entries), encoding="utf-8")
    return entries


def main(check: bool = False) -> int:
    rows, disabled_rows = collect()
    rendered = render_markdown(rows, disabled_rows)
    data = render_data(page_data(rows, disabled_rows))

    if check:
        stale = False
        for path, expected in ((OUTPUT, rendered), (DATA_OUTPUT, data)):
            try:
                current = path.read_text(encoding="utf-8")
            except OSError:
                current = None
            if current != expected:
                print(f"{path} is stale; run "
                      "python3 builder/build_feature_matrix.py", file=sys.stderr)
                stale = True
        if stale:
            return 1
        print(f"{OUTPUT} and {DATA_OUTPUT} are up to date")
        return 0

    OUTPUT.write_text(rendered, encoding="utf-8")
    DATA_OUTPUT.write_text(data, encoding="utf-8")
    print(f"wrote {OUTPUT} and {DATA_OUTPUT} "
          f"({len(rows)} enabled, {len(disabled_rows)} disabled)")
    print(f"yt-dlp: {sum(1 for _, d in rows if d['ytdlp'])}")
    print(f"stash: {sum(1 for _, d in rows if d['stash'])}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="Fail if the generated docs are out of date")
    args = parser.parse_args()
    raise SystemExit(main(check=args.check))

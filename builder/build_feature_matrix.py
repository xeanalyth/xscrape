#!/usr/bin/env python3
"""Generate the xscrape feature matrix and searchable feature page.

Outputs:
    docs/SUPPORTED-FEATURES.md    Markdown matrix (checked in CI)
    docs/SUPPORTED-FEATURES.html  Self-contained searchable page

The published page is also written to the GitHub Pages artifact by
``builder/build_release.py --site`` (as ``index.html`` plus
``scrapers.json``), mirroring the layout of the community scraper list.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "scrapers"
OUTPUT = ROOT / "docs" / "SUPPORTED-FEATURES.md"
HTML_OUTPUT = ROOT / "docs" / "SUPPORTED-FEATURES.html"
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
MARKERS = {
    "url": "🔗",
    "name": "🔍",
    "fragment": "🧠",
    "queryFragment": "🔎",
}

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


def uses_script(directory: Path) -> bool:
    for path in directory.glob("*.yml"):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if re.search(r"^\s*action:\s*script\s*$", text, re.M):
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
        "ytdlp": ytdlp,
        "stash": any(actions.values()),
        "python": uses_script(directory),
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
    return rows, disabled_rows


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


def action_cell(data: Dict[str, Any],
                actions: List[Tuple[str, str]]) -> str:
    markers = [MARKERS[kind] for action, kind in actions
               if data["actions"].get(action)]
    return " ".join(markers) if markers else "—"


def sites_cell(data: Dict[str, Any]) -> str:
    sites = data["sites"]
    if not sites:
        return "—"
    return "<br>".join(html.escape(site) for site in sites)


def row(name: str, data: Dict[str, Any]) -> str:
    fields = [html.escape(name), sites_cell(data)]
    for _, _, actions in ACTION_GROUPS:
        fields.append(action_cell(data, actions))
    fields.extend([
        tick(data["ytdlp"]),
        tick(data["python"]),
        tick(data["cdp"]),
        partial_title_tick(data),
        data["lastUpdate"][:10] or "—",
        data["notes"],
    ])
    return "| " + " | ".join(fields) + " |"


def table_header() -> List[str]:
    columns = ["Platform", "Sites"]
    columns.extend(label for _, label, _ in ACTION_GROUPS)
    columns.extend([
        "yt-dlp", "Python", "CDP", "Partial title", "Last update", "Notes",
    ])
    aligns = ["---", "---"]
    aligns.extend(":---:" for _ in ACTION_GROUPS)
    aligns.extend([":---:", ":---:", ":---:", ":---:", ":---:", "---"])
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
        "Each capability column lists the search types it supports: "
        + ", ".join(f"`{marker}` {label.lower()}"
                    for label, marker in (
                        ("URL", MARKERS["url"]),
                        ("Name", MARKERS["name"]),
                        ("Fragment", MARKERS["fragment"]),
                        ("Query fragment", MARKERS["queryFragment"]))),
        "",
    ])
    for _, label, actions in ACTION_GROUPS:
        details = ", ".join(f"`{MARKERS[kind]}` `{action}`"
                            for action, kind in actions)
        lines.append(f"- **{label}** — {details}")
    lines.extend([
        "- **yt-dlp** — a local extractor plugin exists in `yt_dlp_plugins/`.",
        "- **Python** — the Stash scraper runs a Python script.",
        "- **CDP** — the scraper drives Chrome DevTools Protocol.",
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
        "searchTypes": search_types(data),
        "requires": {
            "python": bool(data["python"]),
            "cdp": bool(data["cdp"]),
        },
        "ytdlp": bool(data["ytdlp"]),
        "partialTitle": partial,
        "lastUpdate": data["lastUpdate"],
        "notes": data["notes"],
        "disabled": bool(data["disabled"]),
    }


def page_data(rows: List[Tuple[str, Dict[str, Any]]],
              disabled_rows: List[Tuple[str, Dict[str, Any]]]) -> List[Dict[str, Any]]:
    return [page_entry(name, data) for name, data in rows + disabled_rows]


PAGE_CSS = """
:root{--fg:#1f2328;--muted:#59636e;--bg:#fff;--line:#d1d9e0;--strip:#f6f8fa;
--accent:#0969da;--tip-bg:#1f2328;--tip-fg:#fff}
@media (prefers-color-scheme:dark){:root{--fg:#e6edf3;--muted:#9198a1;
--bg:#0d1117;--line:#30363d;--strip:#151b23;--accent:#4493f8;
--tip-bg:#e6edf3;--tip-fg:#0d1117}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.navbar{display:flex;flex-wrap:wrap;justify-content:center;gap:1.5rem;
padding:.9rem 1rem;border-bottom:1px solid var(--line)}
.navbar a{font-weight:600}
.wrap{max-width:1500px;margin:0 auto;padding:1.25rem}
header h1{margin:0 0 .35rem;font-size:1.6rem}
header p{margin:0 0 1rem;color:var(--muted)}
#search{width:100%;padding:.65rem .8rem;font-size:1rem;border:1px solid
var(--line);border-radius:6px;background:var(--bg);color:var(--fg)}
#count{margin:.5rem 0 0;color:var(--muted);font-size:.9rem}
.table-scroll{overflow-x:auto;margin-top:1rem;border:1px solid var(--line);
border-radius:8px}
table{width:100%;border-collapse:collapse;font-size:.93rem}
thead{position:sticky;top:0;background:var(--bg);z-index:2}
th,td{padding:.5rem .65rem;border-bottom:1px solid var(--line);
text-align:left;vertical-align:top}
th{white-space:nowrap;font-size:.82rem;text-transform:uppercase;
letter-spacing:.03em;color:var(--muted);background:var(--bg)}
tbody tr:nth-child(even){background:var(--strip)}
tbody tr.disabled{opacity:.65}
tbody tr.hidden{display:none}
td.name{min-width:12rem;font-weight:600}
td.sites{min-width:14rem;max-width:22rem;word-break:break-word}
td.cap{text-align:center;white-space:nowrap}
td.num{text-align:center;white-space:nowrap}
.tooltip{position:relative;cursor:help}
.tooltip .tip{display:none;position:absolute;left:50%;bottom:125%;
transform:translateX(-50%);background:var(--tip-bg);color:var(--tip-fg);
padding:.35rem .5rem;border-radius:5px;font-size:.8rem;white-space:nowrap;
z-index:10;font-weight:400}
.tooltip:hover .tip{display:block}
details{display:inline-block}summary{cursor:pointer;color:var(--muted);
font-weight:400;font-size:.82rem}
details p{white-space:pre-line;margin:.35rem 0 0;color:var(--muted);
font-size:.82rem;font-weight:400}
.notes{max-width:30rem;color:var(--muted);font-size:.85rem}
#top-btn{position:fixed;right:1.25rem;bottom:1.25rem;width:2.6rem;
height:2.6rem;border:0;border-radius:50%;font-size:1.2rem;cursor:pointer;
background:var(--accent);color:#fff;box-shadow:0 2px 8px rgba(0,0,0,.3)}
footer{margin:1.5rem 0;color:var(--muted);font-size:.85rem}
@media(max-width:760px){.wrap{padding:.75rem}td.sites{max-width:12rem}}
"""

PAGE_JS = r"""
const DATA = JSON.parse(document.getElementById('scraper-data').textContent);
const searchInput = document.getElementById('search');
const table = document.getElementById('scraper-list');
const count = document.getElementById('count');
const TYPES = {
  url: ['URL', '🔗'],
  name: ['Name', '🔍'],
  fragment: ['Smart', '🧠'],
  queryFragment: ['Query', '🔎'],
};
const GROUP_LABELS = {
  scene: 'Scene', gallery: 'Gallery', image: 'Images', group: 'Groups',
  performer: 'Performer',
};
const anyTrue = (obj) => Object.values(obj || {}).some(Boolean);

function details(summaryText, values) {
  if (!values || !values.length) {
    const span = document.createElement('span');
    span.textContent = summaryText;
    return span;
  }
  const box = document.createElement('details');
  const summary = document.createElement('summary');
  summary.textContent = summaryText;
  const p = document.createElement('p');
  p.textContent = values.join('\n');
  box.append(summary, p);
  return box;
}

function capability(td, obj) {
  if (!anyTrue(obj)) {
    td.textContent = '—';
    return;
  }
  const wrap = document.createElement('span');
  wrap.className = 'tooltip';
  const tip = document.createElement('span');
  tip.className = 'tip';
  const lines = [];
  let chars = '';
  for (const [key, [label, emoji]] of Object.entries(TYPES)) {
    if (!(key in (obj || {}))) continue;
    lines.push(`${label}: ${obj[key] ? '✅' : '❌'}`);
    if (obj[key]) chars += emoji;
  }
  wrap.textContent = chars;
  tip.textContent = lines.join(' | ');
  wrap.appendChild(tip);
  td.appendChild(wrap);
}

function boolCell(td, value, yes, no) {
  td.textContent = value ? yes : no;
}

function buildRow(item) {
  const tr = document.createElement('tr');
  if (item.disabled) tr.className = 'disabled';

  const name = tr.insertCell();
  name.className = 'name';
  const label = document.createElement('span');
  label.textContent = item.name;
  name.appendChild(label);
  if (item.scrapes && item.scrapes.length) {
    name.appendChild(document.createElement('br'));
    name.appendChild(details(`${item.scrapes.length} site${item.scrapes.length === 1 ? '' : 's'}`, item.scrapes));
  }
  if (item.disabled) {
    name.appendChild(document.createElement('br'));
    const tag = document.createElement('em');
    tag.textContent = 'disabled';
    tag.style.fontWeight = '400';
    name.appendChild(tag);
  }

  const sites = tr.insertCell();
  sites.className = 'sites';
  sites.appendChild(details(item.sites[0] || '—', item.sites.slice(1)));

  for (const key of Object.keys(GROUP_LABELS)) {
    const td = tr.insertCell();
    td.className = 'cap';
    capability(td, item.searchTypes[key]);
  }

  const ytdlp = tr.insertCell();
  ytdlp.className = 'num';
  boolCell(ytdlp, item.ytdlp, '✅', '—');

  const python = tr.insertCell();
  python.className = 'num';
  boolCell(python, item.requires.python, '🐍', '—');

  const cdp = tr.insertCell();
  cdp.className = 'num';
  boolCell(cdp, item.requires.cdp, '🌐', '—');

  const partial = tr.insertCell();
  partial.className = 'num';
  if (item.partialTitle === 'yes') {
    partial.textContent = '✅';
    partial.title = 'Partial titles resolved reliably in the 2026-12-13 audit';
  } else if (item.partialTitle === 'no') {
    partial.textContent = '❌';
    partial.title = 'At least one partial title did not resolve reliably';
  } else if (item.partialTitle === 'none') {
    partial.textContent = '—';
    partial.title = 'No scene title action';
  } else {
    partial.textContent = '?';
    partial.title = 'Not assessed: title too short, no target, or added later';
  }

  const updated = tr.insertCell();
  updated.className = 'num';
  updated.textContent = item.lastUpdate ? item.lastUpdate.slice(0, 10) : '—';
  if (item.lastUpdate) updated.title = item.lastUpdate;

  const notes = tr.insertCell();
  notes.className = 'notes';
  notes.textContent = item.notes || '';

  tr.dataset.search = [
    item.name, item.id, item.filename, item.notes,
    ...(item.sites || []), ...(item.scrapes || []),
  ].join(' ').toLowerCase();
  return tr;
}

const rows = DATA.map(buildRow);
table.append(...rows);

function applyFilter() {
  const query = searchInput.value.trim().toLowerCase();
  let shown = 0;
  for (const tr of rows) {
    const match = !query || tr.dataset.search.includes(query);
    tr.classList.toggle('hidden', !match);
    if (match) shown += 1;
  }
  count.textContent = `${shown} of ${rows.length} packages`;
  if (query) history.replaceState(null, '', `#${encodeURIComponent(query)}`);
  else history.replaceState(null, '', location.pathname + location.search);
}

const initial = decodeURIComponent(location.hash.slice(1));
if (initial) searchInput.value = initial;
applyFilter();

let timer = null;
searchInput.addEventListener('input', () => {
  clearTimeout(timer);
  timer = setTimeout(applyFilter, 150);
});
"""


def render_page(entries: List[Dict[str, Any]], site_url: str = "") -> str:
    repo = "https://github.com/xeanalyth/xscrape"
    try:
        config = tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        repo = str(config.get("release", {}).get("repository") or repo)
        repo = f"https://github.com/{repo}"
    except (OSError, tomllib.TOMLDecodeError, AttributeError):
        pass
    payload = json.dumps(entries, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")
    site_url = (site_url or pages_url()).rstrip("/")
    index_link = (f"{site_url}/main/index.yml" if site_url
                  else "main/index.yml")
    title = "xscrape Scrapers List"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>{PAGE_CSS}</style>
</head>
<body>
<nav class="navbar" aria-label="Project links">
  <a href="{html.escape(repo)}">GitHub</a>
  <a href="{html.escape(index_link)}">Scraper index</a>
  <a href="https://docs.stashapp.cc/beginner-guides/guide-to-scraping/">Guide to Scraping</a>
  <a href="https://docs.stashapp.cc/in-app-manual/scraping/">Scraping Help</a>
</nav>
<main class="wrap">
<header>
  <h1>{html.escape(title)}</h1>
  <p>Searchable feature matrix for the xscrape Stash scrapers and yt-dlp
  extractors. Use the filter to find a package by name, site or note.</p>
  <input type="text" id="search" placeholder="Search by name, site or note…"
    autocomplete="off" spellcheck="false" aria-label="Search packages">
  <p id="count"></p>
</header>
<div class="table-scroll">
<table>
<thead><tr>
  <th>Name</th><th>Sites</th><th>Scene</th><th>Gallery</th><th>Images</th>
  <th>Groups</th><th>Performer</th><th>yt-dlp</th><th>Python</th><th>CDP</th>
  <th>Partial title</th><th>Last update</th><th>Notes</th>
</tr></thead>
<tbody id="scraper-list"></tbody>
</table>
</div>
<footer>
  <p>✅ supported · — not provided. Hover a capability cell for its search
  types (🔗 URL, 🔍 name, 🧠 fragment, 🔎 query fragment). Partial title
  reflects the 2026-12-13 head/middle/tail audit; ? means not assessed.</p>
</footer>
</main>
<button id="top-btn" title="Back to top"
  onclick="window.scrollTo({{top: 0, behavior: 'smooth'}})">↑</button>
<script id="scraper-data" type="application/json">{payload}</script>
<script>{PAGE_JS}</script>
</body>
</html>
"""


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


def write_site(output: Path,
               entries: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Write the published page and data file into a GitHub Pages tree."""
    if entries is None:
        rows, disabled_rows = collect()
        entries = page_data(rows, disabled_rows)
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_text(render_page(entries), encoding="utf-8")
    (output / "scrapers.json").write_text(
        json.dumps(entries, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    return entries


def main(check: bool = False) -> int:
    rows, disabled_rows = collect()
    rendered = render_markdown(rows, disabled_rows)
    entries = page_data(rows, disabled_rows)
    page = render_page(entries)

    if check:
        stale = False
        for path, expected in ((OUTPUT, rendered), (HTML_OUTPUT, page)):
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
        print(f"{OUTPUT} and {HTML_OUTPUT} are up to date")
        return 0

    OUTPUT.write_text(rendered, encoding="utf-8")
    HTML_OUTPUT.write_text(page, encoding="utf-8")
    print(f"wrote {OUTPUT} and {HTML_OUTPUT} "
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

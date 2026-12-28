#!/usr/bin/env python3
"""Daily live tests for the xscrape Stash scrapers and yt-dlp extractors.

Each package is exercised against a real site target:

* Stash packages go through the running Stash GraphQL API, so the actual
  installed script/YAML scraper is invoked exactly as Stash invokes it.
* Packages with a yt-dlp extractor are run through the local yt-dlp plugin
  tree with ``--simulate --dump-single-json``.

Targets are discovered from the Stash library first (a real scene URL that
matches the package's manifest URL patterns). Packages without a matching
library scene use the curated fallbacks in ``builder/live_targets.toml``.

Results are written under ``logs/live-tests/<timestamp>/`` as JSONL plus a
Markdown summary. The tool is read-only: it never writes to Stash.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import ipaddress
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    import yaml
except ImportError:  # pragma: no cover - host Python has PyYAML
    yaml = None

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from local_env import load_local_env  # noqa: E402

load_local_env()
PACKAGES = ROOT / "scrapers"
DEFAULT_GRAPHQL = os.environ.get(
    "STASH_GRAPHQL_URL", "http://127.0.0.1:9999/graphql")
DEFAULT_TARGETS = ROOT / "builder" / "live_targets.toml"
DEFAULT_OUTPUT = ROOT / "logs" / "live-tests"


def _default_ytdlp() -> pathlib.Path:
    configured = os.environ.get("XSCRAPE_YTDLP_BIN")
    if configured:
        return pathlib.Path(configured).expanduser()
    found = shutil.which("yt-dlp")
    return pathlib.Path(found or "yt-dlp")


def _default_ytdlp_config() -> pathlib.Path | None:
    configured = os.environ.get("XSCRAPE_YTDLP_CONFIG")
    return pathlib.Path(configured).expanduser() if configured else None


YTDLP = _default_ytdlp()
YTDLP_CONFIG = _default_ytdlp_config()
# Keep the harness on the working-tree plugins only. Without an isolated
# XDG_CONFIG_HOME, yt-dlp also loads ~/.config/yt-dlp/plugins and an older
# installed copy can shadow the repo extractor under test.
YTDLP_CONFIG_HOME = tempfile.mkdtemp(prefix="xscrape-ytdlp-config-")

EXCLUDE_DIRS = {
    ".git", ".community-backup", "disabled", "dist", "docs", "logs", ".local",
    "builder", "tools", "__pycache__",
}
EXCLUDE_PACKAGES = {"_xscrape_shared", "_xscrape_aylo", "_xscrape_kvs"}

SCENE_ACTIONS = (
    "sceneByURL", "sceneByName", "sceneByFragment", "sceneByQueryFragment")
PERFORMER_ACTIONS = (
    "performerByURL", "performerByName", "performerByFragment")
GROUP_ACTIONS = ("groupByURL", "groupByFragment")
GALLERY_ACTIONS = ("galleryByURL", "galleryByFragment")
ALL_ACTIONS = SCENE_ACTIONS + PERFORMER_ACTIONS + GROUP_ACTIONS + GALLERY_ACTIONS

SCENE_QUERY = """
query($id: ID!, $url: String, $title: String) {
  scrapeSingleScene(
    source: {scraper_id: $id}
    input: {scene_input: {url: $url, title: $title}}
  ) {
    title
    code
    date
    urls
    studio { name }
    performers { name }
  }
}
"""

PERFORMER_QUERY = """
query($id: ID!, $url: String, $name: String) {
  scrapeSinglePerformer(
    source: {scraper_id: $id}
    input: {performer_input: {url: $url, name: $name}}
  ) {
    name
    urls
    birthdate
    country
    measurements
  }
}
"""

LIST_SCRAPERS_QUERY = """
{ listScrapers(types: [SCENE, PERFORMER, GROUP, GALLERY]) { id name } }
"""

SCENE_URL_QUERY = """
query($url: String!) {
  scrapeSceneURL(url: $url) {
    title
    code
    date
    urls
    studio { name }
    performers { name }
  }
}
"""

PERFORMER_URL_QUERY = """
query($url: String!) {
  scrapePerformerURL(url: $url) {
    name
    urls
    birthdate
    country
    measurements
  }
}
"""

GROUP_URL_QUERY = """
query($url: String!) {
  scrapeGroupURL(url: $url) {
    name
    date
    studio { name }
    urls
    front_image
  }
}
"""

GALLERY_URL_QUERY = """
query($url: String!) {
  scrapeGalleryURL(url: $url) {
    title
    date
    urls
    details
  }
}
"""

SCENE_SEARCH_QUERY = """
query($id: ID!, $q: String!) {
  scrapeSingleScene(source: {scraper_id: $id}, input: {query: $q}) {
    title
    code
    date
    urls
    studio { name }
    performers { name }
  }
}
"""

PERFORMER_SEARCH_QUERY = """
query($id: ID!, $q: String!) {
  scrapeSinglePerformer(source: {scraper_id: $id}, input: {query: $q}) {
    name
    urls
    birthdate
    country
    measurements
  }
}
"""

FIND_SCENES_QUERY = """
query($pattern: String!) {
  findScenes(
    filter: {per_page: 30}
    scene_filter: {url: {value: $pattern, modifier: INCLUDES}}
  ) {
    count
    scenes { id title urls }
  }
}
"""

FIND_PERFORMERS_QUERY = """
query($pattern: String!) {
  findPerformers(
    filter: {per_page: 30}
    performer_filter: {url: {value: $pattern, modifier: INCLUDES}}
  ) {
    count
    performers { id name urls }
  }
}
"""

FIND_GROUPS_QUERY = """
query($pattern: String!) {
  findGroups(
    filter: {per_page: 30}
    group_filter: {url: {value: $pattern, modifier: INCLUDES}}
  ) {
    count
    groups { id name urls }
  }
}
"""

URL_RE = re.compile(r"https?://[^\s\"'<>)\]]+")
ASSET_SUFFIXES = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".css", ".js",
    ".m3u8", ".mp4", ".webm", ".avif", ".ico",
}


def graphql(url: str, query: str, variables: Dict[str, Any],
            timeout: float) -> Dict[str, Any]:
    data = json.dumps({"query": query, "variables": variables}).encode()
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"})
    # The Stash endpoint is local/private. urllib's NO_PROXY matching does not
    # understand CIDR ranges such as 10.10.0.0/16, so when the proxy variables
    # are exported (as AGENTS.md recommends for live tests) the request would
    # otherwise go through the proxy and fail with HTTP 403.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        return {"errors": [{"message": f"HTTP {exc.code}"}]}
    except Exception as exc:
        return {"errors": [{"message": repr(exc)}]}


def is_public_url(url: str) -> bool:
    try:
        host = urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return False
    if not host:
        return False
    host = host.lower()
    if host in {"localhost", "jellyfin", "flaresolverr", "byparr"} or host.endswith(".local"):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return True
    return not (address.is_private or address.is_loopback or address.is_link_local)


def is_asset_url(url: str) -> bool:
    path = urllib.parse.urlsplit(url).path.lower()
    return any(path.endswith(suffix) for suffix in ASSET_SUFFIXES)


def clean_url(url: str) -> str:
    return url.rstrip(".,;)")


_PLACEHOLDER_VALUES = {
    "", "abc", "xyz", "test", "example", "placeholder", "none", "null",
    "slug", "id", "video", "model",
}


def is_placeholder_url(url: str) -> bool:
    """Reject documentation/test placeholder URLs such as ``id=`` or ``id=abc``."""
    text = str(url or "").strip()
    if not text:
        return True
    if any(char in text for char in "<>{}"):
        return True
    parts = urllib.parse.urlsplit(text)
    host = (parts.hostname or "").casefold()
    if host in {"example.com", "example.org", "example.net"} or host.endswith(
            ".example"):
        return True
    values = []
    for segment in (parts.path or "").split("/"):
        if "=" in segment:
            values.append(segment.split("=", 1)[1])
    for _key, value in urllib.parse.parse_qsl(
            parts.query, keep_blank_values=True):
        values.append(value)
    for value in values:
        cleaned = value.strip().casefold()
        if cleaned in _PLACEHOLDER_VALUES:
            return True
        if re.fullmatch(r"(?:x+|0+|\?+|\.\.\.|\u2026)", cleaned):
            return True
    return False


def read_manifest(directory: pathlib.Path) -> Dict[str, Any]:
    path = directory / "manifest"
    if not path.is_file():
        return {}
    if yaml is None:
        raise SystemExit("PyYAML is required to read package manifests")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def parse_actions_file(path: pathlib.Path) -> List[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    return [
        action for action in ALL_ACTIONS
        if re.search(r"^" + re.escape(action) + r"\s*:", text, re.M)
    ]


def parse_actions(directory: pathlib.Path) -> List[str]:
    actions = set()
    for path in directory.glob("*.yml"):
        actions.update(parse_actions_file(path))
    return sorted(actions)


def yaml_url_patterns(path: pathlib.Path) -> Dict[str, List[str]]:
    """Extract the action -> URL prefixes declared by one YAML file."""
    result = {"scene": [], "performer": [], "group": [], "gallery": []}
    if yaml is None:
        return result
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return result
    if not isinstance(data, dict):
        return result
    groups = {
        "scene": SCENE_ACTIONS,
        "performer": PERFORMER_ACTIONS,
        "group": GROUP_ACTIONS,
        "gallery": GALLERY_ACTIONS,
    }
    for kind, actions in groups.items():
        for action in actions:
            blocks = data.get(action)
            if isinstance(blocks, dict):
                blocks = [blocks]
            for block in blocks or []:
                if not isinstance(block, dict):
                    continue
                urls = block.get("url")
                if isinstance(urls, str):
                    urls = [urls]
                for url in urls or []:
                    if isinstance(url, str):
                        result[kind].append(url)
    return {kind: list(dict.fromkeys(urls))
            for kind, urls in result.items()}


def has_ytdlp_plugin(directory: pathlib.Path) -> bool:
    root = directory / "yt_dlp_plugins"
    if not root.is_dir():
        return False
    return any(path.suffix == ".py" and "__pycache__" not in path.parts
               for path in root.rglob("*") if path.is_file())


def discover_packages() -> Dict[str, Dict[str, Any]]:
    packages: Dict[str, Dict[str, Any]] = {}
    for directory in sorted(PACKAGES.iterdir()):
        if not directory.is_dir() or directory.name.startswith("."):
            continue
        if directory.name in EXCLUDE_DIRS or directory.name in EXCLUDE_PACKAGES:
            continue
        manifest = read_manifest(directory)
        requires = [str(value) for value in manifest.get("requires") or []]
        # A site package can rely on a family package for its yt-dlp
        # extractors; the merged plugin tree loads the family module.
        ytdlp = has_ytdlp_plugin(directory) or any(
            has_ytdlp_plugin(PACKAGES / requirement)
            for requirement in requires)
        if not manifest and not ytdlp:
            continue
        pid = str(manifest.get("id") or directory.name)
        metadata = manifest.get("metadata") or {}
        package = {
            "id": pid,
            "scraper_id": None,
            "parent": None,
            "directory": directory,
            "name": str(manifest.get("name") or pid),
            "scene_patterns": list(metadata.get("scene_urls") or []),
            "performer_patterns": list(metadata.get("performer_urls") or []),
            "group_patterns": list(metadata.get("group_urls") or []),
            "gallery_patterns": list(metadata.get("gallery_urls") or []),
            "actions": parse_actions(directory),
            "has_ytdlp": ytdlp,
            "has_tests": (directory / "tests").is_dir(),
            "requires": requires,
        }
        packages[pid] = package

        # The local scraper id is the YAML filename stem. Prefer it over the
        # manifest id so a community scraper with the same display name (for
        # example community EastBoys) cannot shadow the xscrape package.
        ymls = sorted(directory.glob("*.yml"))
        if ymls:
            package["scraper_id"] = ymls[0].stem

        # Multi-site packages: test each YAML file as its own Stash scraper.
        # KVS ships one YAML per site, so a single manifest-level test would
        # only ever look for an installed scraper called "kvs".
        if len(ymls) > 1:
            package["actions"] = []
            for yml in ymls:
                patterns = yaml_url_patterns(yml)
                unit_id = f"{pid}/{yml.stem}"
                packages[unit_id] = {
                    "id": unit_id,
                    "scraper_id": yml.stem,
                    "parent": pid,
                    "directory": directory,
                    "name": f"{package['name']} / {yml.stem}",
                    "scene_patterns": patterns["scene"],
                    "performer_patterns": patterns["performer"],
                    "group_patterns": patterns["group"],
                    "actions": parse_actions_file(yml),
                    "has_ytdlp": False,
                    "has_tests": package["has_tests"],
                }
    return packages


def load_targets(path: pathlib.Path) -> Dict[str, Any]:
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    return data


def resolve_timeout(cli_value: Any, configured_value: Any,
                    fallback: float) -> float:
    """Resolve a timeout with CLI > config default > built-in fallback."""
    if cli_value is not None:
        return float(cli_value)
    if configured_value is not None:
        return float(configured_value)
    return float(fallback)


def target_candidates(directory: pathlib.Path) -> List[str]:
    """URLs mentioned in README/tests, for fallback discovery."""
    candidates: List[str] = []
    files = [directory / "README.md"]
    if (directory / "tests").is_dir():
        files.extend(sorted((directory / "tests").rglob("*")))
    for path in files:
        if not path.is_file() or path.suffix not in {
                ".md", ".py", ".json", ".html", ".txt"}:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        candidates.extend(clean_url(match) for match in URL_RE.findall(text))
    return list(dict.fromkeys(candidates))


def looks_like_content_url(url: str, pattern: str) -> bool:
    """Reject site roots and listing URLs that only match the URL prefix."""
    if pattern not in url:
        return False
    tail = url.split(pattern, 1)[1]
    if tail.startswith("?"):
        return bool(tail[1:].strip("/"))
    tail = tail.split("?", 1)[0].strip("/")
    return bool(tail)


def matching_candidates(pattern: str, candidates: Iterable[str]) -> List[str]:
    result = []
    for url in candidates:
        if not looks_like_content_url(url, pattern):
            continue
        if is_placeholder_url(url):
            continue
        if not is_public_url(url) or is_asset_url(url):
            continue
        result.append(url)
    return result


def find_stash_urls(kind: str, patterns: List[str], graphql_url: str,
                    timeout: float) -> Tuple[Optional[str], List[str]]:
    """Return (matching pattern, public URLs) from the Stash library."""
    queries = {
        "scene": (FIND_SCENES_QUERY, "findScenes", "scenes"),
        "performer": (FIND_PERFORMERS_QUERY, "findPerformers", "performers"),
        "group": (FIND_GROUPS_QUERY, "findGroups", "groups"),
    }
    query, data_key, list_key = queries[kind]
    for pattern in patterns:
        if not pattern:
            continue
        result = graphql(graphql_url, query, {"pattern": pattern}, timeout)
        if result.get("errors"):
            continue
        data = (result.get("data") or {}).get(data_key) or {}
        urls: List[str] = []
        for item in data.get(list_key) or []:
            for url in item.get("urls") or []:
                url = clean_url(str(url))
                if (looks_like_content_url(url, pattern)
                        and not is_placeholder_url(url)
                        and is_public_url(url) and not is_asset_url(url)):
                    urls.append(url)
        if urls:
            return pattern, list(dict.fromkeys(urls))
    return None, []


def find_stash_performer_name(patterns: List[str], graphql_url: str,
                              timeout: float) -> Optional[str]:
    for pattern in patterns:
        if not pattern:
            continue
        result = graphql(
            graphql_url, FIND_PERFORMERS_QUERY, {"pattern": pattern}, timeout)
        if result.get("errors"):
            continue
        data = ((result.get("data") or {}).get("findPerformers") or {})
        for performer in data.get("performers") or []:
            name = str(performer.get("name") or "").strip()
            if name:
                return name
    return None


def rotate(values: List[str], offset: int) -> str:
    return values[offset % len(values)]


def resolve_targets(package: Dict[str, Any], overrides: Dict[str, Any],
                    graphql_url: str, timeout: float,
                    day_offset: int) -> Dict[str, Any]:
    """Resolve the live scene/performer/group/search targets for a package."""
    directory = package["directory"]
    candidates = target_candidates(directory)
    resolved: Dict[str, Any] = {
        "scene_url": overrides.get("scene_url"),
        "performer_url": overrides.get("performer_url"),
        "group_url": overrides.get("group_url"),
        "ytdlp_url": overrides.get("ytdlp_url"),
        "search_query": overrides.get("search_query"),
        "performer_name": overrides.get("performer_name"),
        "gallery_url": overrides.get("gallery_url"),
    }

    def resolve(kind: str, patterns: List[str], key: str) -> None:
        if resolved.get(key):
            return
        pattern, urls = find_stash_urls(kind, patterns, graphql_url, timeout)
        if urls:
            resolved[key] = rotate(urls, day_offset)
            resolved[f"{key}_source"] = f"stash:{pattern}"
            return
        for pattern in patterns:
            fallback = matching_candidates(pattern, candidates)
            if fallback:
                resolved[key] = rotate(fallback, day_offset)
                resolved[f"{key}_source"] = "readme/tests"
                return

    actions = set(package["actions"])
    scene_needed = "sceneByURL" in actions
    # yt-dlp-only packages still need a scene URL to hand to the extractor.
    if package.get("has_ytdlp") and not actions:
        scene_needed = True
    if scene_needed and package["scene_patterns"]:
        resolve("scene", package["scene_patterns"], "scene_url")
    if "performerByURL" in actions and package["performer_patterns"]:
        resolve("performer", package["performer_patterns"], "performer_url")
    if "groupByURL" in actions and package["group_patterns"]:
        resolve("group", package["group_patterns"], "group_url")
    if "galleryByURL" in actions:
        # Gallery URLs on the Aylo network are scene URLs, so the scene target
        # doubles as the gallery target when its pattern matches.
        if not resolved["gallery_url"] and resolved.get("scene_url"):
            scene_url = resolved["scene_url"]
            if any(pattern.lower() in scene_url.lower()
                   for pattern in package["gallery_patterns"]):
                resolved["gallery_url"] = scene_url
                resolved["gallery_url_source"] = resolved.get(
                    "scene_url_source", "scene target")

    search_actions = {
        "sceneByName", "sceneByQueryFragment", "sceneByFragment"}
    if not resolved["search_query"] and actions & search_actions:
        # Use a real library title for the site when one is available.
        pattern, urls = find_stash_urls(
            "scene", package["scene_patterns"], graphql_url, timeout)
        if urls:
            result = graphql(
                graphql_url, FIND_SCENES_QUERY, {"pattern": pattern}, timeout)
            data = ((result.get("data") or {}).get("findScenes") or {})
            scenes = [
                scene for scene in data.get("scenes") or []
                if any(pattern in url for url in scene.get("urls") or [])
                and str(scene.get("title") or "").strip()
            ]
            if scenes:
                resolved["search_query"] = scenes[0].get("title")
                resolved["search_query_source"] = f"stash:{pattern}"

    performer_search_actions = {"performerByName"}
    if not resolved.get("performer_name") and actions & performer_search_actions:
        name = find_stash_performer_name(
            package["performer_patterns"], graphql_url, timeout)
        if name:
            resolved["performer_name"] = name
            resolved["performer_name_source"] = "stash"

    if not resolved["ytdlp_url"]:
        for key in ("scene_url", "performer_url", "group_url"):
            if resolved.get(key):
                resolved["ytdlp_url"] = resolved[key]
                resolved["ytdlp_url_source"] = resolved.get(
                    f"{key}_source", "target")
                break

    return resolved


def installed_scrapers(graphql_url: str, timeout: float) -> Dict[str, Dict[str, str]]:
    result = graphql(graphql_url, LIST_SCRAPERS_QUERY, {}, timeout)
    if result.get("errors"):
        return {}
    return {
        str(item["id"]): item for item in result["data"]["listScrapers"]
    }


def find_installed(package: Dict[str, Any],
                   installed: Dict[str, Dict[str, str]]) -> Optional[str]:
    candidates = [
        package.get("scraper_id"), package["id"], package["name"],
        package["directory"].name,
    ]
    lowered = {key.lower(): key for key in installed}
    for candidate in candidates:
        if not candidate:
            continue
        match = lowered.get(str(candidate).lower())
        if match:
            return match
        if "/" in str(candidate):
            match = lowered.get(str(candidate).split("/", 1)[1].lower())
            if match:
                return match
    return None


def stash_scene_url_test(graphql_url: str, url: str,
                         timeout: float) -> Dict[str, Any]:
    """Exercise Stash's URL router (the real sceneByURL path)."""
    started = time.monotonic()
    result = graphql(graphql_url, SCENE_URL_QUERY, {"url": url}, timeout)
    elapsed = time.monotonic() - started
    scene = (result.get("data") or {}).get("scrapeSceneURL")
    real = bool(scene and (scene.get("title") or scene.get("urls")
                           or scene.get("code")))
    errors = result.get("errors") or []
    return {
        "status": "pass" if real else "fail",
        "seconds": round(elapsed, 2),
        "target": url,
        "error": errors[0].get("message") if errors else (
            "" if real else "no scene result"),
        "top": None if not real else {
            "title": scene.get("title"),
            "code": scene.get("code"),
            "date": scene.get("date"),
            "urls": scene.get("urls"),
            "studio": (scene.get("studio") or {}).get("name"),
            "performers": [
                performer.get("name")
                for performer in scene.get("performers") or []
            ],
        },
    }


def stash_performer_url_test(graphql_url: str, url: str,
                             timeout: float) -> Dict[str, Any]:
    """Exercise Stash's URL router (the real performerByURL path)."""
    started = time.monotonic()
    result = graphql(graphql_url, PERFORMER_URL_QUERY, {"url": url}, timeout)
    elapsed = time.monotonic() - started
    performer = (result.get("data") or {}).get("scrapePerformerURL")
    real = bool(performer and (performer.get("name")
                               or performer.get("urls")))
    errors = result.get("errors") or []
    return {
        "status": "pass" if real else "fail",
        "seconds": round(elapsed, 2),
        "target": url,
        "error": errors[0].get("message") if errors else (
            "" if real else "no performer result"),
        "top": None if not real else {
            "name": performer.get("name"),
            "urls": performer.get("urls"),
            "birthdate": performer.get("birthdate"),
            "country": performer.get("country"),
            "measurements": performer.get("measurements"),
        },
    }


def stash_group_url_test(graphql_url: str, url: str,
                         timeout: float) -> Dict[str, Any]:
    """Exercise Stash's group URL router (the real groupByURL path)."""
    started = time.monotonic()
    result = graphql(graphql_url, GROUP_URL_QUERY, {"url": url}, timeout)
    elapsed = time.monotonic() - started
    group = (result.get("data") or {}).get("scrapeGroupURL")
    real = bool(group and (group.get("name") or group.get("urls")))
    errors = result.get("errors") or []
    return {
        "status": "pass" if real else "fail",
        "seconds": round(elapsed, 2),
        "target": url,
        "error": errors[0].get("message") if errors else (
            "" if real else "no group result"),
        "top": None if not real else {
            "name": group.get("name"),
            "date": group.get("date"),
            "urls": group.get("urls"),
            "studio": (group.get("studio") or {}).get("name"),
            "front_image": (group.get("front_image") or "")[:120]
            if group.get("front_image") else None,
        },
    }


def stash_gallery_url_test(graphql_url: str, url: str,
                           timeout: float) -> Dict[str, Any]:
    """Exercise Stash's gallery URL router (the real galleryByURL path)."""
    started = time.monotonic()
    result = graphql(graphql_url, GALLERY_URL_QUERY, {"url": url}, timeout)
    elapsed = time.monotonic() - started
    gallery = (result.get("data") or {}).get("scrapeGalleryURL")
    real = bool(gallery and (gallery.get("title") or gallery.get("urls")))
    errors = result.get("errors") or []
    return {
        "status": "pass" if real else "fail",
        "seconds": round(elapsed, 2),
        "target": url,
        "error": errors[0].get("message") if errors else (
            "" if real else "no gallery result"),
        "top": None if not real else {
            "title": gallery.get("title"),
            "date": gallery.get("date"),
            "urls": gallery.get("urls"),
        },
    }


def stash_scene_search_test(graphql_url: str, scraper_id: str, query: str,
                            timeout: float) -> Dict[str, Any]:
    """Exercise sceneByName through Stash's query input."""
    started = time.monotonic()
    result = graphql(
        graphql_url, SCENE_SEARCH_QUERY, {"id": scraper_id, "q": query},
        timeout)
    elapsed = time.monotonic() - started
    scenes = (result.get("data") or {}).get("scrapeSingleScene") or []
    real = [
        scene for scene in scenes
        if isinstance(scene, dict)
        and (scene.get("title") or scene.get("urls") or scene.get("code"))
    ]
    errors = result.get("errors") or []
    top = real[0] if real else None
    return {
        "status": "pass" if real else "fail",
        "seconds": round(elapsed, 2),
        "target": query,
        "error": errors[0].get("message") if errors else (
            "" if real else "no scene search result"),
        "top": None if not top else {
            "title": top.get("title"),
            "urls": top.get("urls"),
            "studio": (top.get("studio") or {}).get("name"),
        },
    }


def stash_performer_search_test(graphql_url: str, scraper_id: str,
                                query: str, timeout: float) -> Dict[str, Any]:
    """Exercise performerByName through Stash's query input."""
    started = time.monotonic()
    result = graphql(
        graphql_url, PERFORMER_SEARCH_QUERY, {"id": scraper_id, "q": query},
        timeout)
    elapsed = time.monotonic() - started
    performers = (result.get("data") or {}).get("scrapeSinglePerformer") or []
    real = [
        performer for performer in performers
        if isinstance(performer, dict)
        and (performer.get("name") or performer.get("urls"))
    ]
    errors = result.get("errors") or []
    top = real[0] if real else None
    return {
        "status": "pass" if real else "fail",
        "seconds": round(elapsed, 2),
        "target": query,
        "error": errors[0].get("message") if errors else (
            "" if real else "no performer search result"),
        "top": None if not top else {
            "name": top.get("name"),
            "urls": top.get("urls"),
        },
    }


def stash_scene_test(graphql_url: str, scraper_id: str, url: Optional[str],
                     title: Optional[str], timeout: float) -> Dict[str, Any]:
    started = time.monotonic()
    result = graphql(
        graphql_url, SCENE_QUERY,
        {"id": scraper_id, "url": url, "title": title}, timeout)
    elapsed = time.monotonic() - started
    scenes = (result.get("data") or {}).get("scrapeSingleScene") or []
    real = [
        scene for scene in scenes
        if isinstance(scene, dict)
        and (scene.get("title") or scene.get("urls") or scene.get("code"))
    ]
    errors = result.get("errors") or []
    top = real[0] if real else None
    return {
        "status": "pass" if real else "fail",
        "seconds": round(elapsed, 2),
        "target": url or title,
        "error": errors[0].get("message") if errors else (
            "" if real else "no scene result"),
        "top": None if not top else {
            "title": top.get("title"),
            "code": top.get("code"),
            "date": top.get("date"),
            "urls": top.get("urls"),
            "studio": (top.get("studio") or {}).get("name"),
            "performers": [
                performer.get("name")
                for performer in top.get("performers") or []
            ],
        },
    }


def stash_performer_test(graphql_url: str, scraper_id: str, url: Optional[str],
                         name: Optional[str], timeout: float) -> Dict[str, Any]:
    started = time.monotonic()
    result = graphql(
        graphql_url, PERFORMER_QUERY,
        {"id": scraper_id, "url": url, "name": name}, timeout)
    elapsed = time.monotonic() - started
    performers = (result.get("data") or {}).get("scrapeSinglePerformer") or []
    real = [
        performer for performer in performers
        if isinstance(performer, dict)
        and (performer.get("name") or performer.get("urls"))
    ]
    errors = result.get("errors") or []
    top = real[0] if real else None
    return {
        "status": "pass" if real else "fail",
        "seconds": round(elapsed, 2),
        "target": url or name,
        "error": errors[0].get("message") if errors else (
            "" if real else "no performer result"),
        "top": None if not top else {
            "name": top.get("name"),
            "urls": top.get("urls"),
            "birthdate": top.get("birthdate"),
            "country": top.get("country"),
            "measurements": top.get("measurements"),
        },
    }


def ytdlp_proxy() -> Optional[str]:
    for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
                 "ALL_PROXY", "all_proxy"):
        value = os.environ.get(name)
        if value:
            return value
    if YTDLP_CONFIG is None:
        return None
    try:
        text = YTDLP_CONFIG.read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(r'--proxy\s+"([^"]+)"', text)
    return match.group(1) if match else None


def ytdlp_test(url: str, timeout: float,
               use_proxy: bool = True) -> Dict[str, Any]:
    if not YTDLP.is_file():
        return {
            "status": "fail",
            "seconds": 0.0,
            "target": url,
            "error": f"yt-dlp not found at {YTDLP}",
        }
    command = [
        str(YTDLP), "--ignore-config", "--plugin-dirs", str(PACKAGES),
        "--simulate", "--dump-single-json", "--no-warnings", "--no-playlist",
        "--socket-timeout", "30", "--retries", "1",
    ]
    env = os.environ.copy()
    env["XDG_CONFIG_HOME"] = YTDLP_CONFIG_HOME
    if use_proxy:
        proxy = ytdlp_proxy()
        if proxy:
            command.extend(["--proxy", proxy])
    else:
        for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
                     "ALL_PROXY", "all_proxy"):
            env.pop(name, None)
    command.append(url)
    last_error = ""
    for attempt in range(3):
        started = time.monotonic()
        try:
            process = subprocess.run(
                command, capture_output=True, text=True, timeout=timeout,
                env=env)
        except subprocess.TimeoutExpired:
            last_error = f"timed out after {timeout:.0f}s"
            if attempt < 2:
                time.sleep(5 if attempt == 0 else 20)
                continue
            return {
                "status": "fail",
                "seconds": round(time.monotonic() - started, 2),
                "target": url,
                "error": last_error,
            }
        elapsed = time.monotonic() - started
        if process.returncode == 0:
            try:
                info = json.loads(process.stdout)
            except ValueError:
                return {
                    "status": "fail",
                    "seconds": round(elapsed, 2),
                    "target": url,
                    "error": "yt-dlp did not return JSON: "
                             + process.stdout[:300],
                }
            if not (info.get("id") or info.get("title")):
                return {
                    "status": "fail",
                    "seconds": round(elapsed, 2),
                    "target": url,
                    "error": "yt-dlp result has no id/title",
                }
            return {
                "status": "pass",
                "seconds": round(elapsed, 2),
                "target": url,
                "error": "",
                "top": {
                    "id": info.get("id"),
                    "title": info.get("title"),
                    "extractor": info.get("extractor"),
                    "duration": info.get("duration"),
                    "formats": len(info.get("formats") or []),
                },
            }
        last_error = (process.stderr or process.stdout).strip()[-500:]
        retryable = any(token in last_error for token in (
            "429", "Too Many Requests", "timed out", "Tunnel connection failed",
            "Unable to connect to proxy", "Remote end closed connection",
            "Connection reset by peer"))
        if "429" in last_error or "Too Many Requests" in last_error:
            if attempt == 0:
                time.sleep(60)
                continue
            retryable = False
        if attempt < 2 and retryable:
            time.sleep(5 if attempt == 0 else 20)
            continue
        return {
            "status": "fail",
            "seconds": round(elapsed, 2),
            "target": url,
            "error": last_error,
        }
    return {
        "status": "fail",
        "seconds": 0.0,
        "target": url,
        "error": last_error,
    }


def choose_stash_test(package: Dict[str, Any], targets: Dict[str, Any],
                      day_offset: int) -> Optional[Dict[str, Any]]:
    """Prefer URL-based actions, rotating between scene and performer URLs.

    Group and search actions are fallbacks only: group scraping is not
    supported by every Stash build, and search is less precise than a URL.
    """
    actions = set(package["actions"])
    url_choices: List[Dict[str, Any]] = []
    if "sceneByURL" in actions and targets.get("scene_url"):
        url_choices.append({"kind": "scene", "url": targets["scene_url"]})
    if "performerByURL" in actions and targets.get("performer_url"):
        url_choices.append({"kind": "performer",
                            "url": targets["performer_url"]})
    choices = list(url_choices)
    if "sceneByName" in actions:
        if targets.get("search_query"):
            choices.append({"kind": "scene_search",
                            "title": targets["search_query"]})
    if "performerByName" in actions:
        if targets.get("performer_name"):
            choices.append({"kind": "performer_search",
                            "name": targets["performer_name"]})
    if choices:
        return choices[day_offset % len(choices)]
    if "groupByURL" in actions and targets.get("group_url"):
        return {"kind": "group", "url": targets["group_url"]}
    return None


def _requirement_supports(package: Dict[str, Any], key: str) -> bool:
    """True when a required sibling package provides the runtime feature."""
    for requirement in package.get("requires") or []:
        directory = PACKAGES / requirement
        if key == "ytdlp" and has_ytdlp_plugin(directory):
            return True
        if key == "tests" and (directory / "tests").is_dir():
            return True
    return False


def coverage_gaps(packages: Dict[str, Dict[str, Any]]) -> Dict[str, List[str]]:
    gaps: Dict[str, List[str]] = {
        "missing performerByURL": [],
        "missing sceneByName": [],
        "missing yt-dlp plugin": [],
        "missing unit tests": [],
    }
    for pid, package in packages.items():
        actions = set(package["actions"])
        if "sceneByURL" in actions and "performerByURL" not in actions:
            gaps["missing performerByURL"].append(pid)
        if "sceneByURL" in actions and "sceneByName" not in actions:
            gaps["missing sceneByName"].append(pid)
        # Child units (for example a multi-site package's per-YAML units) share
        # the parent package's extractor and tests. Site packages that require
        # a shared family inherit the family's extractor and test suite.
        if not package.get("parent"):
            if not package["has_ytdlp"] and not _requirement_supports(package, "ytdlp"):
                gaps["missing yt-dlp plugin"].append(pid)
            if not package["has_tests"] and not _requirement_supports(package, "tests"):
                gaps["missing unit tests"].append(pid)
    return {key: sorted(value) for key, value in gaps.items()}


def duplicate_community_scrapers(
        packages: Dict[str, Dict[str, Any]]) -> List[Tuple[str, str]]:
    """Find community YAMLs that share a filename stem with an xscrape YAML."""
    community = pathlib.Path("/data/stash/config/scrapers/community")
    if not community.is_dir():
        return []
    local: Dict[str, str] = {}
    for pid, package in packages.items():
        if package.get("parent"):
            continue
        for path in package["directory"].glob("*.yml"):
            local[path.stem.lower()] = pid
    duplicates = []
    for path in sorted(community.rglob("*.yml")):
        pid = local.get(path.stem.lower())
        if pid:
            duplicates.append((pid, str(path)))
    return duplicates


def write_summary(output: pathlib.Path, started: dt.datetime,
                  duration: float, records: List[Dict[str, Any]],
                  packages: Dict[str, Dict[str, Any]]) -> None:
    passed = sum(1 for record in records if record["status"] == "pass")
    failed = sum(1 for record in records if record["status"] == "fail")
    known = sum(1 for record in records if record["status"] == "known")
    skipped = sum(1 for record in records if record["status"] == "skip")
    lines = [
        f"# Daily live plugin tests — {started:%Y-%m-%d %H:%M:%S}",
        "",
        f"- Duration: {duration / 60:.1f} min",
        f"- Tests: **{passed} passed**, **{failed} failed**, "
        f"{known} known issue(s), {skipped} skipped",
        f"- Packages covered: {len(packages)}",
        "",
        "## Failures",
        "",
    ]
    failures = [record for record in records if record["status"] == "fail"]
    if failures:
        lines.extend([
            "| Package | Type | Target | Error |",
            "| --- | --- | --- | --- |",
        ])
        for record in failures:
            target = str(record.get("target") or "")[:100]
            error = str(record.get("error") or "").replace("|", "/")[:200]
            lines.append(
                f"| {record['package']} | {record['type']} | `{target}` | {error} |")
    else:
        lines.append("None.")
    lines.extend(["", "## Known issues", ""])
    known_records = [
        record for record in records if record["status"] == "known"]
    if known_records:
        for record in known_records:
            target = str(record.get("target") or "")[:100]
            lines.append(
                f"- **{record['package']}** ({record['type']}): "
                f"{record.get('error', '')} — `{target}`")
    else:
        lines.append("None.")
    lines.extend(["", "## No live target", ""])
    no_target = [record for record in records if record["status"] == "skip"]
    if no_target:
        for record in no_target:
            lines.append(
                f"- **{record['package']}** ({record['type']}): {record.get('error', '')}")
    else:
        lines.append("None.")
    duplicates = duplicate_community_scrapers(packages)
    lines.extend(["", "## Duplicate community scrapers", ""])
    if duplicates:
        lines.append(
            "These community YAMLs share a filename with an xscrape package and "
            "can shadow the local scraper in Stash. Move them outside the "
            "scrapers tree and reload.")
        lines.append("")
        for pid, path in duplicates:
            lines.append(f"- **{pid}**: `{path}`")
    else:
        lines.append("None.")
    lines.extend(["", "## Slowest tests", ""])
    slow = sorted(
        (record for record in records
         if record["status"] not in {"skip", "known"}),
        key=lambda record: record.get("seconds", 0), reverse=True)[:15]
    if slow:
        lines.extend(["| Package | Type | Seconds |", "| --- | --- | ---: |"])
        for record in slow:
            lines.append(
                f"| {record['package']} | {record['type']} | {record.get('seconds', 0):.1f} |")
    lines.extend(["", "## Coverage gaps", ""])
    gaps = coverage_gaps(packages)
    for gap, values in gaps.items():
        lines.append(f"- **{gap}** ({len(values)}): {', '.join(values) or 'none'}")
    lines.extend(["", "## Per-package results", "",
                  "| Package | Stash | yt-dlp |", "| --- | --- | --- |"])
    by_package: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for record in records:
        by_package.setdefault(record["package"], {})[record["type"]] = record
    for pid in sorted(by_package):
        stash = by_package[pid].get("stash")
        ytdlp = by_package[pid].get("ytdlp")
        def cell(record: Optional[Dict[str, Any]]) -> str:
            if record is None:
                return "—"
            if record["status"] == "skip":
                return "no target"
            return f"{record['status']} ({record.get('seconds', 0):.1f}s)"
        lines.append(f"| {pid} | {cell(stash)} | {cell(ytdlp)} |")
    (output / "summary.md").write_text("\n".join(lines) + "\n",
                                       encoding="utf-8")
    status = {
        "started": started.isoformat(),
        "duration_seconds": round(duration, 1),
        "passed": passed,
        "failed": failed,
        "known": known,
        "skipped": skipped,
        "packages": len(packages),
    }
    (output / "status.json").write_text(
        json.dumps(status, indent=2) + "\n", encoding="utf-8")
    latest = output.parent / "latest"
    try:
        if latest.is_symlink() or latest.exists():
            latest.unlink()
        latest.symlink_to(output.name, target_is_directory=True)
    except OSError:
        pass


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graphql", default=DEFAULT_GRAPHQL)
    parser.add_argument("--targets", type=pathlib.Path, default=DEFAULT_TARGETS)
    parser.add_argument("--output", type=pathlib.Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--package", action="append", default=[],
                        help="Only these package ids (repeatable)")
    parser.add_argument("--kind", choices=["all", "stash", "ytdlp"],
                        default="all")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--stash-timeout", type=float, default=None)
    parser.add_argument("--ytdlp-timeout", type=float, default=None)
    parser.add_argument("--dry-run", action="store_true",
                        help="Resolve and print targets without testing")
    args = parser.parse_args(argv)

    config = load_targets(args.targets)
    defaults = config.get("defaults") or {}
    overrides_all = config.get("packages") or {}
    concurrency = args.concurrency or int(defaults.get("concurrency", 4))
    stash_timeout = resolve_timeout(
        args.stash_timeout, defaults.get("stash_timeout"), 90.0)
    ytdlp_timeout = resolve_timeout(
        args.ytdlp_timeout, defaults.get("ytdlp_timeout"), 120.0)

    packages = discover_packages()
    if args.package:
        wanted = {pid.lower() for pid in args.package}
        packages = {
            pid: package for pid, package in packages.items()
            if pid.lower() in wanted or package["directory"].name.lower() in wanted
        }
    if not packages:
        print("No packages selected.", file=sys.stderr)
        return 1

    installed = installed_scrapers(args.graphql, stash_timeout)
    day_offset = int(dt.datetime.now().strftime("%j"))

    tasks: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    serial_locks: Dict[str, threading.Lock] = {}
    for pid, package in sorted(packages.items()):
        overrides = overrides_all.get(pid) or overrides_all.get(
            package["directory"].name) or {}
        if overrides.get("enabled") is False:
            continue
        package_lock = None
        if overrides.get("sequential"):
            package_lock = serial_locks.setdefault(pid, threading.Lock())
        targets = resolve_targets(
            package, overrides, args.graphql, stash_timeout, day_offset)
        if args.dry_run:
            print(f"{pid}: {package['name']}")
            for key in ("scene_url", "performer_url", "group_url",
                        "search_query", "performer_name", "ytdlp_url"):
                if targets.get(key):
                    print(f"  {key}: {targets[key]}  ({targets.get(key + '_source', 'override')})")
            continue

        if args.kind in {"all", "stash"} and package["actions"]:
            scraper_id = find_installed(package, installed)
            if not scraper_id:
                skipped.append({
                    "package": pid, "type": "stash", "status": "skip",
                    "target": None, "seconds": 0.0,
                    "error": "scraper not installed in Stash",
                })
            else:
                test = choose_stash_test(package, targets, day_offset)
                if not test:
                    skipped.append({
                        "package": pid, "type": "stash", "status": "skip",
                        "target": None, "seconds": 0.0,
                        "error": "no live target",
                    })
                else:
                    test.update({
                        "package": pid, "type": "stash",
                        "scraper_id": scraper_id,
                        "known_issue": overrides.get("known_issue_stash"),
                        "stash_timeout": overrides.get("stash_timeout"),
                        "_lock": package_lock,
                    })
                    tasks.append(test)
                    # Group scraping is always tested when the package declares
                    # a group action, so the group path is exercised even for
                    # packages that also have scene actions.
                    if (test["kind"] != "group"
                            and "groupByURL" in package["actions"]
                            and targets.get("group_url")):
                        tasks.append({
                            "package": pid, "type": "stash",
                            "kind": "group",
                            "url": targets["group_url"],
                            "scraper_id": scraper_id,
                            "known_issue": overrides.get("known_issue_stash"),
                        "stash_timeout": overrides.get("stash_timeout"),
                            "_lock": package_lock,
                        })
                    if (test["kind"] != "gallery"
                            and "galleryByURL" in package["actions"]
                            and targets.get("gallery_url")):
                        tasks.append({
                            "package": pid, "type": "stash",
                            "kind": "gallery",
                            "url": targets["gallery_url"],
                            "scraper_id": scraper_id,
                            "known_issue": overrides.get("known_issue_stash"),
                        "stash_timeout": overrides.get("stash_timeout"),
                            "_lock": package_lock,
                        })

        if args.kind in {"all", "ytdlp"} and package["has_ytdlp"]:
            url = targets.get("ytdlp_url")
            if not url:
                skipped.append({
                    "package": pid, "type": "ytdlp", "status": "skip",
                    "target": None, "seconds": 0.0,
                    "error": "no live target",
                })
            elif overrides.get("skip_ytdlp"):
                skipped.append({
                    "package": pid, "type": "ytdlp", "status": "skip",
                    "target": url, "seconds": 0.0,
                    "error": "disabled in live_targets.toml",
                })
            else:
                tasks.append({
                    "package": pid, "type": "ytdlp", "url": url,
                    "use_proxy": not overrides.get("ytdlp_direct"),
                    "known_issue": overrides.get("known_issue_ytdlp"),
                    "ytdlp_timeout": overrides.get("ytdlp_timeout"),
                    "_lock": package_lock,
                })

    if args.dry_run:
        return 0

    started = dt.datetime.now()
    records: List[Dict[str, Any]] = list(skipped)
    workers = max(1, min(concurrency, len(tasks) or 1))

    def run(task: Dict[str, Any]) -> Dict[str, Any]:
        record = {
            "package": task["package"],
            "type": task["type"],
            "status": "fail",
            "seconds": 0.0,
            "target": task.get("url") or task.get("title"),
            "error": "",
        }
        if task["type"] == "stash":
            stash_seconds = float(
                task.get("stash_timeout") or stash_timeout)
            lock = task.get("_lock")
            if lock is not None:
                lock.acquire()
            try:
                if task["kind"] == "scene":
                    result = stash_scene_url_test(
                        args.graphql, task["url"], stash_seconds)
                elif task["kind"] == "scene_search":
                    result = stash_scene_search_test(
                        args.graphql, task["scraper_id"], task["title"],
                        stash_seconds)
                elif task["kind"] == "performer":
                    result = stash_performer_url_test(
                        args.graphql, task["url"], stash_seconds)
                elif task["kind"] == "performer_search":
                    result = stash_performer_search_test(
                        args.graphql, task["scraper_id"], task["name"],
                        stash_seconds)
                elif task["kind"] == "group":
                    result = stash_group_url_test(
                        args.graphql, task["url"], stash_seconds)
                elif task["kind"] == "gallery":
                    result = stash_gallery_url_test(
                        args.graphql, task["url"], stash_seconds)
                else:
                    result = {
                        "status": "skip", "seconds": 0.0,
                        "target": None,
                        "error": f"unsupported test kind {task['kind']}",
                    }
            finally:
                if lock is not None:
                    lock.release()
        else:
            lock = task.get("_lock")
            if lock is not None:
                lock.acquire()
            try:
                task_timeout = task.get("ytdlp_timeout")
                result = ytdlp_test(
                    task["url"],
                    float(task_timeout if task_timeout is not None
                          else ytdlp_timeout),
                    task.get("use_proxy", True))
            finally:
                if lock is not None:
                    lock.release()
        record.update(result)
        record.setdefault("target", task.get("url") or task.get("title"))
        if record["status"] == "fail" and task.get("known_issue"):
            record["status"] = "known"
            record["error"] = (
                f"{record.get('error', '')} (known: {task['known_issue']})")
        return record

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run, task) for task in tasks]
        for future in concurrent.futures.as_completed(futures):
            records.append(future.result())

    duration = (dt.datetime.now() - started).total_seconds()
    stamp = started.strftime("%Y-%m-%dT%H-%M-%S")
    output = args.output / stamp
    output.mkdir(parents=True, exist_ok=True)
    with (output / "results.jsonl").open("w", encoding="utf-8") as handle:
        for record in sorted(records, key=lambda item: (
                item["package"], item["type"])):
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    write_summary(output, started, duration, records, packages)

    passed = sum(1 for record in records if record["status"] == "pass")
    failed = sum(1 for record in records if record["status"] == "fail")
    known_count = sum(1 for record in records if record["status"] == "known")
    skipped_count = sum(1 for record in records if record["status"] == "skip")
    print(f"Live tests: {passed} passed, {failed} failed, "
          f"{known_count} known, {skipped_count} skipped "
          f"in {duration / 60:.1f} min")
    print(f"Results: {output}")
    print(f"Summary: {output / 'summary.md'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

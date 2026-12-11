#!/usr/bin/env python3
"""Scrape scene and performer metadata from fakings.com.

FAKings is a Next.js site whose watch pages expose the full scene object in the
React Server Component (RSC) flight payload, plus schema.org ``VideoObject``
JSON-LD.  The same public catalogue is available from the FAKNetworks API:

* ``/v1/public/videos/<slug>?lang=en`` for a scene
* ``/v1/performers/<slug>?lang=en`` for a performer
* ``/v1/search?query=...`` for scene and performer search

Scenes are premium/preview pages: the watch page and API expose metadata and a
poster, not an unauthenticated download.  This module only reads metadata.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``), which reads one JSON
  fragment from stdin and writes one JSON fragment (or array) to stdout.

Only the Python standard library is required.  Proxy settings follow the
standard environment variables; ``FAKINGS_PROXY`` overrides them.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.names import (
    normalise_performer_name as _normalise_performer_name,
    sanitise_performer_names as _sanitise_performer_names,
)
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list

BASE = "https://fakings.com"
API_BASE = "https://api.faknetworks.com"
ASSETS_BASE = "https://almacen-faknetworks.b-cdn.net"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "FAKINGS_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
SUPPORTED_LOCALES = {"en", "es"}

SCENE_PATH_RE = re.compile(
    r"/(?:(?P<lang>[a-z]{2})/)?video/(?P<slug>[^/?#]+)", re.I)
PERFORMER_PATH_RE = re.compile(
    r"/(?:(?P<lang>[a-z]{2})/)?(?:actrices|actores)-porno/(?P<slug>[^/?#]+)",
    re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
RESOLUTION_RE = re.compile(
    r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
    r"4k|uhd)\b)+\s*$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bfakings\b"
    r"\s*(?:[.\-]?\s*(?:com|tv|dot\s*com))?\s*[\)\]\}]*\s*")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:/]+|[\s\-–—_|:/]+$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

GENDER_MAP = {
    "girl": "Female",
    "woman": "Female",
    "female": "Female",
    "boy": "Male",
    "man": "Male",
    "male": "Male",
    "trans": "Transgender Female",
    "transgender female": "Transgender Female",
    "transgender male": "Transgender Male",
}

STUDIO_NAME = "FAKings"


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def _normalize_proxy(value: Any) -> str:
    """Use remote DNS for SOCKS proxies (curl/socks5h) inside containers."""
    text = str(value or "").strip()
    if text.casefold().startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if text.casefold().startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _normalize_proxy(_proxy_override)
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            text = value.strip()
            if text.casefold() in ("direct", "none", "off"):
                return None
            return _normalize_proxy(text)
    return None


def _headers(referer: Optional[str] = None) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or f"{BASE}/",
    }


def _curl_text(
        url: str,
        proxy: str,
        headers: Optional[Dict[str, str]] = None) -> str:
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
    ]
    for key, value in (headers or {}).items():
        cmd.extend(["-H", f"{key}: {value}"])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset FAKINGS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout.decode("utf-8", "replace")


def _urllib_text(
        url: str,
        proxy: Optional[str],
        headers: Optional[Dict[str, str]] = None) -> str:
    request = urllib.request.Request(url, headers=headers or _headers())
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set FAKINGS_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
        ) from exc
    return body.decode(charset, "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy, _headers())
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset "
                "the proxy environment variables"
            )
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    try:
        return json.loads(http_text(url, proxy))
    except ValueError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<(?:br|/p|/div|/li)[^>]*>", " ", str(value or ""), flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+([.,!?;:])", r"\1", text)
    return " ".join(text.split())


def _parse_duration(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    match = re.match(r"(\d+)\s*min", text, re.I)
    if match:
        return int(match.group(1)) * 60
    return None


def _parse_date(value: Any) -> Optional[str]:
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "-".join(match.groups()) if match else None


def _locale(value: Any) -> str:
    text = str(value or "").strip().casefold()
    return text if text in SUPPORTED_LOCALES else "en"


def _slug_url(slug: str, lang: str = "en") -> str:
    return f"{BASE}/{_locale(lang)}/video/{urllib.parse.quote(slug)}"


def _performer_url(slug: str, lang: str = "en", gender: Any = None) -> str:
    section = "actrices-porno"
    if str(gender or "").casefold() in ("boy", "man", "male"):
        section = "actores-porno"
    return f"{BASE}/{_locale(lang)}/{section}/{urllib.parse.quote(slug)}"


def _scene_image(filename: Any) -> Optional[str]:
    text = str(filename or "").strip()
    if not text:
        return None
    if text.startswith("http://") or text.startswith("https://"):
        return text.split("?", 1)[0]
    text = text.replace(" ", "%20")
    return f"{ASSETS_BASE}/videos/portada_{text}"


def _performer_image(filename: Any) -> Optional[str]:
    text = str(filename or "").strip()
    if not text:
        return None
    if text.startswith("http://") or text.startswith("https://"):
        return text.split("?", 1)[0]
    text = text.replace(" ", "%20")
    return f"{ASSETS_BASE}/actrices/img_{text}"


def _first(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", [], {}):
            return value
    return None


def _gender(value: Any) -> Optional[str]:
    key = str(value or "").strip().casefold().replace("_", " ")
    return GENDER_MAP.get(key)


def _sanitise_performer_entries(
        entries: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Normalise performer names and drop duplicate/redundant entries."""
    unique: List[Dict[str, Any]] = []
    seen = set()
    for entry in entries:
        name = _normalise_performer_name(entry.get("name"))
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned = dict(entry)
        cleaned["name"] = name
        unique.append(cleaned)
    keep = {
        name.casefold()
        for name in _sanitise_performer_names(
            entry["name"] for entry in unique)
    }
    return [
        entry for entry in unique
        if entry["name"].casefold() in keep
    ]


def _without_empty(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _flight_payload(markup: str) -> str:
    """Concatenate the Next.js RSC flight chunks embedded in a page."""
    parts: List[str] = []
    for match in re.finditer(
            r"self\.__next_f\.push\(\[1,(\"(?:[^\"\\]|\\.)*\")\]\)", markup):
        try:
            parts.append(json.loads(match.group(1)))
        except ValueError:
            continue
    return "".join(parts)


def _json_object_from(payload: str, start: int) -> Optional[Dict[str, Any]]:
    """Decode the JSON object beginning at *start* using a string-aware scan."""
    if start < 0 or start >= len(payload) or payload[start] != "{":
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(payload)):
        char = payload[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        else:
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    try:
                        value = json.loads(payload[start:index + 1])
                    except ValueError:
                        return None
                    return value if isinstance(value, dict) else None
    return None


def _flight_objects(payload: str, key: str) -> List[Dict[str, Any]]:
    """Return every JSON object assigned to *key* in an RSC flight stream."""
    results: List[Dict[str, Any]] = []
    pattern = re.compile(r'"' + re.escape(key) + r'"\s*:\s*')
    for match in pattern.finditer(payload):
        value = _json_object_from(payload, match.end())
        if value is not None:
            results.append(value)
    return results


def _resolve_flight_text(payload: str, value: Any) -> Optional[str]:
    """Resolve an RSC ``$<id>`` reference to its ``<id>:T<len>,<text>`` row."""
    text = str(value or "")
    if not re.fullmatch(r"\$[0-9a-f]+", text):
        return text or None
    row_id = text[1:]
    match = re.search(
        r"(?:^|[^0-9a-f])" + re.escape(row_id) + r":T([0-9a-f]+),", payload)
    if not match:
        return None
    length = int(match.group(1), 16)
    resolved = payload[match.end():match.end() + length]
    return resolved or None


def _json_ld_objects(markup: str) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for match in re.finditer(
            r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
            markup, re.S | re.I):
        try:
            value = json.loads(html.unescape(match.group(1)))
        except ValueError:
            continue
        if isinstance(value, dict):
            results.append(value)
        elif isinstance(value, list):
            results.extend(item for item in value if isinstance(item, dict))
    return results


def _video_json_ld(markup: str) -> Optional[Dict[str, Any]]:
    for item in _json_ld_objects(markup):
        if str(item.get("@type", "")).casefold() == "videoobject":
            return item
        graph = item.get("@graph")
        if isinstance(graph, list):
            for node in graph:
                if isinstance(node, dict) and str(
                        node.get("@type", "")).casefold() == "videoobject":
                    return node
    return None


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = RESOLUTION_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def scene_from_detail(
        detail: Dict[str, Any],
        url: Optional[str] = None,
        lang: str = "en",
        description: Any = None) -> Dict[str, Any]:
    """Convert an API/RSC video object into a Stash scene fragment."""
    title = _clean_text(detail.get("title") or detail.get("name"))
    if not title:
        raise ScraperError("Scene has no title")

    slug = str(detail.get("slug") or "").strip()
    scene_url = str(url or "").strip() or (_slug_url(slug, lang) if slug else None)

    details = _clean_text(_first(
        description, detail.get("description"), detail.get("seoDescription")))
    if details.startswith("$") and re.fullmatch(r"\$[0-9a-f]+", details):
        details = _clean_text(detail.get("seoDescription"))
    if details == title:
        details = ""

    performers = []
    for item in detail.get("performers") or []:
        if not isinstance(item, dict):
            continue
        name = _normalise_performer_name(item.get("name"))
        if not name:
            continue
        entry: Dict[str, Any] = {"name": name}
        performer_slug = str(item.get("slug") or "").strip()
        if performer_slug:
            entry["url"] = _performer_url(
                performer_slug, lang, item.get("gender"))
        performers.append(entry)
    performers = _sanitise_performer_entries(performers)

    tags = []
    for item in detail.get("categories") or []:
        if isinstance(item, dict):
            tags.append(item.get("title"))
        elif isinstance(item, str):
            tags.append(item)
    serie = detail.get("serie")
    if isinstance(serie, dict) and serie.get("title"):
        tags.append(serie.get("title"))

    fragment: Dict[str, Any] = {
        "title": title,
        "url": scene_url,
        "image": _scene_image(detail.get("profile")),
        "date": _parse_date(detail.get("date")),
        "duration": _parse_duration(detail.get("duration")),
        "details": details or None,
        "studio": {
            "name": STUDIO_NAME,
            "url": f"{BASE}/{_locale(lang)}",
        },
        "performers": performers,
        "tags": _normalise_tag_list(tags),
    }
    return _without_empty(fragment)


def parse_scene(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    """Parse a FAKings watch page from its RSC payload or JSON-LD."""
    match = SCENE_PATH_RE.search(str(url or ""))
    lang = _locale(match.group("lang") if match else "en")

    payload = _flight_payload(markup)
    detail: Optional[Dict[str, Any]] = None
    for candidate in _flight_objects(payload, "videoDetail"):
        if candidate.get("title") or candidate.get("slug"):
            detail = candidate
            break

    json_ld = _video_json_ld(markup) or {}
    if detail is None:
        title = _clean_text(_first(json_ld.get("name"), json_ld.get("headline")))
        if not title:
            raise ScraperError("Could not find scene metadata in the page")
        detail = {
            "title": title,
            "description": json_ld.get("description"),
            "date": json_ld.get("uploadDate"),
            "profile": json_ld.get("thumbnailUrl"),
            "slug": match.group("slug") if match else None,
        }
        # Use the JSON-LD thumbnail directly rather than the scene-image helper.
        image = str(json_ld.get("thumbnailUrl") or "").split("?", 1)[0] or None
        fragment = scene_from_detail(
            detail, url, lang, description=json_ld.get("description"))
        if image:
            fragment["image"] = image
        return fragment

    return scene_from_detail(
        detail, url, lang, description=_first(
            json_ld.get("description"),
            _resolve_flight_text(payload, detail.get("description"))))


def fetch_video_detail(slug: str, lang: str = "en") -> Dict[str, Any]:
    url = (
        f"{API_BASE}/v1/public/videos/{urllib.parse.quote(slug)}"
        f"?lang={_locale(lang)}"
    )
    value = http_json(url)
    if not isinstance(value, dict) or not value.get("title"):
        raise ScraperError(f"No scene metadata returned for {slug}")
    return value


def _duration_for(slug: str, video_id: Any, lang: str) -> Optional[int]:
    """Look the scene up in search results to recover its duration."""
    try:
        data = _search(slug, lang=lang, limit=20)
    except ScraperError:
        return None
    for result in data.get("videos") or []:
        if not isinstance(result, dict):
            continue
        duration = _parse_duration(result.get("duration"))
        if duration is None:
            continue
        if video_id is not None and result.get("id") == video_id:
            return duration
        if str(result.get("slug") or "").casefold() == slug.casefold():
            return duration
    return None


def fetch_scene(url: str, proxy: Optional[str] = None) -> Dict[str, Any]:
    target = str(url or "").strip()
    match = SCENE_PATH_RE.search(target)
    if not match:
        raise ScraperError(f"Not a FAKings scene URL: {url!r}")
    slug = urllib.parse.unquote(match.group("slug"))
    lang = _locale(match.group("lang"))

    detail: Optional[Dict[str, Any]] = None
    try:
        detail = fetch_video_detail(slug, lang)
    except ScraperError:
        detail = None

    if detail is not None:
        fragment = scene_from_detail(detail, target, lang)
        duration = _duration_for(slug, detail.get("id"), lang)
        if duration:
            fragment["duration"] = duration
        return fragment

    # API fallback: the watch page carries the same object in its RSC payload.
    return parse_scene(http_text(target, proxy), target)


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def performer_from_detail(
        detail: Dict[str, Any],
        url: Optional[str] = None,
        lang: str = "en") -> Dict[str, Any]:
    name = _normalise_performer_name(detail.get("name"))
    if not name:
        raise ScraperError("Performer has no name")

    slug = str(detail.get("slug") or "").strip()
    fragment: Dict[str, Any] = {
        "name": name,
        "url": str(url or "").strip() or (
            _performer_url(slug, lang, detail.get("gender"))
            if slug else None),
        "image": _performer_image(
            _first(detail.get("profilePhoto"), detail.get("thumbnailFilename"))),
        "gender": _gender(detail.get("gender")),
        "details": _clean_text(detail.get("description")) or None,
    }
    return _without_empty(fragment)


def parse_performer(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    match = PERFORMER_PATH_RE.search(str(url or ""))
    lang = _locale(match.group("lang") if match else "en")
    slug = urllib.parse.unquote(match.group("slug")) if match else ""

    payload = _flight_payload(markup)
    candidates = _flight_objects(payload, "performer")
    detail: Optional[Dict[str, Any]] = None
    for candidate in candidates:
        if not candidate.get("name") and not candidate.get("slug"):
            continue
        if slug and str(candidate.get("slug") or "").casefold() == slug.casefold():
            detail = candidate
            break
        if detail is None:
            detail = candidate
    if detail is None:
        raise ScraperError("Could not find performer metadata in the page")
    return performer_from_detail(detail, url, lang)


def fetch_performer(url: str, proxy: Optional[str] = None) -> Dict[str, Any]:
    target = str(url or "").strip()
    match = PERFORMER_PATH_RE.search(target)
    if not match:
        raise ScraperError(f"Not a FAKings performer URL: {url!r}")
    slug = urllib.parse.unquote(match.group("slug"))
    lang = _locale(match.group("lang"))

    detail: Optional[Dict[str, Any]] = None
    try:
        value = http_json(
            f"{API_BASE}/v1/performers/{urllib.parse.quote(slug)}"
            f"?lang={lang}")
        if isinstance(value, dict) and value.get("name"):
            detail = value
    except ScraperError:
        detail = None

    if detail is not None:
        return performer_from_detail(detail, target, lang)
    return parse_performer(http_text(target, proxy), target)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def _search(query: str, lang: str = "en", limit: int = 20) -> Dict[str, Any]:
    query = (query or "").strip()
    if len(query) < 2:
        return {"performers": [], "videos": [], "categories": []}
    params = urllib.parse.urlencode({
        "query": query,
        "lang": _locale(lang),
        "limit": max(1, min(int(limit), 50)),
        "product": "fakings",
        "type": "premium",
    })
    value = http_json(f"{API_BASE}/v1/search?{params}")
    return value if isinstance(value, dict) else {}


def scene_from_search(item: Dict[str, Any], lang: str = "en") -> Dict[str, Any]:
    slug = str(item.get("slug") or "").strip()
    fragment: Dict[str, Any] = {
        "title": _clean_text(item.get("title")),
        "url": _slug_url(slug, lang) if slug else None,
        "image": _scene_image(item.get("profile")),
        "date": _parse_date(item.get("date")),
        "duration": _parse_duration(item.get("duration")),
        "studio": {"name": STUDIO_NAME, "url": f"{BASE}/{_locale(lang)}"},
    }
    return _without_empty(fragment)


def performer_from_search(item: Dict[str, Any], lang: str = "en") -> Dict[str, Any]:
    slug = str(item.get("slug") or "").strip()
    fragment: Dict[str, Any] = {
        "name": _normalise_performer_name(item.get("name")),
        "url": (_performer_url(slug, lang, item.get("gender"))
                if slug else None),
        "image": _performer_image(item.get("thumbnailFilename")),
        "gender": _gender(item.get("gender")),
    }
    return _without_empty(fragment)


def search_videos(query: str, lang: str = "en", limit: int = 20) -> List[Dict[str, Any]]:
    data = _search(query, lang, limit)
    results = []
    for item in data.get("videos") or []:
        if isinstance(item, dict) and item.get("title"):
            results.append(scene_from_search(item, lang))
    return results


def search_performers(
        query: str, lang: str = "en", limit: int = 20) -> List[Dict[str, Any]]:
    query = _normalise_performer_name(query) or query
    data = _search(query, lang, limit)
    results = []
    for item in data.get("performers") or []:
        if isinstance(item, dict) and item.get("name"):
            results.append(performer_from_search(item, lang))
    return _sanitise_performer_entries(results)


def _pick_best(results: List[Dict[str, Any]], wanted: str) -> Optional[Dict[str, Any]]:
    if not results:
        return None
    target = normalize_title(wanted)
    for item in results:
        if normalize_title(str(item.get("title") or item.get("name") or "")) == target:
            return item
    for item in results:
        candidate = normalize_title(str(item.get("title") or item.get("name") or ""))
        if candidate.startswith(target) or target.startswith(candidate):
            return item
    return results[0]


def _language_from_payload(payload: Dict[str, Any], url: Any = None) -> str:
    match = SCENE_PATH_RE.search(str(url or ""))
    if match:
        return _locale(match.group("lang"))
    match = PERFORMER_PATH_RE.search(str(url or ""))
    if match:
        return _locale(match.group("lang"))
    return "en"


def scene_for_title(
        title: str, lang: str = "en", limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    best = _pick_best(search_videos(cleaned, lang=lang, limit=limit), cleaned)
    if not best:
        return None
    try:
        return fetch_scene(best["url"])
    except (ScraperError, KeyError):
        return best


def scene_for_filename(value: str, lang: str = "en") -> Optional[Dict[str, Any]]:
    return scene_for_title(value, lang=lang)


def performer_for_name(
        name: str, lang: str = "en", limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = _normalise_performer_name(clean_title(name) or name)
    if not cleaned:
        return None
    best = _pick_best(
        search_performers(cleaned, lang=lang, limit=limit), cleaned)
    if not best:
        return None
    try:
        return fetch_performer(best["url"])
    except (ScraperError, KeyError):
        return best


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        cleaned = clean_title(name) or name
        return search_videos(cleaned, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        if url and SCENE_PATH_RE.search(str(url)):
            return fetch_scene(url)

        title = payload.get("title") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = os.path.basename(str(files[0].get("path") or ""))
        lang = _language_from_payload(payload, url)
        return scene_for_filename(str(title), lang=lang) or {}

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        name = str(payload.get("name") or "")
        cleaned = _normalise_performer_name(clean_title(name) or name)
        return search_performers(cleaned, limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if url and PERFORMER_PATH_RE.search(str(url)):
            return fetch_performer(url)

        name = payload.get("name") or ""
        lang = _language_from_payload(payload, url)
        return performer_for_name(str(name), lang=lang) or {}

    raise ScraperError(f"Unsupported Stash action: {action}")


def _stash_result(value: Any) -> Any:
    """Recursively use the current Stash ``urls`` key and clean tag lists."""
    if isinstance(value, dict):
        result: Dict[str, Any] = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "tags" and isinstance(item, list):
                result[key] = _normalise_tag_list(item)
                continue
            result[key] = _stash_result(item)
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_videos(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    results = search_performers(args.name, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        raise ScraperError(f"Could not read {args.input}: {exc}") from exc

    out = sys.stdout if args.out in (None, "-") else open(args.out, "w", encoding="utf-8")
    ok = 0
    failed = 0
    try:
        for target in targets:
            if target.startswith("#"):
                continue
            try:
                fragment = fetch_scene(target)
            except ScraperError as exc:
                failed += 1
                print(f"skip {target}: {exc}", file=sys.stderr)
                continue
            out.write(json.dumps(fragment, ensure_ascii=False) + "\n")
            ok += 1
    finally:
        if out is not sys.stdout:
            out.close()

    print(f"wrote {ok} scene(s), skipped {failed}", file=sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape fakings.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: FAKINGS_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
        ),
    )
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL",
            "sceneByName",
            "sceneByFragment",
            "sceneByQueryFragment",
            "performerByURL",
            "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout",
    )
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser("performer", help="Print a performer fragment for a URL")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)

    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603 - simple module-level option
    parser = build_parser()
    args = parser.parse_args(argv)
    _proxy_override = args.proxy

    try:
        if args.stash:
            payload = json.load(sys.stdin)
            if not isinstance(payload, dict):
                raise ScraperError("Stash input must be a JSON object")
            search_action = args.stash.endswith("ByName")
            try:
                result = stash_action(args.stash, payload)
            except Exception as exc:  # keep Stash batches alive on failures
                print(f"error: {exc}", file=sys.stderr)
                result = [] if search_action else {}
            if result is None:
                result = [] if search_action else {}
            print(json.dumps(_stash_result(result), ensure_ascii=False))
            return 0

        if not getattr(args, "func", None):
            parser.print_help()
            return 2

        return args.func(args)
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON input: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())

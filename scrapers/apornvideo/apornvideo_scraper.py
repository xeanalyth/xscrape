#!/usr/bin/env python3
"""Scrape scene and performer metadata from apornvideo.com.

The site is a Next.js application.  Scene pages carry a JSON-LD VideoObject
for the title, description, upload date, duration and tags, plus a React
Server Components flight payload with the model, thumbnail, canonical path
and source metadata.  Search results (and the site's category/search pages at
``/porn/<slug>/``) expose their first page of video cards in the same flight
payload.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``performer``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Proxy support follows the environment Stash runs in: ``APORNVIDEO_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  SOCKS proxies are supported
through ``curl``.
"""

from __future__ import annotations

import argparse
import html as _html
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.names import normalise_performer_name as _normalise_performer_name
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title
from xscrape_common.index import run_index_cli

BASE = "https://www.apornvideo.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "APORNVIDEO_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"^/(?:video|embed)/(?P<id>[0-9a-f][0-9a-f-]{6,})(?:/[^/?#]*)?/?$", re.I)
PERFORMER_PATH_RE = re.compile(
    r"^/porn/(?P<slug>[a-z0-9]+(?:-[a-z0-9]+)*)/?$", re.I)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\[\(\{]*\s*(?:www\s*[.\-]?\s*)?apornvideo(?:\s*[.\-]?\s*com)?"
    r"\s*[\]\)\}]*\s*")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP helpers (proxy aware)
# ---------------------------------------------------------------------------


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-sSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "APORNVIDEO_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int((status_text or "").strip())
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set APORNVIDEO_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
        ) from exc
    return body.decode("utf-8", "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return text, using the configured proxy when present."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _og(html_text: str, prop: str) -> Optional[str]:
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I | re.S):
        if (_attr(tag, "property") or _attr(tag, "name") or "").casefold() == prop.casefold():
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    og_url = _og(html_text, "og:url")
    return urllib.parse.urljoin(fallback, og_url) if og_url else fallback


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


def clean_title(value: str) -> str:
    """Strip downloader noise and site branding from a title."""
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-\u2013\u2014|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def slugify(value: str) -> str:
    """Mirror the site's client-side search slugifier."""
    text = str(value or "").strip().lstrip("#").lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text


def is_scene_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(str(url or "").strip())
    if (parts.hostname or "").casefold() not in (
            "apornvideo.com", "www.apornvideo.com"):
        return False
    return bool(SCENE_PATH_RE.match(parts.path or ""))


def is_performer_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(str(url or "").strip())
    if (parts.hostname or "").casefold() not in (
            "apornvideo.com", "www.apornvideo.com"):
        return False
    return bool(PERFORMER_PATH_RE.match(parts.path or ""))


# ---------------------------------------------------------------------------
# Next.js flight payload and JSON-LD helpers
# ---------------------------------------------------------------------------


def _flight_text(html_text: str) -> str:
    """Reassemble the inline React Server Components flight payload."""
    parts: List[str] = []
    for match in re.finditer(
            r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)',
            html_text or "", re.S):
        try:
            value = json.loads(match.group(1))
        except ValueError:
            continue
        if isinstance(value, str):
            parts.append(value)
    return "".join(parts)


def _balanced_json(text: str, start: int) -> Optional[str]:
    """Return the JSON object/array starting at *start*, respecting strings."""
    if start < 0 or start >= len(text) or text[start] not in "[{":
        return None
    opening = text[start]
    closing = "]" if opening == "[" else "}"
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def _json_after_marker(text: str, marker: str) -> Optional[Any]:
    index = text.find(marker)
    if index < 0:
        return None
    brace = text.find("{", index + len(marker))
    bracket = text.find("[", index + len(marker))
    starts = [pos for pos in (brace, bracket) if pos >= 0]
    if not starts:
        return None
    start = min(starts)
    raw = _balanced_json(text, start)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def _video_objects(flight: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for match in re.finditer(r'"video"\s*:\s*\{', flight or ""):
        start = flight.find("{", match.start())
        raw = _balanced_json(flight, start)
        if not raw:
            continue
        try:
            value = json.loads(raw)
        except ValueError:
            continue
        if isinstance(value, dict):
            objects.append(value)
    return objects


def _ld_objects(html_text: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for match in re.finditer(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html_text or "", re.S | re.I):
        try:
            value = json.loads(match.group(1).strip())
        except ValueError:
            continue
        values = value if isinstance(value, list) else [value]
        for item in values:
            if isinstance(item, dict):
                objects.append(item)
    return objects


def _video_ld(html_text: str) -> Dict[str, Any]:
    for item in _ld_objects(html_text):
        item_type = item.get("@type")
        types = item_type if isinstance(item_type, list) else [item_type]
        if any(str(value or "").casefold() == "videoobject" for value in types):
            return item
    return {}


def _page_title(html_text: str, video: Dict[str, Any], ld: Dict[str, Any]) -> str:
    title = _clean_text(video.get("title"))
    if not title:
        title = _clean_text(ld.get("name"))
    if not title:
        title = _clean_text(_match(html_text, r"<h1\b[^>]*>(.*?)</h1>"))
    if not title:
        title = _clean_text(_og(html_text, "og:title"))
        title = re.sub(r"(?i)\s*\|\s*apornvideo\s*$", "", title).strip()
    if not title:
        title = _clean_text(_match(html_text, r"<title>(.*?)</title>"))
        title = re.sub(r"(?i)\s*\|\s*apornvideo\s*$", "", title).strip()
    return title


def _iso_duration(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    match = re.fullmatch(
        r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
        text, re.I)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    total = (
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + int(float(seconds or 0)))
    return total if total > 0 else None


def _duration(video: Dict[str, Any], ld: Dict[str, Any]) -> Optional[int]:
    for key in ("durationSec", "duration"):
        value = video.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return int(value)
        if isinstance(value, str) and value.strip().isdigit():
            number = int(value.strip())
            if number > 0:
                return number
    return _iso_duration(ld.get("duration"))


def _date(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", value.strip())
    return match.group(1) if match else None


def _performers(video: Dict[str, Any]) -> List[Dict[str, str]]:
    model = video.get("model")
    names: List[str] = []
    if isinstance(model, str) and model.strip():
        names = [part.strip() for part in model.split(",") if part.strip()]
    result: List[Dict[str, str]] = []
    seen = set()
    for name in names:
        cleaned = _normalise_performer_name(name)
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            result.append({"name": cleaned})
    return result


def _page_tags(html_text: str, flight: str, ld: Dict[str, Any]) -> List[Dict[str, str]]:
    tags: List[Any] = []
    marker = flight.find('"Video tags"')
    if marker >= 0:
        tags_at = flight.find('"tags":[', marker)
        if tags_at >= 0 and tags_at - marker < 4000:
            raw = _balanced_json(flight, flight.find("[", tags_at))
            if raw:
                try:
                    value = json.loads(raw)
                except ValueError:
                    value = []
                if isinstance(value, list):
                    for item in value:
                        if isinstance(item, dict) and item.get("label"):
                            tags.append(str(item["label"]))
                        elif isinstance(item, str):
                            tags.append(item)
    if not tags:
        nav = _match(
            html_text,
            r'<nav\b[^>]*aria-label=["\']Video tags["\'][^>]*>(.*?)</nav>')
        if nav:
            tags = [
                _clean_text(_match(anchor, r">(.*?)</a>"))
                for anchor in re.findall(r"<a\b[^>]*>.*?</a>", nav, re.S | re.I)
            ]
    if not tags:
        genre = ld.get("genre")
        if isinstance(genre, list):
            tags = [str(item) for item in genre if item]
        elif isinstance(genre, str):
            tags = [genre]
    return _normalise_tag_list(tags)


def _video_url(video: Dict[str, Any], fallback: str) -> str:
    path = str(video.get("path") or "").strip()
    if path.startswith("/"):
        return urllib.parse.urljoin(BASE, path)
    video_id = str(video.get("id") or "").strip()
    slug = str(video.get("slug") or "").strip()
    if video_id and slug:
        return f"{BASE}/video/{video_id[:8]}/{slug}/"
    return fallback


def _select_video(
        objects: List[Dict[str, Any]], url: str) -> Optional[Dict[str, Any]]:
    if not objects:
        return None
    if url and is_scene_url(url):
        parts = urllib.parse.urlsplit(url)
        match = SCENE_PATH_RE.match(parts.path or "")
        wanted = (match.group("id") if match else "").split("-")[0].casefold()
        if wanted:
            for video in objects:
                video_id = str(video.get("id") or "").casefold()
                if video_id.startswith(wanted):
                    return video
            for video in objects:
                if f"/{wanted}" in str(video.get("path") or "").casefold():
                    return video
    return objects[0]


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert an APornVideo scene page into a Stash scene fragment."""
    url = str(url or "").strip()
    if not is_scene_url(url):
        raise ScraperError(f"Not an apornvideo.com scene URL: {url!r}")
    if not (html_text or "").strip():
        raise ScraperError(f"Empty response for {url}")

    flight = _flight_text(html_text)
    ld = _video_ld(html_text)
    video = _select_video(_video_objects(flight), url) or {}

    title = _page_title(html_text, video, ld)
    if not title:
        raise ScraperError(f"Scene page has no title: {url}")

    image = (
        video.get("thumbnail")
        or _clean_text((ld.get("thumbnailUrl") or [None])[0]
                       if isinstance(ld.get("thumbnailUrl"), list)
                       else ld.get("thumbnailUrl"))
        or _og(html_text, "og:image")
    )
    date = _date(ld.get("uploadDate")) or _date(video.get("createdAt"))
    details = _clean_text(ld.get("description"))

    scene: Dict[str, Any] = _without_empty({
        "title": title,
        "url": _canonical(html_text, _video_url(video, url)),
        "image": image,
        "date": date,
        "duration": _duration(video, ld),
        "details": details,
        "performers": _performers(video),
        "tags": _page_tags(html_text, flight, ld),
    })
    return scene


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a URL."""
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(url):
        raise ScraperError(f"Not an apornvideo.com scene URL: {value!r}")
    html_text = http_text(url)
    scene = parse_scene(html_text, url)
    canonical = str(scene.get("url") or "")
    if ("/embed/" in urllib.parse.urlsplit(url).path.casefold()
            and canonical and canonical != url and is_scene_url(canonical)):
        # Embed pages only carry the player; the canonical scene page has the
        # model, tags and description.
        try:
            return parse_scene(http_text(canonical), canonical)
        except ScraperError:
            pass
    return scene


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def _scene_from_card(video: Dict[str, Any]) -> Dict[str, Any]:
    title = _clean_text(video.get("title"))
    if not title:
        return {}
    return _without_empty({
        "title": title,
        "url": _video_url(video, BASE + "/"),
        "image": video.get("thumbnail"),
        "date": _date(video.get("createdAt")) or _date(video.get("publishedAt")),
        "duration": _duration(video, {}),
        "performers": _performers(video),
    })


def parse_search_results(
        html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse video cards from a /porn/<slug>/ search results page."""
    flight = _flight_text(html_text)
    items: Any = None
    marker = '"initial_result":{"items":['
    index = flight.find(marker)
    if index >= 0:
        array_start = flight.find("[", index + len('"initial_result":'))
        raw = _balanced_json(flight, array_start)
        if raw:
            try:
                items = json.loads(raw)
            except ValueError:
                items = None
    if not isinstance(items, list):
        # Fall back to any video objects in the flight payload (search cards
        # carry a "video" key, fill cards may carry the object directly).
        items = [
            {"video": video}
            for video in _video_objects(flight)
        ]

    scenes: List[Dict[str, Any]] = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        video = item.get("video") if isinstance(item.get("video"), dict) else item
        scene = _scene_from_card(video)
        scene_url = scene.get("url")
        if not scene or not scene_url or scene_url in seen:
            continue
        seen.add(scene_url)
        scenes.append(scene)
        if limit and len(scenes) >= limit:
            break

    if not scenes:
        # Last resort: read anchors/data attributes directly from the cards.
        for article in re.findall(
                r'<article\b[^>]*data-card=["\']true["\'][^>]*>.*?</article>',
                html_text or "", re.S | re.I):
            href = _match(article, r'href=["\'](/video/[^"\']+)["\']')
            if not href:
                continue
            title = _clean_text(_match(article, r'aria-label=["\']([^"\']+)["\']'))
            if not title:
                title = _clean_text(_match(article, r"<h1[^>]*>(.*?)</h1>"))
            image = _match(article, r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']')
            scene = _without_empty({
                "title": title,
                "url": urllib.parse.urljoin(BASE, href),
                "image": image,
            })
            if not scene.get("title") or scene["url"] in seen:
                continue
            seen.add(scene["url"])
            scenes.append(scene)
            if limit and len(scenes) >= limit:
                break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search APornVideo by title and return scene fragments."""
    slug = slugify(clean_title(title) or title)
    if not slug:
        return []
    try:
        html_text = http_text(f"{BASE}/porn/{slug}/")
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    return parse_search_results(html_text, limit=limit)[:limit]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    results = search_scenes(cleaned, limit=limit)
    best = _pick_best_title(results, cleaned)
    if not best:
        return None
    url = best.get("url")
    if url and is_scene_url(url):
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    return best


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    urls = payload.get("urls")
    url = payload.get("url")
    if not url and isinstance(urls, list) and urls:
        url = urls[0]
    if url and is_scene_url(str(url)):
        return fetch_scene(str(url))
    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


# ---------------------------------------------------------------------------
# Performer / search-page parsing
# ---------------------------------------------------------------------------


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Build a performer fragment from a /porn/<slug>/ search page."""
    if not is_performer_url(url):
        raise ScraperError(f"Not an apornvideo.com performer/search URL: {url!r}")
    if not (html_text or "").strip():
        raise ScraperError(f"Empty response for {url}")

    heading = _clean_text(_match(html_text, r"<h1\b[^>]*>(.*?)</h1>"))
    slug = PERFORMER_PATH_RE.match(
        urllib.parse.urlsplit(url).path or "").group("slug")
    name = heading or slug.replace("-", " ").strip()
    if not name:
        raise ScraperError(f"Performer page has no name: {url}")

    canonical = _canonical(html_text, url)
    return _without_empty({
        "name": name,
        "url": canonical,
    })


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Performer URL is empty")
    if not is_performer_url(url):
        raise ScraperError(f"Not an apornvideo.com performer URL: {value!r}")
    return parse_performer(http_text(url), url)


# ---------------------------------------------------------------------------
# Stash entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(
            str(payload.get("name") or payload.get("title") or ""), limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByFragment":
        urls = payload.get("urls")
        url = payload.get("url")
        if not url and isinstance(urls, list) and urls:
            url = urls[0]
        if url and is_performer_url(str(url)):
            return fetch_performer(str(url))
        return {}
    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    results = search_scenes(args.title, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = _pick_best_title(results, clean_title(args.title) or args.title)
    for row in results:
        row["best_match"] = row is best
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        raise ScraperError(f"Could not read {args.input}: {exc}") from exc
    out = sys.stdout if args.out in (None, "-") else open(
        args.out, "w", encoding="utf-8")
    ok = failed = 0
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
        description="Scrape apornvideo.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: APORNVIDEO_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByFragment",
        ],
        help=("Run as a Stash script scraper: read JSON on stdin, write JSON "
              "on stdout"))
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    performer = sub.add_parser(
        "performer", help="Print a performer fragment from a /porn/ URL")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def _stash_result(value):
    """Recursively rename the deprecated Stash ``url`` key to ``urls``."""
    if isinstance(value, dict):
        result = {}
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


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603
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
            except Exception as exc:  # keep Stash batches alive on scraper failures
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
    except BrokenPipeError:  # e.g. piped into head
        return 0


if __name__ == "__main__":
    sys.exit(main())

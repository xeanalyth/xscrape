#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scrape scene and performer metadata from playvids.com.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or an array of
  fragments) to stdout.

PlayVids is a server-rendered tube.  Scene pages carry a schema.org
``VideoObject`` block (title, thumbnail, upload date, duration and view count),
a ``detail-block`` with the description paragraph, performers, categories and
tags, and a ``channel-info`` block whose linked channel is used as the studio.
User uploads link to an uploader profile instead of a channel and are not
mapped to a studio.

Scene URLs are ``/<locale>/<short-id>/<slug>`` (the locale and ``/vf/`` marker
are optional), legacy ``/v/<short-id>`` and embed ``/embed/<short-id>`` pages.
The short ID is the display ID; the numeric video ID is read from the rating
button and used by the extractors.  Title search uses ``/videos?qry=<query>``.
Performer profiles live at ``/pornstar/<slug>`` and name lookup uses the header
autocomplete endpoint ``/s/suggests-all``.

Final scene and performer results embed artwork as a ``data:`` URI through the
shared image helper, fetched with the same proxy and Referer as the page.
Search results return the scene card's thumbnail URL so Scrape Orchestrator
can show candidate artwork.

Proxy support follows the environment Stash runs in: ``PLAYVIDS_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  ``NO_PROXY`` is honoured.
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
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.images import get_image_data_url
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://www.playvids.com"
SITE_HOSTS = ("playvids.com", "www.playvids.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PLAYVIDS_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30
RETRY_STATUSES = (429, 502, 503, 504)
RETRY_DELAYS = (1.0, 2.0)

SCENE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,12}$")
LOCALE_RE = re.compile(r"^[a-z]{2}$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bplay\s*vids\b"
    r"(?:\s*[.\-]?\s*com)?\s*[\)\]\}]*\s*",
    re.I,
)
RESERVED_SCENE_SEGMENTS = frozenset({
    "account", "advertise", "categories", "category", "channels", "channel",
    "contact-us", "copyright", "dmca", "faq", "gayporn", "login", "logout",
    "pornstar", "pornstars", "privacy", "register", "search", "signup",
    "terms", "tgs", "trending-porn", "u", "upload", "videos",
})
RATE_LIMIT_MARKERS = (
    "Rate Limit Exceeded", "too many requests from you", "crsu-page",
)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class _ImageResponse:
    """Minimal response object accepted by ``get_image_data_url``."""

    def __init__(self, body: bytes, content_type: str, status: int = 200) -> None:
        self.content = body
        self.headers = {"content-type": content_type}
        self.status_code = status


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


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _headers(url: str, referer: Optional[str] = None) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or (BASE + "/"),
    }


def _curl_text(url: str, proxy: Optional[str],
               referer: Optional[str] = None) -> str:
    headers = _headers(url, referer)
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
        "-w", "\n__HTTP_STATUS__%{http_code}",
    ]
    if proxy:
        command += ["--proxy", proxy]
    command.append(url)
    try:
        process = subprocess.run(command, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset PLAYVIDS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    stderr = process.stderr.decode("utf-8", "replace").strip()
    stdout = process.stdout.decode("utf-8", "replace")
    if process.returncode != 0:
        detail = stderr or f"exit code {process.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int((status_text or "").strip())
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str],
                 referer: Optional[str] = None) -> str:
    request = urllib.request.Request(url, headers=_headers(url, referer))
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
            return body.decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set PLAYVIDS_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def _raw_text(url: str, proxy: Optional[str]) -> str:
    if shutil.which("curl"):
        return _curl_text(url, proxy)
    return _urllib_text(url, proxy)


def _is_rate_limited(body: str) -> bool:
    head = (body or "")[:4000]
    return any(marker in head for marker in RATE_LIMIT_MARKERS)


def http_text(url: str, proxy: Optional[str] = None,
              referer: Optional[str] = None) -> str:
    """Fetch *url* as text using the configured proxy when present."""
    active_proxy = _proxy() if proxy is None else proxy
    if active_proxy and _bypass_proxy(url):
        active_proxy = None
    last_error: Optional[ScraperError] = None
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            body = _raw_text(url, active_proxy)
        except ScraperError as exc:
            last_error = exc
            if exc.status is not None and exc.status not in RETRY_STATUSES:
                raise
        else:
            if not _is_rate_limited(body):
                return body
            last_error = ScraperError(
                f"PlayVids rate limited the request to {url}: {body[:120].strip()}",
                status=429)
        if attempt < len(RETRY_DELAYS):
            time.sleep(RETRY_DELAYS[attempt])
    if last_error is not None:
        raise last_error
    raise ScraperError(f"Request failed for {url}")


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    body = http_text(url, proxy=proxy)
    try:
        return json.loads(body)
    except ValueError as exc:
        raise ScraperError(f"Expected JSON from {url}") from exc


def _curl_image(url: str, headers: Optional[Dict[str, str]],
                timeout: float, proxy: Optional[str]) -> _ImageResponse:
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(int(timeout)),
        "-w", "\n__META__%{http_code}|%{content_type}",
    ]
    if proxy:
        command += ["--proxy", proxy]
    for key, value in (headers or {}).items():
        command += ["-H", f"{key}: {value}"]
    command.append(url)
    process = subprocess.run(command, capture_output=True)
    if process.returncode != 0:
        raise ScraperError(
            "Image request failed for %s: %s" % (
                url, process.stderr.decode("utf-8", "replace").strip()))
    body, separator, meta = process.stdout.rpartition(b"\n__META__")
    if not separator:
        raise ScraperError("Image response had no status for %s" % url)
    status_text, _, content_type = meta.decode(
        "latin-1", "replace").strip().partition("|")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status < 200 or status >= 300:
        raise ScraperError("HTTP %s for image %s" % (status, url),
                           status=status)
    return _ImageResponse(body, content_type.strip(), status)


def _urllib_image(url: str, headers: Optional[Dict[str, str]],
                  timeout: float, proxy: Optional[str]) -> _ImageResponse:
    request = urllib.request.Request(url, headers=headers or {})
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read()
            return _ImageResponse(
                body, response.headers.get("Content-Type", ""),
                getattr(response, "status", 200))
    except (urllib.error.URLError, OSError) as exc:
        raise ScraperError(
            "Image request failed for %s: %s" % (url, exc)) from exc


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: float = TIMEOUT) -> _ImageResponse:
    proxy = _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    if shutil.which("curl"):
        return _curl_image(url, headers, timeout, proxy)
    return _urllib_image(url, headers, timeout, proxy)


def _image_data_url(url: Any, page_url: str,
                    cache: Optional[Dict[str, Optional[str]]] = None
                    ) -> Optional[str]:
    if not url:
        return None
    headers = _headers(page_url)
    headers["Accept"] = "image/avif,image/webp,image/*,*/*;q=0.8"
    return get_image_data_url(
        url, client=_image_client, timeout=TIMEOUT,
        headers=headers, referer=page_url, base_url=page_url, cache=cache)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(_html.unescape(text).split())


def _match(text: str, pattern: str,
           flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _first_tag(text: str, pattern: str) -> str:
    match = re.search(pattern, text or "", re.S | re.I)
    return match.group(0) if match else ""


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


def _absolute(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = _html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    og_url = _og(html_text, "og:url")
    return urllib.parse.urljoin(fallback, og_url) if og_url else fallback


def _json_ld(html_text: str) -> Dict[str, Any]:
    """Return the schema.org VideoObject block on the page."""
    for block in re.findall(
            r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>'
            r"(.*?)</script>", html_text or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(block).strip())
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = list(items) + list(data["@graph"])
        for item in items:
            if not isinstance(item, dict):
                continue
            kind = item.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if any(str(value or "").casefold() == "videoobject"
                   for value in kinds):
                return item
    return {}


def _parse_duration(value: Any) -> Optional[int]:
    """Parse the site's ISO-ish duration (``T8M17S``) into seconds."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    match = re.fullmatch(
        r"P?(?:(?P<days>\d+)D)?T?(?:(?P<hours>\d+)H)?"
        r"(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?",
        text, re.I)
    if not match:
        return None
    parts = match.groupdict()
    if not any(parts.values()):
        return None
    return int(
        float(parts["days"] or 0) * 86400
        + float(parts["hours"] or 0) * 3600
        + float(parts["minutes"] or 0) * 60
        + float(parts["seconds"] or 0))


def _parse_clock(value: Any) -> Optional[int]:
    """Parse a listing duration such as ``07:04`` or ``1:02:03``."""
    text = str(value or "").strip()
    if not re.fullmatch(r"\d+(?::\d{1,2}){1,2}", text):
        return None
    total = 0
    for part in text.split(":"):
        total = total * 60 + int(part)
    return total or None


def _date_part(value: Any) -> Optional[str]:
    match = re.match(r"(\d{4}-\d{2}-\d{2})", str(value or "").strip())
    return match.group(1) if match else None


def clean_title(value: Any) -> str:
    """Strip downloader noise, extensions and site branding from a title."""
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-\u2013\u2014|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# URL classification
# ---------------------------------------------------------------------------


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").casefold().rstrip(".")
    return host in SITE_HOSTS


def _path_segments(url: str) -> Optional[List[str]]:
    if not _host_ok(url):
        return None
    parts = urllib.parse.urlsplit(url)
    segments = [
        urllib.parse.unquote(segment)
        for segment in (parts.path or "").split("/") if segment
    ]
    if segments and LOCALE_RE.match(segments[0]) and len(segments[0]) == 2:
        segments = segments[1:]
    return segments


def _valid_scene_id(value: str) -> bool:
    return bool(SCENE_ID_RE.match(value or "")) and \
        value.casefold() not in RESERVED_SCENE_SEGMENTS


def is_scene_url(url: str) -> bool:
    if not _host_ok(str(url or "").strip()):
        return False
    segments = _path_segments(url)
    if not segments:
        return False
    head = segments[0].casefold()
    if head == "embed":
        return len(segments) >= 2 and _valid_scene_id(segments[1])
    if head == "v":
        return len(segments) >= 2 and _valid_scene_id(segments[1])
    if head in RESERVED_SCENE_SEGMENTS:
        return False
    if not _valid_scene_id(segments[0]):
        return False
    if len(segments) >= 2:
        if segments[1].casefold() == "free":
            return False
        if segments[1].casefold() in ("vf", "pc", "sv", "v"):
            return len(segments) >= 3
    return True


def is_embed_url(url: str) -> bool:
    segments = _path_segments(url)
    return bool(segments and segments[0].casefold() == "embed"
                and len(segments) >= 2)


def is_performer_url(url: str) -> bool:
    if not _host_ok(str(url or "").strip()):
        return False
    segments = _path_segments(url)
    return bool(segments and len(segments) >= 2
                and segments[0].casefold() == "pornstar"
                and segments[1].strip())


def _scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    if not is_scene_url(text):
        raise ScraperError(f"Not a PlayVids scene URL: {value!r}")
    return text


def _performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    if not is_performer_url(text):
        raise ScraperError(f"Not a PlayVids performer URL: {value!r}")
    return text


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _detail_block(html_text: str) -> str:
    return _match(
        html_text,
        r'<div\b[^>]*class=["\'][^"\']*\bdetail-(?:video-)?block\b'
        r'[^"\']*["\'][^>]*>(.*?)</div>') or ""


def _parse_anchors(markup: str) -> List[Tuple[str, str]]:
    anchors = []
    for attrs, body in re.findall(
            r"<a\b([^>]*)>(.*?)</a>", markup or "", re.S | re.I):
        href = _attr(attrs, "href")
        if not href:
            continue
        absolute = _absolute(href)
        if not absolute:
            continue
        anchors.append((absolute, _clean_text(body)))
    return anchors


def _channel_url(url: str) -> bool:
    if not _host_ok(url):
        return False
    segments = _path_segments(url)
    if not segments:
        return False
    if segments[0].casefold() == "channel" and len(segments) >= 2:
        return True
    if segments[0].casefold() == "channels":
        return False
    if len(segments) == 2 and segments[1].casefold() == "free":
        return segments[0].casefold() not in RESERVED_SCENE_SEGMENTS
    return False


def _uploader_url(url: str) -> bool:
    segments = _path_segments(url)
    return bool(segments and segments[0].casefold() == "u")


def _parse_scene_rows(html_text: str) -> Tuple[
        List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """Read performers, channel studio and tag names from the detail list."""
    performers: List[Dict[str, Any]] = []
    studios: List[Dict[str, Any]] = []
    tags: List[str] = []
    seen_performers = set()
    seen_studios = set()
    block = _detail_block(html_text)
    for row in re.findall(r"<li\b[^>]*>(.*?)</li>", block, re.S | re.I):
        for href, name in _parse_anchors(row):
            if is_performer_url(href):
                slug = urllib.parse.unquote(
                    urllib.parse.urlsplit(href).path.rstrip("/").rsplit("/", 1)[-1])
                display = name or slug.replace("-", " ")
                key = display.casefold()
                if display and key not in seen_performers:
                    seen_performers.add(key)
                    performers.append({"name": display, "url": href})
                continue
            if _channel_url(href):
                key = href.casefold()
                if name and key not in seen_studios:
                    seen_studios.add(key)
                    studios.append({"name": name, "url": href})
                continue
            if _uploader_url(href):
                continue
            if name:
                tags.append(name)
    return performers, studios, tags


def _scene_studio(html_text: str) -> Optional[Dict[str, Any]]:
    for match in re.finditer(
            r'<h2\b[^>]*class=["\'][^"\']*\btitle-chanel\b[^"\']*["\']'
            r'[^>]*>\s*<a\b([^>]*)>(.*?)</a>',
            html_text or "", re.S | re.I):
        href = _attr(match.group(1), "href")
        name = _clean_text(match.group(2))
        if not href or not name:
            continue
        absolute = _absolute(href)
        if not absolute or _uploader_url(absolute):
            continue
        if _channel_url(absolute):
            return {"name": name, "url": absolute}
        return None
    return None


def _scene_description(html_text: str) -> Optional[str]:
    block = _detail_block(html_text)
    if not block:
        return None
    paragraph = _match(block, r"<p\b[^>]*>(.*?)</p>")
    return _clean_text(paragraph) or None


def _scene_image(html_text: str, data: Dict[str, Any]) -> Optional[str]:
    image = _og(html_text, "og:image")
    if not image:
        thumbnails = data.get("thumbnailUrl")
        if isinstance(thumbnails, list):
            image = next((str(item) for item in thumbnails if item), None)
        elif thumbnails:
            image = str(thumbnails)
    if not image:
        image = _match(
            html_text, r"posterImage\s*:\s*['\"]([^'\"]+)['\"]")
    return _absolute(image)


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a PlayVids scene page into a Stash scene fragment."""
    if not is_scene_url(url):
        raise ScraperError(f"Not a PlayVids scene URL: {url!r}")

    data = _json_ld(html_text)
    title = _clean_text(_match(
        html_text, r"<h1\b[^>]*>(.*?)</h1>"))
    if not title:
        title = _clean_text(data.get("name") or "")
        title = re.sub(r",\s*[^,]+$", "", title).strip()
    if not title:
        title = _clean_text(_og(html_text, "og:title"))
    if not title:
        title = _clean_text(_match(html_text, r"<title>(.*?)</title>"))
        title = re.sub(r"(?i)\s*[-|]\s*playvids\s*$", "", title).strip()
    if not title:
        raise ScraperError(f"Could not find a scene title on {url}")

    performers, studios, tags = _parse_scene_rows(html_text)
    studio = _scene_studio(html_text) or (studios[0] if studios else None)
    scene: Dict[str, Any] = {
        "title": title,
        "url": _canonical(html_text, url),
        "image": _scene_image(html_text, data),
        "details": _scene_description(html_text),
        "date": _date_part(data.get("uploadDate")),
        "duration": _parse_duration(data.get("duration")),
        "performers": performers,
        "studio": studio,
        "tags": _normalise_tag_list(tags),
    }
    return _without_empty(scene)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a URL."""
    url = _scene_url_from(value)
    html_text = http_text(url)
    canonical = _canonical(html_text, url)
    if is_embed_url(url) and canonical != url and is_scene_url(canonical):
        html_text = http_text(canonical)
        url = canonical
    scene = parse_scene(html_text, url)
    if scene.get("image"):
        cache: Dict[str, Optional[str]] = {}
        embedded = _image_data_url(
            scene["image"], scene.get("url") or url, cache=cache)
        if embedded:
            scene["image"] = embedded
        else:
            scene.pop("image", None)
    return scene


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def build_search_url(title: str, page: int = 1) -> str:
    query = urllib.parse.quote_plus(clean_title(title) or str(title or "").strip())
    url = f"{BASE}/videos?qry={query}"
    if page > 1:
        url += f"&page={page}"
    return url


_CARD_START_RE = re.compile(
    r'<div\b[^>]*\bclass=["\'][^"\']*\bitemVideo\b[^"\']*["\'][^>]*>',
    re.S | re.I)


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse ``itemVideo`` result cards from a PlayVids listing page."""
    scenes: List[Dict[str, Any]] = []
    seen = set()
    starts = list(_CARD_START_RE.finditer(html_text or ""))
    for index, match in enumerate(starts):
        end = starts[index + 1].start() if index + 1 < len(starts) else len(html_text or "")
        chunk = (html_text or "")[match.start():end]
        scene_url = None
        for href, _name in _parse_anchors(chunk):
            if is_scene_url(href):
                scene_url = href
                break
        if not scene_url or scene_url in seen:
            continue
        seen.add(scene_url)
        title = _clean_text(_match(
            chunk,
            r'<h5\b[^>]*class=["\'][^"\']*\bcard-title\b[^"\']*["\']'
            r'[^>]*>(.*?)</h5>'))
        if not title:
            title = _clean_text(_attr(
                _first_tag(chunk, r"<img\b[^>]*>"), "alt"))
        if not title:
            continue
        image_tag = _first_tag(chunk, r"<img\b[^>]*>")
        image = _attr(image_tag, "src") or _attr(image_tag, "data-src")
        duration = _parse_clock(_match(
            chunk, r'<span\b[^>]*class=["\'][^"\']*\bduration\b[^"\']*["\']'
                   r'[^>]*>([^<]+)</span>'))
        scenes.append(_without_empty({
            "title": title,
            "url": scene_url,
            "image": _absolute(image),
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search PlayVids by title and return scene fragments."""
    cleaned = clean_title(title) or str(title or "").strip()
    if not cleaned:
        return []
    try:
        html_text = http_text(build_search_url(cleaned))
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    return parse_scene_list(html_text, limit=limit)[:limit]


def scene_for_title(title: str, limit: int = 50) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    results = search_scenes(cleaned, limit=limit)
    best = _pick_best_title(results, cleaned)
    if not best:
        return None
    url = best.get("url")
    if url:
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    return best


def _fragment_urls(payload: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    raw = payload.get("urls")
    if isinstance(raw, str):
        urls.append(raw)
    elif isinstance(raw, list):
        urls.extend(str(item) for item in raw if item)
    url = payload.get("url")
    if isinstance(url, str) and url:
        urls.append(url)
    result: List[str] = []
    for item in urls:
        text = str(item or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_scene_url(url):
            return fetch_scene(url)
    title = str(payload.get("title") or payload.get("name") or "").strip()
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a PlayVids pornstar page into a Stash performer fragment."""
    if not is_performer_url(url):
        raise ScraperError(f"Not a PlayVids performer URL: {url!r}")
    name = _clean_text(_match(
        html_text,
        r'<h1\b[^>]*class=["\'][^"\']*\bname-porstar\b[^"\']*["\']'
        r'[^>]*>(.*?)</h1>'))
    if not name:
        name = _clean_text(_match(html_text, r"<h1\b[^>]*>(.*?)</h1>"))
    if not name:
        name = _clean_text(_match(html_text, r"<title>(.*?)</title>"))
        name = re.sub(r"\s+HD Porn Videos.*$", "", name, flags=re.I).strip()
        name = re.sub(r"(?i)\s*[-|]\s*playvids\s*$", "", name).strip()
    if not name:
        raise ScraperError(f"Could not find the performer name on {url}")

    image = None
    card = _match(
        html_text,
        r'<div\b[^>]*class=["\'][^"\']*\bpornstar-card\b[^"\']*["\']'
        r'[^>]*>(.*?)<!--\s*/pornstar-card\s*-->')
    if not card:
        card = _match(
            html_text,
            r'<div\b[^>]*class=["\'][^"\']*\bpornstar-card\b[^"\']*["\']'
            r'[^>]*>(.*?)<div\b[^>]*class=["\'][^"\']*subheader-carousel')
    if card:
        image = _attr(_first_tag(card, r"<img\b[^>]*>"), "src")
        if image and "/images/thumbs/default-" in image:
            image = None
    if not image:
        image = _og(html_text, "og:image")
    return _without_empty({
        "name": name,
        "url": _canonical(html_text, url),
        "image": _absolute(image),
    })


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer from a profile URL."""
    url = _performer_url_from(value)
    performer = parse_performer(http_text(url), url)
    if performer.get("image"):
        cache: Dict[str, Optional[str]] = {}
        embedded = _image_data_url(
            performer["image"], performer.get("url") or url, cache=cache)
        if embedded:
            performer["image"] = embedded
        else:
            performer.pop("image", None)
    return performer


def search_performers(value: Any, limit: int = 20) -> List[Dict[str, Any]]:
    """Return pornstars from the header autocomplete's ``stars`` map."""
    query = str(value or "").strip()
    if not query:
        return []
    url = (f"{BASE}/s/suggests-all?q={urllib.parse.quote_plus(query)}"
           "&orientation=straight")
    try:
        data = http_json(url)
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    suggest = data.get("suggest") if isinstance(data, dict) else None
    stars = (suggest or {}).get("stars") if isinstance(suggest, dict) else None
    if isinstance(stars, dict):
        items = stars.items()
    elif isinstance(stars, list):
        items = [
            (item.get("name") or item.get("title"),
             item.get("url") or item.get("link"))
            for item in stars if isinstance(item, dict)]
    else:
        items = []
    results: List[Dict[str, Any]] = []
    seen = set()
    for name, link in items:
        name = _clean_text(name)
        href = _absolute(_html.unescape(str(link or "")))
        if not name or not href or not is_performer_url(href):
            continue
        if href in seen:
            continue
        seen.add(href)
        results.append({"name": name, "url": href})
        if limit and len(results) >= limit:
            break
    return results


def performer_for_name(name: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = " ".join(str(name or "").split())
    if not cleaned:
        return None
    results = search_performers(cleaned, limit=limit)
    best = _pick_best_title(results, cleaned, keys=("name",))
    if not best:
        return None
    url = best.get("url")
    if url:
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    return best


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_performer_url(url):
            return fetch_performer(url)
    name = str(payload.get("name") or payload.get("title") or "").strip()
    if not name:
        return {}
    return performer_for_name(name) or {}


# ---------------------------------------------------------------------------
# Stash entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        name = clean_title(
            payload.get("name") or payload.get("title") or "") or \
            str(payload.get("name") or payload.get("title") or "")
        return search_scenes(name, limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(
            payload.get("name") or payload.get("title") or "", limit=20)
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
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
    best = _pick_best_title(results, clean_title(args.title))
    for row in results:
        row["best_match"] = row is best
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2,
                     ensure_ascii=False))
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
        description="Scrape PlayVids metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: PLAYVIDS_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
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
    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def _stash_result(value: Any) -> Any:
    """Recursively rename deprecated keys and normalise tag lists."""
    if isinstance(value, dict):
        result: Dict[str, Any] = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "description":
                key = "details"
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
            except Exception as exc:  # noqa: BLE001 - report, never traceback
                print(f"error: {exc}", file=sys.stderr)
                result = [] if search_action else {}
            print(json.dumps(_stash_result(
                result if result is not None
                else ([] if search_action else {})), ensure_ascii=False))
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
    except (BrokenPipeError, KeyboardInterrupt):
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

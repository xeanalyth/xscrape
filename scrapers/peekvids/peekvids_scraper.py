#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scrape scene and performer metadata from peekvids.com.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``performer``, ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or an array of
  fragments) to stdout.

PeekVids is a server-rendered tube.  Scene pages publish a schema.org
``VideoObject`` block (title, thumbnail, upload date and duration) plus a
``detail-video-block`` that lists the pornstar(s), the categories, the
related channel and the site tags.  The channel is returned as the studio.

Search is the site's own ``/videos?qry=<query>`` listing.  Pornstar lookups
use the header autocomplete endpoint (``/search/suggests-all``), whose
``stars`` map carries the pornstar name and profile URL.

The site answers bursts of requests with a captcha ("Rate Limit Exceeded").
The scraper detects that page, retries briefly, and repeats an
environment-proxied request directly when the proxy egress is the one being
limited.  If the limit persists, it raises a clear error instead of returning an
empty fragment.  Cookies from ``PEEKVIDS_COOKIE``/``PEEKVIDS_COOKIES`` or the
shared cookie store are sent with every request.  A rate-limited search is
treated as an empty result so it does not fail the whole Stash job.

Proxy support follows the environment Stash runs in: ``PEEKVIDS_PROXY`` (or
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
from xscrape_common.cookies import CookieStore
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.stash import coerce_stash_field as _coerce_stash_field
from xscrape_common.index import run_index_cli
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://www.peekvids.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PEEKVIDS_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
COOKIE_ENV_VARS = ("PEEKVIDS_COOKIE", "PEEKVIDS_COOKIES")
TIMEOUT = 30
RETRY_STATUSES = (429, 503)
RETRY_DELAYS = (2.0, 4.0)

SCENE_PATH_RE = re.compile(r"^/v/(?P<slug>[^/?#]+)/(?P<id>[A-Za-z0-9_-]+)/?$")
LEGACY_SCENE_PATH_RE = re.compile(
    r"^/pc/(?P<slug>[^/?#]+)/(?P<id>[A-Za-z0-9_-]+)/?$")
PERFORMER_PATH_RE = re.compile(r"^/pornstar/(?P<slug>[^/?#]+)/?$")
EMBED_PATH_RE = re.compile(r"^/embed/?$")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\[\(\{]*\s*(?:www\s*[.\-]?\s*)?peekvids(?:\s*[.\-]?\s*com)?"
    r"\s*[\]\)\}]*\s*")
RATE_LIMIT_MARKERS = ("Rate Limit Exceeded", "crsu-page",
                      "too many requests from you")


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


def _cookie_store() -> CookieStore:
    return CookieStore()


def _cookie_header(url: str) -> Optional[str]:
    store = _cookie_store()
    store.seed_from_env(COOKIE_ENV_VARS, url)
    return store.header(url)


def _headers(url: str) -> Dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }
    cookie = _cookie_header(url)
    if cookie:
        headers["Cookie"] = cookie
    return headers


def _curl_text(url: str, proxy: str) -> str:
    headers = _headers(url)
    cmd = [
        "curl", "-sSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    if headers.get("Cookie"):
        cmd[1:1] = ["-H", f"Cookie: {headers['Cookie']}"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "PEEKVIDS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
        raise ScraperError(_rate_limit_message(url) if status == 429
                           else f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers(url))
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
            final_url = response.geturl()
            set_cookies = response.headers.get_all("Set-Cookie") or []
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise ScraperError(_rate_limit_message(url), status=429) from exc
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set PEEKVIDS_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
        ) from exc
    _cookie_store().update_from_url(final_url or url, set_cookies)
    return body.decode(charset, "replace")


def _rate_limit_message(url: str) -> str:
    return (
        f"PeekVids rate limited the request to {url} (captcha page). Wait a "
        "while, or pass the captcha in a browser and provide cookies via "
        "PEEKVIDS_COOKIE or PEEKVIDS_COOKIES.")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _raw_text(url: str, proxy: Optional[str]) -> str:
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


def _is_rate_limited(body: str) -> bool:
    return any(marker in (body or "")[:4000]
               for marker in RATE_LIMIT_MARKERS)


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return text, using the configured proxy when present.

    PeekVids rate-limits shared proxy egresses with a reCAPTCHA page. When an
    environment proxy is answered with that page or a 429, repeat the request
    directly once before backing off, then surface a clear rate-limit error.
    An explicit ``proxy``/``--proxy`` is still treated as the only route.
    """
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    routes = [proxy, None] if proxy and not explicit else [proxy]

    last_error: Optional[ScraperError] = None
    for index, route in enumerate(routes):
        has_next_route = index + 1 < len(routes)
        for attempt in range(len(RETRY_DELAYS) + 1):
            try:
                body = _raw_text(url, route)
            except ScraperError as exc:
                last_error = exc
                if exc.status not in RETRY_STATUSES:
                    raise
                if has_next_route:
                    # The proxy egress is the limited route; try direct first.
                    break
                if attempt < len(RETRY_DELAYS):
                    time.sleep(RETRY_DELAYS[attempt])
                    continue
                raise
            if not _is_rate_limited(body):
                return body
            last_error = ScraperError(_rate_limit_message(url), status=429)
            if has_next_route:
                break
            if attempt < len(RETRY_DELAYS):
                time.sleep(RETRY_DELAYS[attempt])
                continue
            raise last_error
    if last_error is not None:
        raise last_error
    raise ScraperError(f"Request failed for {url}")


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    body = http_text(url, proxy=proxy)
    try:
        return json.loads(body)
    except ValueError as exc:
        raise ScraperError(f"Expected JSON from {url}") from exc


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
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


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    og_url = _og(html_text, "og:url")
    return urllib.parse.urljoin(fallback, og_url) if og_url else fallback


def _json_ld(html_text: str) -> Dict[str, Any]:
    """Return the first schema.org VideoObject block on the page."""
    for block in re.findall(
            r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html_text or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(block).strip())
        except ValueError:
            continue
        candidates = data if isinstance(data, list) else [data]
        for item in candidates:
            if not isinstance(item, dict):
                continue
            kind = item.get("@type")
            if kind == "VideoObject" or (
                    isinstance(kind, list) and "VideoObject" in kind):
                return item
    return {}


def _parse_duration(value: Any) -> Optional[int]:
    """Parse the site's ISO-ish duration (``T8M17S``) into seconds."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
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
    """Parse a listing duration such as ``08:17`` or ``1:02:03``."""
    text = str(value or "").strip()
    if not re.fullmatch(r"\d+(?::\d{1,2}){1,2}", text):
        return None
    seconds = 0
    for part in text.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds or None


def _date_part(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    match = re.match(r"(\d{4}-\d{2}-\d{2})", text)
    return match.group(1) if match else None


def clean_title(value: str) -> str:
    """Strip downloader noise and site branding from a title."""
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


def _host(url: str) -> str:
    return (urllib.parse.urlsplit(str(url or "").strip()).hostname or "").casefold()


def is_scene_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(str(url or "").strip())
    if (parts.hostname or "").casefold() not in (
            "peekvids.com", "www.peekvids.com"):
        return False
    path = parts.path or ""
    if EMBED_PATH_RE.match(path):
        return bool(urllib.parse.parse_qs(parts.query).get("v"))
    return bool(SCENE_PATH_RE.match(path) or LEGACY_SCENE_PATH_RE.match(path))


def is_embed_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(str(url or "").strip())
    return (bool(EMBED_PATH_RE.match(parts.path or ""))
            and bool(urllib.parse.parse_qs(parts.query).get("v")))


def is_performer_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(str(url or "").strip())
    if (parts.hostname or "").casefold() not in (
            "peekvids.com", "www.peekvids.com"):
        return False
    return bool(PERFORMER_PATH_RE.match(parts.path or ""))


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------

_DETAIL_LABELS = ("Pornstar", "Category", "Related Channels", "Tags")


def _detail_rows(html_text: str) -> List[Tuple[str, List[Tuple[str, str]]]]:
    """Return ``(label, [(href, text)])`` for every detail row on a page."""
    block = _match(
        html_text,
        r'<div\b[^>]*class=["\'][^"\']*detail-video-block[^"\']*["\'][^>]*>'
        r'(.*?)</div>')
    if not block:
        return []
    rows: List[Tuple[str, List[Tuple[str, str]]]] = []
    for chunk in re.findall(r"<li\b[^>]*>(.*?)</li>", block, re.S | re.I):
        text = _clean_text(re.sub(r"<[^>]+>", " ", chunk))
        label = next(
            (name for name in _DETAIL_LABELS if f"{name}:" in text), None)
        if not label:
            continue
        links = [
            (urllib.parse.urljoin(BASE + "/", _html.unescape(href)),
             _clean_text(link_text))
            for href, link_text in re.findall(
                r"<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
                chunk, re.S | re.I)]
        rows.append((label, links))
    return rows


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a PeekVids scene page into a Stash scene fragment."""
    if not is_scene_url(url):
        raise ScraperError(f"Not a PeekVids scene URL: {url!r}")

    data = _json_ld(html_text)

    title = _clean_text(_match(
        html_text, r'<h1\b[^>]*class=["\'][^"\']*title-video[^"\']*["\'][^>]*>(.*?)</h1>'))
    if not title:
        title = _clean_text(data.get("name") or "").rsplit(",", 1)[0].strip()
    if not title:
        title = _clean_text(_og(html_text, "og:title"))
    if not title:
        title = _clean_text(_match(html_text, r"<title>(.*?)</title>"))
        title = re.sub(r"(?i)\s*[-|]\s*peekvids\s*$", "", title).strip()

    description = _clean_text(data.get("description") or "")
    if not description:
        description = _clean_text(_match(
            html_text,
            r'<div\b[^>]*detail-video-block[^>]*>.*?<p\b[^>]*>(.*?)</p>'))

    rows = _detail_rows(html_text)
    performers: List[Dict[str, Any]] = []
    studios: List[Dict[str, Any]] = []
    tags: List[str] = []
    for label, links in rows:
        if label == "Pornstar":
            for href, name in links:
                if name:
                    performers.append({"name": name, "urls": [href]})
        elif label == "Related Channels":
            for href, name in links:
                if name:
                    studios.append({"name": name, "url": href})
        else:  # Category and Tags
            tags.extend(name for _href, name in links if name)

    scene: Dict[str, Any] = {
        "title": title,
        "url": _canonical(html_text, url),
        "image": _og(html_text, "og:image"),
        "description": description,
        "date": _date_part(data.get("uploadDate")),
        "duration": _parse_duration(data.get("duration")),
        "performers": performers,
        "studio": studios[0] if studios else None,
        "tags": tags,
    }
    if scene["tags"]:
        scene["tags"] = _normalise_tag_list(scene["tags"])
    return _without_empty(scene)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a URL."""
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(url):
        raise ScraperError(f"Not a PeekVids scene URL: {value!r}")
    html_text = http_text(url)
    canonical = _canonical(html_text, url)
    if is_embed_url(url) and canonical != url and is_scene_url(canonical):
        html_text = http_text(canonical)
        url = canonical
    return parse_scene(html_text, url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def build_search_url(title: str, page: int = 1) -> str:
    query = urllib.parse.quote_plus(clean_title(title) or title.strip())
    url = f"{BASE}/videos?qry={query}"
    if page > 1:
        url += f"&page={page}"
    return url


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse result cards from a PeekVids listing page."""
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for chunk in re.split(r"<!-- card -->", html_text or ""):
        if "video-item-" not in chunk:
            continue
        href = _match(
            chunk, r'<h5\b[^>]*class=["\'][^"\']*card-title[^"\']*["\'][^>]*>'
                   r'\s*<a\b[^>]*href=["\']([^"\']+)')
        if not href:
            continue
        scene_url = urllib.parse.urljoin(BASE + "/", _html.unescape(href))
        if scene_url in seen:
            continue
        seen.add(scene_url)
        title = _clean_text(_match(
            chunk,
            r'<h5\b[^>]*class=["\'][^"\']*card-title[^"\']*["\'][^>]*>'
            r'\s*<a\b[^>]*>(.*?)</a>'))
        if not title:
            title = _clean_text(_attr(
                _first_tag(chunk, r"<img\b[^>]*>"), "alt"))
        if not title:
            continue
        image = _attr(_first_tag(chunk, r"<img\b[^>]*>"), "src")
        duration = _parse_clock(_match(
            chunk, r'<span\b[^>]*class=["\'][^"\']*duration[^"\']*["\'][^>]*>'
                   r'([^<]+)</span>'))
        scenes.append(_without_empty({
            "title": title,
            "url": scene_url,
            "image": urllib.parse.urljoin(BASE + "/", image) if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search PeekVids by title and return scene fragments."""
    cleaned = clean_title(title) or str(title or "").strip()
    if not cleaned:
        return []
    try:
        html_text = http_text(build_search_url(cleaned))
    except ScraperError as exc:
        # A rate-limited search is a miss, not a scraper crash for Stash.
        if exc.status in (404, 429, 503):
            return []
        raise
    return parse_scene_list(html_text, limit=limit)[:limit]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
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


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and is_scene_url(url):
        return fetch_scene(url)
    urls = payload.get("urls")
    if isinstance(urls, list):
        for candidate in urls:
            if is_scene_url(str(candidate or "")):
                return fetch_scene(str(candidate))
    title = str(payload.get("title") or payload.get("name") or "")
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
    """Convert a PeekVids pornstar page into a Stash performer fragment."""
    if not is_performer_url(url):
        raise ScraperError(f"Not a PeekVids performer URL: {url!r}")
    name = _clean_text(_match(
        html_text, r'<h1\b[^>]*class=["\'][^"\']*name-pornstar[^"\']*["\'][^>]*>(.*?)</h1>'))
    if not name:
        name = _clean_text(_match(html_text, r"<title>(.*?)</title>"))
        name = re.sub(r"(?i)\s*[-|]\s*peekvids\s*$", "", name).strip()
        name = re.sub(r"(?i)\s+free\b.*$", "", name).strip()
    if not name:
        raise ScraperError(f"Could not find the pornstar name on {url}")

    image = None
    block = _match(
        html_text,
        r'<div\b[^>]*class=["\'][^"\']*img-pornstar[^"\']*["\'][^>]*>(.*?)</div>')
    if block:
        image = _attr(_first_tag(block, r"<img\b[^>]*>"), "src")
        if image and "/images/thumbs/default-" in image:
            image = None
    if not image:
        og_image = _og(html_text, "og:image")
        if og_image and "/images/thumbs/default-" not in og_image:
            image = og_image

    return _without_empty({
        "name": name,
        "url": _canonical(html_text, url),
        "image": urllib.parse.urljoin(BASE + "/", image) if image else None,
    })


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Performer URL is empty")
    if not is_performer_url(url):
        raise ScraperError(f"Not a PeekVids performer URL: {value!r}")
    return parse_performer(http_text(url), url)


def search_performers(value: Any, limit: int = 20) -> List[Dict[str, Any]]:
    """Return pornstars from the header autocomplete's ``stars`` map."""
    query = str(value or "").strip()
    if not query:
        return []
    url = (f"{BASE}/search/suggests-all?q={urllib.parse.quote_plus(query)}"
           "&orientation=straight")
    try:
        data = http_json(url)
    except ScraperError as exc:
        if exc.status in (404, 429):
            return []
        raise
    suggest = data.get("suggest") if isinstance(data, dict) else None
    stars = (suggest or {}).get("stars") if isinstance(suggest, dict) else None
    results: List[Dict[str, Any]] = []
    if isinstance(stars, dict):
        items = stars.items()
    elif isinstance(stars, list):
        items = [
            (item.get("name"), item.get("url") or item.get("link"))
            for item in stars if isinstance(item, dict)]
    else:
        items = []
    for name, link in items:
        name = _clean_text(name)
        if not name or not link:
            continue
        results.append({
            "name": name,
            "urls": [urllib.parse.urljoin(BASE + "/", _html.unescape(str(link)))],
        })
        if limit and len(results) >= limit:
            break
    return results


def performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and is_performer_url(url):
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    name = str(payload.get("name") or "").strip()
    if name:
        results = search_performers(name, limit=10)
        best = _pick_best_title(results, name, keys=("name",))
        if best:
            try:
                return fetch_performer(best["urls"][0])
            except ScraperError:
                return best
    return {}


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
    if action == "performerByName":
        return search_performers(
            str(payload.get("name") or payload.get("title") or ""))
    if action == "performerByFragment":
        return performer_from_fragment(payload)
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
    if is_performer_url(args.target):
        print(json.dumps(fetch_performer(args.target), indent=2,
                         ensure_ascii=False))
        return 0
    results = search_performers(args.target, limit=args.limit)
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
        description="Scrape peekvids.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: PEEKVIDS_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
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
    performer = sub.add_parser(
        "performer", help="Print a performer fragment or search by name")
    performer.add_argument("target")
    performer.add_argument("--limit", type=int, default=20)
    performer.set_defaults(func=_cmd_performer)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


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
            print(json.dumps(_stash_result(result if result is not None
                             else ([] if search_action else {})), ensure_ascii=False))
            return 0
        if not getattr(args, "func", None):
            parser.print_help()
            return 2
        return args.func(args)
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except (BrokenPipeError, KeyboardInterrupt):
        return 130


def _stash_result(value):
    """Recursively rename the deprecated Stash ``url`` key to ``urls``."""
    if isinstance(value, dict):
        result = {}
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
            result[key] = _coerce_stash_field(key, _stash_result(item))
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


if __name__ == "__main__":
    raise SystemExit(main())

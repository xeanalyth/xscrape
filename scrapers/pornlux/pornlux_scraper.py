#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scrape scene and performer metadata from pornlux.com.

PornLUX is an index of videos sourced from Pornhub and xHamster.  Scene pages
live at ``/video/<id>`` and show the title, performers, channels and tags.
Pornhub scenes embed ``pornhub.com/embed/<key>`` iframes; xHamster scenes use
either an ``xh.video/embed/<id>`` iframe or PornLUX's Playerjs player whose
``/videofile/<base64>`` entries decode to ``["xh", "<id>", "<quality>"]``.
Listing/search cards also carry the thumbnail and duration.  Performer pages
live at ``/pornstar/<slug>``; performer name search uses the site's
``/ajax/page_search/pm`` JSON endpoint.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array of fragments)
  to stdout.

Proxy support follows the environment Stash runs in: ``PORNLUX_PROXY`` (or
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
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.index import run_index_cli
from xscrape_common.stash import coerce_stash_field as _coerce_stash_field
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://pornlux.com"
SITE_HOSTS = ("pornlux.com", "www.pornlux.com")
THUMB_BASE = "https://t.porniux.com/videos"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PORNLUX_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 40

VIDEO_PATH_RE = re.compile(r"^/video/(?P<id>[A-Za-z0-9]+)/?$", re.I)
PERFORMER_PATH_RE = re.compile(r"^/pornstar/(?P<slug>[^/?#]+)/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b(?:porn\s*lux|pornlux)"
    r"(?:\s*[.\-]?\s*com)?\s*[\)\]\}]*\s*",
    re.I)
PAGE_TITLE_SUFFIX_RE = re.compile(
    r"\s*[\-|:\u2013\u2014]\s*Porn\s*LUX(?:\.[A-Za-z]+)?\s*$", re.I)
IMDB_OR_AGE_RE = re.compile(r"(?i)^\s*(?:porn\s*lux|home)\s*$")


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


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _request_headers() -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json,"
                  "*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": BASE + "/",
    }


def _curl_text(
        url: str, proxy: Optional[str],
        data: Optional[Dict[str, str]] = None) -> str:
    headers = _request_headers()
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
    if data:
        for key, value in data.items():
            command += ["--data-urlencode", f"{key}={value}"]
    command.append(url)
    try:
        process = subprocess.run(command, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset PORNLUX_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    stderr = process.stderr.decode("utf-8", "replace").strip()
    stdout = process.stdout.decode("utf-8", "replace")
    if process.returncode != 0:
        detail = stderr or f"exit code {process.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(
        url: str, proxy: Optional[str],
        data: Optional[Dict[str, str]] = None) -> str:
    payload = urllib.parse.urlencode(data).encode("utf-8") if data else None
    request = urllib.request.Request(
        url, data=payload, headers=_request_headers())
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set PORNLUX_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def http_text(
        url: str, proxy: Optional[str] = None,
        data: Optional[Dict[str, str]] = None) -> str:
    """Fetch a URL, preferring curl so proxy and compression work."""
    active_proxy = _proxy() if proxy is None else proxy
    if active_proxy and _bypass_proxy(url):
        active_proxy = None
    if shutil.which("curl"):
        return _curl_text(url, active_proxy, data=data)
    return _urllib_text(url, active_proxy, data=data)


def http_json(
        url: str, proxy: Optional[str] = None,
        data: Optional[Dict[str, str]] = None) -> Any:
    """Fetch and decode a JSON API response."""
    text = http_text(url, proxy=proxy, data=data)
    try:
        return json.loads(text)
    except ValueError as exc:
        raise ScraperError(f"Invalid JSON response for {url}: {exc}") from exc


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean(value: Any) -> str:
    return " ".join(_html.unescape(str(value or "")).split())


def _drop_empty(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in fragment.items()
        if value not in (None, "", [], {})
    }


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    return host in SITE_HOSTS


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "",
        re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _parse_duration(value: Any) -> Optional[int]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value) or None
    text = _clean(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
        except ValueError:
            return None
        return total or None
    return None


def clean_title(value: Any) -> str:
    """Strip media extensions, resolution tags and site branding."""
    text = EXTENSION_RE.sub("", _clean(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
        r"4k|uhd)\b)+\s*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def is_scene_url(url: str) -> bool:
    text = _clean(url)
    if not text or not _host_ok(text):
        return False
    path = urllib.parse.urlsplit(text).path or ""
    return bool(VIDEO_PATH_RE.match(path))


def scene_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    absolute = urllib.parse.urljoin(BASE + "/", text)
    if not _host_ok(absolute):
        raise ScraperError(f"Not a PornLUX URL: {value!r}")
    path = urllib.parse.urlsplit(absolute).path or ""
    match = VIDEO_PATH_RE.match(path)
    if not match:
        raise ScraperError(f"Not a PornLUX scene URL: {value!r}")
    return f"{BASE}/video/{match.group('id')}"


def is_performer_url(url: str) -> bool:
    text = _clean(url)
    if not text or not _host_ok(text):
        return False
    path = urllib.parse.urlsplit(text).path or ""
    return bool(PERFORMER_PATH_RE.match(path))


def performer_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Performer URL is empty")
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    absolute = urllib.parse.urljoin(BASE + "/", text)
    if not _host_ok(absolute):
        raise ScraperError(f"Not a PornLUX performer URL: {value!r}")
    path = urllib.parse.urlsplit(absolute).path or ""
    match = PERFORMER_PATH_RE.match(path)
    if not match:
        raise ScraperError(f"Not a PornLUX performer URL: {value!r}")
    slug = urllib.parse.unquote(match.group("slug"))
    return f"{BASE}/pornstar/{urllib.parse.quote(slug)}"


def _scene_title(html_text: str) -> str:
    candidates = []
    for pattern in (
            r'<meta\b[^>]*(?:property|name)=["\'](?:og:title|twitter:title)'
            r'["\'][^>]*\bcontent=["\']([^"\']+)',
            r'<h1\b[^>]*(?:class=["\'][^"\']*\bplayer-header\b[^"\']*["\'])?'
            r'[^>]*>(.*?)</h1>',
            r"<title\b[^>]*>(.*?)</title>"):
        match = re.search(pattern, html_text or "", re.S | re.I)
        if match:
            candidates.append(_clean(re.sub(r"<[^>]+>", " ", match.group(1))))
    for candidate in candidates:
        title = _clean(PAGE_TITLE_SUFFIX_RE.sub("", candidate))
        if title and not IMDB_OR_AGE_RE.match(title):
            return title
    return ""


def _scene_image(html_text: str, video_id: str, base: str) -> str:
    for pattern in (
            r"\bposter\s*:\s*[\"']([^\"']+)",
            r"background-image\s*:\s*url\([\"']?([^\"')]+)",
            r'\bdata-poster\s*=\s*["\']([^"\']+)'):
        match = re.search(pattern, html_text or "", re.I)
        if match:
            value = _clean(_html.unescape(match.group(1)))
            if value and not value.lower().startswith("data:"):
                return urllib.parse.urljoin(base, value)
    return f"{THUMB_BASE}/{urllib.parse.quote(video_id)}.webp"


def _embed_url(html_text: str, base: str) -> Optional[str]:
    container = re.search(
        r'<div\b[^>]*\bid=["\']if_cont["\'][^>]*>(.*?)</div>',
        html_text or "", re.S | re.I)
    scope = container.group(1) if container else html_text
    match = re.search(
        r'<iframe\b[^>]*\bsrc\s*=\s*["\']([^"\']+)["\']',
        scope or "", re.S | re.I)
    if not match:
        return None
    src = _clean(_html.unescape(match.group(1)))
    return urllib.parse.urljoin(base, src) if src else None


def _scene_metadata_blocks(html_text: str) -> Dict[str, Any]:
    performers: List[Dict[str, str]] = []
    tags: List[str] = []
    channels: List[Dict[str, str]] = []
    seen_performers = set()
    seen_tags = set()
    seen_channels = set()
    for block in re.findall(
            r'<div\b[^>]*class=["\'][^"\']*\bvidtags\b[^"\']*["\'][^>]*>'
            r"(.*?)</div>", html_text or "", re.S | re.I):
        for attrs, body in re.findall(
                r"<a\b([^>]*)>(.*?)</a>", block, re.S | re.I):
            href = _attr(attrs, "href")
            if not href:
                continue
            url = urllib.parse.urljoin(BASE + "/", _html.unescape(href))
            path = urllib.parse.urlsplit(url).path or ""
            name = _clean(re.sub(r"<[^>]+>", " ", body))
            if not name:
                seg = path.rstrip("/").rsplit("/", 1)[-1]
                name = urllib.parse.unquote(seg).replace("-", " ")
            if "/pornstar/" in path:
                key = name.casefold()
                if key not in seen_performers:
                    seen_performers.add(key)
                    performers.append({"name": name, "url": url})
            elif "/channel/" in path:
                key = path.casefold()
                if key not in seen_channels:
                    seen_channels.add(key)
                    channels.append({"name": name, "url": url})
            elif "/videos/" in path:
                key = name.casefold()
                if key not in seen_tags:
                    seen_tags.add(key)
                    tags.append(name)
    return {
        "performers": performers,
        "tags": tags,
        "channels": channels,
    }


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    canonical = scene_url_from(url)
    match = VIDEO_PATH_RE.match(urllib.parse.urlsplit(canonical).path or "")
    video_id = match.group("id") if match else ""
    title = _scene_title(html_text)
    if not title:
        raise ScraperError("Video has no title")
    meta = _scene_metadata_blocks(html_text)
    fragment = {
        "title": title,
        "url": canonical,
        "image": _scene_image(html_text, video_id, canonical),
        "performers": meta["performers"],
        "tags": _normalise_tag_list(meta["tags"]),
        "studio": meta["channels"][0] if meta["channels"] else None,
    }
    return _drop_empty(fragment)


def parse_scene_list(
        html_text: str, limit: Optional[int] = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    chunks = re.split(
        r'(?=<div\b[^>]*class=["\'][^"\']*\bthumb\b[^"\']*["\'])',
        html_text or "")
    for chunk in chunks:
        if "/video/" not in chunk:
            continue
        href_match = re.search(r'href=["\'](/video/[A-Za-z0-9]+)["\']', chunk)
        if not href_match:
            continue
        url = urllib.parse.urljoin(BASE, _html.unescape(href_match.group(1)))
        if not is_scene_url(url) or url in seen:
            continue
        title = ""
        title_match = re.search(
            r'<a\b[^>]*class=["\'][^"\']*\bthumb_title\b[^"\']*["\'][^>]*>'
            r"(.*?)</a>", chunk, re.S | re.I)
        if title_match:
            title = _clean(re.sub(r"<[^>]+>", " ", title_match.group(1)))
        if not title:
            img_match = re.search(r"<img\b[^>]*>", chunk, re.I)
            if img_match:
                title = _clean(_attr(img_match.group(0), "alt"))
        if not title:
            continue
        image = ""
        img_match = re.search(r"<img\b[^>]*>", chunk, re.I)
        if img_match:
            for attr_name in ("data-src", "src"):
                value = _attr(img_match.group(0), attr_name)
                if value and not value.lower().startswith("data:"):
                    image = urllib.parse.urljoin(BASE, value)
                    break
        duration_match = re.search(
            r'<div\b[^>]*class=["\'][^"\']*\bthumb_vid_len\b[^"\']*["\'][^>]*>'
            r"(.*?)</div>", chunk, re.S | re.I)
        duration = _parse_duration(
            re.sub(r"<[^>]+>", " ", duration_match.group(1))
            if duration_match else "")
        fragment = _drop_empty({
            "title": title,
            "url": url,
            "image": image,
            "duration": duration,
        })
        seen.add(url)
        scenes.append(fragment)
        if limit and len(scenes) >= limit:
            break
    return scenes


def _date_from_image_url(value: str) -> Optional[str]:
    match = re.search(r"/videos/(\d{4})(\d{2})/(\d{2})/", value or "")
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _enrich_from_embed(scene: Dict[str, Any], embed_url: Optional[str]) -> None:
    """Fill duration/date from a working Pornhub embed when available."""
    if not embed_url:
        return
    parts = urllib.parse.urlsplit(embed_url)
    host = (parts.hostname or "").casefold()
    if not (host == "pornhub.com" or host.endswith(".pornhub.com")
            or host == "pornhub.org" or host.endswith(".pornhub.org")
            or host == "pornhub.net" or host.endswith(".pornhub.net")):
        return
    try:
        embed_html = http_text(embed_url)
    except ScraperError:
        return
    if not re.search(r'"(?:video_duration|video_title)"\s*:', embed_html):
        return
    if not scene.get("duration"):
        match = re.search(r'"video_duration"\s*:\s*"?(\d+)', embed_html)
        if match:
            duration = int(match.group(1))
            if duration:
                scene["duration"] = duration
    if not scene.get("date"):
        match = re.search(
            r'"image_url"\s*:\s*"((?:\\.|[^"\\])*)"', embed_html)
        if match:
            try:
                image_url = json.loads('"' + match.group(1) + '"')
            except ValueError:
                image_url = match.group(1).replace("\\/", "/")
            date = _date_from_image_url(str(image_url))
            if date:
                scene["date"] = date
    if not scene.get("image"):
        match = re.search(
            r'"image_url"\s*:\s*"((?:\\.|[^"\\])*)"', embed_html)
        if match:
            try:
                image_url = json.loads('"' + match.group(1) + '"')
            except ValueError:
                image_url = match.group(1).replace("\\/", "/")
            if image_url:
                scene["image"] = str(image_url)


# ---------------------------------------------------------------------------
# Scene fetching and search
# ---------------------------------------------------------------------------


def fetch_scene(value: Any, enrich: bool = True) -> Dict[str, Any]:
    url = scene_url_from(value)
    markup = http_text(url)
    fragment = parse_scene(markup, url)
    if enrich:
        _enrich_from_embed(fragment, _embed_url(markup, url))
    return fragment


def search_scenes(
        title: str, limit: Optional[int] = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean(title)
    if not query:
        return []
    slug = re.sub(r"\s+", "-", query)
    slug = re.sub(r"[?]+", "", slug)
    url = f"{BASE}/videos/{urllib.parse.quote(slug, safe='-')}"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (400, 404, 410):
            return []
        raise
    return parse_scene_list(markup, limit=limit)


def pick_best_scene(
        scenes: List[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    query = clean_title(title) or _clean(title)
    return _pick_best_title(list(scenes), query, keys=("title",))


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = clean_title(title) or _clean(title)
    if not query:
        return None
    results = search_scenes(query, limit=limit)
    best = pick_best_scene(results, query)
    if not best:
        return None
    url = str(best.get("url") or "")
    if url:
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    return best


def _hydrate_search_results(
        results: List[Dict[str, Any]], title: str,
        limit: int = 2) -> List[Dict[str, Any]]:
    """Attach scene-page metadata to the search results Stash will show."""
    if not results:
        return results
    wanted: List[Dict[str, Any]] = []
    best = pick_best_scene(results, title)
    if best is not None and isinstance(best, dict):
        wanted.append(best)
    if results[0] not in wanted:
        wanted.append(results[0])
    for item in wanted[:limit]:
        url = str(item.get("url") or "")
        if not url:
            continue
        try:
            detail = fetch_scene(url, enrich=False)
        except ScraperError:
            continue
        item.update(detail)
    return results


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def _performer_name(html_text: str, url: str) -> str:
    h1_match = re.search(
        r"<h1\b[^>]*>(.*?)</h1>", html_text or "", re.S | re.I)
    if h1_match:
        name = _clean(re.sub(r"<[^>]+>", " ", h1_match.group(1)))
        name = re.sub(
            r"\s+(?:Sex\s+Videos|Porn\s+Videos|Porn)\s*$", "", name,
            flags=re.I).strip()
        if name:
            return name
    desc = _clean(re.search(
        r'<meta\b[^>]*(?:name|property)=["\']description["\'][^>]*'
        r'content=["\']([^"\']+)', html_text or "", re.I).group(1)) \
        if re.search(
            r'<meta\b[^>]*(?:name|property)=["\']description["\'][^>]*'
            r'content=["\']([^"\']+)', html_text or "", re.I) else ""
    match = re.search(r"\bwith pornstar\s+(.+?)(?:\s+[\u2764\s]|$)", desc, re.I)
    if match:
        return _clean(match.group(1))
    title_match = re.search(
        r"<title\b[^>]*>(.*?)</title>", html_text or "", re.S | re.I)
    if title_match:
        title = _clean(re.sub(r"<[^>]+>", " ", title_match.group(1)))
        match = re.match(r"^(.+?)'s (?:Porn\s+)?Videos?\b", title, re.I)
        if match:
            return _clean(match.group(1))
    raise ScraperError("Performer has no name")


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    canonical = performer_url_from(url)
    name = _performer_name(html_text, canonical)
    return _drop_empty({"name": name, "url": canonical})


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = _clean(name)
    if not cleaned:
        return []
    try:
        payload = http_json(
            f"{BASE}/ajax/page_search/pm", data={"text": cleaned})
    except ScraperError as exc:
        if exc.status in (400, 404, 410):
            return []
        raise
    if not isinstance(payload, dict):
        return []
    performers: List[Dict[str, Any]] = []
    seen = set()
    for item in payload.get("items") or []:
        if not isinstance(item, dict):
            continue
        item_url = _clean(item.get("url"))
        item_name = _clean(item.get("name"))
        if not item_url or not item_name:
            continue
        absolute = urllib.parse.urljoin(BASE + "/", item_url)
        if not is_performer_url(absolute):
            continue
        canonical = performer_url_from(absolute)
        if canonical in seen:
            continue
        seen.add(canonical)
        performers.append({"name": item_name, "url": canonical})
        if limit and len(performers) >= limit:
            break
    return performers


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean(name)
    if not cleaned:
        return None
    matches = search_performers(cleaned, limit=20)
    if not matches:
        return None
    best = _pick_best_title(list(matches), cleaned, keys=("name",))
    if not best:
        return None
    url = str(best.get("url") or "")
    if url:
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Stash wiring
# ---------------------------------------------------------------------------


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
    cleaned: List[str] = []
    for item in urls:
        text = _clean(item)
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_scene_url(url):
            return fetch_scene(url)
    title = _clean(payload.get("title") or payload.get("name"))
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_performer_url(url):
            return fetch_performer(url)
    name = _clean(payload.get("name") or payload.get("title"))
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        name = _clean(payload.get("name") or payload.get("title"))
        name = clean_title(name) or name
        return _hydrate_search_results(
            search_scenes(name, limit=20), name)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(
            _clean(payload.get("name") or payload.get("title")), limit=20)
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
    query = clean_title(args.title) or args.title
    results = search_scenes(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best_scene(results, query)
    print(json.dumps([
        {**scene, "best_match": scene is best} for scene in results
    ], indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    if is_performer_url(args.target):
        result = fetch_performer(args.target)
    else:
        result = performer_for_name(args.target)
        if not result:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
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
            result[key] = _coerce_stash_field(key, _stash_result(item))
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape PornLUX metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: PORNLUX_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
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
    except (BrokenPipeError, KeyboardInterrupt):
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

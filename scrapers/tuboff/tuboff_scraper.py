#!/usr/bin/env python3
"""Scrape scene and performer metadata from tuboff.com.

Tuboff is a server-rendered tube.  Scene pages live at ``/<id>/`` and expose
schema.org ``VideoObject`` metadata plus visible Cast, Tags, Added and Video
Length rows.  Performer pages live at ``/pornstars/<slug>/`` and title the
performer in their main block.  Search results are rendered as
``thumbnail-content`` cards on ``/search/?q=<query>``.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``), which reads one
  JSON fragment from stdin and writes one JSON fragment (or array of fragments)
  to stdout.

Proxy support follows the environment Stash runs in: ``TUBOFF_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  ``NO_PROXY`` is honoured for
environment proxies.
"""

from __future__ import annotations

import argparse
import collections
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
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.tuboff.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "TUBOFF_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(r"^/(?P<id>\d+)/?$")
PERFORMER_PATH_RE = re.compile(
    r"^/pornstars/(?P<slug>[a-z0-9][a-z0-9-]*)/?$", re.I)
SEARCH_PATH = "/search/"
CARD_HREF_RE = re.compile(r"^/(\d+)/?$")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\[\(\{]*\s*(?:www\s*[.\-]?\s*)?tuboff(?:\s*[.\-]?\s*com)?"
    r"\s*[\]\)\}]*\s*")
MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


class ScraperError(RuntimeError):
    """Raised when the page cannot be read or returns unexpected data."""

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
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "TUBOFF_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    })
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
    except urllib.error.HTTPError as exc:
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set TUBOFF_PROXY, "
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
# Small parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _strip_tags(value: Any) -> str:
    return _clean_text(re.sub(r"<[^>]+>", " ", str(value or "")))


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _absolute(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    return urllib.parse.urljoin(base, text)


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    return fallback


def _meta(html_text: str, *names: str) -> Optional[str]:
    wanted = {name.casefold() for name in names}
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I):
        key = _attr(tag, "property") or _attr(tag, "name") or ""
        if key.casefold() in wanted:
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _json_ld(html_text: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", html_text or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (TypeError, ValueError):
            continue
        if isinstance(data, list):
            objects.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            objects.append(data)
    return objects


def _video_object(html_text: str) -> Dict[str, Any]:
    for item in _json_ld(html_text):
        kind = item.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if any(str(value or "").casefold() == "videoobject"
               for value in kinds):
            return item
    return {}


def _anchors(fragment: str) -> List[Tuple[str, str, str]]:
    anchors: List[Tuple[str, str, str]] = []
    for match in re.finditer(
            r"<a\b([^>]*)>(.*?)</a>", fragment or "", re.S | re.I):
        opening = "<a " + match.group(1) + ">"
        href = _attr(opening, "href")
        if not href:
            continue
        title = _clean_text(_attr(opening, "title"))
        text = _strip_tags(match.group(2))
        anchors.append((href, title or text, text))
    return anchors


def _labeled_list(html_text: str, label: str) -> str:
    pattern = re.compile(
        r"<ul\b[^>]*>(.*?)</ul>", re.S | re.I)
    label_re = re.compile(
        r"<span[^>]*>\s*" + re.escape(label) + r"\s*:?\s*</span>",
        re.I)
    for match in pattern.finditer(html_text or ""):
        if label_re.search(match.group(1)):
            return match.group(1)
    return ""


def _entries_for(
        html_text: str, label: str, path_re: re.Pattern) -> List[Dict[str, str]]:
    block = _labeled_list(html_text, label)
    entries: List[Dict[str, str]] = []
    seen = set()
    for href, title, text in _anchors(block):
        match = path_re.match(urllib.parse.urlsplit(
            urllib.parse.urljoin(BASE + "/", href)).path)
        if not match:
            continue
        name = _clean_text(title or text)
        url = urllib.parse.urljoin(BASE + "/", href)
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        entries.append({"name": name, "url": url})
    return entries


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    iso = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if not iso:
        iso = re.search(r"(\d{4})/(\d{1,2})/(\d{1,2})", text)
    if iso:
        year, month, day = (int(part) for part in iso.groups())
        if 1970 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= 31:
            return f"{year:04d}-{month:02d}-{day:02d}"
    match = re.search(
        r"(\d{1,2})\s+([A-Za-z]{3,})\s+(\d{4})", text)
    if match:
        day = int(match.group(1))
        month = MONTHS.get(match.group(2)[:3].casefold())
        year = int(match.group(3))
        if month and 1 <= day <= 31 and 1970 <= year <= 2100:
            return f"{year:04d}-{month:02d}-{day:02d}"
    return None


def _parse_duration(value: Any) -> Optional[int]:
    if isinstance(value, (int, float)):
        seconds = int(value)
        return seconds if seconds > 0 else None
    text = _clean_text(value)
    if not text:
        return None
    iso = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        text, re.I)
    if iso:
        days, hours, minutes, seconds = iso.groups()
        total = (int(days or 0) * 86400 + int(hours or 0) * 3600
                 + int(minutes or 0) * 60 + int(float(seconds or 0)))
        return total if total > 0 else None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        seconds = int(float(text))
        return seconds if seconds > 0 else None
    clock = re.search(r"\b(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\b", text)
    if clock:
        hours, minutes, seconds = clock.groups()
        total = int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)
        return total if total > 0 else None
    return None


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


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


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _clean_text(value).casefold()).strip("-")


# ---------------------------------------------------------------------------
# URL handling
# ---------------------------------------------------------------------------


def is_scene_url(value: Any) -> bool:
    parts = urllib.parse.urlsplit(str(value or "").strip())
    host = (parts.hostname or "").casefold()
    return (
        host in ("tuboff.com", "www.tuboff.com")
        and bool(SCENE_PATH_RE.match(parts.path))
    )


def is_performer_url(value: Any) -> bool:
    parts = urllib.parse.urlsplit(str(value or "").strip())
    host = (parts.hostname or "").casefold()
    if host not in ("tuboff.com", "www.tuboff.com"):
        return False
    match = PERFORMER_PATH_RE.match(parts.path)
    if not match:
        return False
    return not re.fullmatch(r"page\d+", match.group("slug"), re.I)


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("/"):
        text = BASE + text
    if text.startswith(("http://", "https://")):
        if not is_performer_url(text):
            raise ScraperError(f"Not a Tuboff performer URL: {value!r}")
        slug = PERFORMER_PATH_RE.match(
            urllib.parse.urlsplit(text).path).group("slug")
        return f"{BASE}/pornstars/{slug}/"
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a Tuboff performer in {value!r}")
    return f"{BASE}/pornstars/{slug}/"


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a Tuboff video page into a Stash scene fragment."""
    canonical = _canonical(html_text, url)
    video = _video_object(html_text)

    title = _strip_tags(_match(
        html_text,
        r'<div\b[^>]*class="[^"]*\bplayer-title\b[^"]*"[^>]*>'
        r'.*?<h1\b[^>]*>(.*?)</h1>') or "")
    if not title:
        title = _clean_text(_meta(html_text, "og:title"))
    if not title:
        title = _clean_text(video.get("name"))
    if not title:
        raw = _strip_tags(_match(
            html_text, r"<title\b[^>]*>(.*?)</title>") or "")
        title = re.sub(r"\s*-\s*Tuboff\.com\s*$", "", raw, flags=re.I).strip()
    if not title:
        raise ScraperError("Scene page has no title")

    image = _meta(html_text, "og:image")
    if not image:
        thumbs = video.get("thumbnailUrl")
        if isinstance(thumbs, list) and thumbs:
            image = _clean_text(thumbs[0])
        elif isinstance(thumbs, str):
            image = _clean_text(thumbs)
    image = _absolute(image, canonical)

    details = _strip_tags(_match(
        html_text,
        r'<div\b[^>]*class="player-info"[^>]*>.*?'
        r"<h3\b[^>]*>(.*?)</h3>") or "")
    if not details:
        details = _clean_text(video.get("description"))

    date = None
    added = _labeled_list(html_text, "Added")
    if added:
        date = _parse_date(_strip_tags(added))
    if not date:
        date = _parse_date(video.get("uploadDate"))

    duration = None
    length = _labeled_list(html_text, "Video Length")
    if length:
        duration = _parse_duration(_strip_tags(length))
    if not duration:
        duration = _parse_duration(_meta(html_text, "og:duration"))
    if not duration:
        duration = _parse_duration(video.get("duration"))

    performers = _entries_for(
        html_text, "Cast", re.compile(r"^/pornstars/[^/]+/?$", re.I))
    tags = _entries_for(
        html_text, "Tags", re.compile(r"^/tags/[^/]+/?$", re.I))

    studio = None
    pagination = _match(
        html_text, r'(<div\b[^>]*class="[^"]*\bpagination\b[^"]*'
        r'\bvideo\b[^"]*"[^>]*>.*?</div>)')
    if pagination:
        for href, name, _text in _anchors(pagination):
            if re.match(r"^/channels/[^/]+/?$", href, re.I) and name:
                studio = {
                    "name": name,
                    "url": urllib.parse.urljoin(BASE + "/", href),
                }
                break

    fragment = {
        "title": title,
        "url": canonical,
        "date": date,
        "image": image,
        "duration": duration,
        "details": details,
        "studio": studio,
        "performers": performers,
        "tags": _normalise_tag_list(tags),
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(html_text: str, url: str = BASE + "/",
                     limit: int = 20) -> List[Dict[str, Any]]:
    """Parse scene cards from a search or listing page."""
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for match in re.finditer(
            r"<a\b([^>]*class=\"[^\"]*\bthumbnail-content\b[^\"]*\"[^>]*)>"
            r"(.*?)</a>", html_text or "", re.S | re.I):
        opening = "<a " + match.group(1) + ">"
        href = _attr(opening, "href") or ""
        if not CARD_HREF_RE.match(href):
            continue
        card_url = urllib.parse.urljoin(BASE + "/", href)
        if card_url in seen:
            continue
        inner = match.group(2)
        title = _clean_text(_attr(opening, "title"))
        if not title:
            img_tag = _match(inner, r"(<img\b[^>]*>)") or ""
            title = _clean_text(_attr(img_tag, "alt"))
        if not title:
            continue
        image = None
        img_tag = _match(inner, r"(<img\b[^>]*>)") or ""
        if img_tag:
            image = (_attr(img_tag, "data-original")
                     or _attr(img_tag, "data-src")
                     or _attr(img_tag, "src"))
            if image and ("/images/314x177.png" in image
                          or "/images/209x283.png" in image
                          or image.startswith("data:")):
                image = None
        seen.add(card_url)
        scenes.append({
            key: value for key, value in {
                "title": title,
                "url": card_url,
                "image": _absolute(image, BASE + "/") if image else None,
            }.items() if value not in (None, "", [], {})
        })
        if limit and len(scenes) >= limit:
            break
    return scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(text):
        raise ScraperError(f"Not a Tuboff scene URL: {value!r}")
    return parse_scene(http_text(text), text)


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}{SEARCH_PATH}?q={urllib.parse.quote_plus(query)}"
    try:
        html_text = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    return parse_scene_list(html_text, url, limit=limit)


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    candidates = [item for item in items if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = _normalise_title(title)
    if not wanted:
        return candidates[0]
    for item in candidates:
        if _normalise_title(item.get("title", "")) == wanted:
            return item
    best = None
    best_score = 0.0
    for item in candidates:
        candidate = _normalise_title(item.get("title", ""))
        if not candidate:
            continue
        score = SequenceMatcher(None, wanted, candidate).ratio()
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            score = max(score, 0.85)
        if score > best_score:
            best = item
            best_score = score
    return best if best_score >= 0.55 else None


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return None
    best = pick_best(search_scenes(query, limit=limit), query)
    if not best:
        return None
    url = best.get("url")
    if url:
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a Tuboff pornstar page into a Stash performer fragment."""
    canonical = _canonical(html_text, url)
    name = _strip_tags(_match(
        html_text,
        r'<div\b[^>]*class="[^"]*\bmodel\b[^"]*"[^>]*>.*?'
        r"<h1\b[^>]*>(.*?)</h1>") or "")
    if not name:
        name = _strip_tags(_match(
            html_text, r"<h1\b[^>]*>(.*?)</h1>") or "")
    if not name:
        raise ScraperError("Performer page has no name")

    image = None
    model_tag = _match(
        html_text, r'(<div\b[^>]*class="[^"]*\bmodel\b[^"]*"[^>]*>.*?</div>)')
    if model_tag:
        img_tag = _match(model_tag, r"(<img\b[^>]*>)") or ""
        image = (_attr(img_tag, "data-original") or _attr(img_tag, "src"))
        if image and (image.startswith("data:") or "314x177" in image):
            image = None
    fragment = {
        "name": name,
        "url": canonical,
        "image": _absolute(image, canonical) if image else None,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if not is_performer_url(text):
        text = performer_url_from(text)
    return parse_performer(http_text(text), text)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    name = _clean_text(name)
    if not name:
        return []
    try:
        url = performer_url_from(name)
    except ScraperError:
        return []
    try:
        performer = fetch_performer(url)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    return [performer][:max(1, limit)]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    results = search_performers(name, limit=20)
    if not results:
        return None
    wanted = _normalise_title(name)
    for performer in results:
        if _normalise_title(performer.get("name", "")) == wanted:
            return performer
    return results[0]


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and is_scene_url(url):
        return fetch_scene(url)
    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and is_performer_url(url):
        return fetch_performer(url)
    name = str(payload.get("name") or "")
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or ""), limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""), limit=20)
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
        description="Scrape tuboff.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: TUBOFF_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser("performers", help="Find a performer by name")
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
            except Exception as exc:  # keep Stash batches alive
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


if __name__ == "__main__":
    sys.exit(main())

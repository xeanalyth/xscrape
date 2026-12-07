#!/usr/bin/env python3
"""Scrape scene and performer metadata from porn300.com.

Porn300 is server-rendered and marks the scene up with schema.org microdata:
title, description, duration, upload date, thumbnail and keywords are all on
the watch page.  Performer listing pages carry a photo and one-line biography.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``PORN300_PROXY`` (or ``--proxy``) overrides, then
the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or
lower case).  SOCKS proxies are supported through ``curl``.
"""

from __future__ import annotations

import argparse
import datetime as _dt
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

BASE = "https://www.porn300.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PORN300_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(r"/video/([^/?#]+)/?(?:embed/?)?$", re.IGNORECASE)
PERFORMER_PATH_RE = re.compile(r"/pornstar/([^/?#]+)")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:porn\s*300\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


def _normalize_proxy(value):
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
            return _normalize_proxy(value.strip())

    return None


def _headers() -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl",
        "-fsSL",
        "--compressed",
        "--max-time",
        str(TIMEOUT),
        "--proxy",
        proxy,
        "-A",
        USER_AGENT,
        "-H",
        "Accept: text/html,application/xhtml+xml",
        "-H",
        "Accept-Language: en-US,en;q=0.9",
        "-H",
        f"Referer: {BASE}/",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "PORN300_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}"
        )
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers())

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
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set PORN300_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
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
    """GET *url* and return the decoded body, using the configured proxy."""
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
                "proxy environment variables"
            )
        return _urllib_text(url, proxy)

    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    return " ".join(text.split())


def _match(html_text: str, pattern: str, flags: int = re.S) -> Optional[str]:
    match = re.search(pattern, html_text, flags)
    return match.group(1) if match else None


def _tag_attr(tag: str, name: str) -> Optional[str]:
    """Read one HTML attribute, respecting the attribute's own quote style."""
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.I | re.S)
    return html.unescape(match.group(2)).strip() if match else None


def _meta(markup: str, name: str) -> Optional[str]:
    for match in re.finditer(r"<meta\b[^>]*>", markup, re.I):
        tag = match.group(0)
        if name not in (_tag_attr(tag, "name"), _tag_attr(tag, "property")):
            continue
        content = _tag_attr(tag, "content")
        if content:
            return content
    return None


def _link_prop(markup: str, prop: str, attr: str) -> Optional[str]:
    for match in re.finditer(r"<link\b[^>]*>", markup, re.I):
        tag = match.group(0)
        if _tag_attr(tag, "itemprop") != prop:
            continue
        value = _tag_attr(tag, attr)
        if value:
            return value
    return None


def _meta_prop(markup: str, prop: str, attr: str = "content") -> Optional[str]:
    for match in re.finditer(r"<meta\b[^>]*>", markup, re.I):
        tag = match.group(0)
        if _tag_attr(tag, "itemprop") != prop:
            continue
        value = _tag_attr(tag, attr)
        if value:
            return value
    return None


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _srcset_url(value: Any) -> Optional[str]:
    """Return the largest candidate URL from a ``srcset`` attribute."""
    best_url = None
    best_score = -1.0
    for candidate in str(value or "").split(","):
        parts = candidate.strip().split()
        if not parts:
            continue
        url = parts[0]
        if url.startswith("data:"):
            continue
        score = 1.0
        for descriptor in parts[1:]:
            if descriptor.endswith("w") and descriptor[:-1].isdigit():
                score = float(descriptor[:-1])
            elif descriptor.endswith("x"):
                try:
                    score = float(descriptor[:-1]) * 1000
                except ValueError:
                    continue
        if score > best_score:
            best_url, best_score = url, score
    return best_url


def _img_url(tag: str, base: str = BASE + "/") -> Optional[str]:
    """Read an image URL from a tag, following the site's lazy-load attrs."""
    for attr in ("data-src", "data-original", "data-lazy-src", "src"):
        value = _tag_attr(tag, attr)
        if value and not value.startswith("data:"):
            return _absolute_url(value, base)
    return _absolute_url(_srcset_url(_tag_attr(tag, "srcset")), base)


def _first_image(markup: str, base: str = BASE + "/") -> Optional[str]:
    """Return the first usable ``<img>`` URL in a fragment of markup."""
    for match in re.finditer(r"<img\b[^>]*>", markup, re.I):
        image = _img_url(match.group(0), base)
        if image:
            return image
    return None


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.casefold() in ("today", "yesterday", "n/a"):
        return None
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d %b %Y", "%d %B %Y",
                "%b %d, %Y", "%B %d, %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None

    iso = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        text,
        re.I,
    )
    if iso and any(iso.groups()):
        days, hours, minutes, seconds = iso.groups()
        return (
            int(days or 0) * 86400
            + int(hours or 0) * 3600
            + int(minutes or 0) * 60
            + int(float(seconds or 0))
        )

    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total

    match = re.fullmatch(r"(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?", text)
    if match and any(match.groups()):
        hours, minutes, seconds = (int(part or 0) for part in match.groups())
        return hours * 3600 + minutes * 60 + seconds
    return None


def _anchors(markup: str, href_pattern: str) -> List[Dict[str, str]]:
    entries = []
    for match in re.finditer(r"<a\b[^>]*>.*?</a>", markup, re.S | re.I):
        tag = match.group(0)
        href = re.search(r'\bhref=["\']([^"\']+)["\']', tag, re.I)
        if not href or not re.search(href_pattern, html.unescape(href.group(1)), re.I):
            continue
        entries.append({
            "href": html.unescape(href.group(1)),
            "text": _clean_text(tag),
            "tag": tag,
        })
    return entries


def _dedupe_names(names: Iterable[str]) -> List[Dict[str, str]]:
    seen = set()
    result = []
    for name in names:
        cleaned = name.strip()
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            result.append({"name": cleaned})
    return result


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


def canonical_url(markup: str, fallback: Optional[str] = None) -> Optional[str]:
    for match in re.finditer(r"<link\b[^>]*>", markup, re.I):
        tag = match.group(0)
        if not re.search(r'rel=["\']canonical["\']', tag, re.I):
            continue
        href = re.search(r'href=["\']([^"\']+)', tag, re.I)
        if href:
            return html.unescape(href.group(1))
    return fallback


def clean_title(value: str) -> str:
    """Strip the Porn300 suffix and downloader file noise from a title."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(r"\s*[-\u2013|]\s*Porn300(?:\.com)?\s*$", "", text, flags=re.I)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def video_slug_from(value: Any) -> str:
    text = str(value).strip()
    if "/" not in text and not re.match(r"(?i)^https?:", text):
        slug = text.strip("/")
        if slug:
            return slug
        raise ScraperError(f"Could not find a Porn300 video in {value!r}")

    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host and not (host == "porn300.com" or host.endswith(".porn300.com")):
        raise ScraperError(f"Not a porn300.com URL: {value!r}")
    match = VIDEO_PATH_RE.search(parsed.path)
    if match:
        return match.group(1)
    raise ScraperError(f"Could not find a Porn300 video in {value!r}")


def scene_url_from(value: Any) -> str:
    return f"{BASE}/video/{video_slug_from(value)}/"


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    """Convert a Porn300 watch page into a Stash scene fragment."""
    title = _match(
        markup,
        r'<h[12]\b[^>]+itemprop=["\']name["\'][^>]*>(.*?)</h[12]>',
    )
    title = clean_title(title)
    if not title:
        title = clean_title(_meta(markup, "og:title") or "")
    if not title:
        title = clean_title(_match(markup, r"<title>(.*?)</title>") or "")
    if not title:
        raise ScraperError("Video has no title")

    details = _meta(markup, "og:description") or _meta(markup, "description")
    if details and normalize_title(details) == normalize_title(title):
        details = None

    date = _parse_date(_match(
        markup,
        r'<time\b[^>]+itemprop=["\']uploadDate["\'][^>]*'
        r'datetime=["\']([^"\']+)["\']',
    ))
    if not date:
        date = _parse_date(_match(
            markup,
            r'<time\b[^>]+itemprop=["\']uploadDate["\'][^>]*>(.*?)</time>',
        ))

    duration = _parse_duration(_match(
        markup,
        r'<time\b[^>]+itemprop=["\']duration["\'][^>]*'
        r'datetime=["\']([^"\']+)["\']',
    ))
    if duration is None:
        duration = _parse_duration(_match(
            markup,
            r'<time\b[^>]+itemprop=["\']duration["\'][^>]*>.*?'
            r'<strong>\s*([^<]+)\s*</strong>',
        ))

    image = _link_prop(markup, "thumbnailUrl", "href")
    if not image:
        image = _meta_prop(markup, "thumbnailUrl")
    if not image:
        image = _meta(markup, "og:image")
    if not image:
        image = _match(
            markup, r'<video\b[^>]*\bposter=["\']([^"\']+)["\']')
    if not image:
        image = _first_image(markup)
    image = _absolute_url(image) if image else None

    studio = None
    channel = re.search(
        r'<a\b[^>]+href=["\']/channel/([^"\']+)/["\'][^>]*>(.*?)</a>',
        markup,
        re.S | re.I,
    )
    if channel:
        name = _clean_text(channel.group(2))
        if name:
            studio = {
                "name": name,
                "url": f"{BASE}/channel/{html.unescape(channel.group(1))}/",
            }

    tags = [
        entry["text"]
        for entry in _anchors(markup, r"^/tag/")
        if entry["text"]
    ]

    fragment: Dict[str, Any] = {
        "title": title,
        "url": canonical_url(markup, url),
        "date": date,
        "image": image,
        "details": details,
        "duration": duration,
        "studio": studio,
        "tags": _dedupe_names(tags),
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    return parse_scene(http_text(url), url)


def parse_scene_list(markup: str) -> List[Dict[str, Any]]:
    """Parse video result items from a search page."""
    scenes = []
    for match in re.finditer(
        r'<a\b[^>]+href=["\'](/video/[^"\']+)["\'][^>]*>'
        r'(.*?)</a>',
        markup,
        re.S | re.I,
    ):
        block = match.group(2)
        if not re.search(r"\bgrid__item__title\b|\bduration-video\b", block, re.I):
            continue

        title = _match(block, r'<h3\b[^>]*>(.*?)</h3>') or _match(
            block, r'<img\b[^>]*\balt=["\']([^"\']+)["\']')
        title = clean_title(title)
        if not title:
            continue

        image = _first_image(block)

        duration = _parse_duration(_match(
            block, r'<span\b[^>]*\bduration-video\b[^>]*>\s*([^<]+)'
        ))

        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url(match.group(1)),
            "image": image,
            "duration": duration,
        }))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    url = f"{BASE}/search/?q={urllib.parse.quote_plus(title)}"
    scenes = parse_scene_list(http_text(url))
    return scenes[:limit] if limit else scenes


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    candidates = [scene for scene in scenes if isinstance(scene, dict)]
    if not candidates:
        return None

    wanted = normalize_title(title)
    if not wanted:
        return candidates[0]

    for scene in candidates:
        if normalize_title(str(scene.get("title") or "")) == wanted:
            return scene

    for scene in candidates:
        candidate = normalize_title(str(scene.get("title") or ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return scene

    return candidates[0]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None

    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
    if not best:
        return None

    if best.get("url"):
        try:
            return fetch_scene(best["url"])
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def performer_url_from(value: Any) -> str:
    text = str(value).strip()
    match = PERFORMER_PATH_RE.search(text)
    if match:
        if text.startswith("http"):
            host = (urllib.parse.urlsplit(text).hostname or "").casefold()
            if host == "porn300.com" or host.endswith(".porn300.com"):
                return f"{BASE}/pornstar/{match.group(1)}/"
            raise ScraperError(f"Not a Porn300 performer URL: {value!r}")
        return f"{BASE}/pornstar/{match.group(1)}/"

    slug = text.strip("/")
    if slug:
        return f"{BASE}/pornstar/{slug}/"
    raise ScraperError(f"Could not find a Porn300 performer in {value!r}")


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    """Convert a Porn300 /pornstar/ page into a performer fragment."""
    name = _match(
        markup,
        r'<h2\b[^>]+section-header__title--pornstar[^>]*>.*?'
        r'<a\b[^>]*>(.*?)</a>',
    )
    name = _clean_text(name)
    if not name:
        name = _clean_text(_meta(markup, "name"))
        name = re.sub(r"(?i)\s+porn videos\s*-\s*porn300\.com\s*$", "", name)
    if not name:
        raise ScraperError("Performer has no name")

    image = _link_prop(markup, "image", "href")
    if not image:
        image = _meta_prop(markup, "image")
    if not image:
        image = _meta(markup, "og:image")
    if not image:
        image = _first_image(markup)
    details = _meta(markup, "description")

    fragment: Dict[str, Any] = {
        "name": name,
        "url": canonical_url(markup, url),
        "image": _absolute_url(image) if image else None,
        "details": details,
    }
    return _without_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def parse_performer_index(markup: str) -> List[Dict[str, str]]:
    """Parse one /pornstars/ grid page into name/url pairs."""
    entries = []
    seen = set()
    for match in re.finditer(
        r'<a\b[^>]+itemprop=["\']url["\'][^>]+href=["\']'
        r'(/pornstar/[^"\']+)["\'][^>]*>(.*?)</a>',
        markup,
        re.S | re.I,
    ):
        block = match.group(2)
        name = _match(block, r'<h3\b[^>]*itemprop=["\']name["\'][^>]*>(.*?)</h3>')
        if not name:
            name = _match(block, r'<img\b[^>]*\balt=["\']([^"\']+)["\']')
        name = _clean_text(name)
        url = _absolute_url(match.group(1))
        if not name or not url or url in seen:
            continue
        seen.add(url)
        image = _link_prop(block, "image", "href") or _first_image(block)
        entry = {"name": name, "url": url}
        if image:
            entry["image"] = _absolute_url(image)
        entries.append(entry)
    return entries


def performer_index(letter: str, max_pages: int = 5) -> List[Dict[str, str]]:
    """Return the /pornstars/ index for one letter, across a few pages."""
    letter = (letter or "a").casefold()
    if not re.fullmatch(r"[a-z]", letter):
        letter = "a"

    entries: List[Dict[str, str]] = []
    seen = set()
    for page in range(1, max_pages + 1):
        suffix = f"&page={page}" if page > 1 else ""
        markup = http_text(f"{BASE}/pornstars/?character={letter}{suffix}")
        page_entries = parse_performer_index(markup)
        new_entries = [entry for entry in page_entries if entry["url"] not in seen]
        if not new_entries:
            break
        for entry in new_entries:
            seen.add(entry["url"])
            entries.append(entry)
        if not re.search(
                rf'[?&]page={page + 1}(?:&amp;|&)', markup, re.I):
            break
    return entries


def normalize_name(value: str) -> str:
    return " ".join(TITLE_NOISE_RE.sub(" ", (value or "").casefold()).split())


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    wanted = normalize_name(name)
    if not wanted:
        return []

    letter = next((char for char in wanted if char.isalpha()), "a")
    matches = []
    for entry in performer_index(letter):
        normalized = normalize_name(entry["name"])
        if wanted == normalized:
            rank = 0
        elif normalized.startswith(wanted):
            rank = 1
        elif wanted in normalized:
            rank = 2
        elif normalized in wanted:
            rank = 3
        else:
            continue
        matches.append((rank, entry["name"].casefold(), entry))

    matches.sort(key=lambda item: (item[0], item[1]))
    if matches:
        return [entry for _, _, entry in matches[:limit]]

    # Names beyond the first few index pages can still have a canonical
    # /pornstar/<slug>/ page.  Keep it only when it resolves and matches.
    slug = re.sub(r"[^a-z0-9]+", "-", wanted).strip("-")
    if not slug:
        return []
    try:
        performer = fetch_performer(slug)
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    normalized = normalize_name(str(performer.get("name") or ""))
    if normalized and (normalized == wanted or wanted in normalized):
        return [{
            "name": str(performer["name"]),
            "url": str(performer.get("url") or f"{BASE}/pornstar/{slug}/"),
        }]
    return []


def pick_best_performer(
        performers: Iterable[Dict[str, Any]], name: str
) -> Optional[Dict[str, Any]]:
    candidates = [item for item in performers if isinstance(item, dict)]
    if not candidates:
        return None

    wanted = normalize_name(name)
    for performer in candidates:
        if normalize_name(str(performer.get("name") or "")) == wanted:
            return performer
    return candidates[0]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = (name or "").strip()
    if not cleaned:
        return None

    entries = search_performers(cleaned)
    for entry in entries[:5]:
        try:
            performer = fetch_performer(entry["url"])
        except ScraperError as exc:
            if exc.status == 404:
                continue
            raise
        if normalize_name(performer.get("name", "")) == normalize_name(cleaned):
            return performer

    if entries:
        try:
            return fetch_performer(entries[0]["url"])
        except ScraperError as exc:
            if exc.status != 404:
                raise

    slug = re.sub(r"[^a-z0-9]+", "-", cleaned.casefold()).strip("-")
    if not slug:
        return None
    try:
        return fetch_performer(slug)
    except ScraperError as exc:
        if exc.status == 404:
            return None
        raise


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and VIDEO_PATH_RE.search(urllib.parse.urlsplit(str(url)).path):
        return fetch_scene(url)

    title = payload.get("title") or ""
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))

    fragment = scene_for_title(str(title))
    return fragment or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        name = clean_title(name) or name
        return search_scenes(name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        name = str(payload.get("name") or "")
        return search_performers(name, limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if url and PERFORMER_PATH_RE.search(str(url)):
            return fetch_performer(url)

        name = str(payload.get("name") or "")
        performer = performer_for_name(name)
        return performer or {}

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
    rows = [
        {
            "title": scene.get("title"),
            "url": scene.get("url"),
            "image": scene.get("image"),
            "duration": scene.get("duration"),
            "best_match": scene is best,
        }
        for scene in results
    ]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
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
        description="Scrape porn300.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: PORN300_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL or slug")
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

    batch = sub.add_parser("batch", help="Scrape many scene URLs/ids into JSONL")
    batch.add_argument("input", help="Text file with one URL/id per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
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
            except Exception as exc:  # keep Stash batches alive on scraper failures
                print(f"error: {exc}", file=sys.stderr)
                result = [] if search_action else {}
            if result is None:
                result = [] if search_action else {}
            print(json.dumps(result, ensure_ascii=False))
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

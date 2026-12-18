#!/usr/bin/env python3
"""Scrape scene and performer metadata from megatube.xxx.

MegaTube is a KVS site with a custom theme.  Scene pages are server-rendered
HTML and expose metadata through Open Graph tags, the ``#mt-video`` player
attributes and the "About" block.  Video cards appear on search and listing
pages, and performer pages live at ``/<slug>.pornstar``.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``), which reads one
  JSON fragment from stdin and writes one JSON fragment (or array of fragments)
  to stdout.

Proxy support follows the environment Stash runs in: ``MEGATUBE_PROXY`` (or
``--proxy``) overrides, then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or lower case).
``NO_PROXY`` is honoured for environment proxies.
"""

from __future__ import annotations

import argparse
import datetime as _dt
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
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.megatube.xxx"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "MEGATUBE_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_URL_RE = re.compile(
    r"^https?://(?:www\.)?megatube\.xxx/videos/(?P<id>\d+)"
    r"(?:/[^/?#]*)?/?(?:[?#].*)?$",
    re.I,
)
PERFORMER_URL_RE = re.compile(
    r"^https?://(?:www\.)?megatube\.xxx/(?P<slug>[^/?#]+)\.pornstar/?$",
    re.I,
)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?"
    r"(?:megatube(?:[.\-]\s*(?:xxx|com))?"
    r"|porn\s+tube|sex\s+videos|xxx\s+videos?)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)


class ScraperError(RuntimeError):
    """Raised when the page cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


def _normalize_proxy(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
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


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl",
        "-sSL",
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
        "-w",
        "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured") from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")

    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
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
            f"Request failed for {url}: {exc.reason}. Set MEGATUBE_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    return body.decode(charset, "replace")


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit:
        host = urllib.parse.urlsplit(url).hostname
        if host and urllib.request.proxy_bypass(host):
            proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith(("socks", "socks4", "socks5")):
            raise ScraperError("curl is required for SOCKS proxies")
    return _urllib_text(url, proxy)


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _strip_tags(value: Any) -> str:
    return _clean_text(re.sub(r"<[^>]+>", " ", str(value or "")))


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "",
        re.S | re.I)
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


def _meta_content(html_text: str, *names: str) -> Optional[str]:
    wanted = {name.casefold() for name in names}
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I):
        key = _attr(tag, "property") or _attr(tag, "name") or ""
        if key.casefold() in wanted:
            content = _attr(tag, "content")
            if content:
                return content
    return None


def _anchors(block: str) -> List[Tuple[str, str]]:
    results = []
    for match in re.finditer(
            r'<a\b[^>]*href\s*=\s*(["\'])(.*?)\1[^>]*>(.*?)</a>',
            block or "", re.S | re.I):
        href = _clean_text(match.group(2))
        text = _strip_tags(match.group(3))
        if href and text:
            results.append((href, text))
    return results


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


def _parse_duration(value: Any) -> Optional[int]:
    text = _strip_tags(value)
    if not text:
        return None

    # Card labels use compact forms such as "29m:35s" or "1h:02m:03s".
    compact = re.search(
        r"(?:(\d+)\s*h:)?(\d+)\s*m:\s*(\d+)\s*s", text, re.I)
    if compact:
        hours, minutes, seconds = compact.groups()
        return (int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds))

    total = 0
    for match in re.finditer(
            r"(\d+)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
            text, re.I):
        amount = int(match.group(1))
        unit = match.group(2).casefold()
        if unit.startswith("h"):
            total += amount * 3600
        elif unit.startswith("m"):
            total += amount * 60
        else:
            total += amount
    if total:
        return total

    clock = re.search(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b", text)
    if clock:
        first, second, third = clock.groups()
        if third is not None:
            return int(first) * 3600 + int(second) * 60 + int(third)
        return int(first) * 60 + int(second)
    return None


def _parse_relative_date(
        value: Any, today: Optional[_dt.date] = None) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    lowered = text.casefold()
    if lowered in {"today", "just now"}:
        return today.isoformat()
    if lowered == "yesterday":
        return (today - _dt.timedelta(days=1)).isoformat()

    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)

    match = re.search(
        r"\b(\d+|an?|one)\s+"
        r"(second|minute|hour|day|week|month|year)s?\s+ago\b",
        lowered)
    if not match:
        return None
    amount_text, unit = match.groups()
    amount = 1 if amount_text in {"a", "an", "one"} else int(amount_text)
    moments = {
        "second": _dt.timedelta(seconds=amount),
        "minute": _dt.timedelta(minutes=amount),
        "hour": _dt.timedelta(hours=amount),
        "day": _dt.timedelta(days=amount),
        "week": _dt.timedelta(weeks=amount),
        "month": _dt.timedelta(days=30 * amount),
        "year": _dt.timedelta(days=365 * amount),
    }
    return (today - moments[unit]).isoformat()


def _dedupe_tags(names: Iterable[str]) -> List[Dict[str, str]]:
    seen = set()
    tags = []
    for value in names:
        name = _clean_text(value)
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        tags.append({"name": name})
    return tags


def _section_item(html_text: str, label: str) -> Optional[str]:
    pattern = (
        r'<div class="item">\s*' + re.escape(label) +
        r':\s*(.*?)</div>')
    match = re.search(pattern, html_text or "", re.S | re.I)
    return match.group(1) if match else None


# ---------------------------------------------------------------------------
# URL handling
# ---------------------------------------------------------------------------


def is_scene_url(value: Any) -> bool:
    return bool(SCENE_URL_RE.match(str(value or "").strip()))


def is_performer_url(value: Any) -> bool:
    return bool(PERFORMER_URL_RE.match(str(value or "").strip()))


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (value or "").casefold()).strip("-")


def scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("/"):
        text = BASE + text
    if not is_scene_url(text):
        raise ScraperError(f"Not a MegaTube scene URL: {value!r}")
    return text


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("/"):
        text = BASE + text
    if text.startswith(("http://", "https://")):
        if not is_performer_url(text):
            raise ScraperError(f"Not a MegaTube performer URL: {value!r}")
        slug = PERFORMER_URL_RE.match(text).group("slug")
        return f"{BASE}/{slug}.pornstar"
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a MegaTube performer in {value!r}")
    return f"{BASE}/{slug}.pornstar"


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def _scene_title(html_text: str) -> str:
    match = re.search(
        r'<div class="headline-breadcrumbs[^"]*"[^>]*>\s*'
        r'<h1[^>]*>(.*?)</h1>',
        html_text or "", re.S | re.I)
    if match:
        title = _clean_text(match.group(1))
        if title:
            return title
    title = _clean_text(_meta_content(html_text, "og:title"))
    if title:
        return title
    raw = _clean_text(
        (re.search(r"<title>(.*?)</title>", html_text or "",
                   re.S | re.I) or [None, ""])[1])
    return re.sub(r"\s*[\(\[].*$", "", raw).strip()


def _scene_image(html_text: str) -> Optional[str]:
    image = _meta_content(html_text, "og:image")
    if image:
        return _absolute(image)
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?preload\b", tag, re.I):
            if "image" in (_attr(tag, "as") or "").casefold():
                href = _attr(tag, "href")
                if href:
                    return _absolute(href)
    return None


def _scene_description(html_text: str) -> Optional[str]:
    match = re.search(
        r'<div class="item">\s*Description:\s*<em>(.*?)</em>',
        html_text or "", re.S | re.I)
    if match:
        text = _strip_tags(match.group(1))
        if text:
            return text
    for key in ("og:description", "description"):
        text = _strip_tags(_meta_content(html_text, key))
        if text:
            text = re.sub(r"^[^\w]+", "", text).strip()
            if text:
                return text
    return None


def _parse_player_config(html_text: str) -> Dict[str, str]:
    tag_match = re.search(
        r'<div\b[^>]*\bid\s*=\s*["\']mt-video["\'][^>]*>',
        html_text or "", re.S | re.I)
    if not tag_match:
        return {}
    tag = tag_match.group(0)
    return {
        "brand": _attr(tag, "data-brand") or "",
        "hd": _attr(tag, "data-hd") or "",
        "sd": _attr(tag, "data-sd") or "",
        "sd_label": _attr(tag, "data-sd-label") or "",
    }


def parse_scene(
        html_text: str, url: Optional[str] = None,
        today: Optional[_dt.date] = None) -> Dict[str, Any]:
    """Parse a MegaTube scene page into a Stash scene fragment."""
    canonical = _canonical(html_text, url or BASE + "/")
    title = _scene_title(html_text)
    if not title:
        raise ScraperError("Scene has no title")

    details = _scene_description(html_text)
    duration_match = re.search(
        r"Duration:\s*<em>(.*?)</em>", html_text or "", re.S | re.I)
    duration = _parse_duration(duration_match.group(1)) if duration_match else None
    date_match = re.search(
        r"Added on:\s*<em>(.*?)</em>", html_text or "", re.S | re.I)
    date = (_parse_relative_date(date_match.group(1), today)
            if date_match else None)

    studio = None
    paysite = _section_item(html_text, "Paysite")
    if paysite:
        links = _anchors(paysite)
        if links:
            href, name = links[0]
            studio = _without_empty({
                "name": name,
                "url": _absolute(href),
            })
    if studio is None:
        brand = _parse_player_config(html_text).get("brand", "").strip()
        if brand:
            studio = {"name": brand}

    performers = []
    pornstars = _section_item(html_text, "Pornstars")
    if pornstars:
        for href, name in _anchors(pornstars):
            absolute = _absolute(href)
            if absolute and ".pornstar" in absolute:
                performers.append(_without_empty({
                    "name": name, "url": absolute,
                }))

    tag_names: List[str] = []
    for label in ("Categories", "Tags"):
        block = _section_item(html_text, label)
        if not block:
            continue
        for _href, name in _anchors(block):
            tag_names.append(name)
    tags = _dedupe_tags(tag_names)

    return _without_empty({
        "title": title,
        "url": canonical,
        "image": _scene_image(html_text),
        "details": details,
        "duration": duration,
        "date": date,
        "studio": studio,
        "performers": performers,
        "tags": tags,
    })


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    return parse_scene(http_text(url), url)


def _card_duration(chunk: str) -> Optional[int]:
    for match in re.finditer(
            r'<span class="item__flag--duration"([^>]*)>(.*?)</span>',
            chunk, re.S | re.I):
        attrs, body = match.groups()
        if re.search(r"display\s*:\s*none", attrs, re.I):
            continue
        duration = _parse_duration(body)
        if duration:
            return duration
    return None


def parse_scene_list(
        html_text: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Parse video cards from a MegaTube search or listing page."""
    scenes = []
    seen = set()
    for chunk in re.split(r'(?=<div class="item(?:\s[^"]*)?">)', html_text or ""):
        if "megatube.xxx/videos/" not in chunk:
            continue
        link_match = re.search(
            r'<a\b([^>]*\bhref\s*=\s*(["\'])(?P<href>'
            r'(?:https?://(?:www\.)?megatube\.xxx)?/?(?:videos)/\d+/[^"\']*)\2'
            r'[^>]*)>',
            chunk, re.S | re.I)
        if not link_match:
            continue
        href = _absolute(link_match.group("href"))
        if not href:
            continue
        if "megatube.xxx" not in href:
            continue
        shown = re.search(
            r'<strong class="title">\s*(.*?)\s*</strong>',
            chunk, re.S | re.I)
        title = _strip_tags(shown.group(1)) if shown else ""
        if not title:
            title = _clean_text(_attr(link_match.group(1), "title"))
        if not title:
            continue
        if href in seen:
            continue
        seen.add(href)

        image = None
        img = re.search(
            r'<img\b[^>]*class="[^"]*\bthumb\b[^"]*"[^>]*>',
            chunk, re.S | re.I)
        if img:
            image = _absolute(
                _attr(img.group(0), "src") or
                _attr(img.group(0), "data-src"))
        if not image:
            thumb = re.search(
                r'data-mediumthumb="([^"]+)"', chunk, re.I)
            if thumb:
                image = _absolute(thumb.group(1))

        performers = []
        model_block = re.search(
            r'<div class="model-name">\s*(.*?)</div>',
            chunk, re.S | re.I)
        if model_block:
            for model_href, name in _anchors(model_block.group(1)):
                absolute = _absolute(model_href)
                if absolute and ".pornstar" in absolute:
                    performers.append(_without_empty({
                        "name": name, "url": absolute,
                    }))

        studio = None
        paysite = re.search(
            r'<div class="paysite-name">\s*(.*?)</div>',
            chunk, re.S | re.I)
        if paysite:
            links = _anchors(paysite.group(1))
            if links:
                studio = _without_empty({
                    "name": links[0][1],
                    "url": _absolute(links[0][0]),
                })

        added = re.search(
            r'<div class="added">\s*(.*?)\s*</div>',
            chunk, re.S | re.I)
        date = _parse_relative_date(added.group(1)) if added else None

        scenes.append(_without_empty({
            "title": title,
            "url": href,
            "image": image,
            "duration": _card_duration(chunk),
            "date": date,
            "studio": studio,
            "performers": performers,
        }))

    if limit is not None:
        return scenes[:limit]
    return scenes


def search_scenes(
        title: str, limit: Optional[int] = 20) -> List[Dict[str, Any]]:
    """Search megatube.xxx by title and return matching scene fragments."""
    if not title or not title.strip():
        return []
    query = clean_title(title) or title.strip()
    url = f"{BASE}/search/?q={urllib.parse.quote_plus(query)}"
    try:
        body = http_text(url)
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    return parse_scene_list(body, limit=limit)


def clean_title(value: str) -> str:
    """Strip site branding, extensions and downloader noise from a title."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)\s+-\s+(?:porn\s+tube|sex\s+videos|free\s+porn).*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    text = re.sub(r"[\s\-\u2013\u2014_|:,]+$", "", text)
    text = re.sub(r"^[\s\-\u2013\u2014_|:,]+", "", text)
    return text.strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    """Pick the exact title match, then a prefix match, else the first result."""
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


def scene_for_title(
        title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    """Search by title and return the best matching full scene fragment."""
    cleaned = clean_title(title)
    if not cleaned:
        return None
    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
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
# Performers
# ---------------------------------------------------------------------------


def parse_performer(
        html_text: str, url: Optional[str] = None) -> Dict[str, Any]:
    """Convert a MegaTube pornstar page into a Stash performer fragment."""
    name = ""
    header = re.search(
        r'<div class="model-sidebar--header">\s*<h2>(.*?)</h2>',
        html_text or "", re.S | re.I)
    if header:
        name = _strip_tags(header.group(1))
        name = re.sub(r"(?i)\s+XXX\s+VIDEOS\s*$", "", name).strip()
    if not name:
        raw = _strip_tags(
            (re.search(r"<title>(.*?)</title>", html_text or "",
                       re.S | re.I) or [None, ""])[1])
        name = re.split(r"\s*[\u2b50\u26a1]", raw)[0]
        name = re.sub(
            r"(?i)\s*[-|]\s*(?:mega\s*tube|porn\s+tube).*$", "", name).strip()
    if not name:
        raise ScraperError("Performer has no name")

    image = None
    preview = re.search(
        r'<div class="model-sidebar--preview">(.*?)'
        r'(?:<div class="model-preview|<div class="model-sidebar)',
        html_text or "", re.S | re.I)
    if preview:
        img = re.search(r"<img\b[^>]*>", preview.group(1), re.I)
        if img:
            image = _absolute(
                _attr(img.group(0), "src") or
                _attr(img.group(0), "data-src"))

    details = None
    description = re.search(
        r'<div class="description-content">\s*(?:<p>)?(.*?)'
        r'(?:</p>)?\s*</div>',
        html_text or "", re.S | re.I)
    if description:
        text = _strip_tags(description.group(1))
        if text and text.casefold() not in {"no description", "n/a"}:
            details = text

    resolved_url = url or _canonical(html_text, BASE + "/")
    return _without_empty({
        "name": name,
        "url": resolved_url,
        "image": image,
        "details": details,
    })


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    """Find a performer by name, preferring the direct /<slug>.pornstar page."""
    cleaned = (name or "").strip()
    if not cleaned:
        return None

    slug = _slugify(cleaned)
    if slug:
        direct_url = f"{BASE}/{slug}.pornstar"
        try:
            performer = fetch_performer(direct_url)
            if normalize_title(performer.get("name", "")) == normalize_title(
                    cleaned):
                return performer
        except ScraperError as exc:
            if exc.status not in (404, None):
                raise

    # Fall back to the cast shown on matching scene cards and pages.
    wanted = normalize_title(cleaned)
    seen = set()
    scenes = search_scenes(cleaned, limit=10)[:5]
    for scene in scenes:
        people = list(scene.get("performers") or [])
        if not people and scene.get("url"):
            try:
                people = parse_scene(http_text(scene["url"]), scene["url"]) \
                    .get("performers") or []
            except ScraperError:
                people = []
        for person in people:
            person_name = str(person.get("name") or "")
            if normalize_title(person_name) != wanted:
                continue
            person_url = person.get("url")
            if not person_url or person_url in seen:
                continue
            seen.add(person_url)
            try:
                return fetch_performer(person_url)
            except ScraperError as exc:
                if exc.status != 404:
                    raise
    return None


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Return the best matching performer fragment(s) for a name."""
    performer = performer_for_name(name)
    return [performer][:limit] if performer else []


def pick_best_performer(
        performers: Iterable[Dict[str, Any]],
        name: str) -> Optional[Dict[str, Any]]:
    candidates = [p for p in performers if isinstance(p, dict)]
    if not candidates:
        return None
    wanted = normalize_title(name)
    for performer in candidates:
        if normalize_title(str(performer.get("name") or "")) == wanted:
            return performer
    return candidates[0]


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and is_scene_url(url):
        return fetch_scene(url)

    title = payload.get("title") or ""
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    fragment = scene_for_title(str(title))
    return fragment or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and is_performer_url(url):
        return fetch_performer(url)
    return performer_for_name(str(payload.get("name") or "")) or {}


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
        return _performer_from_fragment(payload)

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    results = search_scenes(clean_title(args.title) or args.title,
                            limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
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
    print(f"scraped {ok}, skipped {failed}", file=sys.stderr)
    return 0 if ok or not failed else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape MegaTube scene and performer metadata.")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (default: MEGATUBE_PROXY, HTTPS_PROXY, HTTP_PROXY "
             "or ALL_PROXY)")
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

    batch = sub.add_parser("batch", help="Scrape scene URLs into JSONL")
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

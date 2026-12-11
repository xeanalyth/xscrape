#!/usr/bin/env python3
"""Scrape scene metadata from the VIP4K network.

VIP4K is a multi-site network built on the same tour platform.  Individual
member sites use slightly different page templates, but share the same set of
building blocks:

* ``/en/videos/<id>`` scene pages with a title, poster, description, tags,
  models, duration and one or more trailer sources;
* ``/en/search/<query>`` result pages with cards that carry the duration.

Some member sites expose the full metadata block (vip4k.com), some expose the
compact ``player-info`` block (black4k.com), and some use the ``video-full`` or
``video-details`` layouts.  The parser keys off those shared class names and
falls back to the page title when a field is missing.

Use it as a Stash script scraper (``--stash <action>``) or from the command
line (``scene``, ``search``, ``batch``).

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``VIP4K_PROXY`` (or ``--proxy``) overrides, then the
standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.  SOCKS
proxies are normalised to ``socks5h://`` and use ``curl`` for remote DNS.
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

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "VIP4K_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SITE_NAMES = {
    "vip4k.com": "VIP4K",
    "black4k.com": "Black4K",
    "bride4k.com": "Bride4K",
    "bufu.xxx": "Bufu",
    "cuck4k.com": "Cuck4K",
    "daddy4k.com": "Daddy4K",
    "debt4k.com": "Debt4K",
    "dyke4k.com": "Dyke4K",
    "fist4k.com": "Fist4K",
    "hunt4k.com": "Hunt4K",
    "ignore4k.com": "Ignore4K",
    "loan4k.com": "Loan4K",
    "mature4k.com": "Mature4K",
    "mommy4k.com": "Mommy4K",
    "noir4k.com": "Noir4K",
    "old4k.com": "Old4K",
    "pie4k.com": "Pie4K",
    "pinhole.xxx": "Pinhole",
    "rim4k.com": "Rim4K",
    "serve4k.com": "Serve4K",
    "shame4k.com": "Shame4K",
    "sis.porn": "Sis.Porn",
    "stuck4k.com": "Stuck4K",
    "swap4k.com": "Swap4K",
    "tutor4k.com": "Tutor4K",
}

DOMAINS = tuple(SITE_NAMES)
DEFAULT_DOMAIN = "vip4k.com"
DEFAULT_BASE = f"https://{DEFAULT_DOMAIN}"

SCENE_PATH_RE = re.compile(
    r"^/(?:[a-z]{2}/)?videos/(?P<id>\d+)/?$", re.I)
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")

GENERIC_TITLES = {
    "vip4k.com | dreams cum true",
    "get full access now",
}

SOCKS_HINT = (
    "curl is required for SOCKS proxies; install curl or unset the proxy "
    "environment variables."
)


class ScraperError(RuntimeError):
    """Raised when a site cannot be read or returns unexpected data."""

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
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset VIP4K_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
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
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set VIP4K_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is blocked "
            "in your region."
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
    """GET *url* and return the decoded HTML, using the configured proxy."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(SOCKS_HINT)
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def _clean_url(value: Any) -> str:
    text = html.unescape(str(value or "").strip())
    if text.startswith("//"):
        text = "https:" + text
    parsed = urllib.parse.urlsplit(text)
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, "", ""))


def domain_from_url(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("//"):
        text = "https:" + text
    parsed = urllib.parse.urlsplit(text if "://" in text else f"https://{text}")
    host = (parsed.hostname or "").casefold()
    if host.startswith("www."):
        host = host[4:]
    if host in SITE_NAMES:
        return host
    for suffix in SITE_NAMES:
        if host.endswith("." + suffix):
            return suffix
    raise ScraperError(f"Unsupported VIP4K network URL: {value!r}")


def base_from_url(value: Any) -> str:
    parsed = urllib.parse.urlsplit(str(value or "").strip())
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return DEFAULT_BASE


def is_scene_url(value: Any) -> bool:
    try:
        domain_from_url(value)
    except ScraperError:
        return False
    parsed = urllib.parse.urlsplit(_clean_url(value))
    return bool(SCENE_PATH_RE.match(parsed.path))


def _absolute_url(base: str, value: Any) -> Optional[str]:
    if value is None:
        return None
    text = html.unescape(str(value)).strip()
    if not text:
        return None
    if text.startswith("//"):
        scheme = urllib.parse.urlsplit(base).scheme or "https"
        text = f"{scheme}:{text}"
    return urllib.parse.urljoin(base, text)


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _clean_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip() or None


def _clean_details(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value)
    text = re.sub(r"(?is)<br\s*/?>", "\n", text)
    text = re.sub(r"(?is)</p\s*>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(
        r"\s*(?:Show more|Hide More|Read more|Read More)\s*\u00bb?",
        " ",
        text,
    )
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line).strip() or None


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text, flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _img_src(block: str) -> Optional[str]:
    for tag in re.findall(r"<img\b[^>]*>", block, re.I | re.S):
        for name in ("data-src", "data-original", "src"):
            value = _attr(tag, name)
            if value and not value.startswith("data:"):
                return value
    return None


def _meta(html_text: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", html_text, re.I | re.S):
        tag_name = (_attr(tag, "name") or _attr(tag, "property") or "").casefold()
        if tag_name == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


def _canonical_url(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text, re.I | re.S):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return _clean_url(_absolute_url(fallback, href) or fallback)
    return _clean_url(fallback)


def _document_title(html_text: str) -> Optional[str]:
    return _clean_text(_match(html_text, r"(?is)<title\b[^>]*>(.*?)</title>"))


def _split_list(value: Any) -> List[str]:
    if isinstance(value, str):
        raw = re.split(r",", value)
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raw = []
    result: List[str] = []
    seen = set()
    for item in raw:
        name = _clean_text(item)
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(name)
    return result


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


# ---------------------------------------------------------------------------
# Duration / date helpers
# ---------------------------------------------------------------------------


def _parse_duration(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value) or None

    text = _clean_text(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None

    if ":" in text:
        numbers = []
        for part in text.split(":"):
            digits = re.search(r"\d+", part)
            if not digits:
                return None
            numbers.append(int(digits.group(0)))
        total = 0
        for number in numbers:
            total = total * 60 + number
        return total or None

    units = {
        "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
        "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
        "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    }
    parts = re.findall(
        r"(\d+(?:\.\d+)?)\s*"
        r"(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
        text,
        re.I,
    )
    if parts:
        return int(sum(
            float(amount) * units[unit.lower()] for amount, unit in parts)) or None
    return None


def _date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        year, month, day = match.groups()
        try:
            return _dt.date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            return None
    match = re.search(r"\b(\d{4})(\d{2})(\d{2})\b", text)
    if match:
        year, month, day = match.groups()
        try:
            return _dt.date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _scene_title(html_text: str) -> Optional[str]:
    title_patterns = (
        r'<h1[^>]*class="[^"]*(?:player-description__title|video-full__title|'
        r'video-details__title|player__title|player-item__title)[^"]*"[^>]*>'
        r'(.*?)</h1>',
        r'<div[^>]*class="[^"]*(?:player-info__title|player-item__title)'
        r'[^"]*"[^>]*>(.*?)</div>',
    )
    for pattern in title_patterns:
        value = _match(html_text, pattern)
        if value:
            title = _clean_text(value)
            if title:
                return title

    title = _document_title(html_text)
    if title:
        match = re.match(
            r"^.*?(?:\.com|\.xxx|\.porn)\s*[|:\-]\s*(.+)$", title, re.I)
        if match:
            title = match.group(1)
    if title and title.casefold() not in GENERIC_TITLES:
        return _clean_text(title)
    return None


def _scene_date(html_text: str) -> Optional[str]:
    for value in re.findall(
            r'<span class="player-additional__text">\s*([^<]+)\s*</span>',
            html_text,
            re.I,
    ):
        parsed = _date(value)
        if parsed:
            return parsed

    for pattern in (
        r'itemprop=["\'](?:datePublished|uploadDate)["\'][^>]*content=["\']([^"\']+)',
        r'(?:datePublished|uploadDate)["\']?\s*:\s*["\']([^"\']+)',
        r'class="[^"]*(?:video-info-item--date|item-info__item--date)[^"]*"'
        r'[^>]*>(.*?)</(?:div|li)>',
    ):
        value = _match(html_text, pattern)
        if value:
            parsed = _date(value)
            if parsed:
                return parsed
    return None


def _first_value(block: str, class_name: str) -> Optional[str]:
    match = re.search(
        rf'class="[^"]*{re.escape(class_name)}[^"]*"[^>]*>.*?'
        rf'class="(?:item-info__text|video-info-item__value)"[^>]*>(.*?)</',
        block,
        re.S | re.I,
    )
    return _clean_text(match.group(1)) if match else None


def _scene_duration(html_text: str) -> Optional[int]:
    for block in re.findall(
            r'<li[^>]*class="[^"]*item-info__item[^"]*"[^>]*>(.*?)</li>',
            html_text,
            re.S | re.I,
    ):
        if re.search(r"(?:ico-?clock|video-duration)", block, re.I):
            value = _match(
                block, r'class="item-info__text"[^>]*>(.*?)</div>')
            parsed = _parse_duration(value)
            if parsed:
                return parsed

    for match in re.finditer(
            r'class="[^"]*video-info-item--(?:full-)?duration[^"]*"',
            html_text,
            re.I,
    ):
        window = html_text[match.end():match.end() + 1200]
        value = _match(
            window, r'class="video-info-item__value"[^>]*>(.*?)</span>')
        parsed = _parse_duration(value)
        if parsed:
            return parsed

    for pattern in (
        r'class="[^"]*(?:player__duration|duration__value|'
        r'video-duration)[^"]*"[^>]*>\s*([0-9:]+)',
    ):
        parsed = _parse_duration(_match(html_text, pattern))
        if parsed:
            return parsed
    return None


def _scene_details(html_text: str) -> Optional[str]:
    for pattern in (
        r'<div class="player-description__text"[^>]*>(.*?)</div>',
        r'<div class="player-info__text"[^>]*>(.*?)</div>',
        r'<div class="video-full__desc"[^>]*>(.*?)</div>',
        r'<div class="video-details__text-wr"[^>]*>(.*?)</div>',
        r'<div class="episode-about__desc"[^>]*>(.*?)</div>',
        r'<div class="player-item__text[^"]*"[^>]*>(.*?)</div>',
    ):
        value = _match(html_text, pattern)
        if value:
            cleaned = _clean_details(value)
            if cleaned:
                return cleaned

    for value in (_meta(html_text, "description"), _meta(html_text, "og:description")):
        cleaned = _clean_details(value)
        if cleaned:
            return cleaned
    return None


def _scene_image(html_text: str, base: str) -> Optional[str]:
    value = _match(html_text, r'id="player-rmp"[^>]*data-poster="([^"]+)"')
    if value:
        url = _absolute_url(base, value)
        if url:
            return url

    for tag in re.findall(r"<img\b[^>]*>", html_text, re.I | re.S):
        if "player-item__inner" not in tag.casefold():
            continue
        value = _attr(tag, "data-src") or _attr(tag, "src")
        url = _absolute_url(base, value)
        if url:
            return url

    value = _match(
        html_text,
        r'<img[^>]*(?:src|data-src)="([^"]*(?:/content/sets/|/albums/)'
        r'[^"]+\.(?:jpe?g|png|webp))"',
    )
    url = _absolute_url(base, value)
    if url:
        return url

    for value in re.findall(
            r'(?:srcset|data-srcset)="([^"]*(?:/content/sets/|/albums/)[^"]+)"',
            html_text,
            re.I,
    ):
        first = value.split(",")[0].strip().split(" ")[0]
        url = _absolute_url(base, first)
        if url:
            return url
    return None


def _studio_name(value: Any, fallback: str) -> str:
    text = _clean_text(value)
    if not text:
        return fallback
    key = re.sub(r"[^a-z0-9]", "", text.casefold())
    for domain, name in SITE_NAMES.items():
        if key == re.sub(r"[^a-z0-9]", "", name.casefold()):
            return name
    return text


def _scene_studio(html_text: str, base: str) -> Dict[str, str]:
    value = _match(
        html_text,
        r'class="[^"]*player-additional__site[^"]*"[^>]*>(.*?)</a>',
    )
    if not value:
        value = _match(
            html_text,
            r'class="[^"]*(?:item-info__item--site|video-info-item--site)'
            r'[^"]*"[^>]*>.*?class="(?:item-info__text|video-info-item__value)"'
            r'[^>]*>(.*?)</',
        )
    fallback = SITE_NAMES.get(domain_from_url(base), "VIP4K")
    return {"name": _studio_name(value, fallback)}


def _scene_models(html_text: str) -> List[str]:
    names = re.findall(
        r'<div class="model__name">(.*?)</div>', html_text, re.S | re.I)
    if names:
        return _split_list([_clean_text(name) for name in names])

    for class_name in (
        "video-info-item--full-chanel",
        "video-info-item--publisher",
        "video-info-item--channel",
    ):
        for match in re.finditer(
                rf'class="[^"]*{re.escape(class_name)}[^"]*"', html_text, re.I):
            window = html_text[match.end():match.end() + 1500]
            value = _match(
                window, r'class="video-info-item__value"[^>]*>(.*?)</span>')
            names = _split_list(value)
            if names:
                return names

    for block in re.findall(
            r'<li[^>]*class="[^"]*item-info__item[^"]*"[^>]*>(.*?)</li>',
            html_text,
            re.S | re.I,
    ):
        if not re.search(r"(?:ico-?star2?|ico-star)", block, re.I):
            continue
        values = [
            _clean_text(value)
            for value in re.findall(
                r'class="item-info__text"[^>]*>(.*?)</div>', block, re.S)
        ]
        values = [value for value in values if value]
        if values:
            if len(values) > 1:
                return values
            return _split_list(values[0])
    return []


def _scene_tags(html_text: str) -> List[Dict[str, str]]:
    tags: List[Dict[str, str]] = []
    seen = set()
    for match in re.finditer(
            r'<a[^>]*class="[^"]*tags__item[^"]*"[^>]*>(.*?)</a>',
            html_text,
            re.S | re.I,
    ):
        name = _clean_text(match.group(1))
        if not name or name.casefold() == "see all...":
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        tags.append({"name": name})
    return tags


def parse_scene(
        html_text: str, url: str, domain: Optional[str] = None) -> Dict[str, Any]:
    """Convert a VIP4K network scene page into a Stash fragment."""
    domain = domain or domain_from_url(url)
    base = base_from_url(url)
    canonical = _canonical_url(html_text, url)

    title = _scene_title(html_text)
    if not title:
        raise ScraperError("Scene has no title")

    studio = _scene_studio(html_text, canonical)
    bad_names = {
        re.sub(r"[^a-z0-9]", "", name.casefold())
        for name in list(SITE_NAMES.values()) + [studio.get("name", "")]
    }
    models = [
        name for name in _scene_models(html_text)
        if re.sub(r"[^a-z0-9]", "", name.casefold()) not in bad_names
    ]
    fragment = {
        "title": title,
        "url": canonical,
        "date": _scene_date(html_text),
        "image": _scene_image(html_text, canonical),
        "duration": _scene_duration(html_text),
        "details": _scene_details(html_text),
        "studio": studio,
        "performers": [{"name": name} for name in models],
        "tags": _scene_tags(html_text),
    }
    return _without_empty(fragment)


# ---------------------------------------------------------------------------
# Search / listing parsing
# ---------------------------------------------------------------------------


def _listing_chunk(html_text: str, position: int) -> str:
    start = html_text.rfind('<li class="grid__item"', 0, position)
    if start < 0:
        start = html_text.rfind('<div class="item"', 0, position)
    if start < 0:
        start = max(0, position - 5000)
    end = html_text.find('</li>', position)
    if end < 0:
        end = min(len(html_text), position + 8000)
    return html_text[start:end]


def parse_scene_list(html_text: str, base: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse scene cards from a search or listing page."""
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for match in re.finditer(
            r'<a\b([^>]*class="[^"]*item__title[^"]*"[^>]*)>(.*?)</a>',
            html_text,
            re.S | re.I,
    ):
        tag = f"<a {match.group(1)}>"
        href = _attr(tag, "href")
        if not href:
            continue
        url = _absolute_url(base, href)
        if not url or not is_scene_url(url) or url in seen:
            continue
        title = _clean_text(match.group(2))
        if not title:
            continue
        seen.add(url)
        chunk = _listing_chunk(html_text, match.start())
        image = _absolute_url(base, _img_src(chunk))
        duration = _parse_duration(_match(
            chunk, r'class="item__time"[^>]*>(.*?)</div>'))
        date = _date(_match(
            chunk, r'class="item__date"[^>]*>(.*?)</div>'))
        studio = _clean_text(_match(
            chunk, r'class="item__site[^"]*"[^>]*>(.*?)</a>'))
        models = [
            _clean_text(value)
            for value in re.findall(
                r'class="item-model__text"[^>]*>(.*?)</a>', chunk, re.S)
        ]
        scene = {
            "title": title,
            "url": _clean_url(url),
            "image": image,
            "duration": duration,
            "date": date,
            "studio": (
                {"name": _studio_name(studio, SITE_NAMES.get(
                    domain_from_url(base), "VIP4K"))}
                if studio else None
            ),
            "performers": [{"name": name} for name in models if name],
        }
        scenes.append(_without_empty(scene))
        if limit and len(scenes) >= limit:
            break
    return scenes


# ---------------------------------------------------------------------------
# Pornstar / model index
# ---------------------------------------------------------------------------


def parse_model_index(html_text: str) -> List[Dict[str, str]]:
    """Parse the /en/models A-Z index cards (name and photo only).

    Cards link to the signup form rather than a profile page, so there is no
    performer URL to return.
    """
    models: List[Dict[str, str]] = []
    for match in re.finditer(
            r'<a\b[^>]*class="[^"]*actor-item[^"]*"[^>]*>(.*?)</a>',
            html_text or "", re.S | re.I):
        chunk = match.group(1)
        name = _clean_text(_match(
            chunk, r'class="actor-item__text"[^>]*>(.*?)</div>'))
        if not name:
            continue
        image = _absolute_url(DEFAULT_BASE, _img_src(chunk))
        models.append({
            "name": name,
            "image": image or "",
        })
    return [item for item in models if item["name"]]


def _model_page_url(page: int, domain: str = DEFAULT_DOMAIN) -> str:
    base = f"https://{domain}/en/models/name"
    return base if page <= 1 else f"{base}/{page}"


def _model_page_count(html_text: str) -> int:
    match = re.search(
        r'data-thumbs-pages\s*=\s*["\'](\d+)["\']', html_text or "", re.I)
    try:
        return max(1, int(match.group(1)))
    except (AttributeError, TypeError, ValueError):
        return 1


def performer_for_name(name: str, domain: str = DEFAULT_DOMAIN) -> Optional[Dict[str, Any]]:
    """Binary-search the alphabetically sorted model index for an exact name."""
    wanted = _clean_text(name)
    if not wanted:
        return None
    wanted_key = wanted.casefold()

    first_html = http_text(_model_page_url(1, domain))
    first_entries = parse_model_index(first_html)
    if not first_entries:
        return None

    # The first card can be pinned out of alphabetical order.
    for entry in first_entries:
        if entry["name"].casefold() == wanted_key:
            return {key: value for key, value in entry.items() if value}

    low, high = 1, _model_page_count(first_html)

    while low <= high:
        middle = (low + high) // 2
        page_entries = (first_entries if middle == 1
                        else parse_model_index(
                            http_text(_model_page_url(middle, domain))))
        if not page_entries:
            return None

        first_name = page_entries[0]["name"].casefold()
        last_name = page_entries[-1]["name"].casefold()
        if wanted_key < first_name:
            high = middle - 1
            continue
        if wanted_key > last_name:
            low = middle + 1
            continue
        for entry in page_entries:
            if entry["name"].casefold() == wanted_key:
                return {key: value for key, value in entry.items() if value}
        return None
    return None


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    performer = performer_for_name(name)
    return [performer] if performer and limit != 0 else []


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    return performer_for_name(str(payload.get("name") or "")) or {}


def _clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    candidates = [item for item in items if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = normalize_title(title)
    if not wanted:
        return candidates[0]
    for item in candidates:
        if normalize_title(str(item.get("title") or "")) == wanted:
            return item
    for item in candidates:
        candidate = normalize_title(str(item.get("title") or ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return item
    return candidates[0]


def search_scenes(
        title: str, limit: int = 20, domain: str = DEFAULT_DOMAIN) -> List[Dict[str, Any]]:
    cleaned = _clean_title(title)
    if not cleaned:
        return []
    base = f"https://{domain}"
    url = f"{base}/en/search/{urllib.parse.quote(cleaned, safe='')}"
    return parse_scene_list(http_text(url), base, limit=limit)


def _metadata_from_search(title: str, url: str, domain: str) -> Dict[str, Any]:
    try:
        results = search_scenes(title, limit=20, domain=domain)
    except ScraperError:
        return {}
    wanted = urllib.parse.urlsplit(_clean_url(url)).path.rstrip("/")
    match = None
    for result in results:
        path = urllib.parse.urlsplit(str(result.get("url") or "")).path.rstrip("/")
        if path == wanted:
            match = result
            break
    if not match:
        wanted_title = normalize_title(title)
        for result in results:
            if normalize_title(str(result.get("title") or "")) == wanted_title:
                match = result
                break
    if not match:
        return {}
    return {
        key: match[key] for key in ("duration", "date") if match.get(key)
    }


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(url):
        raise ScraperError(f"Not a VIP4K network scene URL: {value!r}")
    domain = domain_from_url(url)
    scene = parse_scene(http_text(url), url, domain)
    if not scene.get("duration") or not scene.get("date"):
        metadata = _metadata_from_search(
            str(scene.get("title") or ""), url, domain)
        for key in ("duration", "date"):
            if not scene.get(key) and metadata.get(key):
                scene[key] = metadata[key]
    return scene


def scene_for_title(
        title: str, limit: int = 20, domain: str = DEFAULT_DOMAIN) -> Optional[Dict[str, Any]]:
    cleaned = _clean_title(title)
    if not cleaned:
        return None
    results = search_scenes(cleaned, limit=limit, domain=domain)
    best = pick_best(results, cleaned)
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

    domain = payload.get("domain")
    if domain not in SITE_NAMES:
        domain = DEFAULT_DOMAIN
    return scene_for_title(title, domain=domain) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        domain = payload.get("domain")
        if domain not in SITE_NAMES:
            domain = DEFAULT_DOMAIN
        name = str(payload.get("name") or payload.get("title") or "")
        return search_scenes(name, limit=20, domain=domain)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)

    if action == "performerByName":
        return search_performers(
            str(payload.get("name") or ""), limit=20)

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
    domain = args.domain or DEFAULT_DOMAIN
    results = search_scenes(args.target, limit=args.limit, domain=domain)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    performer = performer_for_name(args.name, domain=args.domain)
    if not performer:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(performer, indent=2, ensure_ascii=False))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        raise ScraperError(f"Could not read {args.input}: {exc}") from exc

    out = sys.stdout if args.out in (None, "-") else open(
        args.out, "w", encoding="utf-8")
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
        description="Scrape VIP4K network metadata (Stash fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: VIP4K_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
        ),
    )
    parser.add_argument(
        "--domain",
        choices=sorted(SITE_NAMES),
        default=DEFAULT_DOMAIN,
        help="Network domain used for search when no URL is supplied",
    )
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL",
            "sceneByName",
            "sceneByFragment",
            "sceneByQueryFragment",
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
    search.add_argument("target")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser(
        "performer", help="Look up a name in the A-Z model index")
    performer.add_argument("name")
    performer.set_defaults(func=_cmd_performer)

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
            if args.domain and not payload.get("domain"):
                payload["domain"] = args.domain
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

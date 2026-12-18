#!/usr/bin/env python3
"""Scrape scene and performer metadata from iceporn.com.

IcePorn is server-rendered.  The watch page supplies the channel, relative
publish date, duration, categories and pornstar links, while the same player
configuration endpoint used by DrTuber returns the canonical URL, poster,
duration and MP4 files::

    https://www.iceporn.com/player_config_json/?vid=<id>&aid=0&domain_id=0&embed=0

That endpoint only returns JSON when the request sends the player's Accept
header (``application/json, text/javascript, */*; q=0.01``); otherwise it
returns an empty list.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``ICEPORN_PROXY`` (or ``--proxy``) overrides, then
the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or
lower case).  SOCKS proxies are normalised to ``socks5h://`` and handled by
``curl``.  ``curl_cffi`` is used as an optional TLS-impersonation fallback.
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
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.iceporn.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HTML_ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,"
    "application/json;q=0.8,*/*;q=0.7"
)
JSON_ACCEPT = "application/json, text/javascript, */*; q=0.01"
PROXY_ENV_VARS = (
    "ICEPORN_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(
    r"/(?:video|embed)/"
    r"(?:(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?|(?P<slug_only>[^/?#]+))"
)
VIDEO_ID_RE = re.compile(r"^\d+$")
HTML_VIDEO_ID_RES = (
    re.compile(r"\bconst\s+id\s*=\s*(\d+)"),
    re.compile(r"\bconst\s+vid\s*=\s*(\d+)"),
    re.compile(r"/api/cover/(\d+)/"),
    re.compile(r"/api/mini-video/(\d+)/"),
    re.compile(r'"video_id"\s*:\s*"?(\d+)'),
    re.compile(r'data-(?:video|content)-id=["\'](\d+)'),
)
PERFORMER_PATH_RE = re.compile(r"/pornstar/(?P<slug>[^/?#]+)")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:iceporn(?:\s*[.\-]?\s*(?:com|club|net|tv))?"
    r"|porn\s+tube|sex\s+videos|xxx\s+videos?"
    r"|free\s+porn\s+(?:videos?|movies?))"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)

QUALITY_HEIGHTS = {"lq": 320, "hq": 720, "4k": 2160}

try:  # pragma: no cover - depends on the host environment
    from curl_cffi import requests as _curl_cffi_requests
except Exception:  # pragma: no cover
    _curl_cffi_requests = None


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


def _normalize_proxy(value: Any) -> Optional[str]:
    """Use remote DNS for SOCKS proxies (curl/socks5h) inside containers."""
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


def _curl_text(
        url: str, proxy: str, accept: str = HTML_ACCEPT,
        referer: Optional[str] = None) -> str:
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
        f"Accept: {accept}",
        "-H",
        "Accept-Language: en-US,en;q=0.9",
        "-H",
        f"Referer: {referer or BASE + '/'}",
        "-w",
        "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "ICEPORN_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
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


def _urllib_text(
        url: str, proxy: Optional[str], accept: str = HTML_ACCEPT,
        referer: Optional[str] = None) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": referer or f"{BASE}/",
        },
    )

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
            "Set ICEPORN_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
        ) from exc

    return body.decode(charset, "replace")


def _curl_cffi_text(
        url: str, accept: str = HTML_ACCEPT,
        referer: Optional[str] = None) -> str:
    """Fetch *url* with Chrome TLS impersonation via optional curl_cffi."""
    if _curl_cffi_requests is None:
        raise ScraperError(
            "IcePorn requested a browser/TLS challenge and curl_cffi is not "
            "installed. Install it with 'python3 -m pip install curl_cffi'."
        )
    try:
        response = _curl_cffi_requests.get(
            url,
            impersonate="chrome",
            timeout=TIMEOUT,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": accept,
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": referer or f"{BASE}/",
            },
        )
    except Exception as exc:  # curl_cffi raises its own request exceptions
        raise ScraperError(f"Request failed for {url}: {exc}") from exc
    if response.status_code >= 400:
        raise ScraperError(
            f"HTTP {response.status_code} for {url}",
            status=response.status_code)
    return response.text


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def http_text(
        url: str, proxy: Optional[str] = None, accept: str = HTML_ACCEPT,
        referer: Optional[str] = None) -> str:
    """GET *url* and return the decoded body, using the configured proxy."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    if proxy:
        # curl handles HTTP(S) and SOCKS proxies, including credentials.
        if shutil.which("curl"):
            return _curl_text(url, proxy, accept, referer)
        if proxy.casefold().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables"
            )
        return _urllib_text(url, proxy, accept, referer)

    try:
        return _urllib_text(url, None, accept, referer)
    except ScraperError as exc:
        # A 403/429/503 usually means a Cloudflare-style browser challenge.
        if exc.status in (403, 429, 503):
            return _curl_cffi_text(url, accept, referer)
        raise


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    body = http_text(
        url, proxy=proxy, accept=JSON_ACCEPT,
        referer=f"{BASE}/")
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    return " ".join(text.split())


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text, flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _first_tag(text: str, name: str) -> Optional[str]:
    match = re.search(rf"<{re.escape(name)}\b[^>]*>", text, re.S | re.I)
    return match.group(0) if match else None


def _anchors(block: str) -> Iterator[Tuple[str, str, str]]:
    """Yield (href, text, attrs) for each anchor in *block*."""
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", block, re.S | re.I):
        attrs = match.group(1)
        href = _attr(attrs, "href") or ""
        if href:
            yield href, _clean_text(match.group(2)), attrs


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    if text.isdigit():
        return int(text)
    match = re.search(r"(?<!\d)(\d{1,2}:\d{2}(?::\d{2})?)(?!\d)", text)
    if not match:
        return None
    parts = [int(part) for part in match.group(1).split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def _parse_relative_date(
        value: Any, today: Optional[_dt.date] = None) -> Optional[str]:
    """Convert IcePorn's "75 days ago" text to an ISO date."""
    text = _clean_text(value)
    if not text:
        return None
    today = today or _dt.datetime.now(_dt.timezone.utc).date()

    lowered = text.casefold()
    if "today" in lowered:
        return today.isoformat()
    if "yesterday" in lowered:
        return (today - _dt.timedelta(days=1)).isoformat()

    # Current pages use "Publish Date: 17.04.2020".
    dotted = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$", text)
    if dotted:
        day, month, year = (int(part) for part in dotted.groups())
        try:
            return _dt.date(year, month, day).isoformat()
        except ValueError:
            return None

    match = re.search(
        r"(?i)\b(\d+)\s*(minute|minutes|hour|hours|day|days|week|weeks|"
        r"month|months|year|years)\b", text)
    if not match:
        iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
        return iso.group(1) if iso else None

    amount = int(match.group(1))
    unit = match.group(2).casefold().rstrip("s")
    if unit == "minute" or unit == "hour":
        days = 0
    elif unit == "week":
        days = amount * 7
    elif unit == "month":
        days = amount * 30
    elif unit == "year":
        days = amount * 365
    else:
        days = amount
    return (today - _dt.timedelta(days=days)).isoformat()


def _dedupe(values: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for value in values:
        text = _clean_text(value)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> Optional[int]:
    """Accept a video id (int/str) or an iceporn video/embed URL."""
    text = str(value).strip()
    if VIDEO_ID_RE.match(text):
        return int(text)
    match = VIDEO_PATH_RE.search(text)
    if not match:
        return None
    raw_id = match.group("id")
    return int(raw_id) if raw_id else None


def video_id_from_html(html_text: str) -> Optional[int]:
    """Read the numeric video id from a watch page (slug-only URLs lack it)."""
    for pattern in HTML_VIDEO_ID_RES:
        match = pattern.search(html_text)
        if match:
            return int(match.group(1))
    return None


def video_url_from(value: Any) -> str:
    """Normalise a video id/URL to a canonical iceporn.com video URL."""
    text = str(value).strip()
    if VIDEO_ID_RE.match(text):
        return f"{BASE}/video/{text}/"
    match = VIDEO_PATH_RE.search(text)
    if match:
        raw_id = match.group("id")
        if raw_id:
            slug = match.group("slug")
            suffix = f"/{slug}" if slug else ""
            return f"{BASE}/video/{raw_id}{suffix}"
        return f"{BASE}/video/{match.group('slug_only')}"
    raise ScraperError(f"Could not find an IcePorn video id or slug in {value!r}")


def player_url(video_id: Any) -> str:
    return (
        f"{BASE}/player_config_json/?vid={int(video_id)}"
        "&aid=0&domain_id=0&embed=0")


def _scene_bottom(html_text: str) -> str:
    """Return the scene's .bottom metadata block, if present."""
    match = re.search(
        r'<div[^>]+class="[^"]*\bbottom\b[^"]*"[^>]*>(.*?)'
        r'(?=<div[^>]+class="[^"]*\bbox_report\b|$)', html_text, re.S | re.I)
    return match.group(1) if match else html_text


def _scene_people(
        html_text: str) -> Tuple[List[Dict[str, str]], Optional[Dict[str, str]],
                                  Optional[Dict[str, str]]]:
    performers: List[Dict[str, str]] = []
    channel = None
    uploader = None
    for href, text, attrs in _anchors(_scene_bottom(html_text)):
        absolute = _absolute_url(href)
        if not absolute:
            continue
        classes = (_attr(attrs, "class") or "").casefold()
        if "/pornstar/" in href and text:
            performers.append({"name": text, "url": absolute})
        elif "/channel/" in href and text:
            name = re.sub(r"(?i)^\s*submitted\s*:\s*", "", text).strip()
            if name:
                channel = {"name": name, "url": absolute}
        elif "/user/" in href and text and "video-pornstars" not in classes:
            name = re.sub(r"(?i)^\s*submitted\s*:\s*", "", text).strip()
            if name:
                uploader = {"name": name, "url": absolute}
    return performers, channel, uploader


def _scene_website(html_text: str) -> Optional[Dict[str, str]]:
    """Return the scene's external Website link as a studio, if it has one."""
    match = re.search(
        r'Website\s*:\s*<a\b([^>]*)>(.*?)</a>',
        _scene_bottom(html_text), re.S | re.I)
    if not match:
        return None
    name = _clean_text(match.group(2))
    href = _attr(match.group(1), "href")
    url = _absolute_url(href)
    if not name or not url:
        return None
    candidate = urllib.parse.urlsplit(url)
    target = urllib.parse.parse_qs(candidate.query).get("link") or []
    if target and target[0].strip():
        url = html.unescape(target[0]).strip()
        candidate = urllib.parse.urlsplit(url)
    host = (candidate.hostname or "").casefold()
    if candidate.scheme not in ("http", "https") or not host:
        return None
    if host == "iceporn.com" or host.endswith(".iceporn.com"):
        return None
    if host.startswith(("iceporn.", "www.iceporn.")):
        return None
    return {"name": name, "url": url}


def _scene_categories(html_text: str) -> List[str]:
    bottom = _scene_bottom(html_text)
    block = _match(
        bottom,
        r'<div[^>]+class="[^"]*\bdata_categories\b[^"]*"[^>]*>(.*?)</div>\s*</div>')
    if not block:
        # The current iceporn.tv page lists categories as /category/ links.
        names = []
        for href, text, attrs in _anchors(bottom):
            classes = (_attr(attrs, "class") or "").casefold()
            if ("/category/" in href and "video-pornstars" not in classes
                    and text):
                names.append(text)
        return _dedupe(names)
    names = []
    for href, text, attrs in _anchors(block):
        classes = (_attr(attrs, "class") or "").casefold()
        if "video-pornstars" in classes or "/pornstar/" in href:
            continue
        if text:
            names.append(text)
    return _dedupe(names)


def _scene_date(html_text: str, today: Any = None) -> Optional[str]:
    value = _match(
        html_text,
        r'Added\s+on\s*:\s*<strong[^>]*>(.*?)</strong>')
    if not value:
        value = _match(html_text, r'Added\s+on\s*:\s*([^<]+)')
    if not value:
        value = _match(
            html_text,
            r'Publish\s+Date\s*:\s*</span>\s*<span[^>]*class="Value"[^>]*>'
            r'(.*?)</span>')
    return _parse_relative_date(value, today)


def parse_scene(
        html_text: str, player: Dict[str, Any], url: str,
        today: Any = None) -> Dict[str, Any]:
    """Convert an IcePorn watch page and optional player JSON to a fragment."""
    player = player if isinstance(player, dict) else {}

    title = _clean_text(player.get("title"))
    if not title:
        title = _match(
            html_text,
            r'<h1[^>]*class="[^"]*\bVideoTitle\b[^"]*"[^>]*>(.*?)</h1>')
    if not title:
        title = _match(
            html_text,
            r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"')
    if not title:
        title = _match(html_text, r"<title>(.*?)</title>")
    title = clean_title(_clean_text(title))
    if not title:
        raise ScraperError("Video has no title")

    image = _absolute_url(player.get("poster"))
    if not image:
        image = _absolute_url(_match(
            html_text,
            r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"'))
    if not image:
        image = _absolute_url(_match(
            html_text,
            r'<meta[^>]+content="([^"]+)"[^>]+property="og:image"'))
    if not image:
        image = _absolute_url(
            _match(html_text, r'<video\b[^>]*\bposter="([^"]+)"'))

    duration = None
    try:
        duration = int(float(player.get("duration")))
    except (TypeError, ValueError):
        duration = _parse_duration(
            player.get("duration_format") or player.get("duration"))
    if duration is None:
        duration = _parse_duration(_match(
            html_text, r'Duration\s*:\s*<strong[^>]*>(.*?)</strong>'))
    if duration is None:
        duration = _parse_duration(_match(
            html_text,
            r'Duration\s*:.*?<span[^>]*class="Value"[^>]*>(.*?)</span>'))

    performers, channel, _uploader = _scene_people(html_text)
    website = _scene_website(html_text)
    tags = _scene_categories(html_text)
    date = _scene_date(html_text, today)

    canonical = (
        _absolute_url(player.get("url"))
        or _absolute_url(_match(
            html_text, r'<link[^>]+rel="canonical"[^>]+href="([^"]+)"'))
        or url
    )

    fragment = {
        "title": title,
        "url": canonical,
        "date": date,
        "image": image,
        "duration": duration,
        "studio": website or channel or {"name": "IcePorn", "url": BASE + "/"},
        "performers": _dedupe_people(performers),
        "tags": [{"name": name} for name in tags],
    }
    return _without_empty(fragment)


def _dedupe_people(people: List[Dict[str, str]]) -> List[Dict[str, str]]:
    seen = set()
    result = []
    for person in people:
        key = (person.get("name") or "").casefold()
        if key and key not in seen:
            seen.add(key)
            result.append(person)
    return result


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a video id, id URL or slug-only URL."""
    video_id = video_id_from(value)
    if video_id is None:
        match = VIDEO_PATH_RE.search(str(value))
        if not match:
            raise ScraperError(f"Could not find an IcePorn video id in {value!r}")
        # Current iceporn.tv watch URLs use /video/<slug> with no numeric id.
        # Read the id from the page before requesting the player config.
        url = _absolute_url(str(value).strip())
        if not url:
            raise ScraperError(f"Could not build an IcePorn URL from {value!r}")
        html_text = http_text(url, referer=f"{BASE}/")
        video_id = video_id_from_html(html_text)
        if video_id is None:
            raise ScraperError(f"Could not find a video id on {url!r}")
    else:
        url = video_url_from(value)
        html_text = http_text(url, referer=f"{BASE}/")
    player: Dict[str, Any] = {}
    try:
        loaded = http_json(player_url(video_id))
    except ScraperError:
        loaded = {}
    if isinstance(loaded, dict):
        player = loaded
    return parse_scene(html_text, player, url)


def parse_scene_list(html_text: str) -> List[Dict[str, Any]]:
    """Parse video cards from an IcePorn search listing."""
    start = html_text.find('id="search_results"')
    block = html_text[start:] if start != -1 else html_text
    for marker in (
            '<div class="pagination"', 'id="bottom_pagination"',
            '<div class="footer"'):
        position = block.find(marker)
        if position != -1:
            block = block[:position]
            break

    scenes = []
    seen = set()
    for match in re.finditer(
            r'<a\b([^>]*\bhref="(?P<href>[^"]*/video/[^"]*)"[^>]*)>(?P<body>.*?)</a>',
            block, re.S | re.I):
        href = html.unescape(match.group("href"))
        video_id = video_id_from(href)
        if video_id is None or video_id in seen:
            continue
        body = match.group("body")
        img = _first_tag(body, "img") or ""
        title = _clean_text(_attr(img, "alt"))
        if not title:
            # The second anchor in each card has a truncated title.
            title = _clean_text(body)
        title = re.sub(r"\s*\.\.\.\s*$", "", title).strip()
        if not title or not img:
            continue
        seen.add(video_id)
        image = _absolute_url(
            _attr(img, "data-original") or _attr(img, "src"))
        duration = _parse_duration(_clean_text(
            _match(body, r'<i[^>]*class="[^"]*time[^"]*"[^>]*>(.*?)</i>')
            or _match(body, r'<span[^>]*class="[^"]*time[^"]*"[^>]*>(.*?)</span>')))
        scenes.append(_without_empty({
            "title": title,
            "url": video_url_from(href),
            "image": image,
            "duration": duration,
        }))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search iceporn.com by title and return matching scene fragments."""
    if not title or not title.strip():
        return []
    query = clean_title(title) or title.strip()
    url = f"{BASE}/search/videos/{urllib.parse.quote_plus(query)}"
    try:
        body = http_text(url)
    except ScraperError as exc:
        # IcePorn returns 404 (with a full "no results" page) when a query has
        # no matches. Treat that as an empty result set instead of failing the
        # whole scrape.
        if exc.status == 404:
            return []
        raise
    scenes = parse_scene_list(body)
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    """Strip site branding and downloader suffix noise from a title."""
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
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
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


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    """Search by title and return the best matching scene fragment."""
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


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (value or "").casefold()).strip("-")


def performer_url_from(value: Any) -> str:
    text = str(value).strip()
    match = PERFORMER_PATH_RE.search(text)
    if match:
        if text.startswith("http"):
            host = (urllib.parse.urlsplit(text).hostname or "").casefold()
            if host.endswith("iceporn.com") or host.endswith(
                    ("iceporn.club", "iceporn.net", "iceporn.tv")):
                return text
            raise ScraperError(f"Not an IcePorn performer URL: {value!r}")
        return f"{BASE}/pornstar/{match.group('slug')}"
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find an IcePorn performer in {value!r}")
    return f"{BASE}/pornstar/{slug}/"


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert an IcePorn pornstar page into a Stash performer fragment."""
    name = ""
    for match in re.finditer(r"<h1([^>]*)>(.*?)</h1>", html_text, re.S | re.I):
        attrs = match.group(1)
        text = _clean_text(match.group(2))
        if "logo" in (_attr(attrs, "class") or "").casefold():
            continue
        if text and text.casefold() not in ("iceporn", "porn"):
            name = text
            break
    name = re.sub(
        r"(?i)\s*:\s*(?:pornstar|channel)\s+videos?\s*$", "", name).strip()
    if not name:
        name = _clean_text(_match(html_text, r"<title>(.*?)</title>"))
        name = re.sub(r"(?i)\s*-\s*pornstar.*$", "", name).strip()
    if not name:
        raise ScraperError("Performer has no name")

    image = None
    avatar = _match(
        html_text,
        r'<div[^>]+class="[^"]*(?:pornstar-avatar|pornstar_avatar|avatar)[^"]*"[^>]*>\s*(<img\b[^>]*>)')
    if avatar:
        image = _absolute_url(_attr(avatar, "src"))
    if not image:
        for tag in re.findall(r"<img\b[^>]*>", html_text, re.I):
            if (_attr(tag, "alt") or "").casefold() == name.casefold():
                image = _absolute_url(_attr(tag, "src"))
                break

    fragment = {
        "name": name,
        "url": url,
        "image": image,
    }
    return _without_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer from a pornstar URL or slug."""
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def _performers_in_page(html_text: str) -> List[Dict[str, str]]:
    performers, _channel, _uploader = _scene_people(html_text)
    return performers


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    """Find a performer by name, preferring the direct /pornstar/<slug> page."""
    cleaned = (name or "").strip()
    if not cleaned:
        return None

    slug = _slugify(cleaned)
    if slug:
        try:
            performer = fetch_performer(slug)
            if normalize_title(performer.get("name", "")) == normalize_title(
                    cleaned):
                return performer
        except ScraperError as exc:
            if exc.status not in (404, None):
                raise

    # Fall back to the cast of matching scenes.
    wanted = normalize_title(cleaned)
    seen = set()
    for scene in search_scenes(cleaned, limit=10)[:5]:
        url = scene.get("url")
        if not url:
            continue
        try:
            html_text = http_text(url)
        except ScraperError:
            continue
        for person in _performers_in_page(html_text):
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
    if url and video_id_from(url) is not None:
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
        return performer_for_name(name) or {}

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
            "date": scene.get("date"),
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
        description="Scrape iceporn.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: ICEPORN_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL or id")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser(
        "performer", help="Print a performer fragment for a URL or slug")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser(
        "performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)

    batch = sub.add_parser("batch", help="Scrape many scene URLs/ids into JSONL")
    batch.add_argument("input", help="Text file with one URL/id per line")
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
                # Never exit without a JSON document: Stash treats an empty
                # result as nil and panics in scrapeSceneURL on recent builds.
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

#!/usr/bin/env python3
"""Scrape scene and performer metadata from stiefmutter.com.

Stiefmutter is a white-label Aylo/YouPorn tube.  Watch pages expose the usual
``playervars`` block (title, poster, duration and ``mediaDefinitions``), while
the scene metadata (channel or model uploader, tagged pornstars, categories and
porntags) is present in the server-rendered HTML::

    https://www.stiefmutter.com/watch/<id>/
    https://en.stiefmutter.com/watch/<id>/
    https://www.stiefmutter.com/embed/<id>/

Only ``/watch/<id>/`` is a valid page; a slug after the id returns 404.  The
``en.`` host is an English language alias and is useful when the main host
localises titles and category labels for your region.

The site is geo-blocked in some countries (Australia, for example, gets an
age/registration notice and every watch URL redirects to the homepage).  When
that happens this scraper raises a clear error; set ``STIEFMUTTER_PROXY`` (or
the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables) to an
HTTP(S) or SOCKS proxy in an allowed region.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  ``curl`` is used for proxied
requests (including SOCKS, normalised to ``socks5h://`` for remote DNS) and
``curl_cffi`` is used as an optional TLS-impersonation fallback.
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
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.stiefmutter.com"
EN_BASE = "https://en.stiefmutter.com"
SEARCH_BASE = EN_BASE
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
    "STIEFMUTTER_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(
    r"https?://(?P<host>(?:www|en|m)\.)?stiefmutter\.com/"
    r"(?:watch|embed)/(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?/?(?:[?#]|$)",
    re.IGNORECASE,
)
VIDEO_REL_RE = re.compile(
    r"^/(?:watch|embed)/(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?/?(?:[?#]|$)",
    re.IGNORECASE)
VIDEO_ID_RE = re.compile(r"^\d+$")
PERFORMER_PATH_RE = re.compile(r"/pornstar/(?P<slug>[^/?#]+)", re.IGNORECASE)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_SUFFIX_RE = re.compile(
    r"(?i)\s*(?:\||-|–|—|at)\s*stiefmutter(?:\.com)?\s*$")
DATA_IMAGE_RE = re.compile(r"^data:", re.IGNORECASE)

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
            "STIEFMUTTER_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            "Set STIEFMUTTER_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
        ) from exc

    return body.decode(charset, "replace")


def _curl_cffi_text(
        url: str, accept: str = HTML_ACCEPT,
        referer: Optional[str] = None) -> str:
    """Fetch *url* with Chrome TLS impersonation via optional curl_cffi."""
    if _curl_cffi_requests is None:
        raise ScraperError(
            "Stiefmutter requested a browser/TLS challenge and curl_cffi is not "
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
    if not text or DATA_IMAGE_RE.match(text):
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _image_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    url = _absolute_url(value, base)
    if not url or DATA_IMAGE_RE.match(url):
        return None
    return url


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


def _parse_iso_duration(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    match = re.fullmatch(
        r"P(?:(?P<days>\d+)D)?T?"
        r"(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?"
        r"(?:(?P<seconds>\d+(?:\.\d+)?)S)?",
        text, re.I)
    if not match:
        return None
    parts = {key: float(val or 0) for key, val in match.groupdict().items()}
    total = (
        parts["days"] * 86400 + parts["hours"] * 3600
        + parts["minutes"] * 60 + parts["seconds"])
    return int(total) if total else None


_MONTHS = {
    "jan": 1, "january": 1, "januar": 1,
    "feb": 2, "february": 2, "februar": 2,
    "mar": 3, "march": 3, "märz": 3, "maerz": 3,
    "apr": 4, "april": 4,
    "may": 5, "mai": 5,
    "jun": 6, "june": 6, "juni": 6,
    "jul": 7, "july": 7, "juli": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "oktober": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12, "dezember": 12,
}


def _parse_date(value: Any) -> Optional[str]:
    """Return an ISO ``YYYY-MM-DD`` date from ISO or English/German text."""
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", text)
    if match:
        year, month, day = (int(part) for part in match.groups())
        if 1 <= month <= 12 and 1 <= day <= 31:
            return f"{year:04d}-{month:02d}-{day:02d}"
    match = re.search(
        r"(?i)\b(" + "|".join(_MONTHS) + r")\.?\s+(\d{1,2}),?\s+(\d{4})\b",
        text)
    if match:
        month = _MONTHS[match.group(1).casefold()]
        return f"{int(match.group(3)):04d}-{month:02d}-{int(match.group(2)):02d}"
    match = re.search(
        r"(?i)\b(\d{1,2})\.?\s*(" + "|".join(_MONTHS) + r")\.?\s+(\d{4})\b",
        text)
    if match:
        month = _MONTHS[match.group(2).casefold()]
        return f"{int(match.group(3)):04d}-{month:02d}-{int(match.group(1)):02d}"
    return None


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


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (value or "").casefold()).strip("-")


def _is_site_host(host: str) -> bool:
    host = (host or "").casefold()
    return host == "stiefmutter.com" or host.endswith(".stiefmutter.com")


def _is_geo_block(html_text: str) -> bool:
    """True when the site served its regional registration/age notice."""
    return (
        "checkMyAgeWrapper" in html_text
        or "not currently accepting new account registrations" in html_text
        or "page_params.page_name = 'home'" in html_text
    )


def _geo_block_error() -> ScraperError:
    return ScraperError(
        "Stiefmutter returned its homepage/registration notice instead of the "
        "requested content. The page may be unavailable, or the site is "
        "geo-blocked in this region (Australia, for example). Set "
        "STIEFMUTTER_PROXY, HTTPS_PROXY or HTTP_PROXY to a proxy in an "
        "allowed region.")


def _canonical_host(host: str) -> str:
    host = (host or "").casefold()
    if host.startswith("en."):
        return "en.stiefmutter.com"
    return "www.stiefmutter.com"


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> Optional[str]:
    """Accept a numeric video id or a stiefmutter watch/embed URL."""
    text = str(value or "").strip()
    if VIDEO_ID_RE.match(text):
        return text
    match = VIDEO_PATH_RE.search(text) or VIDEO_REL_RE.search(text)
    return match.group("id") if match else None


def video_url_from(value: Any) -> str:
    """Normalise a video id/URL to a canonical watch URL."""
    text = str(value or "").strip()
    if VIDEO_ID_RE.match(text):
        return f"{BASE}/watch/{text}/"
    match = VIDEO_PATH_RE.search(text)
    if match:
        host = _canonical_host(match.group("host") or "")
        return f"https://{host}/watch/{match.group('id')}/"
    match = VIDEO_REL_RE.search(text)
    if match:
        return f"{BASE}/watch/{match.group('id')}/"
    raise ScraperError(f"Could not find a Stiefmutter video id in {value!r}")


def _watch_block(html_text: str) -> str:
    """Return the scene metadata region, excluding related-video cards."""
    start = html_text.find('id="watch-container"')
    if start == -1:
        return ""
    start = html_text.rfind("<", 0, start) if start else start
    end_positions = []
    for marker in ('id="feature_tabs"', 'id="relatedVideosWrapper"'):
        pos = html_text.find(marker, start)
        if pos != -1:
            end_positions.append(pos)
    end = min(end_positions) if end_positions else len(html_text)
    return html_text[start:end]


def _uploader_block(block: str) -> str:
    start = block.find('class="video-uploaderInfoWrapper"')
    if start == -1:
        return ""
    start = block.rfind("<", 0, start) if start else start
    end_positions = []
    for marker in ("suggestPornstarTemplate", 'id="feature_tabs"'):
        pos = block.find(marker, start)
        if pos != -1:
            end_positions.append(pos)
    end = min(end_positions) if end_positions else len(block)
    return block[start:end]


def _scene_uploader(block: str) -> Optional[Dict[str, Any]]:
    """Return ``{"kind": "studio"|"performer", "name", "url"}``."""
    uploader_block = _uploader_block(block)
    if not uploader_block:
        return None
    match = re.search(
        r'<div[^>]*class="[^"]*\bsubmitByLink\b[^"]*"[^>]*>'
        r"\s*<a\b([^>]*)>(.*?)</a>",
        uploader_block, re.S | re.I)
    if not match:
        return None
    attrs, body = match.group(1), match.group(2)
    href = _attr(attrs, "href")
    name = _clean_text(body)
    if not href or not name:
        return None
    absolute = _absolute_url(href)
    path = urllib.parse.urlsplit(href).path
    kind = "studio" if path.startswith("/channel/") else "performer"
    return {"kind": kind, "name": name, "url": absolute, "_path": path}


def _scene_performers(
        block: str, uploader: Optional[Dict[str, Any]]) -> List[Dict[str, str]]:
    people: List[Tuple[str, str]] = []
    if uploader and uploader.get("kind") == "performer":
        people.append((uploader["name"], uploader.get("url") or ""))
    for href, text, _attrs in _anchors(block):
        path = urllib.parse.urlsplit(href).path
        if not text:
            continue
        if path.startswith("/pornstar/") or path.startswith("/amateur/"):
            absolute = _absolute_url(href)
            if absolute:
                people.append((text, absolute))
    seen = set()
    result = []
    for name, absolute in people:
        name = re.sub(r"[\s,;]+$", "", name).strip()
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            result.append({"name": name, "url": absolute})
    return result


def _scene_tags(block: str) -> List[str]:
    names = []
    for href, text, _attrs in _anchors(block):
        path = urllib.parse.unquote(urllib.parse.urlsplit(href).path)
        if not text:
            continue
        if path.startswith("/category/") or path.startswith("/porntags/"):
            names.append(text)
    return _dedupe(names)


def _scene_details(block: str) -> Optional[str]:
    for pattern in (
            r'<div[^>]*class="[^"]*\bvideo-description\b[^"]*"[^>]*>(.*?)</div>',
            r'<div[^>]*id=["\']videoDescription["\'][^>]*>(.*?)</div>',
            r'<div[^>]*class="[^"]*\bvideoDescription\b[^"]*"[^>]*>(.*?)</div>'):
        text = _clean_text(_match(block, pattern))
        if text:
            return text
    return None


def _is_seo_description(value: Any) -> bool:
    """True for Aylo's auto-generated "watch ... online" meta description."""
    text = _clean_text(value).casefold()
    return (
        not text
        or "stiefmutter.com" in text
        or "online on stiefmutter" in text
        or ("guarda " in text and " online su " in text)
        or text.startswith("watch ")
    )


def _meta_description(html_text: str) -> Optional[str]:
    for pattern in (
            r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)["\']',
            r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+name=["\']description["\']',
            r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']*)["\']',
            r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+property=["\']og:description["\']'):
        text = _clean_text(_match(html_text, pattern))
        if text:
            return text
    return None


def parse_playervars(html_text: str) -> Dict[str, Any]:
    """Parse the ``playervars: { ... }`` object from a watch page."""
    match = re.search(r"\bplayervars\s*:\s*", html_text)
    if not match:
        raise ScraperError(
            "Stiefmutter player configuration (playervars) was not found; "
            "the page may be a geo-block notice or the video may be removed")
    remainder = html_text[match.end():].lstrip()
    try:
        data, _end = json.JSONDecoder().raw_decode(remainder)
    except json.JSONDecodeError as exc:
        raise ScraperError(
            f"Could not parse Stiefmutter playervars: {exc}") from exc
    if not isinstance(data, dict):
        raise ScraperError("Stiefmutter playervars was not a JSON object")
    return data


def parse_json_ld(html_text: str) -> Dict[str, Any]:
    """Return the first schema.org VideoObject (or ImageObject) on the page."""
    found = {}
    for match in re.finditer(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>'
            r"(.*?)</script>",
            html_text, re.S | re.I):
        raw = html.unescape(match.group(1)).strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            if isinstance(graph, list):
                items.extend(graph)
            if item.get("@type") in ("VideoObject", "ImageObject"):
                if item.get("@type") == "VideoObject" or not found:
                    found = item
    return found if isinstance(found, dict) else {}


def parse_scene(
        html_text: str, player: Dict[str, Any], url: str) -> Dict[str, Any]:
    """Convert a Stiefmutter watch page and playervars into a scene fragment."""
    player = player if isinstance(player, dict) else {}
    block = _watch_block(html_text) or html_text
    json_ld = parse_json_ld(html_text)

    title = _clean_text(_match(
        block, r'<h1[^>]*class="[^"]*\bvideoTitle\b[^"]*"[^>]*>(.*?)</h1>'))
    if not title:
        title = _clean_text(json_ld.get("name"))
    if not title:
        title = _clean_text(_match(
            html_text, r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"'))
    if not title:
        title = _clean_text(player.get("video_title"))
    if not title:
        raise ScraperError("Video has no title")
    title = SITE_SUFFIX_RE.sub("", title).strip()

    image = (
        _image_url(player.get("image_url"))
        or _image_url(json_ld.get("thumbnailUrl") or json_ld.get("thumbnail"))
        or _image_url(_match(
            html_text,
            r'<meta[^>]+property="og:image"[^>]+content="([^"]*)"'))
    )

    duration = None
    try:
        duration = int(float(player.get("video_duration")))
    except (TypeError, ValueError):
        duration = _parse_iso_duration(json_ld.get("duration"))
    if duration is None:
        duration = _parse_duration(_match(
            html_text, r'<meta[^>]+property="video:duration"[^>]+content="([^"]*)"'))
    if duration is None:
        duration = _parse_duration(_match(
            block, r'<div[^>]*class="[^"]*\bvideo-duration\b[^"]*"[^>]*>(.*?)</div>'))

    date = _parse_date(json_ld.get("uploadDate") or json_ld.get("datePublished"))
    if not date:
        date = _parse_date(_match(
            block, r'<span[^>]*class="[^"]*\bpublishedDate\b[^"]*"[^>]*>(.*?)</span>'))

    uploader = _scene_uploader(block)
    performers = _scene_performers(block, uploader)
    tags = _scene_tags(block)
    details = _scene_details(block)
    if not details:
        meta_description = _meta_description(html_text)
        if meta_description and not _is_seo_description(meta_description):
            details = meta_description

    studio = None
    if uploader and uploader.get("kind") == "studio":
        studio = {"name": uploader["name"], "url": uploader.get("url")}

    canonical = (
        _absolute_url(_match(
            html_text, r'<link[^>]+rel="canonical"[^>]+href="([^"]+)"'))
        or _absolute_url(_match(
            html_text, r'<meta[^>]+property="og:url"[^>]+content="([^"]*)"'))
        or url
    )

    fragment = {
        "title": title,
        "url": canonical,
        "image": image,
        "duration": duration,
        "date": date,
        "details": details,
        "studio": studio,
        "performers": performers,
        "tags": [{"name": name} for name in tags],
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a video id or URL."""
    video_id = video_id_from(value)
    if video_id is None:
        raise ScraperError(f"Could not find a Stiefmutter video id in {value!r}")
    url = video_url_from(value)
    html_text = http_text(url, referer=f"{BASE}/")
    if 'id="watch-container"' not in html_text:
        if _is_geo_block(html_text):
            raise _geo_block_error()
        raise ScraperError(
            f"Stiefmutter video page for {video_id} did not contain the watch "
            "container; the video may be unavailable")
    player = parse_playervars(html_text)
    return parse_scene(html_text, player, url)


def parse_scene_list(html_text: str) -> List[Dict[str, Any]]:
    """Parse video cards from a Stiefmutter search/listing page."""
    scenes = []
    seen = set()
    for match in re.finditer(
            r"<article\b([^>]*)>(.*?)</article>", html_text, re.S | re.I):
        attrs, body = match.group(1), match.group(2)
        video_id = _attr(attrs, "data-video-id")
        if not video_id or not VIDEO_ID_RE.match(video_id) or video_id in seen:
            continue
        href = _attr(
            _first_tag(body, "a") or "", "href") or ""
        title = _clean_text(_match(
            body,
            r'<a[^>]*class="[^"]*\bvideo-title-text\b[^"]*"[^>]*>(.*?)</a>'))
        if not title:
            title = _clean_text(_attr(attrs, "aria-label"))
        if not title:
            continue
        img = _first_tag(body, "img") or ""
        image = _image_url(
            _attr(img, "data-src") or _attr(img, "data-poster")
            or _attr(img, "src"))
        duration = _parse_duration(_clean_text(_match(
            body,
            r'<div[^>]*class="[^"]*\bvideo-duration\b[^"]*"[^>]*>(.*?)</div>')))
        seen.add(video_id)
        scenes.append(_without_empty({
            "title": title,
            "url": video_url_from(href) if href else video_url_from(video_id),
            "image": image,
            "duration": duration,
        }))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search stiefmutter.com by title and return matching scene fragments."""
    query = (title or "").strip()
    if not query:
        return []
    url = f"{SEARCH_BASE}/search/?" + urllib.parse.urlencode({"query": query})
    try:
        html_text = http_text(url)
    except ScraperError as exc:
        # A no-result search returns 404; that is not a scraper failure.
        if exc.status in (404, 429, 503):
            return []
        raise
    if _is_geo_block(html_text) and "video-box" not in html_text:
        raise _geo_block_error()
    scenes = parse_scene_list(html_text)
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    """Strip site branding, downloader suffix noise and file extensions."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)\b)+\s*$",
        "", text)
    text = SITE_SUFFIX_RE.sub("", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    text = re.sub(r"[\s\-–—_|:,]+$", "", text)
    text = re.sub(r"^[\s\-–—_|:,]+", "", text)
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


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    match = PERFORMER_PATH_RE.search(text)
    if match:
        if text.startswith("http"):
            host = urllib.parse.urlsplit(text).hostname or ""
            if not _is_site_host(host):
                raise ScraperError(f"Not a Stiefmutter performer URL: {value!r}")
            return text.rstrip("/") + "/"
        return f"{BASE}/pornstar/{match.group('slug')}/"
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a Stiefmutter performer in {value!r}")
    return f"{BASE}/pornstar/{slug}/"


def _profile_info(html_text: str) -> Dict[str, str]:
    info = {}
    for match in re.finditer(
            r'<p[^>]*class="[^"]*\binfo-stat-label\b[^"]*"[^>]*>(.*?)</p>'
            r'\s*<p[^>]*class="[^"]*\binfo-stat-data\b[^"]*"[^>]*>(.*?)</p>',
            html_text, re.S | re.I):
        label = _clean_text(match.group(1)).casefold()
        value = _clean_text(match.group(2))
        if label and value:
            info[label] = value
    return info


def _parse_height(value: str) -> Optional[str]:
    text = _clean_text(value)
    match = re.search(r"\((\d{2,3})\s*cm\)", text, re.I)
    if match:
        return str(int(match.group(1)))
    match = re.search(r"(\d+)\s*ft\s*(\d+)\s*in", text, re.I)
    if match:
        return str(round(int(match.group(1)) * 30.48
                         + int(match.group(2)) * 2.54))
    return None


def _parse_performer_country(value: str) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    parts = [part.strip() for part in text.split(",") if part.strip()]
    return parts[-1] if parts else text


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a Stiefmutter pornstar page into a Stash performer fragment."""
    name = _clean_text(_match(
        html_text, r'<h1[^>]*class="[^"]*\bname-title\b[^"]*"[^>]*>(.*?)</h1>'))
    if not name:
        name = _clean_text(_match(html_text, r"<h1[^>]*>(.*?)</h1>"))
    if not name:
        name = _clean_text(_match(html_text, r"<title>(.*?)</title>"))
    name = re.sub(r"(?i)\s+\(?\d+\)?\s*$", "", name).strip()
    name = re.sub(
        r"(?i)\s+(?:porn\s+videos?|pornstar)\b.*$", "", name).strip()
    name = re.sub(r"(?i)\s+at\s+stiefmutter.*$", "", name).strip()
    if not name or name.casefold() in ("stiefmutter", "404"):
        raise ScraperError("Performer has no name")

    avatar_block = _match(
        html_text,
        r'<div[^>]*class="[^"]*\bavatar-wrapper\b[^"]*"[^>]*>(.*?)</div>',
        re.S | re.I)
    avatar = _first_tag(avatar_block or "", "img") or ""
    image = _image_url(
        _attr(avatar, "data-src") or _attr(avatar, "src"))
    if not image:
        image = _image_url(_match(
            html_text, r'<meta[^>]+property="og:image"[^>]+content="([^"]*)"'))

    details = _clean_text(_match(
        html_text,
        r'<div[^>]*class="[^"]*\bprofile-bio\b[^"]*"[^>]*>(.*?)</div>',
        re.S | re.I))
    info = _profile_info(html_text)

    aliases = info.get("performer aka") or info.get("aliases") or info.get("aka")
    if aliases:
        aliases = ", ".join(_dedupe(
            part.strip() for part in re.split(r"[,;]", aliases)))

    birthdate = _parse_date(
        info.get("date of birth") or info.get("birthdate") or info.get("born"))

    fragment = {
        "name": name,
        "url": url,
        "image": image,
        "details": details or None,
        "aliases": aliases or None,
        "birthdate": birthdate,
        "ethnicity": info.get("ethnicity"),
        "country": _parse_performer_country(
            info.get("birth place") or info.get("country") or ""),
        "eye_color": info.get("eye color") or info.get("eyes"),
        "hair_color": info.get("hair") or info.get("hair color"),
        "height": _parse_height(info.get("height") or ""),
        "measurements": info.get("measurements"),
        "fake_tits": info.get("breast type"),
        "career_length": info.get("years active"),
        "tattoos": info.get("tattoos"),
        "piercings": info.get("piercings"),
        "gender": info.get("gender"),
    }
    return _without_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer from a pornstar URL or slug."""
    url = performer_url_from(value)
    html_text = http_text(url, referer=f"{BASE}/")
    if 'class="name-title"' not in html_text:
        if _is_geo_block(html_text):
            raise _geo_block_error()
        raise ScraperError(
            f"Stiefmutter performer page for {url} did not contain a profile")
    return parse_performer(html_text, url)


def _name_matches(candidate: str, wanted: str) -> bool:
    left = normalize_title(candidate)
    right = normalize_title(wanted)
    return bool(left and right and (left == right or left.startswith(right)
                                    or right.startswith(left)))


def _performers_from_search(name: str) -> List[Dict[str, str]]:
    query = (name or "").strip()
    if not query:
        return []
    url = f"{SEARCH_BASE}/search/?" + urllib.parse.urlencode({"query": query})
    try:
        html_text = http_text(url)
    except ScraperError:
        return []
    people = []
    seen = set()
    for href, text, _attrs in _anchors(html_text):
        path = urllib.parse.urlsplit(href).path
        if not path.startswith("/pornstar/") or not text:
            continue
        if not _name_matches(text, query):
            continue
        absolute = _absolute_url(href)
        if not absolute or absolute in seen:
            continue
        seen.add(absolute)
        people.append({"name": text, "url": absolute})
    return people


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Return matching performer fragment(s) for a name."""
    cleaned = (name or "").strip()
    if not cleaned:
        return []
    slug = _slugify(cleaned)
    if slug:
        try:
            performer = fetch_performer(f"{BASE}/pornstar/{slug}/")
            if _name_matches(str(performer.get("name") or ""), cleaned):
                return [performer][:limit]
        except ScraperError as exc:
            if exc.status not in (404, None):
                raise
    results = []
    for person in _performers_from_search(cleaned):
        try:
            performer = fetch_performer(person["url"])
        except ScraperError as exc:
            if exc.status in (404, None):
                continue
            raise
        if _name_matches(str(performer.get("name") or ""), cleaned):
            results.append(performer)
        if len(results) >= limit:
            break
    return results


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    """Find the best matching performer by name."""
    results = search_performers(name, limit=1)
    return results[0] if results else None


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
        description="Scrape stiefmutter.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: STIEFMUTTER_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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


def parse_stash_input(raw: str) -> Dict[str, Any]:
    """Parse Stash's script-scraper stdin, tolerating unescaped quotes.

    Stash sends a JSON object, but some scene names reach the script with inner
    double quotes left unescaped (for example
    ``FAMILYXXX - "My Hot Stepmom..."``), which makes ``json.loads`` fail.
    Recover the name/url/title value from the raw object in that case.
    """
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ScraperError("Stash input must be a JSON object")
        return payload
    except json.JSONDecodeError:
        for key in ("url", "name", "title", "filename"):
            match = re.search(
                r'"%s"\s*:\s*"(.*)"\s*}\s*$' % re.escape(key), raw, re.S)
            if not match:
                continue
            value = match.group(1)
            try:
                value = json.loads(f'"{value}"')
            except (ValueError, TypeError):
                pass
            return {key: value}
        raise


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
            payload = parse_stash_input(sys.stdin.read())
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

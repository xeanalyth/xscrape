#!/usr/bin/env python3
"""Scrape scene and performer metadata from 12milf.com.

12milf is a WordPress site using the KingTube theme and the Clean Tube Player
plugin.  A scene page contains:

* the title, description, upload date, poster and duration in schema.org
  ``VideoObject`` markup (both microdata and a JSON-LD block);
* a Clean Tube Player iframe whose ``q=`` parameter is base64 encoded HTML
  containing every MP4 source (240p, 360p, 480p and 720p);
* category (``/c/``), tag (``/tag/``) and actor (``/actor/``) links.

The first request can return a tiny "Pagina laden" timezone gate.  Requests
therefore always send ``tm_ads_visitor_timezone=Europe/Berlin``, normalise the
host to ``www.12milf.com`` and retry once through curl_cffi if a gate is still
returned.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``, ``formats``, ``performer``,
  ``performers``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``TWELVEMILF_PROXY`` (or ``--proxy``) overrides,
then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables
(upper or lower case).  ``socks5://`` is normalised to ``socks5h://`` and
handled by ``curl``.  ``curl_cffi`` is an optional TLS-impersonation fallback.
"""

from __future__ import annotations

import argparse
import base64
import datetime as _dt
import html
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
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.12milf.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HTML_ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,"
    "application/json;q=0.8,*/*;q=0.7"
)
JSON_ACCEPT = "application/json, text/javascript, */*; q=0.01"
TIMEZONE = "Europe/Berlin"
TIMEZONE_COOKIE = f"tm_ads_visitor_timezone={TIMEZONE}"
PROXY_ENV_VARS = (
    "TWELVEMILF_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
STUDIO = {"name": "12MILF"}

LANG_CODES = {
    "bg", "cs", "da", "de", "el", "es", "fi", "fr", "hu", "it", "nl",
    "no", "pl", "pt", "ro", "sr", "sk", "sl", "sv",
}
RESERVED_PATHS = {
    "actor", "actors", "categories", "contact", "dmca-en", "feed",
    "page", "search", "tag", "tags", "term-of-service", "o", "wp-admin",
    "wp-content", "wp-json", "wp-login", "video-images",
}
VIDEO_PATH_RE = re.compile(r"/(?:actor|actors)/(?P<slug>[^/?#]+)")
POST_IFRAME_RE = re.compile(
    r"<iframe\b[^>]*\bsrc=([\"'])(?P<src>[^\"']*player-x\.php[^\"']*)\1",
    re.S | re.I)
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:12\s*milf(?:\s*[.\-]?\s*com)?|milf\s+porn"
    r"|porno?\s+movies?|sex\s+videos?)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)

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


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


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


def _headers(accept: str, referer: Optional[str] = None) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or f"{BASE}/",
        "Cookie": TIMEZONE_COOKIE,
    }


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
        "-H",
        f"Cookie: {TIMEZONE_COOKIE}",
        "-w",
        "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "TWELVEMILF_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
        url, headers=_headers(accept, referer))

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
            "Set TWELVEMILF_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
        ) from exc

    return body.decode(charset, "replace")


def _curl_cffi_text(
        url: str, accept: str = HTML_ACCEPT,
        referer: Optional[str] = None,
        proxy: Optional[str] = None) -> str:
    """Fetch *url* with Chrome TLS impersonation via optional curl_cffi."""
    if _curl_cffi_requests is None:
        raise ScraperError(
            "12milf requested a browser/TLS challenge and curl_cffi is not "
            "installed. Install it with 'python3 -m pip install curl_cffi'."
        )
    kwargs: Dict[str, Any] = {}
    if proxy:
        kwargs["proxies"] = {"http": proxy, "https": proxy}
    try:
        response = _curl_cffi_requests.get(
            url,
            impersonate="chrome",
            timeout=TIMEOUT,
            headers=_headers(accept, referer),
            **kwargs,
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


def is_timezone_gate(body: str) -> bool:
    """Return True for the small "Pagina laden" timezone-gate document."""
    if not body or len(body) > 8192:
        return False
    lowered = body.casefold()
    return (
        "pagina laden" in lowered
        or "tm_ads_visitor_timezone" in lowered
        or ("location.reload" in lowered and "<video" not in lowered)
    )


def http_text(
        url: str, proxy: Optional[str] = None, accept: str = HTML_ACCEPT,
        referer: Optional[str] = None) -> str:
    """GET *url* and return the decoded body, using the configured proxy."""
    url = normalize_url(url)
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    def fetch_once() -> str:
        if proxy:
            # curl handles HTTP(S) and SOCKS proxies, including credentials.
            if shutil.which("curl"):
                return _curl_text(url, proxy, accept, referer)
            if proxy.casefold().startswith("socks"):
                raise ScraperError(
                    "curl is required for SOCKS proxies; install curl or unset "
                    "the proxy environment variables"
                )
            return _urllib_text(url, proxy, accept, referer)
        try:
            return _urllib_text(url, None, accept, referer)
        except ScraperError as exc:
            if exc.status not in (403, 429, 503):
                raise
            return _curl_cffi_text(url, accept, referer)

    body = ""
    for attempt in range(3):
        try:
            body = fetch_once()
            break
        except ScraperError as exc:
            if exc.status not in (429, 503) or attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))

    if is_timezone_gate(body):
        # The cookie is sent on every request, but a cached gate can still be
        # returned.  A fresh browser-impersonated request is the reliable fix.
        body = _curl_cffi_text(url, accept, referer, proxy)

    if is_timezone_gate(body):
        raise ScraperError(
            "The site returned its timezone gate even with "
            f"{TIMEZONE_COOKIE}; set the cookie manually or retry later.")
    return body


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    body = http_text(url, proxy=proxy, accept=JSON_ACCEPT, referer=f"{BASE}/")
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc


# ---------------------------------------------------------------------------
# URL and text helpers
# ---------------------------------------------------------------------------


def normalize_url(value: Any) -> str:
    """Return a canonical 12milf URL, forcing the www host."""
    text = html.unescape(str(value or "")).strip()
    if not text:
        raise ScraperError("URL is empty")
    if text.startswith("//"):
        text = "https:" + text
    if "://" not in text:
        text = "https://" + text
    parts = urllib.parse.urlsplit(text)
    host = (parts.hostname or "").casefold()
    if host == "12milf.com" or host == "www.12milf.com" or host.endswith(
            ".12milf.com"):
        netloc = "www.12milf.com"
    else:
        netloc = parts.netloc
    return urllib.parse.urlunsplit(
        ("https", netloc, parts.path or "/", parts.query, ""))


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
        rf"\b{re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "", re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _meta_content(text: str, key: str) -> Optional[str]:
    for tag in re.findall(r"<meta\b[^>]*>", text or "", re.I):
        values = {
            _attr(tag, "itemprop"),
            _attr(tag, "property"),
            _attr(tag, "name"),
        }
        if key in values:
            return _attr(tag, "content")
    return None


def _anchors(block: str) -> Iterator[Tuple[str, str, str]]:
    """Yield (href, text, attrs) for each anchor in *block*."""
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", block or "", re.S | re.I):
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


def _dedupe_people(people: List[Dict[str, str]]) -> List[Dict[str, str]]:
    seen = set()
    result = []
    for person in people:
        key = (person.get("name") or "").casefold()
        if key and key not in seen:
            seen.add(key)
            result.append(person)
    return result


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


def _parse_duration(value: Any) -> Optional[int]:
    """Parse ISO 8601 durations, seconds and mm:ss/hh:mm:ss strings."""
    text = _clean_text(value)
    if not text:
        return None
    iso = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        text, re.I)
    if iso:
        days, hours, minutes, seconds = iso.groups()
        return int(
            int(days or 0) * 86400 + int(hours or 0) * 3600
            + int(minutes or 0) * 60 + float(seconds or 0))
    if text.isdigit():
        return int(text)
    match = re.search(r"(?<!\d)(\d{1,2}:\d{2}(?::\d{2})?)(?!\d)", text)
    if not match:
        return None
    parts = [int(part) for part in match.group(1).split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def _iso_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    match = re.search(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)", text)
    if match:
        return match.group(1)
    # WordPress may use a Unix timestamp in a data attribute.
    if text.isdigit() and len(text) == 10:
        try:
            return _dt.datetime.fromtimestamp(
                int(text), _dt.timezone.utc).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _json_ld_nodes(text: str) -> List[Dict[str, Any]]:
    nodes: List[Dict[str, Any]] = []
    for match in re.finditer(
            r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
            text or "", re.S | re.I):
        raw = html.unescape(match.group(1)).strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            nodes.extend(node for node in data["@graph"]
                         if isinstance(node, dict))
        elif isinstance(data, dict):
            nodes.append(data)
        elif isinstance(data, list):
            nodes.extend(node for node in data if isinstance(node, dict))
    return nodes


def _video_ld(text: str) -> Dict[str, Any]:
    for node in _json_ld_nodes(text):
        kind = node.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "VideoObject" in kinds:
            return node
    return {}


def _canonical_url(text: str, fallback: str) -> str:
    for key in ("og:url", "twitter:url"):
        value = _meta_content(text, key)
        if value:
            return normalize_url(value)
    link = re.search(
        r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)',
        text or "", re.I)
    if link:
        return normalize_url(link.group(1))
    return fallback


# ---------------------------------------------------------------------------
# Player (Clean Tube Player) decoding
# ---------------------------------------------------------------------------

_TAG_RE = re.compile(r"<[^>]+>")


def _b64decode(value: str) -> str:
    text = urllib.parse.unquote(html.unescape(value or "")).strip()
    if not text:
        return ""
    text += "=" * (-len(text) % 4)
    try:
        return base64.b64decode(text).decode("utf-8", "replace")
    except (ValueError, TypeError):
        return ""


def decode_player_payload(iframe_src: str) -> str:
    """Decode the ``q=`` parameter of a Clean Tube Player iframe."""
    src = html.unescape(iframe_src or "")
    parsed = urllib.parse.urlsplit(src)
    query = urllib.parse.parse_qs(parsed.query)
    encoded = (query.get("q") or [""])[0]
    if not encoded:
        return ""
    decoded = _b64decode(encoded)
    if not decoded:
        return ""
    # The payload is normally post_id=...&type=video&tag=<urlencoded HTML>.
    if decoded.lstrip().startswith("<"):
        return html.unescape(decoded)
    fields = urllib.parse.parse_qs(decoded, keep_blank_values=True)
    tag = (fields.get("tag") or [""])[0]
    return html.unescape(tag) if tag else ""


def _height_from(value: Optional[str]) -> Optional[int]:
    for match in re.finditer(r"(?<!\d)(\d{3,4})p(?!\d)", value or "", re.I):
        height = int(match.group(1))
        if 100 <= height <= 4320:
            return height
    return None


def parse_player_sources(player_html: str) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Return (formats, poster) from decoded player HTML."""
    formats: List[Dict[str, Any]] = []
    seen = set()
    poster = None
    for tag in re.findall(r"<video\b[^>]*>", player_html or "", re.I):
        poster = _attr(tag, "poster") or poster
    for tag in re.findall(r"<source\b[^>]*>", player_html or "", re.I):
        src = _attr(tag, "src")
        if not src:
            continue
        src = html.unescape(src).strip()
        if src in seen:
            continue
        seen.add(src)
        label = _attr(tag, "label") or ""
        height = _height_from(label) or _height_from(src)
        fmt: Dict[str, Any] = {
            "url": src,
            "format_id": label or (f"{height}p" if height else "source"),
            "ext": "mp4",
        }
        if height:
            fmt["height"] = height
            fmt["format_note"] = f"{height}p"
        formats.append(fmt)
    formats.sort(key=lambda fmt: fmt.get("height") or 0)
    return formats, poster


def player_from_page(text: str) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Find the player iframe in a scene page and decode all its sources."""
    for match in POST_IFRAME_RE.finditer(text or ""):
        player_html = decode_player_payload(match.group("src"))
        if player_html:
            formats, poster = parse_player_sources(player_html)
            if formats:
                return formats, poster
    return [], None


def player_embed_url(text: str) -> Optional[str]:
    match = POST_IFRAME_RE.search(text or "")
    return html.unescape(match.group("src")) if match else None


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def post_id_from(text: str) -> Optional[int]:
    for pattern in (
            r'<article[^>]+\bid="post-(\d+)"',
            r'\bdata-post-id="(\d+)"',
            r'<body[^>]+class="[^"]*\bpost-(\d+)\b'):
        match = re.search(pattern, text or "", re.I)
        if match:
            return int(match.group(1))
    embed = player_embed_url(text)
    if embed:
        decoded = decode_player_payload(embed)
        match = re.search(r'post_id=(\d+)', decoded)
        if match:
            return int(match.group(1))
    return None


def post_slug_from(value: Any) -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if "://" not in text and not text.startswith("/"):
        if re.match(r"(?i)^(?:www\.)?12milf\.com(?:/|$)", text):
            text = "https://" + text
        else:
            text = "/" + text
    path = urllib.parse.urlsplit(
        text if "://" in text else "https://www.12milf.com" + text).path
    parts = [part for part in path.split("/") if part]
    if len(parts) == 2 and parts[0] in LANG_CODES:
        return parts[1]
    if len(parts) == 1:
        return parts[0]
    return None


def is_post_url(value: Any) -> bool:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return False
    if "://" not in text and not text.startswith("/"):
        if re.match(r"(?i)^(?:www\.)?12milf\.com(?:/|$)", text):
            text = "https://" + text
        else:
            text = "https://www.12milf.com/" + text
    parts = urllib.parse.urlsplit(
        text if "://" in text else "https://www.12milf.com" + text)
    segments = [part for part in parts.path.split("/") if part]
    if len(segments) == 2 and segments[0] in LANG_CODES:
        slug = segments[1]
    elif len(segments) == 1:
        slug = segments[0]
    else:
        return False
    return slug.casefold() not in RESERVED_PATHS


def scene_url_from(value: Any) -> str:
    text = html.unescape(str(value or "")).strip()
    if is_post_url(text):
        return normalize_url(text)
    raise ScraperError(f"Not a 12milf scene URL: {value!r}")


def _clean_description(value: Any) -> str:
    text = _clean_text(value)
    # JSON-LD descriptions are truncated with a trailing ellipsis by Yoast;
    # keep the text as published, only drop redundant spacing before it.
    return re.sub(r"\s+([.…])", r"\1", text).strip()


def _scene_title(text: str, ld: Dict[str, Any]) -> str:
    match = re.search(r"<h1[^>]*>(.*?)</h1>", text or "", re.S | re.I)
    title = _clean_text(match.group(1)) if match else ""
    if not title:
        title = _clean_description(ld.get("name"))
    if not title:
        title = _clean_description(_meta_content(text, "og:title"))
    if not title:
        title = _clean_description(_match(text, r"<title>(.*?)</title>"))
        title = re.split(r"\s+[|\-]\s+(?:12\s*milf|MILF PORN)", title)[0]
    if not title:
        raise ScraperError("Scene has no title")
    return title


def _scene_description(text: str, ld: Dict[str, Any]) -> Optional[str]:
    match = re.search(
        r'<div[^>]+class="[^"]*\btm-video-desc__content\b[^"]*"[^>]*>'
        r"(.*?)</div>", text or "", re.S | re.I)
    if match:
        description = _clean_description(match.group(1))
        if description:
            return description
    for value in (
            _meta_content(text, "description"),
            _meta_content(text, "og:description"),
            ld.get("description")):
        description = _clean_description(value)
        if description:
            return description
    return None


def _scene_date(text: str, ld: Dict[str, Any]) -> Optional[str]:
    for value in (
            _meta_content(text, "uploadDate"),
            ld.get("uploadDate"),
            _meta_content(text, "datePublished"),
            ld.get("datePublished")):
        date = _iso_date(value)
        if date:
            return date
    return None


def _scene_image(text: str, ld: Dict[str, Any], poster: Optional[str]) -> Optional[str]:
    values: List[Any] = [
        _meta_content(text, "thumbnailUrl"),
        _meta_content(text, "og:image"),
        poster,
    ]
    thumbnail = ld.get("thumbnailUrl")
    if isinstance(thumbnail, list):
        values.extend(thumbnail)
    else:
        values.append(thumbnail)
    for value in values:
        url = _absolute_url(value)
        if url:
            return url
    return None


def _scene_duration(text: str, ld: Dict[str, Any]) -> Optional[int]:
    for value in (
            _meta_content(text, "duration"),
            ld.get("duration")):
        duration = _parse_duration(value)
        if duration is not None:
            return duration
    return None


def _tags_block(text: str) -> str:
    match = re.search(
        r'<div[^>]+class="[^"]*\btags-list\b[^"]*"[^>]*>(.*?)</div>',
        text or "", re.S | re.I)
    return match.group(1) if match else ""


def _scene_links(text: str) -> Tuple[List[Dict[str, str]], List[str], List[str]]:
    performers: List[Dict[str, str]] = []
    categories: List[str] = []
    tags: List[str] = []
    for href, label, _attrs in _anchors(_tags_block(text)):
        absolute = _absolute_url(href)
        if not absolute:
            continue
        path = urllib.parse.urlsplit(absolute).path
        if "/actor/" in path:
            if label:
                performers.append({"name": label, "url": absolute})
        elif "/c/" in path:
            if label:
                categories.append(label)
        elif "/tag/" in path:
            if label:
                tags.append(label)
    return _dedupe_people(performers), _dedupe(categories), _dedupe(tags)


def parse_scene(text: str, url: str) -> Dict[str, Any]:
    """Convert a 12milf scene page into a Stash scene fragment."""
    if not text or (
            "<html" not in text.casefold()
            and "<article" not in text.casefold()):
        raise ScraperError("Scene page is empty or not HTML")
    ld = _video_ld(text)
    formats, poster = player_from_page(text)
    canonical = _canonical_url(text, normalize_url(url))
    performers, categories, tags = _scene_links(text)

    fragment = {
        "title": _scene_title(text, ld),
        "details": _scene_description(text, ld),
        "date": _scene_date(text, ld),
        "image": _scene_image(text, ld, poster),
        "url": canonical,
        "studio": STUDIO,
        "performers": performers,
        "tags": [{"name": name} for name in _dedupe(categories + tags)],
        "duration": _scene_duration(text, ld),
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a URL."""
    url = scene_url_from(value)
    return parse_scene(http_text(url, referer=f"{BASE}/"), url)


def parse_scene_list(text: str) -> List[Dict[str, Any]]:
    """Parse scene cards from a search or listing page."""
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for match in re.finditer(
            r"<article\b([^>]*)>(.*?)</article>", text or "", re.S | re.I):
        attrs = match.group(1)
        body = match.group(2)
        if "data-post-id" not in attrs:
            continue
        anchor = re.search(
            r'<a\b([^>]*)>(.*?)</a>', body, re.S | re.I)
        if not anchor:
            continue
        href = _attr(anchor.group(1), "href") or ""
        if not href or not is_post_url(href):
            continue
        url = normalize_url(href)
        if url in seen:
            continue
        seen.add(url)

        img = re.search(r"<img\b[^>]*>", body, re.I)
        title = _clean_text(
            _attr(anchor.group(1), "title")
            or (_attr(img.group(0), "alt") if img else "")
            or _match(body, r'<span[^>]*class="[^"]*\bcat-title\b[^"]*"[^>]*>(.*?)</span>')
            or _match(body, r"<header[^>]*>(.*?)</header>"))
        if not title:
            continue
        title = re.sub(r"\s*\.\.\.\s*$", "", title).strip()

        image = _absolute_url(
            _attr(attrs, "data-main-thumb")
            or (_attr(img.group(0), "src") if img else "")
            or (_attr(img.group(0), "data-src") if img else ""))
        duration = _parse_duration(
            _match(body, r'<span[^>]*class="[^"]*\bduration\b[^"]*"[^>]*>(.*?)</span>'))
        scenes.append(_without_empty({
            "title": title,
            "url": url,
            "image": image,
            "duration": duration,
        }))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search 12milf by title and return matching scene fragments."""
    query = clean_title(title) or (title or "").strip()
    if not query:
        return []
    url = f"{BASE}/?s={urllib.parse.quote_plus(query)}"
    try:
        scenes = parse_scene_list(http_text(url, referer=f"{BASE}/"))
    except ScraperError as exc:
        # A rate-limited search is a no-result, not a scraper crash.
        if exc.status in (429, 503):
            return []
        raise
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    """Strip site branding and downloader suffix noise from a title."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)\b)+\s*$",
        "", text)
    text = re.sub(
        r"(?i)\s+[|\-]\s+(?:12\s*milf(?:\s*[.\-]?\s*com)?|"
        r"milf\s+porn.*|porno?\s+movies?.*|sex\s+videos?.*)\s*$",
        "", text)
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


_STOPWORDS = {
    "a", "an", "and", "at", "by", "for", "from", "her", "his", "in",
    "is", "my", "of", "on", "s", "the", "to", "with",
}


def _title_tokens(value: str) -> List[str]:
    return [
        token for token in normalize_title(value).split()
        if token not in _STOPWORDS
    ]


def title_match_score(query: str, candidate: str) -> float:
    """Return 0..1 token overlap between a query and a scene title."""
    wanted = normalize_title(query)
    found = normalize_title(candidate)
    if not wanted or not found:
        return 0.0
    if wanted == found:
        return 1.0
    wanted_tokens = _title_tokens(query)
    found_tokens = set(_title_tokens(candidate))
    if not wanted_tokens:
        return 0.0
    overlap = len(set(wanted_tokens) & found_tokens) / len(wanted_tokens)
    if found.startswith(wanted) or wanted.startswith(found):
        overlap = max(overlap, 0.8)
    return overlap


def _best_scored_scene(
        scenes: Iterable[Dict[str, Any]], query: str,
        threshold: float = 0.6) -> Optional[Dict[str, Any]]:
    best = None
    best_score = 0.0
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        score = title_match_score(query, str(scene.get("title") or ""))
        if score > best_score:
            best, best_score = scene, score
    return best if best_score >= threshold else None


def _fallback_query(title: str) -> Optional[str]:
    """Return a single distinctive word for a relaxed search."""
    for token in _title_tokens(title):
        if len(token) >= 3:
            return token
    return None


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    """Search by title and return the best matching full scene fragment.

    WordPress search ORs terms, so a missing apostrophe ("Prices" instead of
    "Price's") can bury the right scene.  If the full query has no plausible
    match, retry with one distinctive word and keep the original query for
    scoring.  Returning nothing is preferable to attaching unrelated metadata.
    """
    cleaned = clean_title(title)
    if not cleaned:
        return None
    best = _best_scored_scene(
        search_scenes(cleaned, limit=limit), cleaned)
    if not best:
        fallback = _fallback_query(cleaned)
        if fallback and fallback.casefold() != cleaned.casefold():
            best = _best_scored_scene(
                search_scenes(fallback, limit=limit), cleaned)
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
# Performers (actors)
# ---------------------------------------------------------------------------


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (value or "").casefold()).strip("-")


def performer_url_from(value: Any) -> str:
    """Normalise an actor URL, ?actors=slug link or name to /actor/<slug>/."""
    text = html.unescape(str(value or "")).strip()
    if not text:
        raise ScraperError("Performer name/URL is empty")
    if "?actors=" in text or "&actors=" in text:
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(text).query)
        slug = (query.get("actors") or [""])[0]
        if slug:
            return f"{BASE}/actor/{_slugify(slug)}/"
    match = VIDEO_PATH_RE.search(text)
    if match:
        if "://" in text:
            host = (urllib.parse.urlsplit(text).hostname or "").casefold()
            if not (host == "12milf.com" or host == "www.12milf.com"
                    or host.endswith(".12milf.com")):
                raise ScraperError(f"Not a 12milf actor URL: {value!r}")
        return f"{BASE}/actor/{_slugify(match.group('slug'))}/"
    if "://" in text:
        # Any other URL is not an actor page; use the site REST search instead
        # of guessing from the path.
        raise ScraperError(f"Not a 12milf actor URL: {value!r}")
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a 12milf performer in {value!r}")
    return f"{BASE}/actor/{slug}/"


def _performer_name_from_url(url: str) -> Optional[str]:
    path = urllib.parse.urlsplit(url).path.rstrip("/")
    slug = path.split("/")[-1] if path else ""
    if not slug:
        return None
    words = [word for word in re.split(r"[-_]+", slug) if word]
    if not words:
        return None
    return " ".join(word[:1].upper() + word[1:] for word in words)


def _is_placeholder_performer_name(value: str) -> bool:
    text = (value or "").strip().casefold()
    return (
        not text
        or text in {"en", "language: en"}
        or text.startswith("language:")
        or text in {"12milf", "milf porn and porno movies and sex videos"}
    )


def _actor_name_from_page(text: str) -> Optional[str]:
    # Some actor archives use "Helena Price | - MILF PORN ..."; others render
    # a generic "EN | - MILF PORN ..." title, so reject placeholder names.
    title = _clean_description(_match(text, r"<title>(.*?)</title>"))
    if title:
        name = re.split(r"\s+[|\-]\s+", title)[0].strip()
        if not _is_placeholder_performer_name(name):
            return name
    for node in _json_ld_nodes(text):
        kinds = node.get("@type")
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if "BreadcrumbList" not in kinds:
            continue
        items = node.get("itemListElement")
        if not isinstance(items, list) or not items:
            continue
        last = items[-1]
        if isinstance(last, dict):
            name = _clean_text(last.get("name") or last.get("item"))
            if not _is_placeholder_performer_name(name):
                return name
    return None


def parse_performer(text: str, url: str) -> Dict[str, Any]:
    """Convert a 12milf actor archive page into a Stash performer fragment."""
    name = _actor_name_from_page(text)
    if not name:
        # The archive template does not always print the actor name.  The slug
        # in the actor URL is authoritative and is used as the last resort.
        name = _performer_name_from_url(url)
    if not name:
        raise ScraperError("Performer has no name")
    image = None
    for tag in re.findall(r"<img\b[^>]*>", text or "", re.I):
        alt = _clean_text(_attr(tag, "alt"))
        classes = (_attr(tag, "class") or "").casefold()
        if alt.casefold() != name.casefold():
            continue
        if any(marker in classes for marker in (
                "avatar", "actor", "model", "profile")):
            image = _absolute_url(_attr(tag, "src") or _attr(tag, "data-src"))
            break
    fragment = {
        "name": name,
        "url": normalize_url(url),
        "image": image,
    }
    return _without_empty(fragment)


def _performer_fragment(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(item, dict):
        return None
    name = _clean_text(item.get("name"))
    link = item.get("link") or item.get("url")
    if not name or not link:
        return None
    fragment = {
        "name": name,
        "url": normalize_url(link),
        "details": _clean_description(item.get("description")),
    }
    return _without_empty(fragment)


def _actor_api(slug: str) -> Optional[Dict[str, Any]]:
    url = (
        f"{BASE}/wp-json/wp/v2/actors?slug="
        f"{urllib.parse.quote_plus(slug)}&per_page=1")
    data = http_json(url)
    if isinstance(data, list):
        for item in data:
            fragment = _performer_fragment(item)
            if fragment and _slugify(fragment.get("name", "")) == slug:
                return fragment
    return None


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer from an actor URL or slug.

    The actor archive template sometimes renders a generic "EN" heading, so
    the WordPress actors taxonomy is preferred for the canonical name.  The
    archive page remains the fallback (and the only source when REST is
    rate-limited).
    """
    url = performer_url_from(value)
    slug = _slugify(urllib.parse.urlsplit(url).path.rstrip("/").split("/")[-1])
    if slug:
        try:
            api = _actor_api(slug)
        except ScraperError:
            api = None
        if api:
            return api
    try:
        fragment = parse_performer(http_text(url, referer=f"{BASE}/"), url)
    except ScraperError as exc:
        if exc.status not in (404, None):
            raise
        fragment = {}
    if not fragment.get("name"):
        raise ScraperError(f"Performer page has no name: {url}")
    return fragment


def parse_actor_list(data: Any) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    if not isinstance(data, list):
        return performers
    for item in data:
        fragment = _performer_fragment(item)
        if fragment:
            performers.append(fragment)
    return performers


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search the WordPress actors taxonomy for a performer name."""
    query = (name or "").strip()
    if not query:
        return []
    url = (
        f"{BASE}/wp-json/wp/v2/actors?search="
        f"{urllib.parse.quote_plus(query)}&per_page={max(1, int(limit))}")
    try:
        data = http_json(url)
        performers = parse_actor_list(data)
        if performers:
            return performers
    except ScraperError:
        performers = []

    # REST may be rate-limited; the canonical actor URL is a good fallback.
    slug = _slugify(query)
    if slug:
        try:
            fragment = fetch_performer(f"{BASE}/actor/{slug}/")
        except ScraperError:
            return performers
        return [fragment]
    return performers


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    """Find a performer by exact name, preferring the REST actor search."""
    cleaned = (name or "").strip()
    if not cleaned:
        return None
    wanted = normalize_title(cleaned)
    performers = search_performers(cleaned, limit=20)
    for performer in performers:
        if normalize_title(str(performer.get("name") or "")) == wanted:
            return performer
    slug = _slugify(cleaned)
    if slug:
        try:
            performer = fetch_performer(f"{BASE}/actor/{slug}/")
        except ScraperError:
            performer = None
        if performer and normalize_title(
                str(performer.get("name") or "")) == wanted:
            return performer
    return performers[0] if performers else None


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
    if url and is_post_url(url):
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
        return search_scenes(clean_title(name) or name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""), limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if url:
            try:
                return fetch_performer(url)
            except ScraperError:
                pass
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


def _cmd_formats(args: argparse.Namespace) -> int:
    url = scene_url_from(args.target)
    page = http_text(url, referer=f"{BASE}/")
    formats, poster = player_from_page(page)
    if not formats:
        print("No player sources found.", file=sys.stderr)
        return 1
    print(json.dumps({
        "url": url,
        "poster": poster,
        "formats": formats,
    }, indent=2, ensure_ascii=False))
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
        description="Scrape 12milf.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: TWELVEMILF_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    formats = sub.add_parser(
        "formats", help="Print the decoded player MP4 sources for a scene")
    formats.add_argument("target")
    formats.set_defaults(func=_cmd_formats)

    performer = sub.add_parser(
        "performer", help="Print a performer fragment for an actor URL or slug")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser(
        "performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)

    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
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
    except BrokenPipeError:  # e.g. piped into head
        return 0


if __name__ == "__main__":
    sys.exit(main())

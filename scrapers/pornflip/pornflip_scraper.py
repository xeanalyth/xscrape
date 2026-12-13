#!/usr/bin/env python3
"""Scrape scene and performer metadata from pornflip.com.

PornFlip is a server-rendered tube site.  Video pages carry a JSON-LD
``VideoObject`` block, an HTML5 player source (an HLS "URLset" master), and a
server-rendered details block with pornstars, categories and tags.  Performer
pages expose a name and portrait, and the site's suggestion endpoint returns
JSON for performer lookups.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``PORNFLIP_PROXY`` (or ``--proxy``) overrides, then
the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or
lower case).  SOCKS proxies are normalised to ``socks5h://`` and handled by
``curl``.  If the site ever starts rejecting plain HTTP clients, the optional
``curl_cffi`` package is used for Chrome TLS impersonation; without it a clear
error explains how to install it.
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
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.pornflip.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PORNFLIP_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

# PornFlip video ids are 11 base64url-ish characters (e.g. 47Z1KrGKJmS).
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
VIDEO_PATH_RES = (
    re.compile(
        r"^/(?:v|sv|embed)/(?P<id>[A-Za-z0-9_-]{11})(?:[/?#]|$)", re.I),
    re.compile(
        r"^/(?P<id>[A-Za-z0-9_-]{11})(?:/pc)?(?:/[^?#]*)?(?:[?#]|$)", re.I),
)
PERFORMER_PATH_RE = re.compile(r"^/pornstar/(?P<slug>[^/?#]+)", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:pornflip\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b|free\s+porn\s+(?:videos?|movies?)\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)

# curl_cffi is optional.  It is only needed if PornFlip starts returning a
# Cloudflare/TLS challenge that plain urllib/curl cannot pass.
try:  # pragma: no cover - import depends on the host environment
    from curl_cffi import requests as _curl_cffi_requests
except Exception:  # pragma: no cover
    _curl_cffi_requests = None

# Common double-encoded punctuation in PornFlip descriptions.
_MOJIBAKE = {
    "\u00e2\u20ac\u2122": "\u2019",
    "\u00e2\u20ac\u02dc": "\u2018",
    "\u00e2\u20ac\u0153": "\u201c",
    "\u00e2\u20ac\u009d": "\u201d",
    "\u00e2\u20ac\u201d": "\u2014",
    "\u00e2\u20ac\u201c": "\u2013",
    "\u00e2\u20ac\u00a6": "\u2026",
    "\u00c2\u00a0": " ",
}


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
        "Accept: text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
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
            "curl is required when a proxy is configured; install curl or unset "
            "PORNFLIP_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": (
                "text/html,application/xhtml+xml,application/json;q=0.9,"
                "*/*;q=0.8"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": f"{BASE}/",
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
            "Set PORNFLIP_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
        ) from exc

    return body.decode(charset, "replace")


def _curl_cffi_text(url: str) -> str:
    """Fetch *url* with Chrome TLS impersonation via the optional curl_cffi."""
    if _curl_cffi_requests is None:
        raise ScraperError(
            "PornFlip requested a browser/TLS challenge and curl_cffi is not "
            "installed. Install it with 'python3 -m pip install curl_cffi' "
            "(the Stash container and host venv normally already have it)."
        )
    try:
        response = _curl_cffi_requests.get(
            url,
            impersonate="chrome",
            timeout=TIMEOUT,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": (
                    "text/html,application/xhtml+xml,application/json;q=0.9,"
                    "*/*;q=0.8"
                ),
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": f"{BASE}/",
            },
        )
    except Exception as exc:  # curl_cffi raises its own request exceptions
        raise ScraperError(f"Request failed for {url}: {exc}") from exc
    if response.status_code >= 400:
        raise ScraperError(
            f"HTTP {response.status_code} for {url}", status=response.status_code)
    return response.text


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
        # curl handles HTTP(S) and SOCKS proxies, including credentials.
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.casefold().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables"
            )
        return _urllib_text(url, proxy)

    try:
        return _urllib_text(url, None)
    except ScraperError as exc:
        # A 403/429/503 usually means a Cloudflare-style browser challenge.
        if exc.status in (403, 429, 503):
            return _curl_cffi_text(url)
        raise


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    body = http_text(url, proxy)
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _fix_mojibake(value: str) -> str:
    for bad, good in _MOJIBAKE.items():
        value = value.replace(bad, good)
    return value


def _clean_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = _fix_mojibake(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip() or None


def _clean_details(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = _fix_mojibake(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line).strip() or None


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text, flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _og(html_text: str, prop: str) -> Optional[str]:
    wanted = prop.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", html_text, re.I | re.S):
        name = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if name == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


def _canonical_url(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text, re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    og_url = _og(html_text, "og:url")
    if og_url:
        return urllib.parse.urljoin(fallback, og_url)
    return fallback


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


def _document_title(html_text: str) -> Optional[str]:
    return _clean_text(_match(html_text, r"(?is)<title\b[^>]*>(.*?)</title>"))


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


def _slugify(value: Any) -> str:
    text = str(value or "").replace("&", " and ")
    text = re.sub(r"['\u2019]", "", text)
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


# ---------------------------------------------------------------------------
# Date / duration helpers
# ---------------------------------------------------------------------------


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _parse_date(value: Any, now: Optional[_dt.datetime] = None) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.upper() in {"N/A", "UNKNOWN"}:
        return None

    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        year, month, day = match.groups()
        try:
            return _dt.date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            pass

    match = re.search(r"\b(\d{4})(\d{2})(\d{2})\b", text)
    if match:
        year, month, day = match.groups()
        try:
            return _dt.date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            pass

    now = now or _now()
    relative = re.search(
        r"\b(\d+|an?|one)\s+"
        r"(second|minute|hour|day|week|month|year)s?\s+ago\b",
        text.casefold(),
    )
    if relative:
        amount_text, unit = relative.groups()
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
        return (now - moments[unit]).date().isoformat()

    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue

    # Listings show "Nov 18" without a year.  Include the current year in
    # the parsed string so Python 3.13 does not warn about ambiguity.
    for fmt in ("%b %d", "%B %d"):
        try:
            candidate = _dt.datetime.strptime(
                f"{text} {now.year}", f"{fmt} %Y").date()
        except ValueError:
            continue
        if candidate > now.date():
            candidate = candidate.replace(year=now.year - 1)
        return candidate.isoformat()

    return None


def _parse_duration(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value) or None

    text = _clean_text(value)
    if not text:
        return None

    # ISO 8601 duration, as used by the page's JSON-LD ("T7M36S").
    iso = re.fullmatch(
        r"P?(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
        text,
        re.I,
    )
    if iso and any(iso.groups()):
        days, hours, minutes, seconds = (
            float(part or 0) for part in iso.groups())
        total = days * 86400 + hours * 3600 + minutes * 60 + seconds
        return int(total) or None

    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None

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
            float(amount) * units[unit.casefold()]
            for amount, unit in parts)) or None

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
    return None


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def _split_url(value: Any) -> urllib.parse.SplitResult:
    """urlsplit a URL that may be absolute, protocol-relative or root-relative."""
    text = str(value or "").strip()
    if text.startswith("//"):
        text = "https:" + text
    elif text.startswith("/"):
        text = BASE + text
    elif "://" not in text:
        text = f"https://{text}"
    return urllib.parse.urlsplit(text)


def video_id_from(value: Any) -> Optional[str]:
    """Accept a PornFlip video id or any video/embed URL."""
    text = str(value or "").strip()
    if not text:
        return None
    if VIDEO_ID_RE.match(text):
        return text

    parsed = _split_url(text)
    host = (parsed.hostname or "").casefold()
    if host not in {"pornflip.com", "www.pornflip.com"} and not host.endswith(
            ".pornflip.com"):
        return None
    path = parsed.path or "/"
    for pattern in VIDEO_PATH_RES:
        match = pattern.match(path)
        if match:
            return match.group("id")
    return None


def video_url_from(value: Any) -> str:
    """Normalise a video id/URL to the short URL that redirects to canonical."""
    video_id = video_id_from(value)
    if not video_id:
        raise ScraperError(f"Could not find a PornFlip video id in {value!r}")
    return f"{BASE}/v/{video_id}"


def is_video_url(value: Any) -> bool:
    return video_id_from(value) is not None


def performer_url_from(value: Any) -> str:
    """Accept a performer URL, slug or name and return a /pornstar/ URL."""
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer target is empty")

    parsed = _split_url(text)
    host = (parsed.hostname or "").casefold()
    path = parsed.path or "/"
    if text.startswith("/") or host.endswith("pornflip.com"):
        match = PERFORMER_PATH_RE.match(path)
        if match:
            slug = match.group("slug").strip()
            if slug:
                return f"{BASE}/pornstar/{urllib.parse.quote(slug)}"
        if text.startswith("/") or host.endswith("pornflip.com"):
            raise ScraperError(f"Not a PornFlip performer URL: {value!r}")

    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a PornFlip performer in {value!r}")
    return f"{BASE}/pornstar/{slug}"


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _detail_block(html_text: str) -> str:
    marker = '<div class="detail-block">'
    start = html_text.find(marker)
    if start < 0:
        return ""
    end = html_text.find("<!-- comments-wrapper -->", start)
    if end < 0:
        end = html_text.find("<!-- /section-wrapper", start)
    return html_text[start:end if end > start else len(html_text)]


def _json_ld(html_text: str) -> str:
    return _match(
        html_text,
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    ) or ""


def _anchors(block: str) -> List[Dict[str, str]]:
    result: List[Dict[str, str]] = []
    seen = set()
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", block, re.S | re.I):
        attrs, inner = match.groups()
        href = _attr(attrs, "href")
        name = _clean_text(inner)
        if not href or not name:
            continue
        key = (href.casefold(), name.casefold())
        if key in seen:
            continue
        seen.add(key)
        result.append({"name": name, "href": href})
    return result


def _detail_lists(
        html_text: str, base: str) -> Tuple[List[Dict[str, str]], List[str],
                                               Optional[Dict[str, str]]]:
    """Return (performers, tags, studio) from the detail block."""
    block = _detail_block(html_text)
    performers: List[Dict[str, str]] = []
    tags: List[str] = []
    studio: Optional[Dict[str, str]] = None
    seen_performers = set()
    seen_tags = set()

    for item in re.findall(r"<li[^>]*>(.*?)</li>", block, re.S | re.I):
        label = _match(
            item, r"<span>\s*(?:<span>)?\s*([^<:]+?)\s*:</span>")
        label = (label or "").strip().casefold()
        anchors = _anchors(item)
        if not anchors:
            continue

        if "pornstar" in label:
            for anchor in anchors:
                name = anchor["name"]
                key = name.casefold()
                if key in seen_performers:
                    continue
                seen_performers.add(key)
                performer = {"name": name}
                url = _absolute_url(base, anchor["href"])
                if url:
                    performer["url"] = url
                performers.append(performer)
        elif "categor" in label or "tag" in label:
            for anchor in anchors:
                name = anchor["name"]
                key = name.casefold()
                if key in seen_tags:
                    continue
                seen_tags.add(key)
                tags.append(name)
        elif "channel" in label and studio is None:
            name = anchors[0]["name"]
            if name:
                studio = {"name": name}
                url = _absolute_url(base, anchors[0]["href"])
                if url:
                    studio["url"] = url

    return performers, tags, studio


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a PornFlip video page into a Stash scene fragment."""
    canonical = _canonical_url(html_text, url)
    json_ld = _json_ld(html_text)

    title = _clean_text(_match(
        html_text, r"<h1[^>]*>(.*?)</h1>", re.S))
    if not title:
        title = _clean_text(_og(html_text, "og:title"))
    if not title:
        title = _document_title(html_text)
    if not title:
        raise ScraperError("Video has no title")

    details = _clean_details(_match(
        _detail_block(html_text), r"<p[^>]*>(.*?)</p>", re.S))
    if not details:
        # Last resort: the JSON-LD description, without the generic suffix.
        description = _clean_text(_match(
            json_ld, r'"description"\s*:\s*"([^"]+)"'))
        if description:
            description = re.sub(
                r"\s*\(\d+\s*min\)\s*Stream on PornFlip.*$",
                "",
                description,
                flags=re.I,
            ).strip()
            details = description or None

    image = _absolute_url(canonical, _og(html_text, "og:image"))
    if not image:
        image = _absolute_url(canonical, _match(
            json_ld, r'"thumbnailUrl"\s*:\s*\[\s*"([^"]+)"'))

    date = _parse_date(_match(
        json_ld, r'"uploadDate"\s*:\s*"([^"]+)"'))
    if not date:
        date = _parse_date(_match(
            html_text,
            r'<div class="date-publihsed">\s*(.*?)\s*</div>'))

    duration = _parse_duration(_match(
        json_ld, r'"duration"\s*:\s*"([^"]+)"'))
    if not duration:
        duration = _parse_duration(_og(html_text, "og:video:duration"))
    if not duration:
        duration = _parse_duration(_match(
            html_text,
            r'<div class="info-video">.*?<span class="duration">(.*?)</span>',
        ))

    performers, tags, studio = _detail_lists(html_text, canonical)

    fragment = {
        "title": title,
        "url": canonical,
        "details": details,
        "date": date,
        "image": image,
        "duration": duration,
        "studio": studio,
        "performers": performers,
        "tags": [{"name": name} for name in tags],
    }
    return _without_empty(fragment)


def parse_scene_list(html_text: str) -> List[Dict[str, Any]]:
    """Parse video result cards from a search or listing page."""
    starts = [
        match.start()
        for match in re.finditer(
            r'<div class="card[^"]*\bitemVideo\b[^"]*"', html_text, re.I)
    ]
    scenes: List[Dict[str, Any]] = []
    seen = set()

    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(html_text)
        chunk = html_text[start:end]

        href = None
        for anchor in re.finditer(
                r"<a\b([^>]*)>(.*?)</a>", chunk, re.S | re.I):
            candidate = _attr(anchor.group(1), "href")
            if candidate and is_video_url(candidate):
                href = candidate
                break
        if not href:
            continue

        url = _absolute_url(BASE + "/", href)
        if not url:
            continue
        video_id = video_id_from(url)
        if not video_id or video_id in seen:
            continue
        seen.add(video_id)

        title = _clean_text(_match(
            chunk,
            r'<h5[^>]*class="[^"]*card-title[^"]*"[^>]*>\s*'
            r'<a\b[^>]*>(.*?)</a>',
            re.S,
        ))
        if not title:
            title = _clean_text(_match(
                chunk,
                r'<img[^>]+class="[^"]*card-img-top[^"]*"[^>]+alt="([^"]*)"',
                re.S,
            ))
        if not title:
            title = _clean_text(_match(
                chunk, r'<img[^>]+alt="([^"]*)"', re.S))
        if not title:
            continue

        image = _match(
            chunk,
            r'<img[^>]+class="[^"]*card-img-top[^"]*"[^>]+src="([^"]+)"',
            re.S,
        )
        if not image:
            image = _match(chunk, r'<img[^>]+src="([^"]+)"', re.S)

        duration = _parse_duration(_match(
            chunk, r'<span class="duration">(.*?)</span>', re.S))
        date = _parse_date(_match(
            chunk, r'<span class="time-addition">(.*?)</span>', re.S))

        uploader = _clean_text(_match(
            chunk,
            r'<span class="autor">.*?<a\b[^>]*>(.*?)</a>',
            re.S,
        ))
        uploader_url = _match(
            chunk,
            r'<span class="autor">.*?<a\b[^>]*href="([^"]+)"',
            re.S,
        )

        scene: Dict[str, Any] = {
            "title": title,
            "url": url,
            "image": _absolute_url(url, image),
            "duration": duration,
            "date": date,
        }
        if uploader:
            # The listing's "autor" is the uploader/channel; it is useful as
            # a studio hint but the full page provides the production channel.
            scene["studio"] = {"name": uploader}
            studio_url = _absolute_url(url, uploader_url)
            if studio_url:
                scene["studio"]["url"] = studio_url
        scenes.append(_without_empty(scene))

    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search PornFlip by title and return scene fragments."""
    cleaned = (title or "").strip()
    if not cleaned:
        return []
    url = f"{BASE}/videos?qry={urllib.parse.quote_plus(cleaned)}"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    scenes = parse_scene_list(markup)
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    """Strip site branding and downloader suffix noise from a title."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    text = EDGE_SEPARATORS_RE.sub("", text)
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


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a video id or URL."""
    video_id = video_id_from(value)
    if not video_id:
        raise ScraperError(f"Not a PornFlip video URL: {value!r}")
    # /v/<id> redirects to the canonical slugged page and works for /embed/.
    url = f"{BASE}/v/{video_id}"
    return parse_scene(http_text(url), url)


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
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
# Performer parsing
# ---------------------------------------------------------------------------


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a PornFlip pornstar page into a Stash performer fragment."""
    name = _clean_text(_match(
        html_text,
        r'<h1[^>]*class="[^"]*\bname-porstar\b[^"]*"[^>]*>(.*?)</h1>',
        re.S,
    ))
    if not name:
        name = _clean_text(_match(
            html_text, r"Check out\s+(.+?)['\u2019]s page on PornFlip", re.I))
    if not name:
        name = _clean_text(_og(html_text, "og:title"))
        if name:
            name = re.sub(
                r"^Check out\s+|['\u2019]s page on PornFlip$", "", name,
                flags=re.I).strip()
    if not name:
        name = _document_title(html_text)
    if not name:
        raise ScraperError("Performer has no name")

    canonical = _canonical_url(html_text, url)
    image = _absolute_url(canonical, _og(html_text, "og:image"))
    if not image:
        image = _absolute_url(canonical, _match(
            html_text,
            r'<div class="pornstar-card">.*?<img\b[^>]+src="([^"]+)"',
            re.S,
        ))
    if image and ("default-user" in image.casefold()
                  or "/thumbs/default" in image.casefold()):
        image = None

    fragment = {
        "name": name,
        "url": canonical,
        "image": image,
    }
    return _without_empty(fragment)


def performer_index(html_text: Optional[str] = None) -> List[Dict[str, str]]:
    """Return name/URL pairs from the /pornstars index page."""
    if html_text is None:
        html_text = http_text(f"{BASE}/pornstars")

    entries: List[Dict[str, str]] = []
    seen = set()
    # Attributes may contain ">" inside a quoted title (the index tooltips
    # embed an <img> tag), so allow quoted strings while scanning the tag.
    anchor_re = re.compile(
        r'<a\b((?:"[^"]*"|\'[^\']*\'|[^>])*)>(.*?)</a>',
        re.S | re.I,
    )
    for match in anchor_re.finditer(html_text):
        attrs, inner = match.groups()
        href = _attr(attrs, "href")
        if not href or "/pornstar/" not in href:
            continue
        name = _clean_text(inner)
        if not name:
            continue
        url = _absolute_url(BASE + "/", href)
        if not url:
            continue
        key = url.casefold()
        if key in seen:
            continue
        seen.add(key)
        entries.append({"name": name, "url": url})
    return entries


def _suggested_performers(name: str) -> List[Dict[str, str]]:
    url = f"{BASE}/s/suggests-all?q={urllib.parse.quote_plus(name)}"
    try:
        data = http_json(url)
    except ScraperError:
        return []
    stars = ((data or {}).get("suggest") or {}).get("stars")
    entries: List[Dict[str, str]] = []
    if isinstance(stars, dict):
        for star_name, star_url in stars.items():
            if star_name and star_url:
                entries.append({
                    "name": _clean_text(star_name) or str(star_name),
                    "url": _absolute_url(BASE + "/", star_url) or str(star_url),
                })
    elif isinstance(stars, list):
        for star in stars:
            if not isinstance(star, dict):
                continue
            star_name = _clean_text(
                star.get("name") or star.get("title") or star.get("value"))
            star_url = star.get("url") or star.get("link")
            if star_name and star_url:
                entries.append({
                    "name": star_name,
                    "url": _absolute_url(BASE + "/", star_url) or str(star_url),
                })
    return entries


def normalize_name(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", (value or "").casefold()).split())


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    """Return performer name/URL matches, best matches first."""
    wanted = normalize_name(name)
    if not wanted:
        return []

    entries = _suggested_performers(name)
    if not entries:
        entries = performer_index()

    matches = []
    for entry in entries:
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
    return [entry for _, _, entry in matches[:limit]]


def pick_best_performer(
        performers: Iterable[Dict[str, Any]],
        name: str) -> Optional[Dict[str, Any]]:
    candidates = [
        performer for performer in performers if isinstance(performer, dict)]
    if not candidates:
        return None
    wanted = normalize_name(name)
    for performer in candidates:
        if normalize_name(str(performer.get("name") or "")) == wanted:
            return performer
    return candidates[0]


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer from a /pornstar/ URL, slug or name."""
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    """Search the suggestion endpoint and fetch the best matching performer."""
    cleaned = (name or "").strip()
    if not cleaned:
        return None

    entries = search_performers(cleaned, limit=20)
    for entry in entries[:5]:
        try:
            performer = fetch_performer(entry["url"])
        except ScraperError as exc:
            if exc.status == 404:
                continue
            raise
        if normalize_name(str(performer.get("name") or "")) == normalize_name(
                cleaned):
            return performer

    if entries:
        try:
            return fetch_performer(entries[0]["url"])
        except ScraperError as exc:
            if exc.status != 404:
                raise

    # Last resort: derive a slug directly for models missing from suggestions.
    slug = _slugify(cleaned)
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
    if url and is_video_url(url):
        return fetch_scene(url)

    title = str(payload.get("title") or payload.get("name") or "").strip()
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))

    if not title:
        return {}
    fragment = scene_for_title(title)
    return fragment or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and "pornflip.com" in str(url) and PERFORMER_PATH_RE.match(
            _split_url(url).path or ""):
        return fetch_performer(url)

    name = str(payload.get("name") or "").strip()
    performer = performer_for_name(name)
    return performer or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        cleaned = clean_title(name) or name
        return search_scenes(cleaned, limit=20)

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
            "studio": (scene.get("studio") or {}).get("name"),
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
        description="Scrape pornflip.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: PORNFLIP_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

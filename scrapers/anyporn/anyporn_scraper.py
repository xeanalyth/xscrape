#!/usr/bin/env python3
"""Scrape scene and performer metadata from anyporn.com.

AnyPorn is server-rendered.  The watch page publishes a schema.org
``VideoObject`` JSON-LD block (title, description, poster, date, duration)
and a Video Info block with the channel, category links, model links and a
description fallback.  Watch URLs are numeric (``/<id>/``) with an embed
variant at ``/embed/<id>/``.  Model pages live at ``/models/<slug>/`` and
title search runs at ``/search/<query>/``.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``ANYPORN_PROXY`` (or ``--proxy``) overrides, then
the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or
lower case).  SOCKS proxies are normalised to ``socks5h://`` / ``socks4a://``
and handled by ``curl``.  ``curl_cffi`` is an optional TLS-impersonation
fallback.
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

BASE = "https://anyporn.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HTML_ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,"
    "application/json;q=0.8,*/*;q=0.7"
)
PROXY_ENV_VARS = (
    "ANYPORN_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_ID_RE = re.compile(r"^\d+$")
SCENE_PATH_RE = re.compile(r"^/(?:embed/)?(?P<id>\d+)/?$")
PERFORMER_PATH_RE = re.compile(r"^/models/(?P<slug>[^/?#]+)/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:any\s*porn(?:\s*[.\-]?\s*com)?"
    r"|porn\s+tube|sex\s+videos|xxx\s+videos?"
    r"|free\s+porn\s+(?:videos?|movies?))"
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
# HTTP helpers (proxy aware)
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


def _curl_text(
        url: str, proxy: str, accept: str = HTML_ACCEPT,
        referer: Optional[str] = None) -> str:
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", f"Accept: {accept}",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {referer or BASE + '/'}",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "ANYPORN_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            "Set ANYPORN_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
        ) from exc
    return body.decode(charset, "replace")


def _curl_cffi_text(
        url: str, accept: str = HTML_ACCEPT,
        referer: Optional[str] = None) -> str:
    """Fetch *url* with Chrome TLS impersonation via optional curl_cffi."""
    if _curl_cffi_requests is None:
        raise ScraperError(
            "AnyPorn requested a browser/TLS challenge and curl_cffi is not "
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
        if exc.status in (403, 429, 503):
            return _curl_cffi_text(url, accept, referer)
        raise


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
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _anchors(block: str) -> Iterator[Tuple[str, str, str]]:
    """Yield (href, text, attrs) for each anchor in *block*."""
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", block or "", re.S | re.I):
        attrs = match.group(1)
        href = _attr("<a " + attrs + ">", "href") or ""
        if href:
            yield href, _clean_text(match.group(2)), attrs


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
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
            data = json.loads(raw.strip(), strict=False)
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        objects.extend(item for item in items if isinstance(item, dict))
    return objects


def _video_object(html_text: str) -> Dict[str, Any]:
    for item in _json_ld(html_text):
        kind = item.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if any(str(value or "").casefold() == "videoobject"
               for value in kinds):
            return item
    return {}


def _info_block(html_text: str) -> str:
    """Return the scene's Video Info block (channel, categories, models)."""
    start = html_text.find('id="tab_video_info"')
    if start == -1:
        return html_text or ""
    end = html_text.find('id="tab_share"', start)
    if end == -1:
        end = html_text.find('id="tab_comments"', start)
    return html_text[start:end] if end != -1 else html_text[start:]


def _info_items(block: str) -> List[str]:
    return [
        match.group(1)
        for match in re.finditer(
            r"<div[^>]+class=[\"'][^\"']*\bitem\b[^\"']*[\"'][^>]*>(.*?)</div>",
            block or "", re.S | re.I)
    ]


def _parse_date(value: Any, today: Optional[_dt.date] = None) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    iso = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if iso:
        year, month, day = (int(part) for part in iso.groups())
        try:
            return _dt.date(year, month, day).isoformat()
        except ValueError:
            return None
    lowered = text.casefold()
    if lowered in ("today", "just now"):
        today = today or _dt.datetime.now(_dt.timezone.utc).date()
        return today.isoformat()
    if lowered == "yesterday":
        today = today or _dt.datetime.now(_dt.timezone.utc).date()
        return (today - _dt.timedelta(days=1)).isoformat()
    match = re.search(
        r"(?i)\b(\d+)\s*(minute|minutes|hour|hours|day|days|week|weeks|"
        r"month|months|year|years)\b", text)
    if not match:
        return None
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    amount = int(match.group(1))
    unit = match.group(2).casefold().rstrip("s")
    if unit in ("minute", "hour"):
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
    lowered = text.casefold()
    hours = re.search(r"(\d+)\s*h(?:ours?|rs?)?", lowered)
    minutes = re.search(r"(\d+)\s*m(?:in(?:utes?|s)?)?", lowered)
    seconds = re.search(r"(\d+)\s*s(?:ec(?:onds?)?)?", lowered)
    if hours or minutes or seconds:
        total = (int(hours.group(1)) * 3600 if hours else 0)
        total += (int(minutes.group(1)) * 60 if minutes else 0)
        total += (int(seconds.group(1)) if seconds else 0)
        return total if total > 0 else None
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


def _normalize_title(value: Any) -> str:
    cleaned = str(value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def scene_id_from(value: Any) -> Optional[int]:
    """Accept a video id (int/str) or an anyporn.com video/embed URL."""
    text = str(value or "").strip()
    if SCENE_ID_RE.fullmatch(text):
        return int(text)
    parts = urllib.parse.urlsplit(text)
    if parts.scheme in ("http", "https") and parts.netloc:
        host = (parts.hostname or "").casefold()
        if host not in ("anyporn.com", "www.anyporn.com", "m.anyporn.com"):
            return None
        match = SCENE_PATH_RE.match(parts.path)
        return int(match.group("id")) if match else None
    match = re.search(r"/(?:embed/)?(\d+)/?(?:$|[?#])", text)
    return int(match.group(1)) if match else None


def is_scene_url(value: Any) -> bool:
    return scene_id_from(value) is not None


def scene_url_from(value: Any) -> str:
    video_id = scene_id_from(value)
    if video_id is None:
        raise ScraperError(f"Could not find an AnyPorn video id in {value!r}")
    return f"{BASE}/{video_id}/"


def clean_title(value: str) -> str:
    """Strip site branding and downloader suffix noise from a title."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)\s+-\s+(?:porn\s+tube|sex\s+videos|free\s+porn).*$", "", text)
    text = re.sub(r"(?i)\s*\|\s*any\s*porn\s*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    text = re.sub(r"[\s\-\u2013\u2014_|:,]+$", "", text)
    text = re.sub(r"^[\s\-\u2013\u2014_|:,]+", "", text)
    return text.strip()


def _scene_people(
        html_text: str) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, str]],
                                  Optional[str], List[str]]:
    """Parse models, channel and description from the Video Info block."""
    info = _info_block(html_text)
    performers: List[Dict[str, str]] = []
    channel = None
    description = None
    categories: List[str] = []
    seen_people = set()

    def add_person(name: str, url: Optional[str] = None) -> None:
        cleaned = _clean_text(name)
        key = cleaned.casefold()
        if not cleaned or key in seen_people:
            return
        seen_people.add(key)
        person = {"name": cleaned}
        if url:
            person["url"] = url
        performers.append(person)

    for item in _info_items(info):
        plain = _clean_text(item)
        if plain.casefold().startswith("models:"):
            for href, text, _attrs in _anchors(item):
                if re.search(r"/models/[^/?#]+/?", href, re.I) and text:
                    add_person(text, _absolute_url(href))
            for span in re.findall(
                    r"<span\b[^>]*class=[\"'][^\"']*\bmodeltxt\b[^\"']*[\"'][^>]*>"
                    r"(.*?)</span>", item, re.S | re.I):
                add_person(span)
        elif plain.casefold().startswith("categories:"):
            for href, text, _attrs in _anchors(item):
                path = urllib.parse.urlsplit(
                    urllib.parse.urljoin(BASE + "/", href)).path
                if (path.startswith("/categories/") and path != "/categories/"
                        and text):
                    categories.append(text)
        elif plain.casefold().startswith("channel:"):
            if channel is None:
                for href, text, _attrs in _anchors(item):
                    path = urllib.parse.urlsplit(
                        urllib.parse.urljoin(BASE + "/", href)).path
                    if path.startswith("/channel/") and text:
                        channel = {"name": text, "url": _absolute_url(href)}
                        break
        elif plain.casefold().startswith("description:"):
            if description is None:
                em = _match(item, r"<em\b[^>]*>(.*?)</em>")
                value = _clean_text(em) if em else plain[len("Description:"):]
                description = value.strip() or None

    if not performers:
        # Fallback for pages whose Models row is rendered differently.
        for href, text, _attrs in _anchors(info):
            if re.search(r"/models/[^/?#]+/?", href, re.I) and text:
                add_person(text, _absolute_url(href))

    if not categories:
        meta_keywords = _meta(html_text, "keywords")
        if meta_keywords:
            people_keys = {
                _normalize_title(person.get("name")) for person in performers}
            categories = [
                part.strip() for part in meta_keywords.split(",")
                if part.strip()
                and _normalize_title(part) not in people_keys
            ]

    return performers, channel, description, categories


def parse_scene(
        html_text: str, url: str,
        today: Optional[_dt.date] = None) -> Dict[str, Any]:
    """Convert an AnyPorn watch page into a Stash scene fragment."""
    video = _video_object(html_text)
    canonical = _canonical(html_text, url)

    title = _clean_text(video.get("name"))
    if not title:
        title = _clean_text(_meta(html_text, "og:title"))
    if not title:
        title = _clean_text(_match(html_text, r"<title\b[^>]*>(.*?)</title>"))
    title = clean_title(title)
    if not title:
        raise ScraperError("Scene page has no title")

    performers, channel, description, categories = _scene_people(html_text)

    image = video.get("thumbnailUrl")
    if isinstance(image, list):
        image = image[0] if image else None
    if not image:
        image = _meta(html_text, "og:image")
    image = _absolute_url(image, canonical)

    details = _clean_text(video.get("description"))
    if not details:
        details = _clean_text(_meta(html_text, "description"))
    if not details:
        details = description

    date = _parse_date(video.get("uploadDate"), today)
    if not date:
        date = _parse_date(_meta(html_text, "video:release_date"), today)
    if not date:
        submitted = None
        for item in _info_items(_info_block(html_text)):
            plain = _clean_text(item)
            if plain.casefold().startswith("submitted:"):
                submitted = plain[len("Submitted:"):].strip()
                break
        date = _parse_date(submitted, today)

    duration = _parse_duration(video.get("duration"))
    if duration is None:
        duration = _parse_duration(_meta(html_text, "video:duration"))
    if duration is None:
        for item in _info_items(_info_block(html_text)):
            plain = _clean_text(item)
            if plain.casefold().startswith("duration:"):
                duration = _parse_duration(plain[len("Duration:"):].strip())
                break

    studio = channel
    if not studio:
        content_source = _match(
            html_text, r"content_source\s*:\s*['\"]([^'\"]+)['\"]")
        if content_source and content_source.strip():
            studio = {"name": _clean_text(content_source)}

    if not studio:
        studio = {"name": "AnyPorn", "url": BASE + "/"}

    fragment = {
        "title": title,
        "url": canonical,
        "date": date,
        "image": image,
        "duration": duration,
        "details": details,
        "studio": studio,
        "performers": performers,
        "tags": _normalise_tag_list(categories),
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a video id or watch/embed URL."""
    url = scene_url_from(value)
    return parse_scene(http_text(url, referer=f"{BASE}/"), url)


def _list_block(html_text: str) -> str:
    """Slice the video-card listing out of a search or model page."""
    start = html_text.find('class="list-videos"')
    if start == -1:
        start = html_text.find("class='list-videos'")
    block = html_text[start:] if start != -1 else html_text
    for marker in (
            '<div class="pagination', "class='pagination",
            'class="pagination', '<div class="footer'):
        position = block.find(marker)
        if position != -1:
            block = block[:position]
            break
    return block


def parse_scene_list(html_text: str, limit: Optional[int] = None
                     ) -> List[Dict[str, Any]]:
    """Parse video cards from an AnyPorn search or model listing."""
    block = _list_block(html_text or "")
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for chunk in re.split(r"(?=<div class=['\"]item\b)", block)[1:]:
        id_match = re.search(
            r"<a\b[^>]*href=[\"'](?:https?://(?:www\.)?anyporn\.com)?"
            r"/(\d+)/?[\"']", chunk, re.I)
        if not id_match:
            continue
        video_id = id_match.group(1)
        title = _clean_text(_match(
            chunk,
            r"<strong\b[^>]*class=[\"'][^\"']*\btitle\b[^\"']*[\"'][^>]*>"
            r"(.*?)</strong>"))
        if not title:
            img_tag = _match(chunk, r"(<img\b[^>]*>)") or ""
            title = _clean_text(_attr(img_tag, "alt"))
        if not title or video_id in seen:
            continue
        seen.add(video_id)

        img_tag = _match(chunk, r"(<img\b[^>]*>)") or ""
        image = (_attr(img_tag, "data-original")
                 or _attr(img_tag, "data-src")
                 or _attr(img_tag, "src"))
        if image and (image.startswith("data:")
                      or "/images/placeholder.png" in image
                      or "/images/314x177" in image):
            image = None
        duration = _parse_duration(_match(
            chunk, r"element\.innerHTML\s*=\s*[\"']([^\"']+)[\"']"))

        scenes.append(_without_empty({
            "title": title,
            "url": f"{BASE}/{video_id}/",
            "image": _absolute_url(image, BASE + "/") if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search anyporn.com by title and return matching scene fragments."""
    query = clean_title(title) or (title or "").strip()
    if not query:
        return []
    url = f"{BASE}/search/{urllib.parse.quote_plus(query)}/"
    try:
        body = http_text(url, referer=f"{BASE}/")
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    return parse_scene_list(body, limit=limit)


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    """Pick the exact title match, then a prefix match, else the first result."""
    candidates = [scene for scene in scenes if isinstance(scene, dict)]
    if not candidates:
        return None
    wanted = _normalize_title(title)
    if not wanted:
        return candidates[0]
    for scene in candidates:
        if _normalize_title(scene.get("title")) == wanted:
            return scene
    for scene in candidates:
        candidate = _normalize_title(scene.get("title"))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return scene
    return candidates[0]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    """Search by title and return the best matching hydrated scene."""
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


def is_performer_url(value: Any) -> bool:
    parts = urllib.parse.urlsplit(str(value or "").strip())
    host = (parts.hostname or "").casefold()
    if host not in ("anyporn.com", "www.anyporn.com", "m.anyporn.com"):
        return False
    return bool(PERFORMER_PATH_RE.match(parts.path))


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("/"):
        text = BASE + text
    if text.startswith(("http://", "https://")):
        if not is_performer_url(text):
            raise ScraperError(f"Not an AnyPorn performer URL: {value!r}")
        match = PERFORMER_PATH_RE.match(urllib.parse.urlsplit(text).path)
        return f"{BASE}/models/{match.group('slug')}/"
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find an AnyPorn performer in {value!r}")
    return f"{BASE}/models/{slug}/"


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert an AnyPorn model page into a Stash performer fragment."""
    canonical = _canonical(html_text, url)
    name = _clean_text(_match(html_text, r"<h1\b[^>]*>(.*?)</h1>"))
    name = re.sub(
        r"(?i)\s*(?:['\u2019]s)?\s+new\s+videos\s*$", "", name).strip()
    if not name:
        name = _clean_text(_match(html_text, r"<title\b[^>]*>(.*?)</title>"))
        name = re.sub(r"(?i)\s*\|\s*any\s*porn\s*$", "", name).strip()
    if not name:
        raise ScraperError("Performer page has no name")
    return {"name": name, "url": canonical}


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer from a model URL or slug/name."""
    url = performer_url_from(value)
    return parse_performer(http_text(url, referer=f"{BASE}/"), url)


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    """Find a performer by name, preferring the direct /models/<slug>/ page."""
    cleaned = (name or "").strip()
    if not cleaned:
        return None
    wanted = _normalize_title(cleaned)
    slug = _slugify(cleaned)
    if slug:
        try:
            performer = fetch_performer(slug)
            if _normalize_title(performer.get("name")) == wanted:
                return performer
        except ScraperError as exc:
            if exc.status not in (404, 410, None):
                raise

    # Fall back to the cast of matching scenes.
    for scene in search_scenes(cleaned, limit=10)[:5]:
        url = scene.get("url")
        if not url:
            continue
        try:
            parsed = fetch_scene(url)
        except ScraperError:
            continue
        for person in parsed.get("performers") or []:
            if _normalize_title(person.get("name")) != wanted:
                continue
            person_url = person.get("url")
            if person_url:
                try:
                    return fetch_performer(person_url)
                except ScraperError as exc:
                    if exc.status not in (404, 410, None):
                        raise
            return {"name": person.get("name"), "url": person_url} \
                if person_url else {"name": person.get("name")}
    return None


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Return the best matching performer fragment(s) for a name."""
    performer = performer_for_name(name)
    return [performer][:limit] if performer else []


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
    name = str(payload.get("name") or payload.get("title") or "")
    if not name:
        return {}
    return performer_for_name(name) or {}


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
        description="Scrape anyporn.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: ANYPORN_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

    performers = sub.add_parser("performers", help="Look up performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)

    batch = sub.add_parser("batch", help="Scrape scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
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


if __name__ == "__main__":
    sys.exit(main())

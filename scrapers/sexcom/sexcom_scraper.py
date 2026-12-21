#!/usr/bin/env python3
"""Scrape scene and performer metadata from sex.com.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Sex.com is a Next.js site.  Server-rendered pages embed schema.org
``VideoObject`` JSON-LD plus React Server Component flight data carrying the
scene's channel, performers and tags; performer profiles carry their biography
in the same flight data.  Search lives at ``/en/videos?search=<text>`` and
name lookup for performers uses the public ``/portal/api/auto-suggest`` JSON
endpoint.

Final scene and performer results embed their artwork as ``data:`` URIs through
the shared ``xscrape_common.images`` helper, fetched through the same proxy and
headers as the page.  Search actions return lightweight cards without embedded
images.

Proxy support: ``SEXCOM_PROXY`` (or ``--proxy``) overrides, then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or lower case).
"""

from __future__ import annotations

import argparse
import difflib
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli
from xscrape_common.images import get_image_data_url

BASE = "https://www.sex.com"
HOSTS = ("sex.com", "www.sex.com")
IMAGES_BASE = "https://images.sxccdn.com"
VIDEOS_BASE = "https://videos2.sex.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "SEXCOM_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
IMAGE_MAX_BYTES = 2 * 1024 * 1024
HTML_ACCEPT = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
JSON_ACCEPT = "application/json,text/plain,*/*"

SCENE_PATH_RE = re.compile(
    r"^/(?:[a-z]{2}(?:-[a-z]{2})?/)?videos/(?P<id>\d+)(?:/[^/?#]*)?/?$",
    re.I,
)
PERFORMER_PATH_RE = re.compile(
    r"^/(?:[a-z]{2}(?:-[a-z]{2})?/)?pornstars/(?P<id>\d+)(?:/[^/?#]*)?/?$",
    re.I,
)
SCENE_ID_RE = re.compile(r"/(\d+)(?:[/?#]|$)")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?sex\s*[.\-]?\s*com"
    r"\s*[\)\]\}]*\s*")
RESOLUTION_RE = re.compile(
    r"(?i)(?:^|\s)[\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
    r"[\]\)\}]*(?=\s|$)")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
TITLE_NOISE_RE = re.compile(r"[^a-z0-9]+")
ISO_DURATION_RE = re.compile(
    r"^P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)D)?"
    r"(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
    re.I)
FLIGHT_RE = re.compile(
    r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', re.S)
TAG_NOISE_RE = re.compile(r"\s+")
MAX_SEARCH_QUERIES = 4
PHOTO_WIDTH = 908
ACTOR_IMAGE_WIDTH = 120


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def _normalize_proxy(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.casefold() in ("direct", "none", "off"):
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
            return _normalize_proxy(value)
    return None


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _active_proxy(url: str, proxy: Optional[str] = None) -> Optional[str]:
    explicit = bool(proxy) or bool(_proxy_override)
    chosen = _normalize_proxy(proxy) or _proxy()
    if chosen and not explicit and _bypass_proxy(url):
        return None
    return chosen


def _headers(accept: str = HTML_ACCEPT,
             referer: Optional[str] = None) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or f"{BASE}/",
    }


def _curl_text(url: str, proxy: str, accept: str = HTML_ACCEPT,
               referer: Optional[str] = None) -> str:
    headers = _headers(accept, referer)
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "SEXCOM_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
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


def _urllib_text(url: str, proxy: Optional[str],
                 accept: str = HTML_ACCEPT,
                 referer: Optional[str] = None) -> str:
    request = urllib.request.Request(url, headers=_headers(accept, referer))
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
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set SEXCOM_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    return body.decode(charset, "replace")


def http_text(url: str, proxy: Optional[str] = None,
              accept: str = HTML_ACCEPT,
              referer: Optional[str] = None) -> str:
    url = normalize_url(url)
    chosen = _active_proxy(url, proxy)
    if chosen:
        if shutil.which("curl"):
            return _curl_text(url, chosen, accept, referer)
        if chosen.casefold().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset "
                "the proxy environment variables")
        return _urllib_text(url, chosen, accept, referer)
    return _urllib_text(url, None, accept, referer)


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    body = http_text(url, proxy=proxy, accept=JSON_ACCEPT,
                     referer=f"{BASE}/")
    try:
        return json.loads(body)
    except ValueError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc


def _fetch_bytes(url: str, headers: Optional[Dict[str, str]] = None,
                 timeout: int = TIMEOUT) -> Any:
    chosen = _active_proxy(url)
    request_headers = _headers(HTML_ACCEPT, f"{BASE}/")
    request_headers.update(headers or {})
    if chosen and shutil.which("curl"):
        cmd = [
            "curl", "-sSL", "--compressed", "--max-time", str(timeout),
            "--proxy", chosen,
        ]
        for key, value in request_headers.items():
            cmd += ["-H", f"{key}: {value}"]
        cmd.append(url)
        try:
            proc = subprocess.run(cmd, capture_output=True)
        except FileNotFoundError as exc:  # pragma: no cover
            raise ScraperError("curl is required for proxied image fetches") from exc
        if proc.returncode != 0:
            raise ScraperError(
                f"Image request failed for {url}: "
                f"{proc.stderr.decode('utf-8', 'replace').strip()}")
        return proc.stdout, ""
    request = urllib.request.Request(url, headers=request_headers)
    if chosen:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": chosen, "https": chosen}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=timeout) as response:
            return response.read(), (
                response.headers.get_content_type() or "")
    except (urllib.error.URLError, OSError) as exc:
        raise ScraperError(f"Image request failed for {url}: {exc}") from exc


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: int = TIMEOUT) -> Any:
    return _fetch_bytes(url, headers=headers, timeout=timeout)


def _image_data_url(url: Any, page_url: str,
                    cache: Optional[Dict[str, Optional[str]]] = None) -> Optional[str]:
    return get_image_data_url(
        url, client=_image_client, timeout=TIMEOUT,
        max_bytes=IMAGE_MAX_BYTES, referer=page_url, cache=cache)


# ---------------------------------------------------------------------------
# URL and text helpers
# ---------------------------------------------------------------------------


def normalize_url(value: Any) -> str:
    """Return an absolute https://www.sex.com URL for *value*."""
    text = _html.unescape(str(value or "")).strip()
    if not text:
        raise ScraperError("URL is empty")
    if text.startswith("//"):
        text = "https:" + text
    if "://" not in text:
        text = "https://" + text
    parts = urllib.parse.urlsplit(text)
    host = (parts.hostname or "").casefold()
    if host == "sex.com":
        host = "www.sex.com"
    if host not in HOSTS and host != "www.sex.com":
        return urllib.parse.urljoin(text, "")
    netloc = host
    if parts.port:
        netloc = f"{host}:{parts.port}"
    return urllib.parse.urlunsplit(
        ("https", netloc, parts.path or "/", parts.query, ""))


def is_scene_url(url: Any) -> bool:
    try:
        parts = urllib.parse.urlsplit(normalize_url(url))
    except ScraperError:
        return False
    if (parts.hostname or "").casefold() not in HOSTS:
        return False
    return bool(SCENE_PATH_RE.match(parts.path or ""))


def is_performer_url(url: Any) -> bool:
    try:
        parts = urllib.parse.urlsplit(normalize_url(url))
    except ScraperError:
        return False
    if (parts.hostname or "").casefold() not in HOSTS:
        return False
    return bool(PERFORMER_PATH_RE.match(parts.path or ""))


def _scene_id(url: Any) -> Optional[str]:
    try:
        path = urllib.parse.urlsplit(normalize_url(url)).path or ""
    except ScraperError:
        return None
    match = SCENE_PATH_RE.match(path)
    return match.group("id") if match else None


def _performer_id(url: Any) -> Optional[str]:
    try:
        path = urllib.parse.urlsplit(normalize_url(url)).path or ""
    except ScraperError:
        return None
    match = PERFORMER_PATH_RE.match(path)
    return match.group("id") if match else None


def _clean_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = _html.unescape(str(value))
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(text.split()).strip() or None


def _clean_details(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value)
    text = re.sub(r"(?is)<br\s*/?>", "\n", text)
    text = re.sub(r"(?is)</p\s*>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line).strip() or None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _meta(html_text: str, *keys: str) -> Optional[str]:
    wanted = {key.casefold() for key in keys}
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I | re.S):
        names = {
            (_attr(tag, "property") or "").casefold(),
            (_attr(tag, "name") or "").casefold(),
            (_attr(tag, "itemprop") or "").casefold(),
        }
        if names & wanted:
            content = _attr(tag, "content")
            if content:
                return content
    return None


def _canonical_url(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I | re.S):
        rel = (_attr(tag, "rel") or "").casefold()
        if "canonical" not in rel.split():
            continue
        href = _attr(tag, "href")
        if href:
            candidate = urllib.parse.urljoin(fallback, href)
            try:
                return normalize_url(candidate)
            except ScraperError:
                return fallback
    return fallback


def _date(value: Any) -> Optional[str]:
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", str(value or "").strip())
    return match.group(1) if match else None


def _iso_duration(value: Any) -> Optional[int]:
    if isinstance(value, (int, float)) and value > 0:
        return int(value)
    match = ISO_DURATION_RE.match(str(value or "").strip())
    if not match:
        return None
    _years, _months, days, hours, minutes, seconds = match.groups()
    total = (
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + int(float(seconds or 0)))
    return total or None


def _capitalize(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    return " ".join(word[:1].upper() + word[1:].lower()
                    for word in re.split(r"[-_\s]+", text) if word)


def clean_title(value: Any) -> str:
    text = _clean_text(value) or ""
    text = EXTENSION_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = RESOLUTION_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-\u2013\u2014_|:/]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _title_key(value: Any) -> str:
    text = clean_title(value).casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", text).split())


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# Flight data and JSON-LD parsing
# ---------------------------------------------------------------------------


def flight_text(html_text: str) -> str:
    """Return the decoded React Server Component flight payload."""
    parts: List[str] = []
    for match in FLIGHT_RE.finditer(html_text or ""):
        try:
            value = json.loads(match.group(1))
        except ValueError:
            continue
        if isinstance(value, str):
            parts.append(value)
    return "".join(parts)


def _json_at(text: str, start: int) -> Optional[Any]:
    if start < 0 or start >= len(text) or text[start] not in "{[":
        return None
    try:
        value, _end = json.JSONDecoder().raw_decode(text, start)
    except ValueError:
        return None
    return value


def _iter_objects_after_key(flight: str, key: str):
    pattern = re.compile(r'"' + re.escape(key) + r'"\s*:\s*\{')
    for match in pattern.finditer(flight or ""):
        start = flight.find("{", match.start())
        value = _json_at(flight, start)
        if isinstance(value, dict):
            yield value


def _video_object(flight: str, expected_id: Optional[str] = None) -> Dict[str, Any]:
    fallback: Dict[str, Any] = {}
    for obj in _iter_objects_after_key(flight, "video"):
        if not obj.get("title") or obj.get("id") is None:
            continue
        if expected_id is not None and str(obj.get("id")) == str(expected_id):
            return obj
        if not fallback:
            fallback = obj
    return fallback


def _pornstar_object(flight: str,
                     expected_id: Optional[str] = None) -> Dict[str, Any]:
    fallback: Dict[str, Any] = {}
    for obj in _iter_objects_after_key(flight, "pornstar"):
        if not obj.get("name") or obj.get("id") is None:
            continue
        if isinstance(obj.get("id"), bool):
            continue
        if not str(obj.get("id")).isdigit():
            continue
        if expected_id is not None and str(obj.get("id")) == str(expected_id):
            return obj
        if not fallback:
            fallback = obj
    return fallback


def _video_details(flight: str) -> Dict[str, Any]:
    for obj in _iter_objects_after_key(flight, "videoDetails"):
        if isinstance(obj.get("tags"), list):
            return obj
    return {}


def _flight_pornstars(flight: str) -> List[Dict[str, Any]]:
    pattern = re.compile(r'"pornstars"\s*:\s*\[')
    for match in pattern.finditer(flight or ""):
        start = flight.find("[", match.start())
        value = _json_at(flight, start)
        if not isinstance(value, list):
            continue
        items = [item for item in value
                 if isinstance(item, dict) and item.get("name")
                 and item.get("id") is not None]
        if items:
            return items
    return []


def _videos_array(flight: str) -> List[Dict[str, Any]]:
    pattern = re.compile(r'"videos"\s*:\s*\[')
    for match in pattern.finditer(flight or ""):
        start = flight.find("[", match.start())
        value = _json_at(flight, start)
        if not isinstance(value, list):
            continue
        items = [item for item in value
                 if isinstance(item, dict) and item.get("title")
                 and item.get("id") is not None]
        if items:
            return items
    return []


def _json_ld_nodes(html_text: str) -> List[Dict[str, Any]]:
    nodes: List[Dict[str, Any]] = []
    for match in re.finditer(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html_text or "", re.S | re.I):
        try:
            data = json.loads(match.group(1).strip())
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            if "@graph" in item and isinstance(item["@graph"], list):
                nodes.extend(node for node in item["@graph"]
                             if isinstance(node, dict))
            else:
                nodes.append(item)
    return nodes


def _video_ld(html_text: str) -> Dict[str, Any]:
    for node in _json_ld_nodes(html_text):
        kinds = node.get("@type")
        kinds = kinds if isinstance(kinds, list) else [kinds]
        if any(str(kind or "").casefold() == "videoobject"
               for kind in kinds):
            return node
    return {}


def _resolve_flight_ref(flight: str, value: Any) -> Optional[str]:
    """Resolve a flight chunk reference such as ``$3a`` to its text."""
    if not isinstance(value, str) or not value.startswith("$"):
        return _clean_details(value)
    ref = value[1:]
    if not ref or ref == "undefined":
        return None
    match = re.search(
        r"(?:^|\n)" + re.escape(ref) + r":T([0-9a-fA-F]+),", flight or "")
    if match:
        length = int(match.group(1), 16)
        raw = flight[match.end():].encode("utf-8", "replace")
        return _clean_details(raw[:length].decode("utf-8", "replace"))
    quoted = re.search(
        r"(?:^|\n)" + re.escape(ref) + r":(\"(?:[^\"\\]|\\.)*\")",
        flight or "", re.S)
    if quoted:
        try:
            return _clean_details(json.loads(quoted.group(1)))
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _scene_image(video: Dict[str, Any], ld: Dict[str, Any],
                 html_text: str) -> Optional[str]:
    thumbnail = ld.get("thumbnailUrl")
    if isinstance(thumbnail, list):
        thumbnail = thumbnail[0] if thumbnail else None
    for candidate in (thumbnail, _meta(html_text, "og:image",
                                       "twitter:image")):
        text = _clean_text(candidate)
        if text:
            return urllib.parse.urljoin(BASE + "/", text)
    video_id = video.get("id")
    poster = _clean_text(video.get("posterImage"))
    if video_id is not None and poster:
        return (
            f"{IMAGES_BASE}/videos/{video_id}/{PHOTO_WIDTH}/{poster}.jpeg")
    return None


def _scene_performers(ld: Dict[str, Any], flight: str) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    seen = set()

    def add(name: Any, url: Any = None) -> None:
        cleaned = _clean_text(name)
        if not cleaned:
            return
        key = cleaned.casefold()
        if key in seen:
            return
        seen.add(key)
        entry: Dict[str, Any] = {"name": cleaned}
        performer_url = None
        if url:
            text = _clean_text(url)
            if text:
                try:
                    absolute = urllib.parse.urljoin(BASE + "/", text)
                    pid = _performer_id(absolute)
                except ScraperError:
                    pid = None
                if pid:
                    performer_url = f"{BASE}/en/pornstars/{pid}"
                elif text.startswith("http"):
                    performer_url = text
        if performer_url:
            entry["urls"] = [performer_url]
        performers.append(entry)

    actors = ld.get("actor")
    if isinstance(actors, dict):
        actors = [actors]
    for actor in actors or []:
        if isinstance(actor, dict):
            add(actor.get("name"), actor.get("url"))
    if not performers:
        for item in _flight_pornstars(flight):
            pid = item.get("id")
            url = f"{BASE}/en/pornstars/{pid}" if pid is not None else None
            add(item.get("name"), url)
    return performers


def _scene_studio(video: Dict[str, Any], ld: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    channel = video.get("channel")
    if isinstance(channel, dict):
        name = _clean_text(channel.get("name"))
        if name:
            studio: Dict[str, Any] = {"name": name}
            if channel.get("id") is not None:
                studio["url"] = f"{BASE}/en/channels/{channel['id']}"
            return studio
    company = ld.get("productionCompany")
    if isinstance(company, list) and company:
        company = company[0]
    if isinstance(company, dict):
        name = _clean_text(company.get("name"))
        if name:
            studio = {"name": name}
            if company.get("url"):
                studio["url"] = urllib.parse.urljoin(BASE + "/",
                                                     str(company["url"]))
            return studio
    return None


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a Sex.com scene page into a raw Stash scene fragment."""
    if not is_scene_url(url):
        raise ScraperError(f"Not a sex.com scene URL: {url!r}")

    flight = flight_text(html_text)
    ld = _video_ld(html_text)
    expected_id = _scene_id(url)
    video = _video_object(flight, expected_id)
    if not ld and not video:
        raise ScraperError("Scene page has no VideoObject metadata")

    video_id = video.get("id")
    if video_id is None:
        url_match = re.search(r"/videos/(\d+)", str(ld.get("url") or ""))
        video_id = url_match.group(1) if url_match else expected_id

    title = _clean_text(ld.get("name")) or _clean_text(video.get("title"))
    if not title:
        title = _clean_text(_meta(html_text, "og:title", "twitter:title"))
    if not title:
        title = _clean_text(
            re.search(r"<title[^>]*>(.*?)</title>", html_text or "",
                      re.S | re.I).group(1)
            if re.search(r"<title[^>]*>(.*?)</title>", html_text or "",
                         re.S | re.I) else None)
    if title:
        title = re.sub(r"(?i)\s*\|\s*Sex\.com\s*$", "", title).strip()
    if not title:
        raise ScraperError("Scene page has no title")

    canonical = _canonical_url(html_text, normalize_url(url))
    if not is_scene_url(canonical):
        canonical = f"{BASE}/en/videos/{video_id}" if video_id else normalize_url(url)

    duration = video.get("durationSec")
    if not isinstance(duration, int) or duration <= 0:
        duration = _iso_duration(ld.get("duration"))
    date = _date(video.get("publishedAt")) or _date(ld.get("uploadDate"))
    details = _video_details(flight)
    tag_names = [
        tag.get("name") for tag in details.get("tags") or []
        if isinstance(tag, dict) and tag.get("name")
    ]
    if not tag_names:
        tag_names = [
            tag for tag in (ld.get("genre") if isinstance(ld.get("genre"), list)
                            else [ld.get("genre")]) if tag
        ]

    fragment: Dict[str, Any] = {
        "title": title,
        "urls": [canonical],
        "image": _scene_image(video, ld, html_text),
        "duration": duration,
        "date": date,
        "studio": _scene_studio(video, ld),
        "performers": _scene_performers(ld, flight),
        "tags": _normalise_tag_list(tag_names),
    }
    return _without_empty(fragment)


def _card_fragment(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    video_id = item.get("id")
    title = _clean_text(item.get("title"))
    if video_id is None or not title:
        return None
    fragment: Dict[str, Any] = {
        "title": title,
        "urls": [f"{BASE}/en/videos/{video_id}"],
        "duration": item.get("durationSec"),
        "date": _date(item.get("publishedAt")),
    }
    poster = _clean_text(item.get("posterImage"))
    if poster:
        fragment["image"] = (
            f"{IMAGES_BASE}/videos/{video_id}/{PHOTO_WIDTH}/{poster}.jpeg")
    channel = item.get("channel")
    if isinstance(channel, dict):
        name = _clean_text(channel.get("name"))
        if name:
            studio: Dict[str, Any] = {"name": name}
            if channel.get("id") is not None:
                studio["url"] = f"{BASE}/en/channels/{channel['id']}"
            fragment["studio"] = studio
    if not isinstance(fragment.get("duration"), int):
        fragment.pop("duration", None)
    return _without_empty(fragment)


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse scene cards from a Sex.com search page."""
    flight = flight_text(html_text)
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for item in _videos_array(flight):
        fragment = _card_fragment(item)
        if not fragment:
            continue
        url = fragment["urls"][0]
        if url in seen:
            continue
        seen.add(url)
        scenes.append(fragment)
        if limit and len(scenes) >= limit:
            break
    return scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text or not is_scene_url(text):
        raise ScraperError(f"Not a sex.com scene URL: {value!r}")
    url = normalize_url(text)
    page = http_text(url, referer=f"{BASE}/")
    fragment = parse_scene(page, url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], fragment["urls"][0])
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def _search_url(query: str, page: int = 1) -> str:
    params: Dict[str, Any] = {"search": query}
    if page and page > 1:
        params["page"] = page
    return f"{BASE}/en/videos?{urllib.parse.urlencode(params)}"


def search_scenes(query: Any, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    page = http_text(_search_url(text), referer=f"{BASE}/")
    return parse_scene_list(page, limit=limit)


def _search_queries(title: Any) -> List[str]:
    cleaned = clean_title(title)
    tokens = cleaned.split()
    queries: List[str] = []
    for count in range(len(tokens), 0, -1):
        query = " ".join(tokens[:count])
        if query and query not in queries:
            queries.append(query)
        if count <= 2 or len(queries) >= MAX_SEARCH_QUERIES:
            break
    return queries


def pick_best_scene(scenes: Iterable[Dict[str, Any]],
                    title: Any) -> Optional[Dict[str, Any]]:
    candidates = [item for item in scenes if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = _title_key(title)
    if not wanted:
        return candidates[0]
    best = None
    best_ratio = 0.0
    for scene in candidates:
        key = _title_key(scene.get("title"))
        if key == wanted:
            return scene
        ratio = difflib.SequenceMatcher(None, wanted, key).ratio()
        if ratio > best_ratio:
            best = scene
            best_ratio = ratio
    if best is not None and (
            best_ratio >= 0.85
            or _title_key(best.get("title")).startswith(wanted)
            or wanted.startswith(_title_key(best.get("title")))):
        return best
    return None


def scene_for_title(title: Any, limit: int = 20) -> Dict[str, Any]:
    cleaned = clean_title(title)
    if not cleaned:
        return {}
    wanted = _title_key(cleaned)
    fallback: Optional[Dict[str, Any]] = None
    for query in _search_queries(cleaned):
        try:
            scenes = search_scenes(query, limit=limit)
        except ScraperError:
            scenes = []
        best = pick_best_scene(scenes, cleaned)
        if best:
            if _title_key(best.get("title")) == wanted:
                try:
                    return fetch_scene(best["urls"][0])
                except ScraperError:
                    return best
            if fallback is None:
                fallback = best
        if fallback is not None and len(scenes) > 0:
            break
    if fallback:
        try:
            return fetch_scene(fallback["urls"][0])
        except ScraperError:
            return fallback
    return {}


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if not url:
        urls = payload.get("urls")
        if isinstance(urls, list) and urls:
            url = urls[0]
    if url:
        try:
            url_text = normalize_url(url)
        except ScraperError:
            url_text = ""
        if url_text and is_scene_url(url_text):
            return fetch_scene(url_text)

    title = str(payload.get("title") or payload.get("name") or "").strip()
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(clean_title(title) or title) or {}


# ---------------------------------------------------------------------------
# Performer parsing and lookup
# ---------------------------------------------------------------------------


def _performer_image(obj: Dict[str, Any]) -> Optional[str]:
    pid = obj.get("id")
    thumb = _clean_text(obj.get("standingThumbnail"))
    if pid is None or not thumb:
        return None
    return f"{IMAGES_BASE}/actors/{pid}/{ACTOR_IMAGE_WIDTH}/{thumb}.jpeg"


def _gender(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    key = text.casefold().replace("_", " ")
    mapping = {
        "female": "Female",
        "woman": "Female",
        "male": "Male",
        "man": "Male",
        "transsexual woman": "Transgender Female",
        "trans woman": "Transgender Female",
        "female (trans)": "Transgender Female",
        "transsexual man": "Transgender Male",
        "trans man": "Transgender Male",
        "non binary": "Non-Binary",
        "nonbinary": "Non-Binary",
    }
    return mapping.get(key, text)


def _yes_no(value: Any) -> Optional[str]:
    if isinstance(value, bool):
        return "Yes" if value else None
    text = _clean_text(value)
    if not text:
        return None
    if text.casefold() in ("true", "yes", "1"):
        return "Yes"
    if text.casefold() in ("false", "no", "0"):
        return None
    return text


def performer_from_object(obj: Dict[str, Any], flight: str,
                          url: Optional[str] = None) -> Dict[str, Any]:
    name = _clean_text(obj.get("name"))
    if not name:
        raise ScraperError("Performer has no name")
    pid = obj.get("id")
    profile_url = url
    if pid is not None:
        profile_url = f"{BASE}/en/pornstars/{pid}"
    if not profile_url:
        raise ScraperError("Performer has no URL")

    bio = obj.get("bio") if isinstance(obj.get("bio"), dict) else {}
    details = _resolve_flight_ref(flight, obj.get("description"))
    fragment: Dict[str, Any] = {
        "name": name,
        "urls": [profile_url],
        "image": _performer_image(obj),
        "details": details,
        "gender": _gender(obj.get("gender")),
        "birthdate": _date(bio.get("birthdate")),
        "country": _clean_text(bio.get("birthplaceCountry")),
        "ethnicity": _capitalize(bio.get("ethnicity")),
        "hair_color": _capitalize(bio.get("hairColor")),
        "eye_color": _capitalize(bio.get("eyeColor")),
    }
    height = bio.get("heightCm")
    if isinstance(height, (int, float)) and height > 0:
        fragment["height"] = str(int(height))
    weight = bio.get("weightKg")
    if isinstance(weight, (int, float)) and weight > 0:
        fragment["weight"] = str(int(weight))
    fragment["tattoos"] = _yes_no(bio.get("hasTattoo"))
    fragment["piercings"] = _yes_no(bio.get("hasPiercing"))
    return _without_empty(fragment)


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a Sex.com performer profile page into a raw Stash fragment."""
    if not is_performer_url(url):
        raise ScraperError(f"Not a sex.com performer URL: {url!r}")
    flight = flight_text(html_text)
    expected_id = _performer_id(url)
    obj = _pornstar_object(flight, expected_id)
    if not obj:
        raise ScraperError("Performer page has no profile data")
    canonical = _canonical_url(html_text, normalize_url(url))
    if not is_performer_url(canonical):
        canonical = f"{BASE}/en/pornstars/{obj.get('id')}"
    return performer_from_object(obj, flight, canonical)


def parse_auto_suggest(data: Any) -> List[Dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    performers: List[Dict[str, Any]] = []
    seen = set()
    for item in data.get("pornstars") or []:
        if not isinstance(item, dict):
            continue
        name = _clean_text(item.get("name"))
        pid = item.get("id")
        if not name or pid is None:
            continue
        key = (name.casefold(), str(pid))
        if key in seen:
            continue
        seen.add(key)
        fragment: Dict[str, Any] = {
            "name": name,
            "urls": [f"{BASE}/en/pornstars/{pid}"],
            "image": _performer_image(item),
        }
        performers.append(_without_empty(fragment))
    return performers


def search_performers(name: Any, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean_text(name)
    if not query or len(query) < 2:
        return []
    params = {
        "search": query,
        "pornstar-limit": max(1, int(limit)),
        "creator-limit": 3,
        "channel-limit": 3,
        "tag-limit": 7,
        "tag-synonym-limit": 7,
        "sexual-orientation": "straight",
    }
    url = f"{BASE}/portal/api/auto-suggest?{urllib.parse.urlencode(params)}"
    try:
        data = http_json(url)
    except ScraperError:
        return []
    return parse_auto_suggest(data)


def _pick_performer(performers: Iterable[Dict[str, Any]],
                    name: Any) -> Optional[Dict[str, Any]]:
    candidates = [item for item in performers if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = _title_key(name)
    for performer in candidates:
        if _title_key(performer.get("name")) == wanted:
            return performer
    if len(candidates) == 1 and wanted:
        return candidates[0]
    return None


def performer_for_name(name: Any) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    candidates = search_performers(cleaned, limit=20)
    wanted = _title_key(cleaned)
    for performer in candidates:
        if _title_key(performer.get("name")) == wanted:
            urls = performer.get("urls") or []
            if urls:
                try:
                    return fetch_performer(urls[0])
                except ScraperError:
                    return performer
    if candidates:
        candidate = candidates[0]
        ratio = difflib.SequenceMatcher(
            None, wanted, _title_key(candidate.get("name"))).ratio()
        if ratio >= 0.85:
            return candidate
    return None


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text or not is_performer_url(text):
        raise ScraperError(f"Not a sex.com performer URL: {value!r}")
    url = normalize_url(text)
    page = http_text(url, referer=f"{BASE}/")
    fragment = parse_performer(page, url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], fragment["urls"][0])
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if not url:
        urls = payload.get("urls")
        if isinstance(urls, list) and urls:
            url = urls[0]
    if url:
        try:
            url_text = normalize_url(url)
        except ScraperError:
            url_text = ""
        if url_text and is_performer_url(url_text):
            return fetch_performer(url_text)
    name = str(payload.get("name") or payload.get("title") or "").strip()
    performer = performer_for_name(name) if name else None
    return performer or {}


# ---------------------------------------------------------------------------
# Stash entry point
# ---------------------------------------------------------------------------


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
        name = str(payload.get("name") or payload.get("title") or "")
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
    print(f"wrote {ok} scene(s), skipped {failed}", file=sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape sex.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: SEXCOM_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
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
    performer = sub.add_parser(
        "performer", help="Print a performer fragment for a URL")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)
    return parser


def _stash_result(value: Any) -> Any:
    """Rename deprecated ``url`` fields and normalise returned tags."""
    if isinstance(value, dict):
        result: Dict[str, Any] = {}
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


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Scrape scene and performer metadata from faphouse.com / fhchannel.com.

FapHouse and FHChannel are the same catalogue served from two domains.  Video
pages use ``/videos/<slug>-<shortid>`` and embed a ``view-state-data`` JSON
blob with the numeric video id, studio, performer names, duration and publish
date.  The visible page supplies the title, description, poster, categories
and the signed free-trailer URL.

The full videos are purchase-gated.  This module only reads public HTML; it
never requests media and never tries to bypass paywalls, DRM or authentication.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``), which reads one JSON
  fragment from stdin and writes one JSON fragment (or array of fragments) to
  stdout.

``curl_cffi`` is used for Chrome TLS/browser impersonation.  A ``curl``
subprocess fallback keeps SOCKS proxies working when curl_cffi is missing.
``socks5://`` proxies are rewritten to ``socks5h://`` so DNS is resolved by
the proxy inside containers.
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
from xscrape_common.titles import pick_best as _pick_best_title

try:  # pragma: no cover - exercised implicitly when the host has curl_cffi
    from curl_cffi import requests as _curl_requests
except Exception:  # pragma: no cover - optional dependency
    _curl_requests = None

BASE = "https://faphouse.com"
ALT_BASE = "https://fhchannel.com"
SITE_DOMAINS = ("faphouse.com", "fhchannel.com")
SHORT_DOMAINS = ("fhgte.com",)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "FAPHOUSE_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 40

SCENE_PATH_RE = re.compile(
    r"/videos/(?:(?P<slug>[^/?#]+)-)?(?P<id>[A-Za-z0-9]{4,12})(?:/)?$",
    re.IGNORECASE)
PERFORMER_PATH_RE = re.compile(
    r"/(?P<kind>pornstars|models)/(?P<slug>[^/?#]+)(?:/)?$",
    re.IGNORECASE)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b(?:faphouse|fhchannel)"
    r"(?:\s*[.\-]?\s*com)?\b\s*[\)\]\}]*\s*")
XXX_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*xxx\s+videos?\b\s*[\)\]\}]*\s*")
# Discreet Access / Serious-Cash network sites whose scenes are also carried
# by FapHouse/FHChannel (including 18Videoz and its sister tours).  Local
# filenames often start with the site name before the scene title.
NETWORK_SITE_NAMES = (
    "18videoz", "18 videoz",
    "teenylovers", "teeny lovers",
    "casualteensex", "casual teen sex",
    "younglibertines", "young libertines",
    "youngsexparties", "young sex parties",
    "teensanalyzed", "teens analyzed",
    "sellyourgf", "sell your gf", "sellyourgirlfriend",
    "sell your girlfriend",
    "pornfilms3d", "porn films 3d",
    "firstanaldate", "first anal date",
    "bangmyteenass", "bang my teen ass",
    "youngcourtesans", "young courtesans",
    "18flesh", "18 flesh",
    "18pussyclub", "18 pussy club",
    "girlsnextdoorabused", "girls next door abused",
    "homepornotapes", "home pornotapes",
    "ishootmygirl", "i shoot my girl",
    "mydirtygf", "my dirty gf",
    "nasty-angels", "nasty angels",
    "olddicksyoungchix", "old dicks young chix",
    "teen-teacher", "teen teacher",
)
_NETWORK_ALT = "|".join(
    re.escape(name).replace(r"\ ", r"\s+")
    for name in sorted(NETWORK_SITE_NAMES, key=len, reverse=True))
NETWORK_NOISE_RE = re.compile(
    r"(?i)^\s*[\(\[\{]*\s*(?:" + _NETWORK_ALT + r")"
    r"(?:\s*[.\-]?\s*com)?\s*[\)\]\}]*\s*(?:[-–—_|:/]+\s*)?")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:/]+|[\s\-–—_|:/]+$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None
_sessions: Dict[str, Any] = {}


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def _normalize_proxy(value: Any) -> str:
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
            text = value.strip()
            if text.casefold() in ("direct", "none", "off"):
                return None
            return _normalize_proxy(text)
    return None


def _headers(referer: Optional[str] = None) -> Dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9",
        "Accept-Language": "en-US,en;q=0.9",
    }
    if referer:
        headers["Referer"] = referer
    return headers


def _session(proxy: Optional[str]):
    key = proxy or ""
    session = _sessions.get(key)
    if session is None and _curl_requests is not None:
        session = _curl_requests.Session(impersonate="chrome", trust_env=False)
        if proxy:
            session.proxies = {"http": proxy, "https": proxy}
        _sessions[key] = session
    return session


def _curl_text(
        url: str,
        proxy: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Fetch through curl so SOCKS proxies work without extra Python deps."""
    if not shutil.which("curl"):
        return None
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "-A", USER_AGENT,
    ]
    if proxy:
        cmd.extend(["--proxy", proxy])
    else:
        cmd.extend(["--noproxy", "*"])
    for key, value in (headers or {}).items():
        cmd.extend(["-H", f"{key}: {value}"])
    cmd.append(url)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: {result.stderr.strip()}")
    return result.stdout


def _urllib_text(url: str, headers: Dict[str, str]) -> str:
    request = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set FAPHOUSE_PROXY or HTTPS_PROXY if the site is blocked.") from exc
    return body.decode(charset, "replace")


def http_text(
        url: str,
        proxy: Optional[str] = None,
        referer: Optional[str] = None) -> str:
    """GET *url* and return the decoded body.

    Uses a persistent curl_cffi session with Chrome impersonation.  Falls back
    to the ``curl`` binary (needed for SOCKS proxies) and to urllib as a last
    resort.  Media URLs are never requested.
    """
    proxy = proxy or _proxy()
    headers = _headers(referer or url)

    session = _session(proxy)
    if session is not None:
        try:
            response = session.get(url, headers=headers, timeout=TIMEOUT)
            if response.status_code < 400:
                return response.text
            if not proxy:
                raise ScraperError(
                    f"HTTP {response.status_code} for {url}",
                    status=response.status_code)
        except ScraperError:
            if not proxy:
                raise
        except Exception as exc:
            if not proxy:
                raise ScraperError(f"Request failed for {url}: {exc}") from exc

    if proxy:
        body = _curl_text(url, proxy=proxy, headers=headers)
        if body is not None:
            return body
    return _urllib_text(url, headers)


def _get_with_fallback(path: str) -> str:
    """Fetch *path* from faphouse.com, retrying the twin fhchannel.com."""
    try:
        return http_text(BASE + path)
    except ScraperError:
        return http_text(ALT_BASE + path)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    return " ".join(text.split())


def _clean_block(value: Any) -> str:
    text = re.sub(
        r"(?i)<br\s*/?>|</(?:p|li|h[1-6]|div)\s*>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line)


def _match(html_text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, html_text, flags)
    return match.group(1) if match else None


def _og(html_text: str, prop: str) -> Optional[str]:
    patterns = (
        rf'<meta[^>]+property=["\']{re.escape(prop)}["\'][^>]+'
        rf'content="([^"]*)"',
        rf"<meta[^>]+property=['\"]{re.escape(prop)}['\"][^>]+"
        rf"content='([^']*)'",
        rf'<meta[^>]+content="([^"]*)"[^>]+'
        rf'property=["\']{re.escape(prop)}["\']',
        rf"<meta[^>]+content='([^']*)'[^>]+"
        rf"property=['\"]{re.escape(prop)}['\"]",
        rf'<meta[^>]+name=["\']{re.escape(prop)}["\'][^>]+'
        rf'content="([^"]*)"',
    )
    for pattern in patterns:
        value = _match(html_text, pattern)
        if value is not None:
            return html.unescape(value).strip()
    return None


def _canonical(html_text: str) -> Optional[str]:
    return _match(
        html_text,
        r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
    ) or _match(
        html_text,
        r'<link[^>]+href=["\']([^"\']+)["\'][^>]+rel=["\']canonical["\']',
    )


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


def _unique_named(entries: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    unique = []
    for entry in entries:
        key = str(entry.get("name") or "").casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(entry)
    return unique


def _unique_scenes(entries: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    unique = []
    for entry in entries:
        key = str(entry.get("url") or "").casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(entry)
    return unique


def _slugify(value: Any) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", str(value or "").casefold()).strip("-")
    return text


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    for fmt in (
            "%d.%m.%Y", "%d/%m/%Y", "%Y/%m/%d",
            "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_duration(value: Any) -> Optional[int]:
    """Parse seconds, ``26:35``, ``1:02:03`` or ISO-8601 into seconds."""
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    match = re.fullmatch(
        r"P?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?"
        r"(?:(\d+(?:\.\d+)?)S)?)?",
        text, re.IGNORECASE)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    if not any((days, hours, minutes, seconds)):
        return None
    return int(
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + float(seconds or 0))


def _int_or_none(value: Any) -> Optional[int]:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _normalize(value: Any) -> str:
    cleaned = str(value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def normalize_title(value: str) -> str:
    return _normalize(value)


def normalize_name(value: str) -> str:
    return _normalize(value)


# ---------------------------------------------------------------------------
# URL handling
# ---------------------------------------------------------------------------


def _site_host(host: str) -> Optional[str]:
    host = (host or "").casefold().rstrip(".")
    for short_domain in SHORT_DOMAINS:
        if host == short_domain or host.endswith("." + short_domain):
            return "fhchannel.com"
    for domain in SITE_DOMAINS:
        if host == domain:
            return domain
        if host.endswith("." + domain):
            prefix = host[:-(len(domain) + 1)]
            if re.fullmatch(r"[a-z]{2,3}", prefix):
                return domain
    return None


def is_site_url(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    candidate = text if "://" in text else "https://" + text.lstrip("/")
    return _site_host(urllib.parse.urlsplit(candidate).hostname or "") is not None


def scene_url_from(value: Any) -> str:
    """Return a canonical ``/videos/<slug>-<shortid>`` URL for either domain."""
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Empty video URL")

    if text.startswith("/"):
        candidate = BASE + text
    elif "://" not in text:
        candidate = "https://" + text
    else:
        candidate = text

    parsed = urllib.parse.urlsplit(candidate)
    domain = _site_host(parsed.hostname or "")
    if domain is None:
        raise ScraperError(f"Not a FapHouse/FHChannel URL: {value!r}")

    match = SCENE_PATH_RE.search(parsed.path)
    if not match:
        raise ScraperError(f"Could not find a video id in {value!r}")
    slug = match.group("slug")
    video_id = match.group("id")
    if slug:
        return f"https://{domain}/videos/{slug}-{video_id}"
    return f"https://{domain}/videos/{video_id}"


def video_id_from(value: Any) -> Optional[str]:
    """Return the short id (for example ``jWz804``) from an id or URL."""
    text = str(value or "").strip()
    if not text:
        return None
    if "://" not in text and "/" not in text:
        return text if re.fullmatch(r"[A-Za-z0-9]{4,12}", text) else None
    try:
        url = scene_url_from(text)
    except ScraperError:
        return None
    match = SCENE_PATH_RE.search(urllib.parse.urlsplit(url).path)
    return match.group("id") if match else None


def performer_url_from(value: Any) -> str:
    """Return a ``/pornstars/<slug>`` or ``/models/<slug>`` URL."""
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Empty performer URL")

    looks_like_url = (
        "://" in text or text.startswith("/")
        or any(domain in text.casefold() for domain in SITE_DOMAINS))
    if looks_like_url:
        candidate = text if "://" in text else (
            text if text.startswith("/") else "https://" + text)
        parsed = urllib.parse.urlsplit(candidate)
        domain = _site_host(parsed.hostname or "")
        if domain is None:
            raise ScraperError(f"Not a FapHouse/FHChannel URL: {value!r}")
        match = PERFORMER_PATH_RE.search(parsed.path)
        if match:
            kind = match.group("kind").casefold()
            slug = _slugify(match.group("slug"))
            return f"https://{domain}/{kind}/{slug}"

    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a performer in {value!r}")
    return f"{BASE}/pornstars/{slug}"


# ---------------------------------------------------------------------------
# Embedded JSON
# ---------------------------------------------------------------------------


def _script_json(html_text: str, script_id: str) -> Optional[Dict[str, Any]]:
    match = re.search(
        r'<script\b[^>]*\bid=["\']' + re.escape(script_id) + r'["\'][^>]*>'
        r'(.*?)</script>', html_text, re.S | re.I)
    if not match:
        return None
    try:
        data = json.loads(match.group(1).strip())
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _video_state(html_text: str) -> Dict[str, Any]:
    state = _script_json(html_text, "view-state-data") or {}
    video = state.get("video")
    return video if isinstance(video, dict) else {}


def _view_event(html_text: str) -> Dict[str, Any]:
    state = _script_json(html_text, "view-state-data") or {}
    events = state.get("viewEvents")
    if isinstance(events, list) and events and isinstance(events[0], dict):
        data = events[0].get("data")
        if isinstance(data, dict):
            return data
    return {}


def _string_list(value: Any) -> List[str]:
    if isinstance(value, str):
        value = [value]
    if isinstance(value, dict):
        value = list(value.values())
    if not isinstance(value, list):
        return []
    names = []
    seen = set()
    for item in value:
        name = _clean_text(item)
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            names.append(name)
    return names


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def _scene_title(html_text: str) -> Optional[str]:
    for match in re.finditer(r"<h1\b[^>]*>(.*?)</h1>", html_text, re.S | re.I):
        title = _clean_text(match.group(1))
        if title and "verify your age" not in title.casefold():
            return title
    return None


def _scene_duration(html_text: str) -> Optional[int]:
    duration = _parse_duration(_match(
        html_text,
        r'<span[^>]+class=["\'][^"\']*video-info-details__video-duration'
        r'[^"\']*["\'][^>]*>(.*?)</span>'))
    if duration is not None:
        return duration
    duration = _parse_duration(_match(
        html_text, r'data-el-duration=["\']([^"\']+)["\']'))
    if duration is not None:
        return duration
    return _parse_duration(_og(html_text, "og:video:duration"))


def _scene_description(html_text: str) -> Optional[str]:
    value = _match(
        html_text, r'data-el-content-description\s*=\s*"([^"]*)"')
    if value is None:
        value = _match(
            html_text, r"data-el-content-description\s*=\s*'([^']*)'")
    if value:
        text = _clean_block(value)
        if text:
            return text
    value = _match(
        html_text,
        r'<div[^>]+class=["\'][^"\']*'
        r'video-info-details__description["\'][^>]*>(.*?)</div>')
    if value:
        paragraph = _match(value, r"<p\b[^>]*>(.*?)</p>")
        if paragraph:
            text = _clean_block(paragraph)
            if text:
                return text
    return _og(html_text, "og:description")


def _scene_image(html_text: str) -> Optional[str]:
    image = _og(html_text, "og:image")
    if image:
        return _absolute_url(image)
    image = _match(
        html_text,
        r'<link[^>]+href=["\']([^"\']+)["\'][^>]+as=["\']image["\']')
    if not image:
        image = _match(
            html_text,
            r'<link[^>]+as=["\']image["\'][^>]+href=["\']([^"\']+)["\']')
    return _absolute_url(image)


def _scene_trailer(html_text: str) -> Optional[str]:
    """Return the signed free-trailer URL, if the page exposes one."""
    for pattern in (
            r'<link[^>]+href=["\']([^"\']*/trailer/[^"\']*\.mp4)["\']',
            r'https://[^"\'<>\s]+?/trailer/[^"\'<>\s]+?\.mp4'):
        match = re.search(pattern, html_text, re.I)
        if match:
            return html.unescape(match.group(1) if match.groups()
                                 else match.group(0))
    return None


def _category_container(html_text: str) -> str:
    match = re.search(
        r'<div\b[^>]*class=["\'][^"\']*'
        r'video-info-details__categories[^"\']*["\'][^>]*>',
        html_text, re.I)
    if not match:
        return ""
    start = match.end()
    end = html_text.find("</div>", start)
    return html_text[start:end if end != -1 else start + 30000]


def _category_links(html_text: str) -> List[Dict[str, str]]:
    links = []
    for match in re.finditer(
            r"<a\b([^>]*)>(.*?)</a>",
            _category_container(html_text), re.S | re.I):
        attrs, inner = match.group(1), match.group(2)
        href = _match(attrs, r'href=["\']([^"\']+)["\']')
        if not href:
            continue
        name = _clean_text(inner)
        if not name:
            name = _clean_text(_match(attrs, r'title=["\']([^"\']+)["\']'))
        if not name:
            continue
        links.append({"name": name, "href": html.unescape(href)})
    return _unique_named(links)


def _performer_links(html_text: str) -> List[Dict[str, str]]:
    entries = []
    for link in _category_links(html_text):
        path = urllib.parse.urlsplit(link["href"]).path
        if path.startswith(("/pornstars/", "/models/")):
            entries.append(link)
    return _unique_named(entries)


def _tag_links(html_text: str) -> List[Dict[str, str]]:
    entries = []
    for link in _category_links(html_text):
        path = urllib.parse.urlsplit(link["href"]).path
        if path.startswith(("/c/", "/categories/", "/tags/")):
            entries.append({"name": link["name"]})
    return _unique_named(entries)


def _is_studio_profile_url(url: Optional[str]) -> bool:
    if not url:
        return False
    return urllib.parse.urlsplit(url).path.startswith("/studios/")


def _find_performer_url(
        name: str,
        links: Iterable[Dict[str, str]],
        studio: Optional[Dict[str, str]] = None) -> Optional[str]:
    wanted = name.casefold()
    links = list(links)
    for link in links:
        if link["name"].casefold() == wanted:
            return _absolute_url(link["href"])
    slug = _slugify(name)
    if slug:
        for link in links:
            if slug in link["href"].casefold():
                return _absolute_url(link["href"])
    if studio and studio.get("name", "").casefold() == wanted:
        return _absolute_url(studio.get("url"))
    return None


def _studio_from_html(html_text: str) -> Optional[Dict[str, str]]:
    match = re.search(
        r'<a\b[^>]*class=["\'][^"\']*video-info-details__studio-link'
        r'[^"\']*["\'][^>]*>(.*?)</a>', html_text, re.S | re.I)
    if not match:
        return None
    attrs = match.group(0)
    href = _match(attrs, r'href=["\']([^"\']+)["\']')
    name = _clean_text(match.group(1))
    if not name:
        return None
    entry = {"name": name}
    url = _absolute_url(href)
    if url:
        entry["url"] = url
    return entry


def parse_scene(
        html_text: str,
        url: str,
        page_url: Optional[str] = None) -> Dict[str, Any]:
    """Convert a FapHouse/FHChannel video page into a Stash scene fragment."""
    video = _video_state(html_text)
    event = _view_event(html_text)

    title = (
        _clean_text(video.get("title"))
        or _scene_title(html_text)
        or _clean_text(event.get("video title"))
        or _og(html_text, "og:title"))
    if not title:
        raise ScraperError("Video has no title")
    title = SITE_NOISE_RE.sub(" ", title)
    title = " ".join(title.split()).strip()

    details = _scene_description(html_text) or ""
    if _normalize(details) == _normalize(title):
        details = ""

    release_date = (
        _parse_date(video.get("publishedAt"))
        or _parse_date(_match(
            html_text, r'Published:\s*([0-9][0-9./-]+)'))
        or _parse_date(_match(
            html_text, r'video-info-details__video-publish-date[^>]*>(.*?)</span>')))

    duration = _int_or_none(video.get("duration"))
    if duration is None:
        duration = _scene_duration(html_text)

    studio = None
    studio_name = _clean_text(video.get("studioName"))
    studio_url = _absolute_url(video.get("studioUrl"))
    if studio_name:
        studio = {"name": studio_name}
        if studio_url:
            studio["url"] = studio_url
    if not studio:
        studio = _studio_from_html(html_text)

    performer_links = _performer_links(html_text)
    names = _string_list(video.get("pornstarNames"))
    performers = []
    for name in names:
        performer_url = _find_performer_url(name, performer_links, studio)
        # Studio-only catalogue entries put the studio name in pornstarNames;
        # a /studios/ profile is not a performer.
        if _is_studio_profile_url(performer_url):
            continue
        entry = {"name": name}
        if performer_url:
            entry["url"] = performer_url
        performers.append(entry)

    if not performers:
        for link in performer_links:
            if studio and _absolute_url(link["href"]) == studio.get("url"):
                continue
            entry = {"name": link["name"]}
            link_url = _absolute_url(link["href"])
            if link_url:
                entry["url"] = link_url
            performers.append(entry)
    performers = _unique_named(performers)

    canonical = _canonical(html_text)
    scene_url = _absolute_url(canonical or page_url or url) or url
    if not is_site_url(scene_url):
        scene_url = scene_url_from(scene_url)

    fragment = {
        "title": title,
        "details": details,
        "url": scene_url,
        "date": release_date,
        "image": _scene_image(html_text),
        "duration": duration,
        "studio": studio,
        "performers": performers,
        "tags": _tag_links(html_text),
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a FapHouse/FHChannel URL."""
    url = scene_url_from(value)
    html_text = http_text(url)
    return parse_scene(html_text, url, page_url=url)


def parse_scene_list(
        html_text: str, base: str = BASE + "/") -> List[Dict[str, Any]]:
    """Parse video cards from a FapHouse search page."""
    scenes = []
    chunks = re.split(
        r'(?=<div\b[^>]*class=["\'][^"\']*thumb_col4[^"\']*["\']'
        r'[^>]*data-el=["\']Thumb["\'])',
        html_text, flags=re.I)
    for chunk in chunks:
        if "thumb_col4" not in chunk[:400]:
            continue
        href = _match(
            chunk,
            r'<a\b[^>]*class=["\'][^"\']*\bt-vl\b[^"\']*["\']'
            r'[^>]*href=["\']([^"\']+)["\']')
        if not href:
            href = _match(
                chunk,
                r'<a\b[^>]*href=["\']([^"\']*/videos/[^"\']+)["\']'
                r'[^>]*class=["\'][^"\']*\bt-vl\b')
        if not href:
            continue
        href = urllib.parse.urlsplit(_absolute_url(href, base) or "")._replace(
            fragment="").geturl()
        if "/videos/" not in href:
            continue

        title = _clean_text(_match(
            chunk,
            r'<a\b[^>]*class=["\'][^"\']*\bt-tv\b[^"\']*["\'][^>]*>'
            r'(.*?)</a>'))
        if not title:
            title = _clean_text(_match(
                chunk,
                r'<a\b[^>]*href=["\'][^"\']*/videos/[^"\']+["\']'
                r'[^>]*title=["\']([^"\']+)["\']'))
        if not title:
            continue

        image = _match(
            chunk, r'<img\b[^>]*class=["\'][^"\']*\bt-i\b[^"\']*["\']'
                   r'[^>]*src=["\']([^"\']+)["\']')
        if not image:
            image = _match(chunk, r'<img\b[^>]*src=["\']([^"\']+)["\']')

        duration = None
        duration_text = _clean_text(_match(
            chunk,
            r'<div\b[^>]*class=["\'][^"\']*\bt-vi\b[^"\']*["\'][^>]*>'
            r'(.*?)</div>'))
        for candidate in re.findall(r"\d+(?::\d+)+", duration_text or ""):
            duration = _parse_duration(candidate)
            if duration is not None:
                break

        studio = None
        performer = None
        for match in re.finditer(
                r'<a\b([^>]*)>(.*?)</a>', chunk, re.S | re.I):
            attrs, inner = match.group(1), match.group(2)
            link = _match(attrs, r'href=["\']([^"\']+)["\']')
            if not link or not link.startswith(("/models/", "/studios/",
                                                "/pornstars/")):
                continue
            name = _clean_text(inner)
            if not name:
                name = _clean_text(_match(
                    attrs, r'title=["\']([^"\']+)["\']'))
            if not name:
                continue
            entry = {"name": name, "url": _absolute_url(link, base)}
            if link.startswith("/pornstars/"):
                performer = entry
            elif studio is None:
                studio = entry

        scene = {
            "title": title,
            "url": href,
            "image": _absolute_url(image, base),
            "duration": duration,
            "studio": studio,
            "performers": [performer] if performer else [],
        }
        scenes.append(_without_empty(scene))
    return _unique_scenes(scenes)


def clean_title(value: str) -> str:
    """Strip FapHouse/FHChannel and downloader suffix noise from a title."""
    text = html.unescape((value or "").strip())
    text = EXTENSION_RE.sub("", text)
    text = NETWORK_NOISE_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = XXX_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    text = EDGE_SEPARATORS_RE.sub("", text)
    return text.strip()


def _scene_rank(scene: Dict[str, Any], wanted: str) -> int:
    candidate = _normalize(scene.get("title"))
    if not wanted:
        return 0
    if candidate == wanted:
        return 0
    if candidate.startswith(wanted) or wanted.startswith(candidate):
        return 1
    if wanted in candidate:
        return 2
    return 3


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    """Pick the closest title match, or ``None`` below the confidence floor."""
    return _pick_best_title(
        scenes, title, normalise=_normalize, keys=("title",))


def search_scenes(
        title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    query = clean_title(title) or (title or "").strip()
    if not query:
        return []
    params = urllib.parse.urlencode({"q": query})
    try:
        page = _get_with_fallback(f"/search/videos?{params}")
    except ScraperError:
        return []
    results = parse_scene_list(page)
    wanted = _normalize(query)
    results.sort(key=lambda scene: _scene_rank(scene, wanted))
    return results[:limit] if limit else results


def _title_query_variants(title: str) -> List[str]:
    """Return search queries, dropping leading site/performer segments."""
    cleaned = clean_title(title) or (title or "").strip()
    variants: List[str] = []
    if cleaned:
        variants.append(cleaned)

    parts = [part.strip() for part in re.split(
        r"\s+[-–—_|]\s+", cleaned) if part.strip()]
    for index in range(1, min(len(parts), 3)):
        variant = " - ".join(parts[index:]).strip()
        if variant and variant not in variants:
            variants.append(variant)
    return variants


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    for query in _title_query_variants(title):
        results = search_scenes(query, limit=20)
        best = pick_best_scene(results, query)
        if not best:
            continue
        url = best.get("url")
        if url:
            try:
                return fetch_scene(url)
            except ScraperError:
                pass
        return best
    return None


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def _profile_text(html_text: str) -> str:
    match = re.search(
        r'<div\b[^>]*class=["\'][^"\']*details-block__content[^"\']*["\']'
        r'[^>]*>', html_text, re.I)
    if not match:
        return ""
    start = match.end()
    end = html_text.find("</details>", start)
    return html_text[start:end if end != -1 else start + 30000]


def _performer_aliases(html_text: str) -> Optional[str]:
    value = _match(
        html_text,
        r'<div\b[^>]*class=["\'][^"\']*fh-studio-header__known-as'
        r'[^"\']*["\'][^>]*>(.*?)</div>')
    if not value:
        return None
    text = _clean_text(value)
    text = re.sub(r"(?i)^also\s+known\s+as\s*:?\s*", "", text).strip()
    text = text.rstrip(".")
    aliases = [_clean_text(part) for part in text.split(",")]
    aliases = [alias for alias in aliases if alias]
    return ", ".join(aliases) if aliases else None


def _performer_details(html_text: str) -> Optional[str]:
    content = _profile_text(html_text)
    if not content:
        return None
    content = re.sub(
        r'<div\b[^>]*class=["\'][^"\']*fh-studio-header__known-as'
        r'[^"\']*["\'][^>]*>.*?</div>', " ", content, flags=re.S | re.I)
    content = re.split(
        r'<p\b[^>]*class=["\'][^"\']*awards-header', content,
        maxsplit=1, flags=re.I)[0]
    paragraphs = []
    for match in re.finditer(r"<p\b([^>]*)>(.*?)</p>", content, re.S | re.I):
        attrs = match.group(1)
        if re.search(r'class=["\'][^"\']*(?:awards|subtitles)', attrs, re.I):
            continue
        text = _clean_block(match.group(2))
        if not text:
            continue
        # Award lists are plain <p> blocks on some profiles; they are not bio.
        if re.match(r"(?i)^(?:awards\b|faphouse\s+awards\b)", text):
            break
        paragraphs.append(text)
    if paragraphs:
        return "\n\n".join(paragraphs)
    return None


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a FapHouse/FHChannel performer page into a Stash fragment."""
    name = _scene_title(html_text) or ""
    name = re.sub(
        r"(?i)\s+porn\s+videos?(?:\s*[:\-|].*)?$", "", name).strip()
    if not name:
        raise ScraperError("Performer has no name")

    details = _performer_details(html_text)
    if not details:
        candidate = _og(html_text, "og:description")
        if candidate and _normalize(candidate) != _normalize(name):
            details = candidate

    canonical = _canonical(html_text)
    performer_url = _absolute_url(canonical or url) or url

    fragment = {
        "name": name,
        "url": performer_url,
        "image": _scene_image(html_text),
        "aliases": _performer_aliases(html_text),
        "details": details,
    }
    return _without_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer page from a URL or slug."""
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def parse_performer_list(
        html_text: str, base: str = BASE + "/") -> List[Dict[str, str]]:
    """Parse performer cards from the ``/pornstars?q=`` search page."""
    entries = []
    pattern = re.compile(
        r'<a\b([^>]*class=["\'][^"\']*creator__thumb[^"\']*["\'][^>]*)>',
        re.I)
    for match in pattern.finditer(html_text):
        attrs = match.group(1)
        href = _match(attrs, r'href=["\']([^"\']+)["\']')
        if not href or not href.startswith(("/pornstars/", "/models/")):
            continue
        name = _clean_text(_match(attrs, r'title=["\']([^"\']+)["\']'))
        if not name:
            name = _clean_text(_match(attrs, r'alt=["\']([^"\']+)["\']'))
        chunk = html_text[match.end():match.end() + 6000]
        image = _match(
            chunk,
            r'<img\b[^>]*class=["\'][^"\']*creator__thumb-picture'
            r'[^"\']*["\'][^>]*src=["\']([^"\']+)["\']')
        if not image:
            image = _match(chunk, r'<img\b[^>]*src=["\']([^"\']+)["\']')
        if not name:
            name = _clean_text(_match(chunk, r'alt=["\']([^"\']+)["\']'))
        if not name:
            continue
        entry = {
            "name": name,
            "url": _absolute_url(href, base),
            "image": _absolute_url(image, base),
        }
        entries.append(_without_empty(entry))
    return _unique_named(entries)


def search_performers(
        name: str, limit: Optional[int] = None) -> List[Dict[str, str]]:
    """Search FapHouse performers at ``/pornstars?q=<name>``."""
    query = (name or "").strip()
    if not query:
        return []
    params = urllib.parse.urlencode({"q": query})
    page = _get_with_fallback(f"/pornstars?{params}")
    results = parse_performer_list(page)
    wanted = _normalize(query)
    results.sort(key=lambda entry: (
        0 if _normalize(entry["name"]) == wanted else
        1 if _normalize(entry["name"]).startswith(wanted) else
        2 if wanted in _normalize(entry["name"]) else 3,
        entry["name"].casefold(),
    ))
    return results[:limit] if limit else results


def pick_best_performer(
        performers: Iterable[Dict[str, Any]], name: str) -> Optional[Dict[str, Any]]:
    candidates = [p for p in performers if isinstance(p, dict) and p.get("name")]
    if not candidates:
        return None
    wanted = _normalize(name)
    for performer in candidates:
        if _normalize(performer.get("name")) == wanted:
            return performer
    return candidates[0]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    entries = search_performers(name, limit=10)
    best = pick_best_performer(entries, name)
    if not best:
        return None
    try:
        return fetch_performer(best["url"])
    except ScraperError as exc:
        if exc.status == 404:
            return None
        raise


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _title_from_fragment(payload: Dict[str, Any]) -> str:
    title = str(payload.get("title") or payload.get("name") or "")
    if title:
        return title
    files = payload.get("files")
    if isinstance(files, list) and files and isinstance(files[0], dict):
        return os.path.basename(str(files[0].get("path") or ""))
    return ""


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and is_site_url(url):
        try:
            return fetch_scene(url)
        except ScraperError:
            pass

    title = _title_from_fragment(payload)
    cleaned = clean_title(title) or title
    fragment = scene_for_title(cleaned) if cleaned else None
    return fragment or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and is_site_url(url):
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    name = str(payload.get("name") or "")
    performer = performer_for_name(name) if name else None
    return performer or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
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
            "duration": scene.get("duration"),
            "image": scene.get("image"),
            "studio": (scene.get("studio") or {}).get("name"),
            "best_match": scene is best,
        }
        for scene in results
    ]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    target = args.target
    if is_site_url(target) and PERFORMER_PATH_RE.search(
            urllib.parse.urlsplit(
                target if "://" in target else "https://" + target).path):
        fragment = fetch_performer(target)
    else:
        fragment = performer_for_name(target)
        if not fragment:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(fragment, indent=2, ensure_ascii=False))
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
        description="Scrape faphouse.com / fhchannel.com metadata "
                    "(Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (default: FAPHOUSE_PROXY, HTTPS_PROXY, HTTP_PROXY, "
             "ALL_PROXY)")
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

    performer = sub.add_parser(
        "performer", help="Print a performer fragment for a URL or name")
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


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    _index_result = run_index_cli(arguments, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603 - simple module-level option
    parser = build_parser()
    args = parser.parse_args(arguments)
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

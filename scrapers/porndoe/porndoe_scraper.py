#!/usr/bin/env python3
"""Scrape scene and performer metadata from porndoe.com.

PornDoe is a server-rendered site with a Vue/Bunny player.  Watch pages carry
schema.org ``VideoObject`` JSON-LD (title, description, thumbnail, release date,
duration, channel and cast) plus HTML tag/category links.  The full player
manifest is exposed by ``/service/index.json`` and the embed fallback by
``/service/embed.json``.  Performer pages carry schema.org ``Person`` JSON-LD
and a small profile table.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``), which reads one JSON
  fragment from stdin and writes one JSON fragment (or array of fragments) to
  stdout.

PornDoe rejects ordinary HTTP clients with 403.  When ``curl_cffi`` is
available this module fetches pages with Chrome TLS/browser impersonation; a
``curl`` subprocess fallback keeps SOCKS proxies working when curl_cffi is
missing.  ``socks5://`` proxies are rewritten to ``socks5h://`` so DNS is
resolved by the proxy inside containers.

Only the Python standard library is required.  ``curl_cffi`` is optional but
strongly recommended.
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
from xscrape_common.cookies import CookieStore
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list

try:  # pragma: no cover - exercised implicitly when the host has curl_cffi
    from curl_cffi import requests as _curl_requests
except Exception:  # pragma: no cover - optional dependency
    _curl_requests = None

BASE = "https://porndoe.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PORNDOE_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
LOCALES = {"br", "de", "es", "fr", "it"}
SEARCH_SEGMENTS = ("str", "m2f", "gay")

SCENE_PATH_RE = re.compile(
    r"/(?:(?P<lang>[a-z]{2})/)?(?:watch|embed)/(?P<id>[a-z0-9]+)",
    re.IGNORECASE)
PERFORMER_PATH_RE = re.compile(
    r"/(?:(?P<lang>[a-z]{2})/)?pornstars-profile/(?P<slug>[^/?#]+)",
    re.IGNORECASE)
VIDEO_ID_RE = re.compile(r"^pd[a-z0-9]+$", re.IGNORECASE)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bporndoe"
    r"(?:\s*[.\-]?\s*com)?\b\s*[\)\]\}]*\s*")
XXX_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*xxx\s+videos?\b\s*[\)\]\}]*\s*")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:/]+|[\s\-–—_|:/]+$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

COUNTRY_MAP = {
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "united kingdom": "GB",
    "england": "GB",
    "canada": "CA",
    "australia": "AU",
    "france": "FR",
    "germany": "DE",
    "italy": "IT",
    "spain": "ES",
    "brazil": "BR",
    "japan": "JP",
    "south korea": "KR",
    "china": "CN",
    "russia": "RU",
    "ukraine": "UA",
    "czech republic": "CZ",
    "czechia": "CZ",
    "hungary": "HU",
    "poland": "PL",
    "romania": "RO",
    "mexico": "MX",
    "colombia": "CO",
    "argentina": "AR",
    "netherlands": "NL",
    "belgium": "BE",
    "sweden": "SE",
    "norway": "NO",
    "denmark": "DK",
    "finland": "FI",
    "switzerland": "CH",
    "austria": "AT",
    "ireland": "IE",
    "portugal": "PT",
    "greece": "GR",
    "turkey": "TR",
    "india": "IN",
    "philippines": "PH",
    "thailand": "TH",
    "vietnam": "VN",
    "south africa": "ZA",
}

ETHNICITY_MAP = {
    "white": "Caucasian",
    "caucasian": "Caucasian",
    "asian": "Asian",
    "black": "Black",
    "ebony": "Black",
    "latina": "Hispanic",
    "latin": "Hispanic",
    "hispanic": "Hispanic",
    "indian": "Indian",
    "arab": "Middle Eastern",
    "middle eastern": "Middle Eastern",
    "mixed": "Mixed",
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None
_sessions: Dict[str, Any] = {}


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

    # PornDoe's edge blocks the shared datacenter proxy with Cloudflare 403s.
    # Default to direct egress; PORNDOE_PROXY can point at a working proxy and
    # PORNDOE_USE_GLOBAL_PROXY=1 restores inherited-proxy behaviour.
    specific = os.environ.get("PORNDOE_PROXY")
    if specific is not None:
        text = specific.strip()
        if not text or text.casefold() in ("direct", "none", "off"):
            return None
        return _normalize_proxy(text)

    if os.environ.get("PORNDOE_USE_GLOBAL_PROXY", "").strip().casefold() in (
            "1", "true", "yes", "on"):
        for name in PROXY_ENV_VARS:
            if name == "PORNDOE_PROXY":
                continue
            value = os.environ.get(name)
            if value and value.strip():
                return _normalize_proxy(value.strip())

    return None


def _headers(referer: Optional[str] = None, ajax: bool = False) -> Dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9",
        "Accept-Language": "en-US,en;q=0.9",
    }
    if referer:
        headers["Referer"] = referer
    if ajax:
        headers["X-Requested-With"] = "XMLHttpRequest"
    return headers


def _cookie_store() -> CookieStore:
    return CookieStore()


def _session(proxy: Optional[str]):
    key = proxy or ""
    session = _sessions.get(key)
    if session is None and _curl_requests is not None:
        session = _curl_requests.Session(impersonate="chrome", trust_env=False)
        if proxy:
            session.proxies = {"http": proxy, "https": proxy}
        for name, value in _cookie_store().pairs(BASE):
            try:
                session.cookies.set(name, value)
            except Exception:  # pragma: no cover - curl_cffi API variants
                pass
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
    if cookie := _cookie_store().header(url):
        cmd.extend(["-H", f"Cookie: {cookie}"])
    cmd.append(url)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: {result.stderr.strip()}")
    return result.stdout


def _urllib_text(url: str, headers: Dict[str, str]) -> str:
    request_headers = dict(headers)
    if cookie := _cookie_store().header(url):
        request_headers["Cookie"] = cookie
    request = urllib.request.Request(url, headers=request_headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
            set_cookies = response.headers.get_all("Set-Cookie") or []
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set PORNDOE_PROXY or HTTPS_PROXY if the site is blocked.") from exc
    _cookie_store().update_from_url(url, set_cookies)
    return body.decode(charset, "replace")


def http_text(
        url: str,
        proxy: Optional[str] = None,
        referer: Optional[str] = None,
        ajax: bool = False) -> str:
    """GET *url* and return the decoded body.

    Uses a persistent curl_cffi session with Chrome impersonation so cookies
    from a watch page are available to ``/service/*.json``.  Falls back to the
    ``curl`` binary for SOCKS proxies and to urllib as a last resort.
    """
    proxy = proxy or _proxy()
    headers = _headers(referer or url, ajax=ajax)

    session = _session(proxy)
    if session is not None:
        try:
            response = session.get(url, headers=headers, timeout=TIMEOUT)
            _cookie_store().update_from_url(
                url, cookies=getattr(response, "cookies", None))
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


def http_json(
        url: str,
        proxy: Optional[str] = None,
        referer: Optional[str] = None,
        ajax: bool = True) -> Dict[str, Any]:
    """GET *url* and decode a JSON object."""
    text = http_text(url, proxy=proxy, referer=referer, ajax=ajax)
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc
    if not isinstance(data, dict):
        raise ScraperError(f"Unexpected JSON from {url}")
    return data


# ---------------------------------------------------------------------------
# Generic HTML helpers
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


def _match(html_text: str, pattern: str, flags: int = re.S) -> Optional[str]:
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
        value = _match(html_text, pattern, re.I | re.S)
        if value is not None:
            return html.unescape(value).strip()
    return None


def _json_ld_items(html_text: str) -> List[Dict[str, Any]]:
    """Flatten every object in every JSON-LD block, including @graph."""
    items: List[Dict[str, Any]] = []
    for match in re.finditer(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>'
            r'(.*?)</script>', html_text, re.S | re.I):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        stack: List[Any] = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
                continue
            if not isinstance(item, dict):
                continue
            items.append(item)
            graph = item.get("@graph")
            if isinstance(graph, list):
                stack.extend(graph)
            main = item.get("mainEntity")
            if isinstance(main, dict):
                stack.append(main)
    return items


def _typed_items(html_text: str, wanted: str) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    for item in _json_ld_items(html_text):
        value = item.get("@type")
        types = value if isinstance(value, list) else [value]
        if wanted in types:
            found.append(item)
    return found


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


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_duration(value: Any) -> Optional[int]:
    """Parse ``T1M24S``, ``PT1H2M3S``, ``84`` or ``1:24`` into seconds."""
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


def _locale_from_host(host: str) -> Optional[str]:
    label = (host or "").split(".")[0].casefold()
    return label if label in LOCALES else None


def _host_for(locale: Optional[str]) -> str:
    return f"{locale}.porndoe.com" if locale else "porndoe.com"


# ---------------------------------------------------------------------------
# URL handling
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> Optional[str]:
    """Accept a PornDoe id or a watch/embed URL."""
    text = str(value or "").strip()
    if VIDEO_ID_RE.match(text):
        return text.casefold()
    match = SCENE_PATH_RE.search(text)
    return match.group("id").casefold() if match else None


def video_url_from(value: Any) -> str:
    """Return a canonical watch URL, handling locale subdomains and paths."""
    text = str(value or "").strip()
    if VIDEO_ID_RE.match(text):
        return f"{BASE}/watch/{text.casefold()}"

    candidate = text if "://" in text else (
        "https://porndoe.com" + text if text.startswith("/")
        else "https://" + text)
    parsed = urllib.parse.urlsplit(candidate)
    host = (parsed.hostname or "").casefold()
    if host != "porndoe.com" and not host.endswith(".porndoe.com"):
        raise ScraperError(f"Not a PornDoe URL: {value!r}")

    match = SCENE_PATH_RE.search(parsed.path)
    if not match:
        raise ScraperError(f"Could not find a PornDoe video id in {value!r}")
    locale = match.group("lang") or _locale_from_host(host)
    if locale and locale not in LOCALES:
        locale = None
    return f"https://{_host_for(locale)}/watch/{match.group('id').casefold()}"


def performer_url_from(value: Any) -> str:
    """Return a performer profile URL, handling locale subdomains/paths."""
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Empty performer URL")

    looks_like_url = (
        "://" in text or text.startswith("/")
        or "porndoe.com" in text.casefold())
    if looks_like_url:
        candidate = text if "://" in text else (
            text if text.startswith("/") else "https://" + text)
        parsed = urllib.parse.urlsplit(
            candidate if "://" in candidate
            else "https://" + candidate.lstrip("/"))
        host = (parsed.hostname or "").casefold()
        match = PERFORMER_PATH_RE.search(parsed.path)
        if match:
            locale = match.group("lang") or _locale_from_host(host)
            if locale and locale not in LOCALES:
                locale = None
            return (
                f"https://{_host_for(locale)}/pornstars-profile/"
                f"{match.group('slug')}")
        if host and host != "porndoe.com" and not host.endswith(".porndoe.com"):
            raise ScraperError(f"Not a PornDoe URL: {value!r}")

    slug = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    if not slug:
        raise ScraperError(f"Could not find a PornDoe performer in {value!r}")
    return f"{BASE}/pornstars-profile/{slug}"


# ---------------------------------------------------------------------------
# Player API
# ---------------------------------------------------------------------------


def _service_matches(payload: Dict[str, Any], video_id: str) -> bool:
    player = payload.get("player")
    if not isinstance(player, dict):
        return False
    link = str(player.get("link") or "")
    return not link or video_id.casefold() in link.casefold()


def fetch_service_payload(value: Any) -> Optional[Dict[str, Any]]:
    """Return the watch-page ``/service/index.json`` payload, if usable."""
    url = video_url_from(value)
    video_id = video_id_from(url)
    service_url = urllib.parse.urljoin(url, "/service/index.json")
    try:
        data = http_json(service_url, referer=url, ajax=True)
    except ScraperError:
        return None
    payload = data.get("payload")
    if isinstance(payload, dict) and video_id and _service_matches(
            payload, video_id):
        return payload
    return None


def fetch_embed_payload(value: Any) -> Optional[Dict[str, Any]]:
    """Return the ``/service/embed.json`` fallback payload, if usable."""
    url = video_url_from(value)
    video_id = video_id_from(url)
    embed_url = urllib.parse.urljoin(url, f"/embed/{video_id}")
    service_url = urllib.parse.urljoin(url, "/service/embed.json")
    try:
        data = http_json(service_url, referer=embed_url, ajax=True)
    except ScraperError:
        return None
    payload = data.get("payload")
    return payload if isinstance(payload, dict) else None


def _service_poster(service: Optional[Dict[str, Any]]) -> Optional[str]:
    if not isinstance(service, dict):
        return None
    player = service.get("player")
    if isinstance(player, dict):
        return _absolute_url(player.get("poster"))
    return None


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def _scene_title(html_text: str) -> Optional[str]:
    for match in re.finditer(r"<h1[^>]*>(.*?)</h1>", html_text, re.S | re.I):
        title = _clean_text(match.group(1))
        if title and "verify your age" not in title.casefold():
            return title
    return None


def _scene_tags(html_text: str) -> List[Dict[str, str]]:
    entries = []
    pattern = re.compile(
        r'<a class="-pc-item" href="(/(?:category|tag)/[^"]+)"'
        r'\s+title="([^"]*)"', re.IGNORECASE)
    for match in pattern.finditer(html_text):
        name = _clean_text(match.group(2))
        if name:
            entries.append({"name": name})
    return _unique_named(entries)


def _scene_performers(html_text: str) -> List[Dict[str, str]]:
    entries = []
    pattern = re.compile(
        r'<a class="movie-actor-item"\s+href="(/pornstars-profile/[^"]+)"'
        r'\s+title="([^"]*)"', re.IGNORECASE)
    for match in pattern.finditer(html_text):
        name = _clean_text(match.group(2))
        if name:
            entries.append({
                "name": name,
                "url": _absolute_url(match.group(1)),
            })
    return _unique_named(entries)


def _studio_from_json_ld(video: Dict[str, Any], page_url: str) -> Optional[Dict[str, str]]:
    for key in ("producer", "publisher"):
        value = video.get(key)
        if isinstance(value, list):
            value = value[0] if value else None
        if not isinstance(value, dict):
            continue
        name = _clean_text(value.get("name"))
        if name:
            return {
                "name": name,
                "url": _absolute_url(value.get("url"), page_url),
            }
    return None


def parse_scene(
        html_text: str,
        url: str,
        service: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Convert a PornDoe watch page into a Stash scene fragment."""
    video = next(iter(_typed_items(html_text, "VideoObject")), {})

    title = _clean_text(video.get("name")) or _scene_title(html_text)
    if not title:
        raise ScraperError("Video has no title")
    title = SITE_NOISE_RE.sub(" ", title)
    title = " ".join(title.split()).strip()

    raw_description = _clean_block(video.get("description"))
    details = raw_description if normalize_title(
        raw_description) != normalize_title(title) else ""

    thumbnails = video.get("thumbnailUrl") or []
    if isinstance(thumbnails, str):
        thumbnails = [thumbnails]
    image = _service_poster(service)
    if not image:
        image = next(
            (_absolute_url(item, url) for item in thumbnails if item), None)
    if not image:
        candidate = _og(html_text, "og:image")
        if candidate and "logo" not in candidate.casefold():
            image = _absolute_url(candidate, url)

    canonical = _match(
        html_text,
        r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
        re.I)
    canonical = _absolute_url(
        canonical or video.get("contentUrl"), url) or url

    release_date = _parse_date(
        video.get("uploadDate") or video.get("datePublished"))
    duration = _parse_duration(video.get("duration"))
    if duration is None:
        duration = _parse_duration(_og(html_text, "og:video:duration"))

    performers = []
    actor = video.get("actor") or []
    if isinstance(actor, dict):
        actor = [actor]
    for person in actor:
        if not isinstance(person, dict):
            continue
        name = _clean_text(person.get("name"))
        if name:
            performers.append({
                "name": name,
                "url": _absolute_url(person.get("url"), url),
            })
    performers = _unique_named(performers) or _scene_performers(html_text)

    tags = _scene_tags(html_text)
    studio = _studio_from_json_ld(video, url)

    fragment = {
        "title": title,
        "details": details,
        "url": canonical,
        "date": release_date,
        "image": image,
        "duration": duration,
        "studio": studio,
        "performers": performers,
        "tags": tags,
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a PornDoe id or URL."""
    url = video_url_from(value)
    html_text = http_text(url)
    service = fetch_service_payload(url)
    return parse_scene(html_text, url, service=service)


def parse_scene_list(html_text: str, base: str = BASE + "/") -> List[Dict[str, Any]]:
    """Parse video cards from a PornDoe search page."""
    scenes = []
    for chunk in re.split(r'(?=<div class="video-item")', html_text):
        if not chunk.lstrip().startswith('<div class="video-item"'):
            continue
        link = re.search(
            r'<a class="video-item-link"[^>]*href="([^"]+)"'
            r'(?:[^>]*aria-label="([^"]*)")?', chunk, re.I | re.S)
        if not link:
            continue
        href = _absolute_url(link.group(1), base)
        if not href or "/watch/" not in href:
            continue

        title = _clean_text(_match(
            chunk,
            r'<span class="video-item-title"[^>]*>(.*?)</span>', re.S))
        if not title:
            title = _clean_text(link.group(2))
        if not title:
            continue

        duration_text = _match(
            chunk, r'<div class="video-item"[^>]*data-duration="([^"]+)"', re.S)
        image = _match(chunk, r'<svg[^>]+data-src="([^"]+)"', re.S)
        if not image:
            image = _match(chunk, r'<img[^>]+src="([^"]+)"', re.S)

        studio = None
        site = re.search(
            r'<a class="video-item-site"\s+href="([^"]+)"[^>]*>(.*?)</a>',
            chunk, re.S | re.I)
        if site:
            studio = {
                "name": _clean_text(site.group(2)),
                "url": _absolute_url(site.group(1), base),
            }
        else:
            site = re.search(
                r'<span class="video-item-site"[^>]*>(.*?)</span>',
                chunk, re.S | re.I)
            if site:
                name = _clean_text(site.group(1))
                if name:
                    studio = {"name": name}

        performers = []
        for actor in re.finditer(
                r'<a class="video-item-actor"[^>]*href="([^"]+)"'
                r'[^>]*title="([^"]*)"', chunk, re.I):
            name = _clean_text(actor.group(2))
            if name:
                performers.append({
                    "name": name,
                    "url": _absolute_url(actor.group(1), base),
                })
        if not performers:
            for actor in re.finditer(
                    r'<span class="video-item-actor"[^>]*title="([^"]*)"',
                    chunk, re.I):
                name = _clean_text(actor.group(1))
                if name:
                    performers.append({"name": name})

        scene = {
            "title": title,
            "url": href,
            "image": _absolute_url(image, base),
            "duration": _parse_duration(duration_text),
            "studio": studio,
            "performers": _unique_named(performers),
        }
        scenes.append(_without_empty(scene))
    return _unique_scenes(scenes)


def clean_title(value: str) -> str:
    """Strip PornDoe branding and downloader suffix noise from a title."""
    text = html.unescape((value or "").strip())
    text = EXTENSION_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = XXX_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    text = EDGE_SEPARATORS_RE.sub("", text)
    return text.strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def normalize_name(value: str) -> str:
    return normalize_title(value)


def _scene_rank(scene: Dict[str, Any], wanted: str) -> int:
    candidate = normalize_title(str(scene.get("title") or ""))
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
    """Pick the exact title match, then prefix/contains, else the first result."""
    candidates = [scene for scene in scenes if isinstance(scene, dict)]
    if not candidates:
        return None
    wanted = normalize_title(title)
    return min(candidates, key=lambda scene: _scene_rank(scene, wanted))


def search_scenes(
        title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search PornDoe by title across its straight, trans and gay sections."""
    query = clean_title(title) or (title or "").strip()
    if not query:
        return []

    results: List[Dict[str, Any]] = []
    for segment in SEARCH_SEGMENTS:
        params = urllib.parse.urlencode({"keywords": query})
        url = f"{BASE}/{segment}/search?{params}"
        try:
            page = http_text(url)
        except ScraperError:
            continue
        results.extend(parse_scene_list(page))

    results = _unique_scenes(results)
    wanted = normalize_title(query)
    results.sort(key=lambda scene: _scene_rank(scene, wanted))
    return results[:limit] if limit else results


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    """Search by title and fetch the best match's full page."""
    results = search_scenes(title, limit=20)
    best = pick_best_scene(results, clean_title(title) or title)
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


def _profile_info(html_text: str) -> Dict[str, str]:
    rows: Dict[str, str] = {}
    pattern = re.compile(
        r'<div class="-mhi-strong">(.*?)</div>\s*'
        r'<div class="-mhi-text">(.*?)</div>', re.S | re.I)
    for match in pattern.finditer(html_text):
        label = _clean_text(match.group(1)).rstrip(":").strip()
        value = _clean_text(match.group(2))
        if label and value:
            rows[label.casefold()] = value
    return rows


def _country_code(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    parts = [part.strip() for part in _clean_text(value).split(",") if part.strip()]
    for candidate in reversed(parts):
        mapped = COUNTRY_MAP.get(candidate.casefold())
        if mapped:
            return mapped
        if len(candidate) == 2 and candidate.isalpha():
            return candidate.upper()
    return None


def _bio_traits(text: str) -> Dict[str, str]:
    traits: Dict[str, str] = {}
    bio = _clean_text(text)
    height = re.search(
        r"(?i)(?:height of|stands at(?: a height of)?|height:?)\s*"
        r"(\d)\s*['’]\s*(\d{1,2})", bio)
    if height:
        cm = round((int(height.group(1)) * 12 + int(height.group(2))) * 2.54)
        traits["height"] = str(cm)
    weight = re.search(
        r"(?i)(?:weighs?\s*)(\d{2,3})\s*(?:pounds|lbs?)\b", bio)
    if weight:
        traits["weight"] = str(round(int(weight.group(1)) * 0.45359237))
    eyes = re.search(
        r"(?i)\b(blue|brown|green|hazel|grey|gray)\s+eyes\b", bio)
    if eyes:
        traits["eye_color"] = eyes.group(1).title()
    hair = re.search(
        r"(?i)\b(blonde|blond|brown|black|red|auburn)\s+hair\b", bio)
    if hair:
        value = hair.group(1).title()
        traits["hair_color"] = "Blonde" if value == "Blond" else value
    return traits


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a PornDoe performer page into a Stash performer fragment."""
    person = next(iter(_typed_items(html_text, "Person")), {})

    name = _clean_text(person.get("name"))
    if not name:
        heading = _match(html_text, r"<h1[^>]*>(.*?)</h1>")
        name = _clean_text(heading)
    name = re.sub(r"(?i)\s+porn\s+videos?\s*$", "", name).strip()
    if not name:
        raise ScraperError("Performer has no name")

    image = _absolute_url(person.get("image"), url)
    if not image:
        image = _absolute_url(_match(
            html_text, r'class="-mha-channel-svg"[^>]+data-src="([^"]+)"'), url)
    if not image:
        candidate = _og(html_text, "og:image")
        if candidate and "logo" not in candidate.casefold():
            image = _absolute_url(candidate, url)

    rows = _profile_info(html_text)
    country = None
    country_match = re.search(
        r'href="/pornstars/country/([a-z]{2})"', html_text, re.I)
    if country_match:
        country = country_match.group(1).upper()
    if not country:
        country = _country_code(
            person.get("nationality") or rows.get("birth place"))

    ethnicity = rows.get("ethnicity")
    if ethnicity:
        ethnicity = ETHNICITY_MAP.get(ethnicity.casefold(), ethnicity)

    bio = _match(
        html_text,
        r'<div class="-actor-less-content"[^>]*>(.*?)</div>\s*</div>',
        re.S)
    if not bio:
        bio = person.get("description")
    details = _clean_block(bio) if bio else ""
    traits = _bio_traits(details) if details else {}

    aliases = person.get("alternateName") or person.get("additionalName")
    if isinstance(aliases, list):
        aliases = ", ".join(
            _clean_text(item) for item in aliases if _clean_text(item))

    canonical = _match(
        html_text,
        r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
        re.I)
    canonical = _absolute_url(canonical or person.get("url"), url) or url

    fragment = {
        "name": name,
        "url": canonical,
        "image": image,
        "aliases": aliases,
        "birthdate": _parse_date(person.get("birthDate")),
        "country": country,
        "ethnicity": ethnicity,
        "hair_color": traits.get("hair_color"),
        "eye_color": traits.get("eye_color"),
        "height": traits.get("height"),
        "weight": traits.get("weight"),
        "measurements": rows.get("measurements"),
        "details": details,
    }
    return _without_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer page from a URL or slug."""
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def parse_performer_list(html_text: str, base: str = BASE + "/") -> List[Dict[str, str]]:
    """Parse performer cards from the /pornstars search page."""
    entries = []
    for chunk in re.split(r'(?=<div class="actors-list-item")', html_text):
        if not chunk.lstrip().startswith('<div class="actors-list-item"'):
            continue
        link = re.search(
            r'<a\s+href="(/pornstars-profile/[^"]+)"'
            r'(?:[^>]*title="([^"]*)")?', chunk, re.I)
        if not link:
            continue
        name = _clean_text(link.group(2))
        if not name:
            name = _clean_text(_match(
                chunk, r"</span>\s*<span>(.*?)</span>", re.S))
        if not name:
            continue
        image = _match(chunk, r'<svg[^>]+data-src="([^"]+)"', re.S)
        if not image:
            image = _match(chunk, r'<img[^>]+src="([^"]+)"', re.S)
        entry = {
            "name": name,
            "url": _absolute_url(link.group(1), base),
            "image": _absolute_url(image, base),
        }
        entries.append(_without_empty(entry))
    return _unique_named(entries)


def search_performers(name: str, limit: Optional[int] = None) -> List[Dict[str, str]]:
    """Search PornDoe performers by name."""
    query = (name or "").strip()
    if not query:
        return []
    params = urllib.parse.urlencode({"keywords": query})
    page = http_text(f"{BASE}/pornstars?{params}")
    results = parse_performer_list(page)
    wanted = normalize_name(query)
    results.sort(key=lambda entry: (
        0 if normalize_name(entry["name"]) == wanted else
        1 if normalize_name(entry["name"]).startswith(wanted) else
        2 if wanted in normalize_name(entry["name"]) else 3,
        entry["name"].casefold(),
    ))
    return results[:limit] if limit else results


def pick_best_performer(
        performers: Iterable[Dict[str, Any]], name: str) -> Optional[Dict[str, Any]]:
    candidates = [p for p in performers if isinstance(p, dict) and p.get("name")]
    if not candidates:
        return None
    wanted = normalize_name(name)
    for performer in candidates:
        if normalize_name(str(performer.get("name") or "")) == wanted:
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
    if url and video_id_from(url) is not None and "porndoe.com" in str(url):
        return fetch_scene(url)

    title = _title_from_fragment(payload)
    cleaned = clean_title(title) or title
    fragment = scene_for_title(cleaned) if cleaned else None
    return fragment or {}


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
        url = payload.get("url")
        if url and "porndoe.com" in str(url):
            return fetch_performer(url)
        performer = performer_for_name(str(payload.get("name") or ""))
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
        description="Scrape porndoe.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (default: PORNDOE_PROXY, HTTPS_PROXY, HTTP_PROXY, "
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

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL or id")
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

    batch = sub.add_parser("batch", help="Scrape many scene URLs/ids into JSONL")
    batch.add_argument("input", help="Text file with one URL/id per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


def _index_entries(_index_url, _timeout, limit, kind):
    """Return the latest scenes from the site's home listing."""
    if kind not in {"scene", "auto", "all"}:
        return []
    scenes = parse_scene_list(http_text(f"{BASE}/"))
    return [{"url": scene["url"], "title": scene["title"]} for scene in scenes[:limit or None]]


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(
        argv, __file__, entries_provider=_index_entries)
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

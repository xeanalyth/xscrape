#!/usr/bin/env python3
"""Scrape scene and performer metadata from pornhat.com.

PornHat is server-rendered and carries a schema.org ``VideoObject`` JSON-LD
block with the clean title, cast, studio, tags, duration, date and thumbnail.
Performer pages live at ``/models/<slug>/`` and studio/channel pages at
``/sites/<slug>/``.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``PORNHAT_PROXY`` (or ``--proxy``) overrides, then
the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or
lower case).  SOCKS proxies are supported through ``curl``.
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

BASE = "https://www.pornhat.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PORNHAT_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(r"/video/(?:(\d+)/)?([^/?#]+)/?", re.IGNORECASE)
EMBED_PATH_RE = re.compile(r"/embed/(\d+)", re.IGNORECASE)
MODEL_PATH_RE = re.compile(r"/models/([^/?#]+)")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:porn\s*hat\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")

_LD_JSON_RE = re.compile(
    r'<script\b[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.I | re.S,
)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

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
        "Referer": f"{BASE}/",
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
        "-H",
        f"Referer: {BASE}/",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "PORNHAT_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}"
        )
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
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set PORNHAT_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
        ) from exc

    return body.decode("utf-8", "replace")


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
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables"
            )
        return _urllib_text(url, proxy)

    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    return " ".join(text.split())


def _match(html_text: str, pattern: str, flags: int = re.S) -> Optional[str]:
    match = re.search(pattern, html_text, flags)
    return match.group(1) if match else None


def _tag_attr(tag: str, name: str) -> Optional[str]:
    """Read one HTML attribute, respecting the attribute's own quote style."""
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.I | re.S)
    return html.unescape(match.group(2)).strip() if match else None


def _meta(markup: str, name: str) -> Optional[str]:
    for match in re.finditer(r"<meta\b[^>]*>", markup, re.I):
        tag = match.group(0)
        if name not in (_tag_attr(tag, "name"), _tag_attr(tag, "property")):
            continue
        content = _tag_attr(tag, "content")
        if content:
            return content
    return None


def _json_ld(markup: str) -> Dict[str, Any]:
    """Return the page's schema.org VideoObject/Movie block, if present."""
    for match in _LD_JSON_RE.finditer(markup):
        try:
            data = json.loads(match.group(1))
        except (TypeError, ValueError):
            continue
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            if candidate.get("@type") in ("VideoObject", "Movie"):
                return candidate
    return {}


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.casefold() in ("today", "yesterday", "n/a"):
        return None
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None

    if re.fullmatch(r"\d+", text):
        return int(text)

    iso = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        text,
        re.I,
    )
    if iso and any(iso.groups()):
        days, hours, minutes, seconds = iso.groups()
        return (
            int(days or 0) * 86400
            + int(hours or 0) * 3600
            + int(minutes or 0) * 60
            + int(float(seconds or 0))
        )

    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total

    match = re.fullmatch(r"(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?", text)
    if match and any(match.groups()):
        hours, minutes, seconds = (int(part or 0) for part in match.groups())
        return hours * 3600 + minutes * 60 + seconds
    return None


def _names(value: Any) -> List[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    names = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("name")
        name = _clean_text(item)
        if name and name.casefold() not in {n.casefold() for n in names}:
            names.append(name)
    return names


def _dedupe_names(names: Iterable[str]) -> List[Dict[str, str]]:
    seen = set()
    result = []
    for name in names:
        cleaned = name.strip()
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            result.append({"name": cleaned})
    return result


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


def canonical_url(markup: str, fallback: Optional[str] = None) -> Optional[str]:
    for match in re.finditer(r"<link\b[^>]*>", markup, re.I):
        tag = match.group(0)
        if not re.search(r'rel=["\']canonical["\']', tag, re.I):
            continue
        href = re.search(r'href=["\']([^"\']+)', tag, re.I)
        if href:
            return html.unescape(href.group(1))
    return fallback


def clean_title(value: str) -> str:
    """Strip the PornHat suffix and downloader file noise from a title."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)^\s*HD\s*[▶►]\ufe0f?\s*(?:video\s+)?", "", text)
    text = re.sub(
        r"(?i)\s*[-\u2013|]\s*(?:HD\s*[▶►]\ufe0f?\s*)?(?:video\s+)?"
        r"PORNHAT(?:\.COM)?\s*$",
        "",
        text,
    )
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> Optional[str]:
    text = str(value).strip()
    if re.fullmatch(r"\d+", text):
        return text
    match = EMBED_PATH_RE.search(text)
    if match:
        return match.group(1)
    match = re.search(r"/video/(\d+)/", text)
    return match.group(1) if match else None


def scene_url_from(value: Any) -> str:
    """Return a fetchable watch URL (embed pages are resolved by the caller)."""
    text = str(value).strip()
    if re.fullmatch(r"\d+", text):
        return f"{BASE}/embed/{text}"
    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host and not (host == "pornhat.com" or host.endswith(".pornhat.com")):
        raise ScraperError(f"Not a pornhat.com URL: {value!r}")
    if EMBED_PATH_RE.search(parsed.path) or VIDEO_PATH_RE.search(parsed.path):
        return urllib.parse.urlunsplit(("https", "www.pornhat.com", parsed.path, "", ""))
    raise ScraperError(f"Could not find a PornHat video in {value!r}")


def _watch_url(url: str) -> str:
    """Resolve an embed URL to the canonical watch page."""
    if not EMBED_PATH_RE.search(urllib.parse.urlsplit(url).path):
        return url
    embed_markup = http_text(url)
    return canonical_url(embed_markup, url) or url


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    """Convert a PornHat watch page into a Stash scene fragment."""
    ld = _json_ld(markup)

    title = clean_title(
        str(ld.get("name") or "")
        or _meta(markup, "og:title")
        or _match(markup, r"<title>(.*?)</title>")
        or ""
    )
    if not title:
        raise ScraperError("Video has no title")

    details = _clean_text(ld.get("description") or "")
    if not details:
        details = _clean_text(_meta(markup, "og:description") or "")
    if not details or normalize_title(details) == normalize_title(title):
        details = None
    if details and details.casefold() in ("about \u2666", "about"):
        details = None

    image = _absolute_url(ld.get("thumbnailUrl"))
    if not image:
        image = _absolute_url(_meta(markup, "og:image"))

    duration = _parse_duration(ld.get("duration"))
    if duration is None:
        duration = _parse_duration(_meta(markup, "og:duration"))

    studio = None
    channel = re.search(
        r'<span>\s*Channel:\s*</span>\s*<a\b(?P<tag>[^>]*)>'
        r'(?P<name>.*?)</a>',
        markup,
        re.S | re.I,
    )
    if channel:
        tag = channel.group("tag")
        name = _clean_text(channel.group("name"))
        if not name:
            name = html.unescape(
                _match(tag, r'\bdata-title=["\']([^"\']+)["\']') or ""
            )
        url = _match(tag, r'\bhref=["\']([^"\']+)["\']')
        if not url:
            url = _match(tag, r'"url":\s*"([^"]+)"')
        if name:
            studio = {"name": name, "url": _absolute_url(url)}

    performers = _names(ld.get("actor"))
    if not performers:
        performers = [
            html.unescape(value)
            for value in re.findall(
                r'data-setup=\'[^\']*?"url":\s*"/models/[^"]+",\s*'
                r'"title":\s*"([^"]+)"',
                markup,
            )
        ]

    tags = _names(ld.get("keywords"))
    if not tags:
        tags = [
            _clean_text(match.group(1))
            for match in re.finditer(
                r'<a\b[^>]+href=["\']/tags/[^"\']+["\'][^>]*>(.*?)</a>',
                markup,
                re.S | re.I,
            )
        ]

    fragment: Dict[str, Any] = {
        "title": title,
        "url": canonical_url(markup, url),
        "date": _parse_date(ld.get("uploadDate")),
        "image": image,
        "details": details,
        "duration": duration,
        "studio": studio,
        "performers": _dedupe_names(performers),
        "tags": _dedupe_names(tags),
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    url = _watch_url(url)
    return parse_scene(http_text(url), url)


def parse_scene_list(markup: str) -> List[Dict[str, Any]]:
    """Parse video result items from a search page."""
    scenes = []
    for part in re.split(r'<div class="item thumb-bl[^"]*"', markup)[1:]:
        href = _match(part, r'<a\b[^>]+href=["\'](/video/[^"\']+)["\']')
        if not href:
            continue
        title = _match(part, r'<a\b[^>]+href=["\']/video/[^"\']+["\'][^>]*'
                             r'title=["\']([^"\']*)["\']')
        if not title:
            title = _match(part, r'<img\b[^>]*\balt=["\']([^"\']+)["\']')
        title = clean_title(title)
        if not title:
            continue

        image = _match(part, r'<img\b[^>]*\bdata-original=["\']([^"\']+)["\']')
        if not image:
            image = _match(part, r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']')
        if image and image.startswith("data:"):
            image = None

        duration = _parse_duration(_match(
            part,
            r'<li>\s*<i\b[^>]*\bfa-clock-o\b[^>]*>\s*</i>\s*'
            r'<span>\s*([^<]+)\s*</span>',
        ))

        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url(href),
            "image": _absolute_url(image) if image else None,
            "duration": duration,
        }))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    url = f"{BASE}/search/?q={urllib.parse.quote_plus(title)}"
    scenes = parse_scene_list(http_text(url))
    return scenes[:limit] if limit else scenes


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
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
    cleaned = clean_title(title)
    if not cleaned:
        return None

    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
    if not best:
        return None

    if best.get("url"):
        try:
            return fetch_scene(best["url"])
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def performer_url_from(value: Any) -> str:
    text = str(value).strip()
    match = MODEL_PATH_RE.search(text)
    if match:
        if text.startswith("http"):
            host = (urllib.parse.urlsplit(text).hostname or "").casefold()
            if host == "pornhat.com" or host.endswith(".pornhat.com"):
                return f"{BASE}/models/{match.group(1)}/"
            raise ScraperError(f"Not a PornHat performer URL: {value!r}")
        return f"{BASE}/models/{match.group(1)}/"

    slug = text.strip("/")
    if slug:
        return f"{BASE}/models/{slug}/"
    raise ScraperError(f"Could not find a PornHat performer in {value!r}")


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    """Convert a PornHat /models/ page into a performer fragment."""
    name = _match(markup, r"<h1\b[^>]*>(.*?)</h1>")
    name = _clean_text(name)
    name = re.sub(r"(?i)\s+porn videos\s*$", "", name).strip()
    if not name:
        name = _clean_text(_meta(markup, "og:title"))
    if not name:
        raise ScraperError("Performer has no name")

    image = _match(
        markup,
        r'data-setup=\'[^\']*?"screenshot":\s*"([^"]+)"',
    )
    if not image:
        image = _meta(markup, "og:image")

    fragment: Dict[str, Any] = {
        "name": name,
        "url": canonical_url(markup, url),
        "image": _absolute_url(image) if image else None,
    }
    return _without_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def parse_performer_list(markup: str) -> List[Dict[str, str]]:
    entries = []
    seen = set()
    for match in re.finditer(
            r"<a\b[^>]+href=[\"'](/models/[^\"']+)[\"'][^>]*>(.*?)</a>",
            markup,
            re.S | re.I):
        tag = match.group(0)
        href = html.unescape(match.group(1))
        if re.fullmatch(r"/models/\d+/", href):
            continue
        name = _match(tag, r'\btitle=["\']([^"\']+)["\']')
        if not name:
            name = _clean_text(match.group(2))
        name = _clean_text(name)
        url = _absolute_url(href)
        if not name or not url or url in seen:
            continue
        seen.add(url)
        entries.append({"name": name, "url": url})
    return entries


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    if not name or not name.strip():
        return []
    markup = http_text(f"{BASE}/search/?q={urllib.parse.quote_plus(name)}")
    entries = parse_performer_list(markup)[:limit]
    if entries:
        return entries

    wanted = normalize_name(name)
    slug = re.sub(r"[^a-z0-9]+", "-", wanted).strip("-")
    if not slug:
        return []
    try:
        performer = fetch_performer(slug)
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    normalized = normalize_name(str(performer.get("name") or ""))
    if normalized and (normalized == wanted or wanted in normalized):
        return [{
            "name": str(performer["name"]),
            "url": str(performer.get("url") or f"{BASE}/models/{slug}/"),
        }]
    return []


def normalize_name(value: str) -> str:
    return " ".join(TITLE_NOISE_RE.sub(" ", (value or "").casefold()).split())


def pick_best_performer(
        performers: Iterable[Dict[str, Any]], name: str
) -> Optional[Dict[str, Any]]:
    candidates = [item for item in performers if isinstance(item, dict)]
    if not candidates:
        return None

    wanted = normalize_name(name)
    for performer in candidates:
        if normalize_name(str(performer.get("name") or "")) == wanted:
            return performer
    return candidates[0]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = (name or "").strip()
    if not cleaned:
        return None

    entries = search_performers(cleaned)
    for entry in entries[:5]:
        try:
            performer = fetch_performer(entry["url"])
        except ScraperError as exc:
            if exc.status == 404:
                continue
            raise
        if normalize_name(performer.get("name", "")) == normalize_name(cleaned):
            return performer

    if entries:
        try:
            return fetch_performer(entries[0]["url"])
        except ScraperError as exc:
            if exc.status != 404:
                raise

    slug = re.sub(r"[^a-z0-9]+", "-", cleaned.casefold()).strip("-")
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
    if url and (
            EMBED_PATH_RE.search(str(url))
            or VIDEO_PATH_RE.search(urllib.parse.urlsplit(str(url)).path)):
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
        if url and MODEL_PATH_RE.search(str(url)):
            return fetch_performer(url)

        name = str(payload.get("name") or "")
        performer = performer_for_name(name)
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
            "image": scene.get("image"),
            "duration": scene.get("duration"),
            "best_match": scene is best,
        }
        for scene in results
    ]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_model(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_models(args: argparse.Namespace) -> int:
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

    out = sys.stdout if args.out in (None, "-") else open(args.out, "w", encoding="utf-8")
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
        description="Scrape pornhat.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: PORNHAT_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

    model = sub.add_parser("model", help="Print a performer fragment")
    model.add_argument("target")
    model.set_defaults(func=_cmd_model)

    models = sub.add_parser("models", help="Search performers by name")
    models.add_argument("name")
    models.add_argument("--limit", type=int, default=20)
    models.set_defaults(func=_cmd_models)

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

#!/usr/bin/env python3
"""Scrape scene and performer metadata from tubebdsm.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Tube BDSM is an aggregator.  Every video card links to ``/out/?l=<token>``; the
token is a base64-encoded CBOR/MessagePack blob containing the destination URL.
The tube itself exposes title, thumbnail, duration, performers and source site
on its search cards, which is what these scrapers use.  There are no per-video
pages on tubebdsm.com.

Proxy support follows the environment Stash runs in: ``TUBEBDSM_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  SOCKS proxies are supported
through ``curl``.
"""

from __future__ import annotations

import argparse
import base64
import binascii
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

BASE = "https://www.tubebdsm.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "TUBEBDSM_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

OUT_PATH_RE = re.compile(r"/out/(?:\?|$)")
PERFORMER_PATH_RE = re.compile(r"/pornstar/(?P<slug>[^/?#]+)")
SLUG_RE = re.compile(r"[^a-z0-9]+")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:tube\s*bdsm\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


_proxy_override: Optional[str] = None


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "TUBEBDSM_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set TUBEBDSM_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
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
    """GET *url* and return text, using the configured proxy when present."""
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
                "proxy environment variables")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _match(pattern: str, text: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    if not match:
        return None
    return match.group(1) if match.groups() else match.group(0)


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    return fallback


def _parse_duration(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    match = re.match(r"(\d+)\s*min", text, re.I)
    if match:
        return int(match.group(1)) * 60
    return None


def _dedupe(values: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for value in values:
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def _slugify(value: str) -> str:
    return SLUG_RE.sub("-", _clean_text(value).casefold()).strip("-")


def clean_title(value: str) -> str:
    """Strip downloader noise and Tube BDSM branding from a title."""
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)",
                  "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


# ---------------------------------------------------------------------------
# Outgoing-link token decoding
# ---------------------------------------------------------------------------


def decode_out_url(value: Any) -> Optional[str]:
    """Return the destination URL stored in a tubebdsm ``/out/?l=`` token."""
    text = str(value or "").strip()
    if not text:
        return None
    parsed = urllib.parse.urlsplit(text)
    query = urllib.parse.parse_qs(parsed.query)
    token = (query.get("l") or [None])[0]
    if not token:
        return None
    token = urllib.parse.unquote(token)
    token += "=" * (-len(token) % 4)
    try:
        data = base64.b64decode(token, validate=False)
    except (binascii.Error, ValueError):
        return None
    match = re.search(rb"https?://[\x21-\x7e]+", data)
    if not match:
        return None
    target = match.group(0).decode("utf-8", "replace")
    return target.rstrip("\\\"'<>")


def _title_from_url(url: str) -> Optional[str]:
    """Derive a readable title from a URL slug."""
    path = urllib.parse.urlsplit(url).path
    slug = path.rstrip("/").rsplit("/", 1)[-1]
    slug = re.sub(r"(?i)\.(?:html?|php|aspx?)$", "", slug)
    slug = re.sub(r"^\d+[-_]?", "", slug)
    slug = slug.replace("-", " ").replace("_", " ")
    return _clean_text(slug) or None


def _meta_content(html_text: str, prop: str) -> Optional[str]:
    """Return the ``content`` of an Open Graph or ``name`` meta tag."""
    match = re.search(
        rf'<meta\b[^>]*(?:property|name)=["\']{re.escape(prop)}["\'][^>]*'
        r'content=["\']([^"\']*)["\']', html_text or "", re.I)
    if not match:
        match = re.search(
            rf'<meta\b[^>]*content=["\']([^"\']*)["\'][^>]*'
            rf'(?:property|name)=["\']{re.escape(prop)}["\']', html_text or "", re.I)
    return _clean_text(match.group(1)) if match else None


def _json_ld_objects(html_text: str) -> Iterable[Dict[str, Any]]:
    """Yield every object in the page's JSON-LD blocks, including @graph."""
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", html_text or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                yield item
                graph = item.get("@graph")
                if isinstance(graph, list):
                    stack.extend(graph)


_VIDEO_SCHEMA_TYPES = {
    "videoobject", "movie", "clip", "tvepisode", "tvseries", "creativework",
}


def _schema_types(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item).casefold() for item in value]
    return [str(value).casefold()] if value else []


def _name_list(value: Any) -> List[str]:
    """Flatten schema.org actor/keyword values to a list of names."""
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    names = []
    for item in values:
        if isinstance(item, dict):
            name = item.get("name") or item.get("alternateName")
        else:
            name = item
        if isinstance(name, str):
            names.extend(part.strip() for part in name.split(","))
    return [name for name in (_clean_text(v) for v in names) if name]


def _parse_iso_duration(value: Any) -> Optional[int]:
    if not isinstance(value, str):
        return _parse_duration(value)
    match = re.fullmatch(
        r"P(?:(?P<days>\d+)D)?T?"
        r"(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?",
        value.strip(), re.I)
    if not match or not any(match.groupdict().values()):
        return _parse_duration(value)
    parts = {key: int(number or 0) for key, number in match.groupdict().items()}
    return (parts["days"] * 86400 + parts["hours"] * 3600
            + parts["minutes"] * 60 + parts["seconds"]) or None


def _clean_site_name(value: Optional[str]) -> Optional[str]:
    name = _clean_text(value)
    if not name:
        return None
    name = re.sub(r"(?i)\s+(?:videos?|porn|tube|com)\s*$", "", name).strip()
    return name or None


def _site_from_url(url: str) -> Optional[str]:
    host = urllib.parse.urlsplit(url).hostname or ""
    host = re.sub(r"(?i)^www\d*\.", "", host)
    host = host.split(".")[0] if host else ""
    return _clean_text(host).replace("-", " ").title() or None


def _script_list(html_text: str, *names: str) -> List[str]:
    """Read a comma-separated JS string variable such as ``video_tags``."""
    for name in names:
        match = re.search(
            rf"""{re.escape(name)}\s*:\s*['"]([^'"]*)['"]""",
            html_text or "", re.I)
        if match:
            return [part.strip() for part in match.group(1).split(",")
                    if part.strip()]
    return []


def _category_tags(html_text: str) -> List[str]:
    """Read labels from a KVS-style video page.

    KVS themes (which most Tube BDSM destinations use) publish
    ``video_tags``/``video_categories`` in an inline script, and print a
    ``Categories:`` row under the player. Read the script first, then fall
    back to the visible row.
    """
    tags = _script_list(html_text, "video_tags")
    tags += _script_list(html_text, "video_categories")
    if tags:
        return tags
    marker = re.search(
        r"<span[^>]*>\s*Categories?\s*:\s*</span>", html_text or "", re.I)
    if not marker:
        return []
    segment = html_text[marker.end():marker.end() + 2000].split("</div>", 1)[0]
    return [
        name for name in (
            _clean_text(re.sub(r"<[^>]+>", " ", anchor))
            for anchor in re.findall(r"<a\b[^>]*>(.*?)</a>", segment, re.S | re.I))
        if name
    ]


def parse_destination_page(html_text: str, url: str) -> Dict[str, Any]:
    """Parse the video page a Tube BDSM ``/out/`` link points at.

    Tube BDSM only has listing cards, so the destination page is the only
    source for description, date and tags. Most partner tubes publish a
    schema.org ``VideoObject``; the meta tags and headings are used as
    fallbacks when they do not.
    """
    video: Dict[str, Any] = {}
    for obj in _json_ld_objects(html_text):
        if _VIDEO_SCHEMA_TYPES & set(_schema_types(obj.get("@type"))):
            video = obj
            break

    fragment: Dict[str, Any] = {}
    title = (_clean_text(video.get("name"))
             or _clean_text(_match(r"<h1\b[^>]*>(.*?)</h1>", html_text))
             or _meta_content(html_text, "og:title")
             or _meta_content(html_text, "twitter:title")
             or _clean_text(_match(r"<title\b[^>]*>(.*?)</title>", html_text)))
    if title:
        fragment["title"] = title

    details = (_clean_text(video.get("description"))
               or _meta_content(html_text, "og:description")
               or _meta_content(html_text, "description"))
    if details:
        fragment["details"] = details

    date = video.get("uploadDate") or video.get("datePublished")
    if isinstance(date, str):
        match = re.match(r"(\d{4}-\d{2}-\d{2})", date.strip())
        if match:
            fragment["date"] = match.group(1)

    duration = video.get("duration")
    if duration not in (None, ""):
        seconds = _parse_iso_duration(duration)
        if seconds:
            fragment["duration"] = seconds

    image = video.get("thumbnailUrl") or video.get("image")
    if isinstance(image, list):
        image = image[0] if image else None
    if isinstance(image, dict):
        image = image.get("url")
    image = image or _meta_content(html_text, "og:image")
    if image:
        fragment["image"] = urllib.parse.urljoin(url, str(image).strip())

    performers = _name_list(video.get("actor"))
    if not performers:
        performers = [
            name for name in (
                _clean_text(_match(r"<a\b[^>]*itemprop=[\"']actor[\"'][^>]*>(.*?)</a>",
                                   block))
                for block in re.findall(
                    r"<a\b[^>]*itemprop=[\"']actor[\"'][^>]*>.*?</a>",
                    html_text or "", re.S | re.I))
            if name
        ]
    if not performers:
        performers = _script_list(html_text, "video_models", "video_actors")
    performer_keys = {name.casefold() for name in performers}
    if performers:
        fragment["performers"] = [{"name": name} for name in _dedupe(performers)]

    tags = _name_list(video.get("keywords")) or _category_tags(html_text)
    tags = [
        tag for tag in _dedupe(tags)
        if tag.casefold() not in performer_keys
        and not re.fullmatch(r"(?i)\d{3,4}p", tag)
    ]
    if tags:
        fragment["tags"] = [{"name": tag} for tag in tags]

    publisher = video.get("publisher")
    if isinstance(publisher, dict):
        publisher = publisher.get("name")
    site = (_clean_site_name(publisher if isinstance(publisher, str) else None)
            or _clean_site_name(_meta_content(html_text, "og:site_name"))
            or _site_from_url(url))
    if site:
        fragment["studio"] = {"name": site}

    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _target_title(url: str) -> Optional[str]:
    """Derive a readable title from a destination URL or its page."""
    try:
        page = http_text(url)
    except ScraperError:
        page = ""
    if page:
        title = parse_destination_page(page, url).get("title")
        if title:
            return title
    return _title_from_url(url)


# ---------------------------------------------------------------------------
# Card parsing
# ---------------------------------------------------------------------------


def _parse_card(chunk: str) -> Optional[Dict[str, Any]]:
    public_id = _match(r'data-public-id="([^"]+)"', chunk)
    href = _match(r'href="([^"]*/out/\?l=[^"]+)"', chunk)
    if not public_id or not href:
        return None
    href = _html.unescape(href)
    out_url = urllib.parse.urljoin(BASE, href)

    title_tag = _match(r'(<a\b[^>]*class="[^"]*item-title[^"]*"[^>]*>)', chunk)
    title = _clean_text(_attr(title_tag or "", "title"))
    if not title:
        title = _clean_text(_match(
            r'<a\b[^>]*class="[^"]*item-title[^"]*"[^>]*>(.*?)</a>', chunk))

    image_tag = _match(r'(<img\b[^>]*class="[^"]*item-image[^"]*"[^>]*>)', chunk)
    image = _attr(image_tag or "", "src") or _attr(image_tag or "", "data-src")
    if image:
        image = urllib.parse.urljoin(BASE, image)

    times = TIME_RE.findall(_clean_text(chunk))
    duration = _parse_duration(times[-1]) if times else None

    performers = []
    for tag in re.findall(
            r'<a\b[^>]*class="[^"]*pornstar-label[^"]*"[^>]*>', chunk, re.I):
        name = _clean_text(_attr(tag, "title"))
        if name:
            performers.append({"name": name})

    source_tag = _match(
        r'<a\b[^>]*class="[^"]*item-source[^"]*"[^>]*>(.*?)</a>', chunk)
    source = re.sub(r"<[^>]+>", " ", source_tag or "").strip()
    source = re.sub(r"\s+", " ", _html.unescape(source)).strip() or None

    return {
        key: value for key, value in {
            "title": title,
            "url": out_url,
            "image": image,
            "duration": duration,
            "performers": performers,
            "studio": {"name": source} if source else None,
        }.items() if value not in (None, "", [], {})
    }


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse video cards from a Tube BDSM search/listing page."""
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(
        r'(?=<div class="card[^"]*"[^>]*data-public-id=")', html_text or "")
    for chunk in chunks:
        card = _parse_card(chunk)
        if not card:
            continue
        scenes.append(card)
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/search/a/{urllib.parse.quote(query)}"
    return parse_scene_list(http_text(url), limit=limit)


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    candidates = [item for item in items if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = _normalise_title(title)
    if not wanted:
        return candidates[0]
    for item in candidates:
        if _normalise_title(item.get("title", "")) == wanted:
            return item
    for item in candidates:
        candidate = _normalise_title(item.get("title", ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return item
    return candidates[0]


def _merge_card(card: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    """Keep card metadata and fill the gaps from the destination page."""
    merged = dict(extra)
    merged.update({key: value for key, value in card.items()
                   if value not in (None, "", [], {})})
    tags: List[Dict[str, str]] = []
    seen = set()
    performer_keys = {
        str(person.get("name", "")).casefold()
        for person in (merged.get("performers") or [])
    }
    for source in (card.get("tags") or [], extra.get("tags") or []):
        for tag in source:
            name = str(tag.get("name", ""))
            key = name.casefold()
            if key and key not in seen and key not in performer_keys:
                seen.add(key)
                tags.append(tag)
    if tags:
        merged["tags"] = tags
    return merged


def _exact_card(cards: Iterable[Dict[str, Any]], target: str) -> Optional[Dict[str, Any]]:
    wanted = target.rstrip("/")
    for card in cards:
        decoded = (decode_out_url(card.get("url")) or "").rstrip("/")
        if decoded and decoded == wanted:
            return card
    return None


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Resolve a Tube BDSM link and return scene metadata.

    The token in ``/out/?l=`` names the destination exactly, so the destination
    page is parsed first. A Tube BDSM search is only used for enrichment and
    only when a card decodes back to the same destination; a loose title match
    is never substituted, because aggregator search can return unrelated
    videos with similar titles.
    """
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    out_url = urllib.parse.urljoin(BASE, text)
    target = decode_out_url(out_url)
    if not target:
        if re.match(r"(?i)https?://", text):
            target = text
            out_url = text
        else:
            raise ScraperError(f"Not a Tube BDSM outgoing video URL: {value!r}")

    try:
        destination_html = http_text(target)
    except ScraperError:
        destination_html = ""
    destination = parse_destination_page(destination_html, target)
    if not destination.get("title"):
        destination["title"] = _title_from_url(target)
    if not destination.get("title"):
        raise ScraperError(f"Could not resolve Tube BDSM link {value!r}")

    cards: List[Dict[str, Any]] = []
    try:
        cards = search_scenes(destination["title"], limit=20)
    except ScraperError:
        cards = []

    card = _exact_card(cards, target)
    if card:
        fragment = _merge_card(card, destination)
    else:
        fragment = destination
    fragment["url"] = out_url
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}



def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return None
    return pick_best(search_scenes(query, limit=limit), query)


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a Tube BDSM pornstar page into a Stash performer fragment."""
    persons = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", html_text or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        persons.extend(
            item for item in items
            if isinstance(item, dict)
            and str(item.get("@type", "")).casefold() == "person"
        )

    person = persons[0] if persons else {}
    name = _clean_text(person.get("name"))
    if not name:
        match = re.search(
            r'<h1\b[^>]*class="[^"]*content-header-title[^"]*"[^>]*>'
            r'.*?<span>\s*(.*?)\s*</span>', html_text, re.S | re.I)
        if match:
            name = _clean_text(match.group(1))
    name = re.sub(r"\s+Tube\s*$", "", name, flags=re.I).strip()
    if not name:
        raise ScraperError("Performer has no name")

    description = _clean_text(_match(
        r'<meta\s+name="description"\s+content="([^"]*)"', html_text))
    fragment = {
        "name": name,
        "url": _canonical(html_text, url),
        "details": description or None,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    match = PERFORMER_PATH_RE.search(text)
    if match:
        url = urllib.parse.urljoin(BASE, f"/pornstar/{match.group('slug')}")
    else:
        slug = _slugify(text)
        if not slug:
            raise ScraperError(f"Could not find a Tube BDSM performer in {value!r}")
        url = f"{BASE}/pornstar/{slug}"
    return parse_performer(http_text(url), url)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return []
    try:
        performer = fetch_performer(cleaned)
    except ScraperError:
        return []
    return [{
        "name": performer["name"],
        "url": performer["url"],
    }]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    try:
        return fetch_performer(cleaned)
    except ScraperError:
        return None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and OUT_PATH_RE.search(url):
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
    if url and PERFORMER_PATH_RE.search(url):
        return fetch_performer(url)
    name = str(payload.get("name") or "")
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or ""), limit=20)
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
    results = search_scenes(args.title, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best(results, clean_title(args.title))
    for row in results:
        row["best_match"] = row is best
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_decode(args: argparse.Namespace) -> int:
    target = decode_out_url(args.target)
    if not target:
        print("Could not decode URL.", file=sys.stderr)
        return 1
    print(target)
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
        description="Scrape Tube BDSM metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: TUBEBDSM_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for an /out/ URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    decode = sub.add_parser("decode", help="Decode an /out/?l= token")
    decode.add_argument("target")
    decode.set_defaults(func=_cmd_decode)

    model = sub.add_parser("model", help="Print a performer fragment")
    model.add_argument("target")
    model.set_defaults(func=_cmd_model)

    models = sub.add_parser("models", help="Check whether a performer exists")
    models.add_argument("name")
    models.add_argument("--limit", type=int, default=20)
    models.set_defaults(func=_cmd_models)

    batch = sub.add_parser("batch", help="Scrape many /out/ URLs into JSONL")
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

#!/usr/bin/env python3
"""Scrape scene and performer metadata from punishworld.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

punishworld.com publishes complete scene metadata in a schema.org
``VideoObject`` JSON-LD graph: title, description, upload date, duration,
actors, tags and the direct CDN ``contentUrl``.  Actor pages publish a
schema.org ``Person``.  This script parses that structured data and only falls
back to the visible HTML for search cards.

Proxy support follows the environment Stash runs in: ``PUNISHWORLD_PROXY``
(or ``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  SOCKS proxies are supported
through ``curl``.
"""

from __future__ import annotations

import argparse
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

BASE = "https://punishworld.com"
# WordPress page that lists the "actors" taxonomy. The numeric prefix is the
# page id the theme assigns; update it if the site is rebuilt.
ACTOR_INDEX_PATH = "20709-video-actors"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PUNISHWORLD_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(r"^/(?P<id>\d+)-[^/?#]+/?$")
EMBED_PATH_RE = re.compile(r"^/embed/(?P<id>\d+)")
ACTOR_PATH_RE = re.compile(r"/actor/(?P<slug>[^/?#]+)")
ACTOR_QUERY_RE = re.compile(r"[?&]actors=(?P<slug>[^&#]+)")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:punishworld\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")

# The site generates SEO descriptions from templates such as
# "This one's hot: <title> – <tags> – click punishworld.com."  Strip the
# template phrase and the trailing site plug, keep the descriptive middle.
DESCRIPTION_PREFIX_RE = re.compile(
    r"^(?:this\s+one[’']?s\s+hot|lust\s+unleashed|private\s+tape|hot\s+scene"
    r"|the\s+wait\s+is\s+over)"
    r"\s*:\s*", re.IGNORECASE)
DESCRIPTION_SUFFIX_RE = re.compile(
    r"\s*(?:[–—-]\s*)?(?:on|click|now\s+at|at|hosted\s+by)\s+"
    r"punishworld\.com\.?\s*$", re.IGNORECASE)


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
            "PUNISHWORLD_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set PUNISHWORLD_PROXY, "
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
    return match.group(1) if match else None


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
    if text.startswith("P"):
        match = re.fullmatch(
            r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
            text, re.I)
        if match:
            days, hours, minutes, seconds = match.groups()
            total = (int(days or 0) * 86400 + int(hours or 0) * 3600
                     + int(minutes or 0) * 60 + float(seconds or 0))
            return int(total) or None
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


def _date(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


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
    return re.sub(r"[^a-z0-9]+", "-", _clean_text(value).casefold()).strip("-")


def clean_description(value: Any) -> Optional[str]:
    """Strip the site's SEO template phrase and trailing site plug."""
    text = _clean_text(value)
    if not text:
        return None
    text = DESCRIPTION_PREFIX_RE.sub("", text)
    text = DESCRIPTION_SUFFIX_RE.sub("", text)
    text = text.strip(" \t\r\n-–—")
    return text or None


def clean_title(value: str) -> str:
    """Strip downloader noise and punishworld branding from a title."""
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
# JSON-LD helpers
# ---------------------------------------------------------------------------


def _ld_graph(html_text: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
            html_text or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        if isinstance(data, list):
            objects.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            graph = data.get("@graph")
            if isinstance(graph, list):
                objects.extend(item for item in graph if isinstance(item, dict))
            objects.append(data)
    return objects


def _typed(graph: Iterable[Dict[str, Any]], type_name: str) -> List[Dict[str, Any]]:
    wanted = type_name.casefold()
    return [
        item for item in graph
        if str(item.get("@type", "")).casefold() == wanted
    ]


def _person_name(graph: List[Dict[str, Any]], actor: Any) -> Optional[str]:
    if isinstance(actor, dict):
        name = _clean_text(actor.get("name"))
        if name:
            return name
        actor = actor.get("@id")
    if not isinstance(actor, str):
        return None
    for person in _typed(graph, "Person"):
        if person.get("@id") == actor or person.get("url") == actor:
            name = _clean_text(person.get("name"))
            if name:
                return name
    match = re.search(r"/actor/[^/]*?-([^/]+)/", actor)
    return _clean_text(match.group(1)).replace("-", " ") if match else None


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a punishworld video page into a Stash scene fragment."""
    graph = _ld_graph(html_text)
    videos = _typed(graph, "VideoObject")
    if not videos:
        raise ScraperError("Scene page has no VideoObject metadata")
    video = videos[0]
    canonical = _canonical(html_text, url)

    title = _clean_text(video.get("name"))
    if not title:
        title = _clean_text(_match(r"<h1\b[^>]*>(.*?)</h1>", html_text))
    if not title:
        raise ScraperError("Video has no title")

    thumbs = video.get("thumbnailUrl")
    image = None
    if isinstance(thumbs, list) and thumbs:
        image = _clean_text(thumbs[0])
    elif isinstance(thumbs, str):
        image = _clean_text(thumbs)
    if image:
        image = urllib.parse.urljoin(canonical, image)

    actors = video.get("actor")
    if isinstance(actors, dict):
        actors = [actors]
    performers = [
        {"name": name}
        for name in _dedupe(
            _person_name(graph, actor)
            for actor in (actors or [])
        )
        if name
    ]

    about = video.get("about")
    if isinstance(about, dict):
        about = [about]
    tag_names = []
    for item in about or []:
        if isinstance(item, dict):
            tag_names.append(item.get("name"))
    if not tag_names:
        tag_names = [
            part.strip()
            for part in str(video.get("keywords") or "").split(",")
            if part.strip()
        ]
    performer_keys = {p["name"].casefold() for p in performers}
    tags = [
        {"name": name}
        for name in _dedupe(tag_names)
        if name.casefold() not in performer_keys
    ]

    details = clean_description(video.get("description"))

    fragment = {
        "title": title,
        "url": canonical,
        "date": _date(video.get("uploadDate")),
        "image": image,
        "duration": _parse_duration(video.get("duration")),
        "details": details,
        "performers": performers,
        "tags": tags,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse scene cards from a search result page."""
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div\s+class="video-block)', html_text or "")
    for chunk in chunks:
        if 'class="video-block' not in chunk:
            continue
        post_id = _match(r'data-post-id="(\d+)"', chunk)
        if not post_id:
            continue
        href = _match(
            rf'href="(https?://(?:www\.)?punishworld\.com/{post_id}-[^"]+)"',
            chunk)
        if not href:
            continue
        title = _clean_text(_match(
            r'<span\s+class="title">(.*?)</span>', chunk))
        if not title:
            title = _clean_text(_attr(
                _match(r'(<a\b[^>]*class="thumb[^"]*"[^>]*>)', chunk) or "",
                "aria-label"))
        if not title:
            continue
        image = _match(
            r'<img\b[^>]*class="[^"]*video-img[^"]*"[^>]*\bsrc="([^"]+)"',
            chunk)
        if not image:
            image = _match(
                r'<img\b[^>]*class="[^"]*video-img[^"]*"[^>]*\bdata-src="([^"]+)"',
                chunk)
        if not image:
            image = _match(r'<img\b[^>]*\bsrc="([^"]+)"', chunk)
        if not image:
            image = _match(r'<img\b[^>]*\bdata-src="([^"]+)"', chunk)
        duration = _parse_duration(_match(
            r'<span\s+class="duration[^"]*">\s*([^<]+?)\s*</span>', chunk))
        scenes.append({
            key: value for key, value in {
                "title": title,
                "url": href,
                "image": urllib.parse.urljoin(BASE, image) if image else None,
                "duration": duration,
            }.items() if value not in (None, "", [], {})
        })
        if limit and len(scenes) >= limit:
            break
    return scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a URL or numeric id."""
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if text.isdigit():
        text = f"{BASE}/{text}-x/"
    if not re.search(r"/(?:\d+-|embed/\d+)", text):
        raise ScraperError(f"Not a punishworld scene URL: {value!r}")
    if EMBED_PATH_RE.search(urllib.parse.urlsplit(text).path):
        # Embed pages carry only the player; the canonical link points at the
        # full scene page with the JSON-LD graph.
        embed_html = http_text(text)
        canonical = _canonical(embed_html, text)
        if canonical != text:
            return parse_scene(http_text(canonical), canonical)
    return parse_scene(http_text(text), text)


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/?s={urllib.parse.quote_plus(query)}"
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


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return None
    best = pick_best(search_scenes(query, limit=limit), query)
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
    """Convert a punishworld actor page into a Stash performer fragment."""
    graph = _ld_graph(html_text)
    people = _typed(graph, "Person")
    person = people[0] if people else {}
    canonical = _canonical(html_text, url)

    name = _clean_text(person.get("name"))
    if not name:
        name = _clean_text(_match(
            r'<h1\b[^>]*>\s*(?:<[^>]+>\s*)*(.*?)</h1>', html_text))
    if not name:
        raise ScraperError("Performer has no name")

    image = None
    image_ref = person.get("image")
    if isinstance(image_ref, dict):
        image = _clean_text(image_ref.get("url"))
        if not image and image_ref.get("@id"):
            for item in _typed(graph, "ImageObject"):
                if item.get("@id") == image_ref.get("@id"):
                    image = _clean_text(item.get("url"))
                    break
    elif isinstance(image_ref, str):
        image = _clean_text(image_ref)
    if not image:
        match = re.search(
            r'<div\b[^>]*class="[^"]*(?:actor|model|profile)[^"]*"[^>]*>'
            r'.*?<img\b[^>]*\bsrc="([^"]+)"', html_text, re.S | re.I)
        if match:
            image = match.group(1)
    if image:
        image = urllib.parse.urljoin(canonical, image)

    description = _clean_text(_match(
        r'<meta\s+name="description"\s+content="([^"]*)"', html_text))
    if description and ".com" in description and "porn" in description:
        # The site's meta description is useful but generic; keep it only when
        # it says more than the name.
        if name.casefold() not in description.casefold():
            description = None

    fragment = {
        "name": name,
        "url": canonical,
        "image": image,
        "details": description or None,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _actor_entries(html_text: str) -> List[Dict[str, str]]:
    entries: List[Dict[str, str]] = []
    for match in re.finditer(
            r'<a\b([^>]*(?:href="[^"]*(?:/actor/|\?actors=)[^"]*")[^>]*)>(.*?)</a>',
            html_text or "", re.S | re.I):
        attrs, inner = match.groups()
        href = _attr(match.group(0), "href")
        if not href:
            continue
        slug = None
        actor_match = ACTOR_PATH_RE.search(href)
        if actor_match:
            slug = actor_match.group("slug")
        else:
            query_match = ACTOR_QUERY_RE.search(href)
            if query_match:
                slug = urllib.parse.unquote(query_match.group("slug"))
        if not slug:
            continue
        name = _clean_text(_attr(match.group(0), "title"))
        if not name:
            name = _clean_text(re.sub(r"<[^>]+>", " ", inner))
        if not name:
            continue
        entries.append({
            "name": name,
            "url": f"{BASE}/actor/{slug}/",
        })
    # Dedupe by URL.
    out: List[Dict[str, str]] = []
    seen = set()
    for entry in entries:
        key = entry["url"].casefold()
        if key not in seen:
            seen.add(key)
            out.append(entry)
    return out


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if not ACTOR_PATH_RE.search(text):
        slug = _slugify(text)
        if not slug:
            raise ScraperError(f"Could not find a punishworld performer in {value!r}")
        text = f"{BASE}/actor/{slug}/"
    return parse_performer(http_text(text), text)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    wanted = _normalise_title(name)
    if not wanted:
        return []
    entries: List[Dict[str, str]] = []

    # The WordPress REST API exposes the "actors" taxonomy and is much more
    # reliable than the site-wide HTML search for performer names.
    try:
        payload = http_text(
            f"{BASE}/wp-json/wp/v2/actors?search="
            f"{urllib.parse.quote_plus(name)}&per_page={max(1, limit)}")
        data = json.loads(payload)
    except (ScraperError, ValueError, TypeError):
        data = []
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            performer_name = _clean_text(item.get("name"))
            link = str(item.get("link") or "").strip()
            if performer_name and link:
                entries.append({"name": performer_name, "url": link})

    # Fall back to the visible search page and actor index when the REST API
    # is unavailable.
    if not entries:
        try:
            entries.extend(_actor_entries(http_text(
                f"{BASE}/?s={urllib.parse.quote_plus(name)}")))
        except ScraperError:
            pass
    if not entries:
        for page in (1, 2, 3):
            index_url = (f"{BASE}/{ACTOR_INDEX_PATH}/"
                         if page == 1
                         else f"{BASE}/{ACTOR_INDEX_PATH}/page/{page}/")
            try:
                entries.extend(_actor_entries(http_text(index_url)))
            except ScraperError:
                break

    matches = []
    seen = set()
    for entry in entries:
        key = entry["url"].casefold()
        if key in seen:
            continue
        normalised = _normalise_title(entry["name"])
        if normalised == wanted:
            rank = 0
        elif normalised.startswith(wanted):
            rank = 1
        elif wanted in normalised:
            rank = 2
        elif normalised in wanted:
            rank = 3
        else:
            continue
        seen.add(key)
        matches.append((rank, entry["name"].casefold(), entry))
    matches.sort(key=lambda item: (item[0], item[1]))
    return [entry for _, _, entry in matches[:limit]]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    entries = search_performers(cleaned)
    for entry in entries:
        try:
            performer = fetch_performer(entry["url"])
        except ScraperError:
            continue
        if _normalise_title(performer.get("name", "")) == _normalise_title(cleaned):
            return performer
    if entries:
        try:
            return fetch_performer(entries[0]["url"])
        except ScraperError:
            pass
    return None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and re.search(r"/(?:\d+-|embed/\d+)", url):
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
    if url and ACTOR_PATH_RE.search(url):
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


def _cmd_model(args: argparse.Namespace) -> int:
    if ACTOR_PATH_RE.search(str(args.target)):
        result = fetch_performer(args.target)
    else:
        result = performer_for_name(args.target)
        if not result:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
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
        description="Scrape punishworld.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: PUNISHWORLD_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL or id")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    model = sub.add_parser("model", help="Print a performer fragment for a URL")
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

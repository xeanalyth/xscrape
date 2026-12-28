#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scrape scene and performer metadata from xhamster.tv.

xHamster TV is a server-rendered tube that mirrors videos hosted by
xHamster.com through ``xh.video`` embeds.  Scene pages live at
``/video/<slug>/`` (with optional language and orientation prefixes), and
model pages live at ``/model/<slug>/``.  The visible page supplies the title,
published date, duration, artwork, categories, tags and linked models; the
meta description is a generic SEO template and is not returned as details.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array of fragments)
  to stdout.

Proxy support follows the environment Stash runs in: ``XHAMSTERTV_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  ``NO_PROXY`` is honoured.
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
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.index import run_index_cli
from xscrape_common.stash import coerce_stash_field as _coerce_stash_field
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import normalise_title as _normalise_title
from xscrape_common.titles import pick_best as _pick_best_title
from xscrape_common.triggers import run_trigger_words_cli

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://xhamster.tv"
SITE_HOSTS = ("xhamster.tv", "www.xhamster.tv")
TRIGGER_WORDS = (
    "xHamster TV",
    "xHamsterTV",
    "xHamster.tv",
)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "XHAMSTERTV_PROXY",
    "XHAMSTER_TV_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"^/(?:(?:[a-z]{2}|gay|shemale)/)*video/(?P<slug>[^/?#]+)/?$", re.I)
PERFORMER_PATH_RE = re.compile(
    r"^/(?:(?:[a-z]{2}|gay|shemale)/)*model/(?P<slug>[^/?#]+)/?$", re.I)
LANGUAGE_SEGMENT_RE = re.compile(r"^[a-z]{2}$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:x\s*hamster\s*\.?\s*tv|xhamstertv)\b\s*[\)\]\}]*\s*",
    re.I,
)
DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
CLOCK_RE = re.compile(r"^\d+(?::\d+)+$")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP helpers (proxy aware)
# ---------------------------------------------------------------------------


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _request_headers() -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": BASE + "/",
    }


def _curl_text(url: str, proxy: Optional[str]) -> str:
    headers = _request_headers()
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
        "-w", "\n__HTTP_STATUS__%{http_code}",
    ]
    if proxy:
        command += ["--proxy", proxy]
    command.append(url)
    try:
        process = subprocess.run(command, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured") from exc
    stderr = process.stderr.decode("utf-8", "replace").strip()
    stdout = process.stdout.decode("utf-8", "replace")
    if process.returncode != 0:
        detail = stderr or f"exit code {process.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_request_headers())
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set XHAMSTERTV_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """Fetch a URL, preferring curl so proxy and compression work."""
    active_proxy = _proxy() if proxy is None else proxy
    if active_proxy and _bypass_proxy(url):
        active_proxy = None
    if shutil.which("curl"):
        return _curl_text(url, active_proxy)
    return _urllib_text(url, active_proxy)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean(value: Any) -> str:
    return " ".join(_html.unescape(str(value or "")).split())


def _drop_empty(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in fragment.items()
        if value not in (None, "", [], {})
    }


def _document(markup: str):
    try:
        return lxml_html.fromstring(markup or "<html></html>")
    except (ValueError, TypeError) as exc:
        raise ScraperError(f"Could not parse page HTML: {exc}") from exc


def _xpath_class(name: str) -> str:
    return (f'contains(concat(" ", normalize-space(@class), " "),'
            f' " {name} ")')


def _meta(doc, key: str) -> str:
    wanted = key.casefold()
    for meta in doc.xpath("//meta"):
        name = meta.get("property") or meta.get("name") or ""
        if name.casefold() != wanted:
            continue
        value = _clean(meta.get("content"))
        if value:
            return value
    return ""


def _normalise_image_url(value: Any) -> str:
    text = _clean(value)
    if not text:
        return ""
    if text.startswith("//"):
        text = "https:" + text
    elif text.startswith("/"):
        text = BASE + text
    parts = urllib.parse.urlsplit(text)
    if parts.scheme.casefold() not in ("http", "https") or not parts.netloc:
        return ""
    path = re.sub(r"/{2,}", "/", parts.path or "")
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, path, parts.query, ""))


def _parse_clock(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    if CLOCK_RE.fullmatch(text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    if text.isdigit():
        return int(text) or None
    return None


def _normalise_date(value: Any) -> str:
    match = DATE_RE.search(_clean(value))
    return match.group(1) if match else ""


def _normalise_path(path: str, marker: str) -> Optional[str]:
    """Return a canonical English site path for a scene or model URL.

    Language prefixes are dropped so metadata and tags stay in English while
    the orientation prefix (``gay``/``shemale``) is preserved.
    """
    segments = [part for part in (path or "").split("/") if part]
    try:
        index = segments.index(marker)
    except ValueError:
        return None
    if index + 1 >= len(segments) or len(segments) > index + 2:
        return None
    orientation: List[str] = []
    for segment in segments[:index]:
        lowered = segment.casefold()
        if lowered in ("gay", "shemale"):
            if lowered not in orientation:
                orientation.append(lowered)
        elif LANGUAGE_SEGMENT_RE.match(segment):
            continue
        else:
            return None
    slug = segments[index + 1]
    if not slug or slug in (".", ".."):
        return None
    return "/" + "/".join(orientation + [marker, slug]) + "/"


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    return host in SITE_HOSTS


def _site_url_from(value: Any, marker: str, label: str) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError(f"{label} URL is empty")
    if "://" not in text:
        if text.startswith("//"):
            text = "https:" + text
        elif text.startswith("/"):
            text = BASE + text
        else:
            first = text.split("/", 1)[0].lower()
            if first in SITE_HOSTS:
                text = "https://" + text
            elif "/" not in text:
                text = f"{BASE}/{marker}/{text.strip('/')}/"
            else:
                text = "https://" + text
    absolute = urllib.parse.urljoin(BASE + "/", text)
    if not _host_ok(absolute):
        raise ScraperError(f"Not an xHamster TV {label} URL: {value!r}")
    parts = urllib.parse.urlsplit(absolute)
    path = _normalise_path(parts.path or "", marker)
    if not path:
        raise ScraperError(f"Not an xHamster TV {label} URL: {value!r}")
    return BASE + path


def _canonical_site_url(doc, marker: str) -> str:
    for href in doc.xpath('//link[@rel="canonical"]/@href'):
        text = _clean(href)
        if not text:
            continue
        try:
            return _site_url_from(text, marker, "scene" if marker == "video"
                                  else "performer")
        except ScraperError:
            continue
    return ""


def is_scene_url(url: str) -> bool:
    try:
        _site_url_from(url, "video", "scene")
        return True
    except ScraperError:
        return False


def is_performer_url(url: str) -> bool:
    try:
        _site_url_from(url, "model", "performer")
        return True
    except ScraperError:
        return False


def scene_url_from(value: Any) -> str:
    return _site_url_from(value, "video", "scene")


def performer_url_from(value: Any) -> str:
    return _site_url_from(value, "model", "performer")


def scene_slug_from(value: Any) -> str:
    url = scene_url_from(value)
    match = SCENE_PATH_RE.match(urllib.parse.urlsplit(url).path or "")
    if not match:
        raise ScraperError(f"Not an xHamster TV scene URL: {value!r}")
    return urllib.parse.unquote(match.group("slug"))


def performer_slug_from(value: Any) -> str:
    url = performer_url_from(value)
    match = PERFORMER_PATH_RE.match(urllib.parse.urlsplit(url).path or "")
    if not match:
        raise ScraperError(f"Not an xHamster TV performer URL: {value!r}")
    return urllib.parse.unquote(match.group("slug"))


def _slugify(value: Any) -> str:
    """Mirror the site's search-form slugifier for title and name queries."""
    text = _clean(value).casefold()
    text = "".join(
        char for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char))
    text = re.sub(r"\s+", "-", text)
    text = re.sub(r"-+", "-", text)
    text = re.sub(r"[^-a-z0-9]", "", text)
    return text.strip("-")


def clean_title(value: Any) -> str:
    """Strip media extensions, resolution tags and site branding."""
    text = re.split(r"[\\/]", str(value or "").strip())[-1]
    text = EXTENSION_RE.sub("", text)
    text = _clean(text)
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)[\[(]?\s*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
        r"4k|uhd)\b\s*[\])]?", " ", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


# ---------------------------------------------------------------------------
# Scene parsing and fetching
# ---------------------------------------------------------------------------


def _scene_root(doc, h1):
    ancestors = h1.xpath(
        f"ancestor::div[{_xpath_class('iz')}][1]")
    return ancestors[0] if ancestors else h1


def _title_from_scene(doc, h1: Optional[Any]) -> str:
    if h1 is not None:
        title = _clean(h1.text_content())
        if title:
            return title
    title = _meta(doc, "og:title")
    if title:
        return title
    raw = _clean(doc.xpath("string(//title)"))
    raw = re.sub(r"(?i)^\s*watch\s+", "", raw)
    raw = re.sub(
        r"(?i)\s+porn\s+video\s*-\s*x\s*hamster\s*tv\s*$", "", raw)
    raw = re.sub(
        r"(?i)\s*-\s*x\s*hamster\s*tv\s*$", "", raw)
    return raw.strip()


def parse_scene(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    """Convert an xhamster.tv video page into a Stash scene fragment."""
    doc = _document(markup)
    h1_nodes = doc.xpath(f"//h1[{_xpath_class('yt')}]")
    if not h1_nodes:
        h1_nodes = doc.xpath("//h1")
    h1 = h1_nodes[0] if h1_nodes else None
    title = _title_from_scene(doc, h1)
    if not title:
        raise ScraperError("Page has no scene title")
    root = _scene_root(doc, h1) if h1 is not None else doc

    date = ""
    for node in root.xpath(f".//div[{_xpath_class('my')}]//em"):
        date = _normalise_date(node.text_content())
        if date:
            break
    if not date:
        date = _normalise_date(_meta(doc, "og:video:release_date"))

    duration = None
    for node in root.xpath(
            f".//em[contains(concat(' ', normalize-space(@class), ' '),"
            f" ' tu ')]"):
        duration = _parse_clock(node.text_content())
        if duration:
            break
    if duration is None:
        for node in root.xpath(f".//div[{_xpath_class('my')}]//em"):
            duration = _parse_clock(node.text_content())
            if duration:
                break

    performers: List[Dict[str, Any]] = []
    seen_performers = set()
    for anchor in root.xpath(".//a[@href]"):
        href = anchor.get("href") or ""
        try:
            performer_url = performer_url_from(
                urllib.parse.urljoin(BASE + "/", href))
        except ScraperError:
            continue
        name = _clean(anchor.text_content())
        if not name:
            continue
        key = name.casefold()
        if key in seen_performers:
            continue
        seen_performers.add(key)
        performers.append({"name": name, "urls": [performer_url]})

    category_names: List[str] = []
    tag_names: List[str] = []
    for block in root.xpath(f".//div[{_xpath_class('cy')}]"):
        for anchor in block.xpath(".//a"):
            name = _clean(anchor.text_content())
            if not name:
                continue
            href = anchor.get("href") or ""
            path = urllib.parse.urlsplit(
                urllib.parse.urljoin(BASE + "/", href)).path
            if "/search/" in (path or "").casefold():
                tag_names.append(name)
            else:
                category_names.append(name)
    tags = _normalise_tag_list(category_names + tag_names)

    image = _normalise_image_url(_meta(doc, "og:image"))
    if not image:
        for src in root.xpath(".//img/@src"):
            image = _normalise_image_url(src)
            if image:
                break

    scene_url = _canonical_site_url(doc, "video")
    if not scene_url and url:
        try:
            scene_url = scene_url_from(url)
        except ScraperError:
            scene_url = ""
    if not scene_url:
        meta_url = _meta(doc, "og:url")
        if meta_url:
            try:
                scene_url = scene_url_from(meta_url)
            except ScraperError:
                scene_url = ""

    fragment = {
        "title": title,
        "urls": [scene_url] if scene_url else [],
        "date": date,
        "duration": duration,
        "image": image,
        "performers": performers,
        "tags": tags,
    }
    return _drop_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene page from a URL or slug."""
    url = scene_url_from(value)
    return parse_scene(http_text(url), url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def parse_search(markup: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse video cards from an xhamster.tv listing or search page."""
    doc = _document(markup)
    scenes: List[Dict[str, Any]] = []
    seen = set()
    cards = doc.xpath(
        f"//div[{_xpath_class('th')}]")
    for card in cards:
        for anchor in card.xpath(".//a[@href]"):
            href = anchor.get("href") or ""
            try:
                scene_url = scene_url_from(
                    urllib.parse.urljoin(BASE + "/", href))
            except ScraperError:
                continue
            if scene_url in seen:
                break
            image_nodes = anchor.xpath(".//img")
            image = ""
            if image_nodes:
                img = image_nodes[0]
                src = img.get("src") or ""
                if not src or src.startswith("data:"):
                    src = img.get("data-src") or img.get("data-srcset") or ""
                if src.startswith("data:"):
                    src = ""
                image = _normalise_image_url(src)
                if not image:
                    for candidate in re.split(r"\s*,\s*|\s+", src):
                        if candidate.strip():
                            image = _normalise_image_url(
                                candidate.strip().split(" ")[0])
                            if image:
                                break
            title = _clean(anchor.get("title"))
            if not title:
                text_nodes = anchor.xpath(
                    f".//span[{_xpath_class('dc')}]")
                if text_nodes:
                    title = _clean(text_nodes[0].text_content())
            if not title and image_nodes:
                title = _clean(image_nodes[0].get("alt"))
            if not title:
                break
            duration = None
            time_nodes = anchor.xpath(".//time")
            if not time_nodes:
                time_nodes = card.xpath(".//time")
            if time_nodes:
                duration = _parse_clock(time_nodes[0].text_content())
            seen.add(scene_url)
            scenes.append(_drop_empty({
                "title": title,
                "urls": [scene_url],
                "image": image,
                "duration": duration,
            }))
            break
        if limit and len(scenes) >= limit:
            break
    return scenes


def build_search_url(title: Any) -> str:
    slug = _slugify(clean_title(title) or title)
    if not slug:
        return ""
    return f"{BASE}/search/{urllib.parse.quote(slug)}/"


def _search_queries(cleaned: str):
    seen = set()
    yield cleaned
    seen.add(cleaned.casefold())
    words = re.findall(r"[A-Za-z0-9]+", _html.unescape(cleaned))
    for count in (6, 4, 2):
        if len(words) <= count:
            continue
        candidate = " ".join(words[:count])
        if candidate and candidate.casefold() not in seen:
            seen.add(candidate.casefold())
            yield candidate


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search xhamster.tv by title and return lightweight scene cards."""
    cleaned = clean_title(title) or str(title or "").strip()
    if not cleaned:
        return []
    fallback: List[Dict[str, Any]] = []
    for query_text in _search_queries(cleaned):
        url = build_search_url(query_text)
        if not url:
            continue
        try:
            markup = http_text(url)
        except ScraperError as exc:
            if exc.status in (404, 429, 503):
                return fallback
            raise
        results = parse_search(markup, limit=limit)
        if not results:
            continue
        if _pick_best_title(results, cleaned, keys=("title",)) is not None:
            return results
        if not fallback:
            fallback = results
    return fallback


def pick_best_scene(
        scenes: List[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(list(scenes), title, keys=("title",))


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    results = search_scenes(cleaned, limit=limit)
    best = pick_best_scene(results, cleaned)
    if not best:
        return None
    url = (best.get("urls") or [None])[0]
    if url:
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def parse_performer(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    """Convert an xhamster.tv model page into a Stash performer fragment."""
    doc = _document(markup)
    name = ""
    for node in doc.xpath("//h1"):
        text = _clean(node.text_content())
        text = re.sub(r"(?i)\s+porn\s+videos?$", "", text).strip()
        if text:
            name = text
            break
    if not name:
        title = _clean(doc.xpath("string(//title)"))
        match = re.match(
            r"(?i)^porn\s+videos?\s+of\s+(.+?)\s*-\s*x\s*hamster\s*tv\s*$",
            title)
        if match:
            name = match.group(1).strip()
    if not name and url:
        try:
            name = performer_slug_from(url).replace("-", " ").title()
        except ScraperError:
            name = ""
    if not name:
        raise ScraperError("Page is not an xhamster.tv performer profile")

    profile_url = _canonical_site_url(doc, "model")
    if not profile_url and url:
        try:
            profile_url = performer_url_from(url)
        except ScraperError:
            profile_url = ""
    fragment = {
        "name": name,
        "urls": [profile_url] if profile_url else [],
    }
    return _drop_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a model profile from a URL or slug."""
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    """Resolve a performer name directly, then via scene cast links."""
    cleaned = _clean(name)
    if not cleaned:
        return None
    slug = _slugify(cleaned)
    if slug:
        try:
            return fetch_performer(slug)
        except ScraperError as exc:
            if exc.status not in (404, 410):
                raise
    wanted = _normalise_title(cleaned)
    if not wanted:
        return None
    try:
        results = search_scenes(cleaned, limit=10)
    except ScraperError:
        return None
    for card in results[:5]:
        url = (card.get("urls") or [None])[0]
        if not url:
            continue
        try:
            scene = fetch_scene(url)
        except ScraperError:
            continue
        for performer in scene.get("performers") or []:
            if _normalise_title(performer.get("name")) != wanted:
                continue
            profile_url = (performer.get("urls") or [None])[0]
            if profile_url:
                try:
                    return fetch_performer(profile_url)
                except ScraperError:
                    pass
            return performer
    return None


def search_performers(
        name: str, limit: int = 20) -> List[Dict[str, Any]]:
    fragment = performer_for_name(name)
    if not fragment:
        return []
    return [fragment][:limit] if limit else [fragment]


# ---------------------------------------------------------------------------
# Stash wiring
# ---------------------------------------------------------------------------


def _fragment_urls(payload: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    raw = payload.get("urls")
    if isinstance(raw, str):
        urls.append(raw)
    elif isinstance(raw, list):
        urls.extend(str(item) for item in raw if item)
    url = payload.get("url")
    if isinstance(url, str) and url:
        urls.append(url)
    cleaned: List[str] = []
    for item in urls:
        text = _clean(item)
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_scene_url(url):
            return fetch_scene(url)
    title = _clean(
        payload.get("title") or payload.get("name") or payload.get("query"))
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_performer_url(url):
            return fetch_performer(url)
    name = _clean(payload.get("name") or payload.get("title"))
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        name = _clean(payload.get("name") or payload.get("title"))
        cleaned = clean_title(name) or name
        return search_scenes(cleaned, limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(
            _clean(payload.get("name") or payload.get("title")), limit=20)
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
    print(json.dumps([
        {**scene, "best_match": scene is best} for scene in results
    ], indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(
        fetch_performer(args.target), indent=2, ensure_ascii=False))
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


def _stash_result(value):
    """Recursively rename deprecated keys and normalise Stash output."""
    if isinstance(value, dict):
        result: Dict[str, Any] = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "description":
                key = "details"
            if key == "tags" and isinstance(item, list):
                result[key] = _normalise_tag_list(item)
                continue
            result[key] = _coerce_stash_field(key, _stash_result(item))
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape xHamster TV metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: XHAMSTERTV_PROXY, HTTPS_PROXY, "
              "HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def trigger_words() -> List[str]:
    """Return default filename trigger words for Scrape Orchestrator."""
    return list(TRIGGER_WORDS)


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    trigger_result = run_trigger_words_cli(arguments, trigger_words)
    if trigger_result is not None:
        return trigger_result
    _index_result = run_index_cli(arguments, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603
    parser = build_parser()
    args = parser.parse_args(arguments)
    _proxy_override = args.proxy
    try:
        if args.stash:
            payload = json.load(sys.stdin)
            if not isinstance(payload, dict):
                raise ScraperError("Stash input must be a JSON object")
            try:
                result = stash_action(args.stash, payload)
            except Exception as exc:
                print(f"error: {exc}", file=sys.stderr)
                result = [] if args.stash.endswith("ByName") else {}
            if result is None:
                result = [] if args.stash.endswith("ByName") else {}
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
    raise SystemExit(main())

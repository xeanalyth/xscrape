#!/usr/bin/env python3
"""Scrape scene and performer metadata from gosexpod.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Scene pages publish schema.org ``VideoObject`` JSON-LD with the title,
description, upload date, duration, actors, keywords, thumbnail and media URL,
plus a details block with the linked performers, categories and tags.  Performer
pages live at ``/pornstars/indexpornstars.php?pornstar=<slug>`` and expose the
name in the heading.  Search results live at ``/search/videos.php?q=<query>``.

Proxy support follows the environment Stash runs in: ``GOSEXPOD_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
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
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.gosexpod.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "GOSEXPOD_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"/videos/(?P<slug>[^/?#]+?)-(?P<id>\d+)\.html(?:[?#].*)?$")
PERFORMER_PATH = "/pornstars/indexpornstars.php"
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"\s*[-–—|]\s*(?:gosexpod(?:\.com)?(?:\s+tube)?|best\s+.*?xxx\s+videos?"
    r"|free\s+daily.*)\s*$",
    re.IGNORECASE,
)
STOPWORDS = {
    "a", "an", "and", "at", "by", "for", "from", "her", "his", "in", "is",
    "of", "on", "or", "the", "to", "with",
}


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
            "GOSEXPOD_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set GOSEXPOD_PROXY, "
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


def _strip_tags(value: Any) -> str:
    text = re.sub(r"(?i)<br\s*/?>", " ", str(value or ""))
    return _clean_text(re.sub(r"<[^>]+>", "", text))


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
    if text.startswith("P") or re.fullmatch(r"T(?:\d+[HMS])+", text):
        match = re.fullmatch(
            r"(?:P(?:(\d+)D)?)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
            text, re.I)
        if match and any(match.groups()):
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


def _tag_items(values: Iterable[str]) -> List[Dict[str, str]]:
    return [{"name": name} for name in _dedupe(values)]


def clean_title(value: str) -> str:
    """Strip downloader noise and gosexpod branding from a title."""
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)",
                  "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    previous = None
    while previous != text:
        previous = text
        text = SITE_NOISE_RE.sub("", text).strip()
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return text.strip()


def _slugify_performer(name: str) -> str:
    parts = [part for part in re.split(r"[^A-Za-z0-9]+", _clean_text(name)) if part]
    return "-".join(part[:1].upper() + part[1:] for part in parts)


def performer_url_for_name(name: str) -> str:
    slug = _slugify_performer(name)
    return f"{BASE}{PERFORMER_PATH}?pornstar={urllib.parse.quote(slug)}"


def is_scene_url(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    if "gosexpod.com" in text and not re.match(r"https?://", text, re.I):
        text = "https://" + text.lstrip("/")
    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host not in ("gosexpod.com", "www.gosexpod.com"):
        return False
    return bool(SCENE_PATH_RE.search(parsed.path))


def is_performer_url(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    if "gosexpod.com" in text and not re.match(r"https?://", text, re.I):
        text = "https://" + text.lstrip("/")
    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host not in ("gosexpod.com", "www.gosexpod.com"):
        return False
    if parsed.path.rstrip("/") != PERFORMER_PATH:
        return False
    return bool(_performer_query_slug(text))


def _performer_query_slug(url: str) -> Optional[str]:
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    values = query.get("pornstar") or []
    slug = _clean_text(values[0] if values else "")
    return slug or None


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
    return None


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _scene_title(html_text: str, video: Dict[str, Any]) -> Optional[str]:
    for pattern in (
            r'<h1\b[^>]*class=["\'][^"\']*video__title[^"\']*["\'][^>]*>(.*?)</h1>',
            r"<h1\b[^>]*>(.*?)</h1>"):
        title = _strip_tags(_match(pattern, html_text))
        if title:
            return clean_title(title)
    title = clean_title(video.get("name") or "")
    return title or None


def _scene_description(html_text: str, video: Dict[str, Any]) -> Optional[str]:
    raw = _match(
        r'<p\b[^>]*class=["\'][^"\']*example2[^"\']*["\'][^>]*>(.*?)</p>',
        html_text)
    if raw:
        raw = re.sub(
            r'<span\b[^>]*class=["\'][^"\']*full_description_more_less[^"\']*["\'][^>]*>.*?</span>',
            "", raw, flags=re.S | re.I)
        text = _strip_tags(raw)
        if text:
            return text
    text = _clean_text(video.get("description"))
    if not text:
        return None
    text = re.sub(r"^Watch\s+", "", text, flags=re.I)
    text = re.sub(
        r"\s*[-–—]?\s*Gosexpod\.com Tube\b.*$", "", text, flags=re.I).strip()
    return text or None


def _detail_field(html_text: str, label: str) -> Optional[str]:
    pattern = (
        rf'<span\b[^>]*class=["\'][^"\']*video-details__title[^"\']*["\'][^>]*>'
        rf'\s*{re.escape(label)}\s*:?\s*</span>\s*'
        r'<span\b[^>]*class=["\'][^"\']*video-details__text[^"\']*["\'][^>]*>'
        r'(.*?)</span>')
    value = _strip_tags(_match(pattern, html_text))
    return value or None


def _detail_links(html_text: str) -> Tuple[List[Dict[str, str]], List[str], List[str]]:
    performers: List[Dict[str, str]] = []
    categories: List[str] = []
    tags: List[str] = []
    pattern = (
        r'<a\b(?=[^>]*class=["\'][^"\']*\btag\b[^"\']*["\'])'
        r'[^>]*\bhref=["\']([^"\']+)["\'][^>]*>(.*?)</a>'
    )
    for href, inner in re.findall(pattern, html_text or "", re.S | re.I):
        href = _html.unescape(href).strip()
        name = _strip_tags(inner)
        if not name:
            continue
        if "indexpornstars.php" in href:
            url = urllib.parse.urljoin(BASE + "/", href)
            performers.append({"name": name, "url": url})
        elif "indexcat.php" in href:
            categories.append(name)
        elif "indextags.php" in href:
            tags.append(name)
    out: List[Dict[str, str]] = []
    seen = set()
    for entry in performers:
        key = entry["name"].casefold()
        if key not in seen:
            seen.add(key)
            out.append(entry)
    return out, _dedupe(categories), _dedupe(tags)


def _json_people(graph: List[Dict[str, Any]], video: Dict[str, Any]) -> List[str]:
    actors = video.get("actor")
    if isinstance(actors, dict):
        actors = [actors]
    return [
        name for name in _dedupe(
            _person_name(graph, actor) for actor in (actors or []))
        if name
    ]


def _keyword_names(video: Dict[str, Any]) -> List[str]:
    keywords = video.get("keywords")
    if isinstance(keywords, list):
        return _dedupe(str(item) for item in keywords)
    return _dedupe(
        part.strip() for part in str(keywords or "").split(",") if part.strip())


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a gosexpod video page into a Stash scene fragment."""
    graph = _ld_graph(html_text)
    videos = _typed(graph, "VideoObject")
    if not videos:
        raise ScraperError("Scene page has no VideoObject metadata")
    video = videos[0]
    canonical = _canonical(html_text, url)

    title = _scene_title(html_text, video)
    if not title:
        raise ScraperError("Video has no title")

    image = None
    thumbs = video.get("thumbnailUrl")
    if isinstance(thumbs, list) and thumbs:
        image = _clean_text(thumbs[0])
    elif isinstance(thumbs, str):
        image = _clean_text(thumbs)
    if not image:
        image = _attr(_match(r"(<video\b[^>]*>)", html_text) or "", "poster")
    if image:
        image = urllib.parse.urljoin(canonical, image)

    performers, categories, detail_tags = _detail_links(html_text)
    detail_names = {p["name"].casefold() for p in performers}
    for name in _json_people(graph, video):
        if name.casefold() not in detail_names:
            performers.append({"name": name})
            detail_names.add(name.casefold())

    performer_keys = {p["name"].casefold() for p in performers}
    tag_names = categories + detail_tags
    if not tag_names:
        tag_names = _keyword_names(video)
    tags = [
        {"name": name}
        for name in _dedupe(tag_names)
        if name.casefold() not in performer_keys
    ]

    details = _scene_description(html_text, video)
    studio_name = _detail_field(html_text, "Site") or _detail_field(
        html_text, "Network")
    studio = {"name": studio_name} if studio_name else None

    fragment = {
        "title": title,
        "url": canonical,
        "date": _date(video.get("uploadDate")),
        "image": image,
        "duration": _parse_duration(video.get("duration")),
        "details": details,
        "performers": performers,
        "tags": tags,
        "studio": studio,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse scene cards from a search result page."""
    scenes: List[Dict[str, Any]] = []
    pattern = re.compile(
        r'<a\b(?=[^>]*class=["\'][^"\']*\bthumbs__item\b[^"\']*["\'])'
        r'([^>]*)>(.*?)</a>', re.S | re.I)
    for match in pattern.finditer(html_text or ""):
        attrs, inner = match.groups()
        href = _attr("<a " + attrs + ">", "href")
        if not href:
            continue
        url = urllib.parse.urljoin(BASE + "/", _html.unescape(href))
        if not is_scene_url(url):
            continue
        title = _strip_tags(_match(
            r'<p\b[^>]*class=["\'][^"\']*thumbs__info_text[^"\']*["\'][^>]*>'
            r'(.*?)</p>', inner))
        if not title:
            title = _strip_tags(_attr(
                _match(r"(<img\b[^>]*>)", inner) or "", "alt"))
        if not title:
            continue
        image_tag = _match(r"(<img\b[^>]*>)", inner) or ""
        image = _attr(image_tag, "data-src") or _attr(image_tag, "src")
        if image and "/m/include/" not in image:
            image = urllib.parse.urljoin(BASE + "/", image)
        elif _attr(image_tag, "data-src"):
            image = urllib.parse.urljoin(BASE + "/", _attr(image_tag, "data-src"))
        else:
            image = None
        duration_block = _match(
            r'<div\b[^>]*class=["\'][^"\']*thumbs__bage_right[^"\']*["\'][^>]*>'
            r'(.*?)</div>', inner) or ""
        duration = _parse_duration(_strip_tags(_match(
            r'<span\b[^>]*class=["\'][^"\']*thumbs__bage_text[^"\']*["\'][^>]*>'
            r'(.*?)</span>', duration_block)))
        tags: List[str] = []
        for raw_tags in re.findall(
                r'<span\b[^>]*class=["\'](?![^"\']*thumbs__info_days)[^"\']*'
                r'thumbs__info_tags[^"\']*["\'][^>]*>(.*?)</span>',
                inner, re.S | re.I):
            for part in _strip_tags(raw_tags).split(","):
                part = part.strip()
                if part and not re.fullmatch(r"\.+", part) and part != "...":
                    tags.append(part)
        scene = {
            "title": title,
            "url": url,
            "image": image,
            "duration": duration,
            "tags": _tag_items(tags),
        }
        scenes.append({key: value for key, value in scene.items()
                       if value not in (None, "", [], {})})
        if limit and len(scenes) >= limit:
            break
    return scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a URL."""
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if text.startswith("/"):
        text = BASE + text
    elif "gosexpod.com" in text and not re.match(r"https?://", text, re.I):
        text = "https://" + text.lstrip("/")
    if not is_scene_url(text):
        raise ScraperError(f"Not a gosexpod scene URL: {value!r}")
    return parse_scene(http_text(text), text)


def build_search_url(query: str, page: int = 1) -> str:
    return (
        f"{BASE}/search/videos.php?q={urllib.parse.quote_plus(query)}"
        f"&righttab=&page={max(1, int(page))}")


def search_scenes(title: str, limit: int = 20, page: int = 1) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    return parse_scene_list(http_text(build_search_url(query, page)), limit=limit)


def _query_variants(title: str) -> List[str]:
    cleaned = clean_title(title) or _clean_text(title)
    if not cleaned:
        return []
    variants = [cleaned]
    words = [word for word in re.split(r"\W+", cleaned) if word]
    content = [word for word in words if word.casefold() not in STOPWORDS]
    if len(content) > 3:
        candidate = " ".join(content[-3:])
        if candidate.casefold() not in {item.casefold() for item in variants}:
            variants.append(candidate)
    if len(words) > 3:
        candidate = " ".join(words[-3:])
        if candidate.casefold() not in {item.casefold() for item in variants}:
            variants.append(candidate)
    return variants[:3]


def _pick_exact(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    candidates = [item for item in items if isinstance(item, dict)]
    wanted = _normalise_title(title)
    if not candidates:
        return None
    if not wanted:
        return candidates[0]
    for item in candidates:
        if _normalise_title(item.get("title", "")) == wanted:
            return item
    wanted_tokens = set(wanted.split())
    best = None
    best_score = 0.0
    for item in candidates:
        candidate = _normalise_title(item.get("title", ""))
        if not candidate:
            continue
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return item
        tokens = set(candidate.split())
        union = wanted_tokens | tokens
        score = len(wanted_tokens & tokens) / len(union) if union else 0.0
        if score > best_score:
            best_score = score
            best = item
    if best is not None and best_score >= 0.7:
        return best
    return None


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    return _pick_exact(items, title)


def scene_for_title(title: str, limit: int = 48) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title) or _clean_text(title)
    if not cleaned:
        return None
    tried = set()
    for query in _query_variants(cleaned):
        key = query.casefold()
        if key in tried:
            continue
        tried.add(key)
        try:
            results = parse_scene_list(
                http_text(build_search_url(query, 1)), limit=limit)
        except ScraperError:
            continue
        match = _pick_exact(results, cleaned)
        if not match:
            continue
        url = match.get("url")
        if url:
            try:
                return fetch_scene(url)
            except ScraperError:
                pass
        return match
    return None


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a gosexpod pornstar page into a Stash performer fragment."""
    page_title = _clean_text(_match(r"<title[^>]*>(.*?)</title>", html_text))
    if page_title.casefold().startswith("404") or "page not found" in page_title.casefold():
        raise ScraperError("Performer page not found")
    heading = _strip_tags(_match(r"<h1\b[^>]*>(.*?)</h1>", html_text))
    name = _clean_text(re.split(r"\s*/\s*", heading)[0]) if heading else ""
    if not name:
        title_match = re.match(
            r"(.+?)\s+tube videos\b", page_title, re.I)
        if title_match:
            name = _clean_text(title_match.group(1))
    if not name or name.casefold() in ("popular videos", "404"):
        raise ScraperError("Performer has no name")
    if name.casefold() == "popular videos":
        raise ScraperError("Performer page not found")
    canonical = _canonical(html_text, url)
    return {"name": name, "url": canonical}


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if is_performer_url(text):
        url = text if re.match(r"https?://", text, re.I) else "https://" + text.lstrip("/")
        return parse_performer(http_text(url), url)
    if "/pornstars/" in text and "pornstar=" in text:
        url = urllib.parse.urljoin(BASE + "/", text)
        return parse_performer(http_text(url), url)
    if _performer_query_slug(text):
        url = urllib.parse.urljoin(BASE + "/", text)
        return parse_performer(http_text(url), url)
    name = _clean_text(text)
    if not name:
        raise ScraperError(f"Could not find a gosexpod performer in {value!r}")
    performer = performer_for_name(name)
    if not performer:
        raise ScraperError(f"Could not find a gosexpod performer in {value!r}")
    return performer


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    cleaned = _clean_text(name)
    wanted = _normalise_title(cleaned)
    if not wanted:
        return []
    url = performer_url_for_name(cleaned)
    try:
        performer = parse_performer(http_text(url), url)
    except ScraperError:
        return []
    normalised = _normalise_title(performer.get("name", ""))
    if normalised == wanted or wanted in normalised or normalised in wanted:
        return [performer]
    return []


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    results = search_performers(name)
    return results[0] if results else None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _payload_url(payload: Dict[str, Any]) -> str:
    url = payload.get("url")
    if not url:
        urls = payload.get("urls")
        if isinstance(urls, list) and urls:
            url = urls[0]
        elif isinstance(urls, str):
            url = urls
    return str(url or "").strip()


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = _payload_url(payload)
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
    url = _payload_url(payload)
    if url and is_performer_url(url):
        return fetch_performer(url)
    name = str(payload.get("name") or "")
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or ""), limit=48)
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
    if is_performer_url(args.target) or "pornstar=" in str(args.target):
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
        description="Scrape gosexpod.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: GOSEXPOD_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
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

    model = sub.add_parser("model", help="Print a performer fragment for a URL or name")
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


def _stash_result(value: Any) -> Any:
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

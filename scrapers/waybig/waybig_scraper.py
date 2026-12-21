#!/usr/bin/env python3
"""Scrape scene and performer metadata from waybig.com.

WAYBIG is a gay porn catalogue and blog.  It exposes two scene page shapes:

* ``/video/<slug>-<id>.html`` — tube pages with a ``VideoObject`` JSON-LD
  block, performer/studio/category links, tags and a direct MP4 player.
* ``/blog/<YYYY>/<MM>/<DD>/<slug>/`` — editorial review posts with an
  ``Article`` JSON-LD graph, categories, performer tags and an embedded video
  (self-hosted MP4 or an ``/embed/<id>`` player).

Performer profiles live at ``/pornstars/<slug>-<id>.html``.  Video search uses
``/search/videos/<query>/``, blog search uses ``/blog/?s=<query>`` and performer
search returns a closest-matches grid at ``/pornstars/<query>/``.

Two ways to use the module:

* Standalone CLI (``scene``, ``performer``, ``search``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array) to stdout.

Proxy support follows the environment Stash runs in: ``WAYBIG_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).
"""

from __future__ import annotations

import argparse
import datetime as _dt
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
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://www.waybig.com"
BLOG_BASE = BASE + "/blog"
SITE_HOSTS = ("waybig.com", "www.waybig.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "WAYBIG_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 40

VIDEO_PATH_RE = re.compile(
    r"^/video/(?P<slug>[^/?#]+?)-(?P<id>\d+)\.html$", re.I)
EMBED_PATH_RE = re.compile(r"^/embed/(?P<id>\d+)/?$", re.I)
BLOG_PATH_RE = re.compile(
    r"^/blog/(?P<year>\d{4})/(?P<month>\d{2})/(?P<day>\d{2})/"
    r"(?P<slug>[^/?#]+)/?$", re.I)
PERFORMER_PATH_RE = re.compile(
    r"^/pornstars/(?P<slug>[^/?#]+?)-(?P<id>\d+)\.html$", re.I)

EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bwaybig\b\s*[\)\]\}]*\s*",
    re.I)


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
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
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
        raise ScraperError("curl is required when a proxy is configured") from exc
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
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set WAYBIG_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """Fetch a page, preferring curl so redirects and SOCKS proxies work."""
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


def _document(markup: str):
    try:
        return lxml_html.fromstring(markup)
    except (ValueError, TypeError) as exc:
        raise ScraperError(f"Could not parse page HTML: {exc}") from exc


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


def _ld_nodes(doc) -> List[Dict[str, Any]]:
    nodes: List[Dict[str, Any]] = []
    for script in doc.xpath('//script[@type="application/ld+json"]'):
        try:
            data = json.loads(script.text or "")
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            items = data.get("@graph") or data
        else:
            items = data
        if isinstance(items, dict):
            items = [items]
        for node in items or []:
            if isinstance(node, dict):
                nodes.append(node)
    return nodes


def _ld_of_type(doc, wanted: str) -> Dict[str, Any]:
    for node in _ld_nodes(doc):
        node_type = node.get("@type")
        if node_type == wanted or (
                isinstance(node_type, list) and wanted in node_type):
            return node
    return {}


def _canonical(doc, fallback: str) -> str:
    for href in doc.xpath('//link[@rel="canonical"]/@href'):
        value = _clean(href)
        if value.startswith("http"):
            return value
    value = _meta(doc, "og:url")
    if value.startswith("http"):
        return value
    return _clean(fallback)


def _absolute(value: Any, base: str = BASE + "/") -> str:
    text = _clean(value)
    if not text:
        return ""
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _drop_empty(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in fragment.items()
        if value not in (None, "", [], {})
    }


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    return any(host == site or host.endswith("." + site) for site in SITE_HOSTS)


def _dedupe_names(values: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for value in values:
        name = _clean(value)
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            out.append(name)
    return out


def _parse_date(value: Any) -> str:
    text = _clean(value)
    if not text:
        return ""
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        try:
            return _dt.date(*(int(part) for part in match.groups())).isoformat()
        except ValueError:
            return ""
    for fmt in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def _parse_duration(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = _clean(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    iso = re.fullmatch(
        r"P(?:(?P<days>\d+)D)?"
        r"(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?"
        r"(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?",
        text, re.I)
    if iso and any(iso.groups()):
        parts = {key: float(val or 0) for key, val in iso.groupdict().items()}
        return int(
            parts["days"] * 86400 + parts["hours"] * 3600
            + parts["minutes"] * 60 + parts["seconds"]) or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    units = {
        "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
        "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
        "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    }
    parts = re.findall(
        r"(\d+(?:\.\d+)?)\s*"
        r"(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
        text, re.I)
    if parts:
        total = sum(float(amount) * units[unit.lower()] for amount, unit in parts)
        return int(total) or None
    return None


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", _clean(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
        r"4k|uhd)\b)+\s*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def is_video_url(url: str) -> bool:
    if not url or not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(url).path or ""
    return bool(VIDEO_PATH_RE.match(path) or EMBED_PATH_RE.match(path))


def is_blog_url(url: str) -> bool:
    if not url or not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(url).path or ""
    return bool(BLOG_PATH_RE.match(path))


def is_scene_url(url: str) -> bool:
    return is_video_url(url) or is_blog_url(url)


def is_performer_url(url: str) -> bool:
    if not url or not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(url).path or ""
    return bool(PERFORMER_PATH_RE.match(path))


def scene_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    absolute = _absolute(text, BASE + "/")
    if not _host_ok(absolute):
        raise ScraperError(f"Not a WAYBIG URL: {value!r}")
    path = urllib.parse.urlsplit(absolute).path or ""
    if (VIDEO_PATH_RE.match(path) or EMBED_PATH_RE.match(path)
            or BLOG_PATH_RE.match(path)):
        return BASE + path
    raise ScraperError(f"Not a WAYBIG scene URL: {value!r}")


def performer_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Performer URL is empty")
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    absolute = _absolute(text, BASE + "/")
    if not _host_ok(absolute):
        raise ScraperError(f"Not a WAYBIG performer URL: {value!r}")
    path = urllib.parse.urlsplit(absolute).path or ""
    if PERFORMER_PATH_RE.match(path):
        return BASE + path
    raise ScraperError(f"Not a WAYBIG performer URL: {value!r}")


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _video_duration_from_info(doc) -> Optional[int]:
    for elem in doc.xpath(
            '//div[contains(@class,"content-base-info")]'
            '//div[contains(@class,"info-elem")]'):
        text = _clean(elem.text_content())
        if re.fullmatch(r"\d+(?::\d+)+", text):
            return _parse_duration(text)
    return None


def _video_date_from_info(doc) -> str:
    for elem in doc.xpath(
            '//div[contains(@class,"content-base-info")]'
            '//div[contains(@class,"info-elem")]'):
        text = _clean(elem.text_content())
        if re.search(r"[A-Za-z]{3,}\s+\d{1,2},\s+\d{4}", text):
            return _parse_date(text)
    return ""


def _video_performers(doc) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()
    for anchor in doc.xpath(
            '//div[contains(@class,"content-links") and '
            'contains(@class,"-models")]//a[contains(@href,"/pornstars/")]'):
        href = _absolute(anchor.get("href"), BASE + "/")
        if not href or not PERFORMER_PATH_RE.match(
                urllib.parse.urlsplit(href).path or ""):
            continue
        name = _clean(
            " ".join(anchor.xpath('.//*[contains(@class,"sub-label")]//text()'))
        ) or _clean(anchor.get("title")) or _clean(anchor.text_content())
        if not name:
            continue
        key = (name.casefold(), href.casefold())
        if key in seen:
            continue
        seen.add(key)
        performers.append({"name": name, "url": href})
    return performers


def _video_studio(doc) -> Dict[str, str]:
    for anchor in doc.xpath(
            '//nav[contains(@class,"video-page-breadcrumb")]'
            '//a[contains(@href,"/studios/")]'):
        name = _clean(anchor.text_content())
        href = _absolute(anchor.get("href"), BASE + "/")
        if name and href:
            return {"name": name, "url": href}
    for link in doc.xpath(
            '//aside[contains(@class,"video-studio-card")]'
            '//a[contains(@class,"video-studio-profile-link") and @href]'):
        href = _absolute(link.get("href"), BASE + "/")
        names = doc.xpath(
            '//aside[contains(@class,"video-studio-card")]'
            '//*[@id="video-studio-card-title"]//text()')
        name = _clean(" ".join(names))
        if name and href:
            return {"name": name, "url": href}
    eyebrow = _clean(" ".join(doc.xpath(
        '//div[contains(@class,"video-section-heading")]'
        '//span[contains(@class,"video-page-eyebrow")]//text()')))
    if eyebrow:
        return {"name": eyebrow}
    title = _clean(" ".join(doc.xpath(
        '//aside[contains(@class,"video-studio-card")]'
        '//*[@id="video-studio-card-title"]//text()')))
    return {"name": title} if title else {}


def _scene_tags(doc) -> List[Dict[str, str]]:
    names: List[str] = []
    for anchor in doc.xpath(
            '//div[contains(@class,"content-links") and '
            'contains(@class,"-niches")]//a'
            ' | //div[contains(@class,"content-links") and '
            'contains(@class,"-tags")]//a'):
        name = _clean(anchor.text_content())
        if name:
            names.append(name)
    return _normalise_tag_list(_dedupe_names(names))


def _scene_details(doc, video_ld: Dict[str, Any]) -> str:
    for node in doc.xpath(
            '//div[contains(@class,"content-desc")]'
            '//*[contains(@class,"expand-inner")]'):
        text = _clean(node.text_content())
        if text:
            return text
    text = _clean(video_ld.get("description"))
    if text:
        return text
    return _meta(doc, "description") or _meta(doc, "og:description")


def _scene_image(doc, video_ld: Dict[str, Any], base: str) -> str:
    image = video_ld.get("thumbnailUrl")
    if isinstance(image, list):
        image = next((item for item in image if item), "")
    image = _clean(image) or _meta(doc, "og:image")
    if not image:
        for node in doc.xpath('//video[@poster]/@poster'):
            image = _clean(node)
            if image:
                break
    return _absolute(image, base)


def parse_video_page(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a WAYBIG tube video page into a Stash scene fragment."""
    doc = _document(html_text)
    video_ld = _ld_of_type(doc, "VideoObject")
    canonical = _canonical(doc, url)
    path = urllib.parse.urlsplit(canonical).path or ""

    title = _clean(" ".join(doc.xpath(
        '//header[contains(@class,"video-page-masthead")]//h1//text()')))
    if not title:
        title = _clean(" ".join(doc.xpath("//h1//text()")))
    if not title:
        title = _clean(video_ld.get("name"))
    if not title:
        title = _clean(_meta(doc, "og:title"))
        if title.upper().endswith(" - WAYBIG"):
            title = title[:-len(" - WAYBIG")].strip()
    if not title:
        raise ScraperError("Scene has no title")

    match = VIDEO_PATH_RE.match(path) or EMBED_PATH_RE.match(path)
    video_id = match.group("id") if match else ""
    if not video_id:
        video_id = _clean(url)

    date = _parse_date(video_ld.get("uploadDate"))
    if not date:
        date = _video_date_from_info(doc)
    duration = _parse_duration(video_ld.get("duration"))
    if not duration:
        duration = _video_duration_from_info(doc)

    fragment = {
        "title": title,
        "code": video_id,
        "url": canonical,
        "date": date,
        "image": _scene_image(doc, video_ld, canonical),
        "details": _scene_details(doc, video_ld),
        "duration": duration,
        "studio": _video_studio(doc),
        "performers": _video_performers(doc),
        "tags": _scene_tags(doc),
    }
    return _drop_empty(fragment)


def _blog_post_id(doc, html_text: str) -> str:
    for match in re.finditer(r'id=["\']post-(\d+)["\']', html_text or ""):
        return match.group(1)
    match = re.search(r'"postId"\s*:\s*(\d+)', html_text or "")
    if match:
        return match.group(1)
    match = re.search(r"\bmore-(\d+)\b", html_text or "")
    return match.group(1) if match else ""


def _blog_performers(doc) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    by_name: Dict[str, Dict[str, str]] = {}
    # Entry tags on WAYBIG blog posts are performer names.
    for anchor in doc.xpath(
            '//div[contains(@class,"entry-tags")]//a'):
        name = _clean(anchor.text_content())
        if not name:
            continue
        key = name.casefold()
        if key not in by_name:
            entry: Dict[str, str] = {"name": name}
            by_name[key] = entry
            performers.append(entry)
    # Newer posts also link performer profile pages in the article body.
    for anchor in doc.xpath(
            '//div[contains(@class,"entry-content")]'
            '//a[contains(@href,"/pornstars/")]'):
        href = _absolute(anchor.get("href"), BASE + "/")
        if not href or not PERFORMER_PATH_RE.match(
                urllib.parse.urlsplit(href).path or ""):
            continue
        name = _clean(anchor.text_content())
        if not name:
            continue
        key = name.casefold()
        if key in by_name:
            by_name[key].setdefault("url", href)
            continue
        entry = {"name": name, "url": href}
        by_name[key] = entry
        performers.append(entry)
    return performers


def _blog_studio(doc) -> Dict[str, str]:
    for anchor in doc.xpath(
            '//div[contains(@class,"entry-content")]'
            '//a[contains(@href,"/studios/")]'):
        href = _absolute(anchor.get("href"), BASE + "/")
        name = _clean(anchor.text_content())
        if name and href:
            return {"name": name, "url": href}
    return {}


def parse_blog_page(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a WAYBIG blog review post into a Stash scene fragment."""
    doc = _document(html_text)
    article = _ld_of_type(doc, "Article")
    canonical = _canonical(doc, url)
    path = urllib.parse.urlsplit(canonical).path or ""
    path_match = BLOG_PATH_RE.match(path)

    title = _clean(" ".join(doc.xpath(
        '//h1[contains(@class,"entry-title")]//text()')))
    if not title:
        title = _clean(_meta(doc, "og:title"))
    if not title:
        title = _clean(article.get("headline"))
    if not title:
        title = _clean(" ".join(doc.xpath("//title/text()")).split(" - ", 1)[0])
    if not title:
        raise ScraperError("Scene has no title")

    date = ""
    if path_match:
        try:
            date = _dt.date(
                int(path_match.group("year")),
                int(path_match.group("month")),
                int(path_match.group("day"))).isoformat()
        except ValueError:
            date = ""
    if not date:
        date = _parse_date(article.get("datePublished"))
    if not date:
        date = _parse_date(" ".join(doc.xpath(
            '//*[contains(@class,"meta-date")]//text()')))

    image = _clean(article.get("thumbnailUrl")) or _meta(doc, "og:image")
    if not image:
        for node in doc.xpath(
                '//div[contains(@class,"entry-content")]//img/@src'):
            image = _clean(node)
            if image:
                break

    tags: List[str] = []
    for anchor in doc.xpath(
            '//div[contains(@class,"entry-categories")]//a'):
        name = _clean(anchor.text_content())
        if name:
            tags.append(name)

    fragment = {
        "title": title,
        "code": _blog_post_id(doc, html_text),
        "url": canonical,
        "date": date,
        "image": _absolute(image, canonical),
        "details": _meta(doc, "description") or _meta(doc, "og:description"),
        "studio": _blog_studio(doc),
        "performers": _blog_performers(doc),
        "tags": _normalise_tag_list(_dedupe_names(tags)),
    }
    return _drop_empty(fragment)


def parse_embed_page(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a bare WAYBIG embed player page into a minimal scene fragment."""
    doc = _document(html_text)
    canonical = _canonical(doc, url)
    match = EMBED_PATH_RE.match(urllib.parse.urlsplit(canonical).path or "")
    video_id = match.group("id") if match else ""
    if not video_id:
        raise ScraperError(f"Not a WAYBIG embed URL: {url!r}")
    image = ""
    for node in doc.xpath("//video/@poster"):
        image = _absolute(node, canonical)
        if image:
            break
    fragment = {
        "title": f"WAYBIG video {video_id}",
        "code": video_id,
        "url": canonical,
        "image": image,
    }
    return _drop_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    path = urllib.parse.urlsplit(url).path or ""
    markup = http_text(url)
    if BLOG_PATH_RE.match(path):
        return parse_blog_page(markup, url)
    if EMBED_PATH_RE.match(path):
        return parse_embed_page(markup, url)
    return parse_video_page(markup, url)


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def _height_to_cm(value: Any) -> str:
    text = _clean(value)
    if not text:
        return ""
    if re.fullmatch(r"\d{3}", text):
        return text
    match = re.match(r"(\d+)\s*['\u2032]\s*(\d+)", text)
    if match:
        feet, inches = int(match.group(1)), int(match.group(2))
        return str(round((feet * 12 + inches) * 2.54))
    match = re.match(r"(\d+)\.(\d+)\s*$", text)
    if match:
        feet, inches = int(match.group(1)), int(match.group(2))
        if 3 <= feet <= 8 and 0 <= inches <= 11:
            return str(round((feet * 12 + inches) * 2.54))
    match = re.match(r"(\d+)\s*cm", text, re.I)
    return match.group(1) if match else ""


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a WAYBIG performer profile into a Stash performer fragment."""
    doc = _document(html_text)
    canonical = _canonical(doc, url)

    name = _clean(" ".join(doc.xpath(
        '//header[contains(@class,"wb-profile-masthead")]//h1//text()')))
    if not name:
        name = _clean(" ".join(doc.xpath("//h1//text()")))
    if not name:
        name = _clean(_meta(doc, "og:title")).split(" | ", 1)[0].strip()
    if not name:
        raise ScraperError("Performer has no name")

    details = ""
    for node in doc.xpath(
            '//div[contains(@class,"model-desc")]'
            '//*[contains(@class,"expand-inner")]'):
        details = _clean(node.text_content())
        if details:
            break
    if not details:
        details = _meta(doc, "description")

    image = _meta(doc, "og:image")
    if not image:
        for node in doc.xpath(
                '//div[contains(@class,"model-avatar")]//img/@src'):
            image = _absolute(node, canonical)
            if image:
                break
    image = _absolute(image, canonical)

    info: Dict[str, str] = {}
    for item in doc.xpath(
            '//ul[contains(@class,"model-list")]/li'):
        label = _clean(" ".join(
            item.xpath('.//*[contains(@class,"sub-label")]//text()')))
        value = _clean(" ".join(
            item.xpath('.//*[contains(@class,"desc")]//text()')))
        if label and value:
            info[label.rstrip(":").strip().casefold()] = value

    aliases = info.get("a.k.a.") or info.get("aka") or info.get("aliases") or ""
    height = _height_to_cm(info.get("height"))
    fragment = {
        "name": name,
        "url": canonical,
        "image": image,
        "details": details,
        "aliases": aliases,
        "height": height,
        "hair_color": info.get("hair", ""),
        "eye_color": info.get("eyes", ""),
        "ethnicity": info.get("ethnicity", ""),
        "tattoos": info.get("tattoos", ""),
        "piercings": info.get("piercings", ""),
    }
    return _drop_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def _video_cards(doc) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    cards = doc.xpath(
        '//div[contains(@class,"item-inner-col")]')
    for card in cards:
        anchor = None
        for candidate in card.xpath('.//a[@href]'):
            href = _absolute(candidate.get("href"), BASE + "/")
            if not href:
                continue
            if VIDEO_PATH_RE.match(urllib.parse.urlsplit(href).path or ""):
                anchor = candidate
                break
        if anchor is None:
            continue
        href = _absolute(anchor.get("href"), BASE + "/")
        if not href or href in seen:
            continue
        title = (_clean(anchor.get("title"))
                 or _clean(" ".join(card.xpath(
                     './/*[contains(@class,"item-name-inner")]//text()')))
                 or _clean(" ".join(card.xpath(
                     './/*[contains(@class,"item-name")]//text()'))))
        if not title:
            continue
        image = ""
        for img in card.xpath(".//img"):
            image = _absolute(
                img.get("src") or img.get("data-src") or "", BASE + "/")
            if image:
                break
        performers: List[Dict[str, str]] = []
        performer_seen = set()
        for link in card.xpath(
                './/*[contains(@class,"item-models")]'
                '//a[contains(@href,"/pornstars/")]'):
            performer_url = _absolute(link.get("href"), BASE + "/")
            performer_name = (_clean(link.get("title"))
                              or _clean(link.text_content()))
            if not performer_name:
                continue
            key = (performer_name.casefold(), performer_url.casefold())
            if key in performer_seen:
                continue
            performer_seen.add(key)
            entry: Dict[str, str] = {"name": performer_name}
            if performer_url:
                entry["url"] = performer_url
            performers.append(entry)
        studio = ""
        for link in card.xpath(
                './/*[contains(@class,"item-user")]//a'):
            studio = _clean(link.text_content())
            if studio:
                break
        date = ""
        for node in card.xpath('.//*[contains(@class,"item-date")]'):
            date = _parse_date(node.text_content())
            if date:
                break
        seen.add(href)
        scenes.append(_drop_empty({
            "title": title,
            "url": href,
            "image": image,
            "date": date,
            "studio": {"name": studio} if studio else {},
            "performers": performers,
        }))
    return scenes


def _blog_cards(doc) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for article in doc.xpath('//article[contains(@class,"postbox")]'):
        anchor = None
        for candidate in article.xpath(
                './/h2[contains(@class,"entry-title")]//a[@href]'
                ' | .//a[@rel="bookmark" and @href]'):
            href = _absolute(candidate.get("href"), BASE + "/")
            if not href:
                continue
            if BLOG_PATH_RE.match(urllib.parse.urlsplit(href).path or ""):
                anchor = candidate
                break
        if anchor is None:
            continue
        href = _absolute(anchor.get("href"), BASE + "/")
        if not href or href in seen:
            continue
        title = _clean(anchor.text_content())
        if not title:
            continue
        image = ""
        for img in article.xpath(".//img"):
            image = _absolute(
                img.get("src") or img.get("data-src") or "", BASE + "/")
            if image:
                break
        performers: List[Dict[str, str]] = []
        for link in article.xpath(
                './/div[contains(@class,"entry-tags")]//a'):
            name = _clean(link.text_content())
            if name:
                performers.append({"name": name})
        tags: List[str] = []
        for link in article.xpath(
                './/div[contains(@class,"entry-categories")]//a'):
            name = _clean(link.text_content())
            if name:
                tags.append(name)
        date = _parse_date(" ".join(article.xpath(
            './/*[contains(@class,"meta-date")]//text()')))
        seen.add(href)
        scenes.append(_drop_empty({
            "title": title,
            "url": href,
            "image": image,
            "date": date,
            "performers": performers,
            "tags": _normalise_tag_list(_dedupe_names(tags)),
        }))
    return scenes


def search_video_scenes(
        query: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    url = f"{BASE}/search/videos/{urllib.parse.quote(query, safe='')}/"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    scenes = _video_cards(_document(markup))
    return scenes[:limit] if limit else scenes


def search_blog_scenes(
        query: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    url = f"{BLOG_BASE}/?{urllib.parse.urlencode({'s': query})}"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    scenes = _blog_cards(_document(markup))
    return scenes[:limit] if limit else scenes


def _merge_scene_results(
        video_results: List[Dict[str, Any]],
        blog_results: List[Dict[str, Any]],
        limit: Optional[int] = None) -> List[Dict[str, Any]]:
    merged: List[Dict[str, Any]] = []
    seen = set()
    total = max(len(video_results), len(blog_results))
    for index in range(total):
        for source in (video_results, blog_results):
            if index >= len(source):
                continue
            item = source[index]
            url = str(item.get("url") or "").casefold()
            if not url or url in seen:
                continue
            seen.add(url)
            merged.append(item)
            if limit and len(merged) >= limit:
                return merged
    return merged


def search_scenes(
        title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    cleaned = " ".join(title.split())
    results = _search_both(cleaned, limit)
    if not results:
        simplified = " ".join(re.sub(r"[^\w\s-]", " ", cleaned).split())
        if simplified and simplified != cleaned:
            results = _search_both(simplified, limit)
    return results[:limit] if limit else results


def _search_both(title: str, limit: Optional[int]) -> List[Dict[str, Any]]:
    video_results: List[Dict[str, Any]] = []
    blog_results: List[Dict[str, Any]] = []
    errors: List[ScraperError] = []
    for func, bucket in ((search_video_scenes, video_results),
                         (search_blog_scenes, blog_results)):
        try:
            bucket.extend(func(title, limit=limit))
        except ScraperError as exc:
            errors.append(exc)
    results = _merge_scene_results(video_results, blog_results, limit=limit)
    if not results and errors and len(errors) == 2:
        raise errors[-1]
    return results


def pick_best_scene(
        scenes: List[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(list(scenes), title, keys=("title",))


def scene_for_title(
        title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
    if not best:
        return None
    try:
        return fetch_scene(str(best.get("url") or ""))
    except ScraperError:
        return best


def search_performers(
        name: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    query = _clean(name)
    if not query:
        return []
    url = f"{BASE}/pornstars/{urllib.parse.quote(query, safe='')}/"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    doc = _document(markup)
    performers: List[Dict[str, Any]] = []
    seen = set()
    for card in doc.xpath(
            '//section[contains(@class,"pornstar-results-shell")]'
            '//div[contains(@class,"item-col") and '
            'contains(@class,"-model")]'):
        anchor = None
        for candidate in card.xpath('.//a[@href]'):
            href = _absolute(candidate.get("href"), BASE + "/")
            if not href:
                continue
            if PERFORMER_PATH_RE.match(urllib.parse.urlsplit(href).path or ""):
                anchor = candidate
                break
        if anchor is None:
            continue
        href = _absolute(anchor.get("href"), BASE + "/")
        if not href or href.casefold() in seen:
            continue
        performer_name = (
            _clean(anchor.get("title"))
            or _clean(" ".join(card.xpath(
                './/*[contains(@class,"item-name")]//text()')))
            or _clean(anchor.text_content()))
        if not performer_name:
            continue
        seen.add(href.casefold())
        performers.append({"name": performer_name, "url": href})
        if limit and len(performers) >= limit:
            break
    return performers


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean(name)
    if not cleaned:
        return None
    results = search_performers(cleaned, limit=20)
    best = _pick_best_title(results, cleaned, keys=("name",))
    if not best:
        return None
    try:
        return fetch_performer(str(best.get("url") or ""))
    except ScraperError:
        return best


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
    title = _clean(payload.get("title"))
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
    name = _clean(payload.get("name")) or _clean(payload.get("title"))
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        name = _clean(payload.get("name") or payload.get("title"))
        name = clean_title(name) or name
        return search_scenes(name, limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(
            str(payload.get("name") or payload.get("title") or ""),
            limit=20)
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    if is_performer_url(args.target):
        result = fetch_performer(args.target)
    else:
        result = performer_for_name(args.target)
        if not result:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape WAYBIG metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: WAYBIG_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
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
    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override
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
            except Exception as exc:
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
    raise SystemExit(main())

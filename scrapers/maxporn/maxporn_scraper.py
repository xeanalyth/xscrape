#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scrape scene and performer metadata from max.porn.

MAX.PORN is a server-rendered tube site.  Scene pages live at
``/videos/<id>/<slug>/`` (with ``/embed/<id>`` embeds resolving to the full
page) and publish a schema.org ``VideoObject`` JSON-LD block plus a visible
channel, cast and tag list.  Model pages live at ``/models/<slug>/`` and list
that model's videos; title search uses ``/search/?q=<query>``.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array of fragments)
  to stdout.

Proxy support follows the environment Stash runs in: ``MAXPORN_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  ``NO_PROXY`` is honoured.
"""

from __future__ import annotations

import argparse
import html as _html
import ipaddress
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
from typing import Any, Dict, Iterable, List, Optional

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

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://max.porn"
SITE_HOSTS = ("max.porn", "www.max.porn")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "MAXPORN_PROXY",
    "MAX_PORN_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"^/videos/(?P<id>\d+)/(?P<slug>[^/?#]+)/?$", re.I)
EMBED_PATH_RE = re.compile(r"^/embed/(?P<id>\d+)/?$", re.I)
MODEL_PATH_RE = re.compile(r"^/models/(?P<slug>[^/?#]+)/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b(?:max\s*[.\-]?\s*porn|maxporn)"
    r"\b\s*[\)\]\}]*\s*",
    re.I,
)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
CLOCK_RE = re.compile(r"^\d+(?::\d+)+$")
STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "film", "for", "from",
    "in", "is", "it", "movie", "of", "on", "or", "scene", "the", "to",
    "video", "videos", "with",
})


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
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    if not host:
        return False
    if host == "localhost" or host.endswith(".local"):
        return True
    try:
        address = ipaddress.ip_address(host)
        if (address.is_loopback or address.is_link_local
                or address in ipaddress.ip_network("10.10.0.0/16")):
            return True
    except ValueError:
        pass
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
        "-H", "Accept: " + headers["Accept"],
        "-H", "Accept-Language: " + headers["Accept-Language"],
        "-H", "Referer: " + headers["Referer"],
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
    proxies = {"http": proxy, "https": proxy} if proxy else {}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set MAXPORN_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return text, preferring curl for proxy support."""
    active_proxy = _proxy() if proxy is None else proxy
    if active_proxy and _bypass_proxy(url):
        active_proxy = None
    if shutil.which("curl"):
        return _curl_text(url, active_proxy)
    return _urllib_text(url, active_proxy)


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def _clean(value: Any) -> str:
    return " ".join(_html.unescape(str(value or "")).split())


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    return host in SITE_HOSTS


def _site_parts(value: Any, label: str) -> urllib.parse.SplitResult:
    text = _clean(value)
    if not text:
        raise ScraperError(f"{label} URL is empty")
    if "://" not in text:
        if text.startswith("//"):
            text = "https:" + text
        elif text.startswith("/"):
            text = BASE + text
        else:
            text = BASE + "/" + text.lstrip("/")
    parts = urllib.parse.urlsplit(text)
    if not _host_ok(parts.geturl()):
        raise ScraperError(f"Not a max.porn {label} URL: {value}")
    return parts


def scene_url_from(value: Any) -> str:
    """Return a canonical max.porn scene or embed URL, or raise."""
    text = _clean(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if re.fullmatch(r"\d+", text):
        return f"{BASE}/embed/{text}"
    parts = _site_parts(text, "scene")
    path = parts.path or ""

    embed_match = EMBED_PATH_RE.match(path)
    if embed_match:
        return f"{BASE}/embed/{embed_match.group('id')}"

    scene_match = SCENE_PATH_RE.match(path)
    if scene_match:
        return (
            f"{BASE}/videos/{scene_match.group('id')}/"
            f"{scene_match.group('slug')}/"
        )
    raise ScraperError(f"Not a max.porn scene URL: {value}")


def is_scene_url(url: Any) -> bool:
    try:
        scene_url_from(url)
        return True
    except ScraperError:
        return False


def _is_embed_url(url: str) -> bool:
    try:
        path = urllib.parse.urlsplit(scene_url_from(url)).path
    except ScraperError:
        return False
    return bool(EMBED_PATH_RE.match(path or ""))


def _is_video_url(url: str) -> bool:
    try:
        path = urllib.parse.urlsplit(scene_url_from(url)).path
    except ScraperError:
        return False
    return bool(SCENE_PATH_RE.match(path or ""))


def performer_url_from(value: Any) -> str:
    """Return a canonical max.porn model URL, or raise."""
    text = _clean(value)
    if not text:
        raise ScraperError("Performer URL is empty")
    if "://" not in text and not text.startswith("/"):
        if not re.fullmatch(r"[A-Za-z0-9._~%\-]+", text):
            raise ScraperError(f"Not a max.porn performer URL: {value}")
        text = f"{BASE}/models/{text.strip('/')}/"
    parts = _site_parts(text, "performer")
    match = MODEL_PATH_RE.match(parts.path or "")
    if not match:
        raise ScraperError(f"Not a max.porn performer URL: {value}")
    slug = urllib.parse.unquote(match.group("slug")).strip("/")
    if not slug:
        raise ScraperError(f"Not a max.porn performer URL: {value}")
    return f"{BASE}/models/{urllib.parse.quote(slug)}/"


def is_performer_url(url: Any) -> bool:
    try:
        performer_url_from(url)
        return True
    except ScraperError:
        return False


def _slugify(value: Any) -> str:
    text = _clean(value).casefold().replace("&", " and ")
    text = "".join(
        char for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def _absolute_url(value: Any, base: Optional[str] = None) -> str:
    text = _clean(value)
    if not text or text.startswith(("data:", "javascript:", "blob:")):
        return ""
    if text.startswith("//"):
        text = "https:" + text
    if base:
        text = urllib.parse.urljoin(base, text)
    parts = urllib.parse.urlsplit(text)
    if parts.scheme.casefold() not in ("http", "https") or not parts.netloc:
        return ""
    return text


def build_search_url(title: Any) -> str:
    query = _clean(title)
    if not query:
        return ""
    return f"{BASE}/search/?{urllib.parse.urlencode({'q': query})}"


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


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


def _ld_objects(markup: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", markup or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip(), strict=False)
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            if isinstance(graph, list):
                objects.extend(
                    entry for entry in graph if isinstance(entry, dict))
            objects.append(item)
    return objects


def _is_type(item: Dict[str, Any], wanted: str) -> bool:
    value = item.get("@type")
    values = value if isinstance(value, list) else [value]
    wanted_key = wanted.casefold()
    return any(str(entry or "").casefold() == wanted_key for entry in values)


def _video_object(objects: List[Dict[str, Any]]) -> Dict[str, Any]:
    for item in objects:
        if _is_type(item, "VideoObject"):
            return item
    return {}


def _url_value(value: Any) -> str:
    if isinstance(value, list):
        for item in value:
            found = _url_value(item)
            if found:
                return found
        return ""
    if isinstance(value, dict):
        for key in ("url", "contentUrl", "@id"):
            found = _url_value(value.get(key))
            if found:
                return found
        return ""
    return _clean(value)


def _parse_duration(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    if text.upper().startswith("P"):
        match = re.fullmatch(
            r"P(?:(\d+(?:\.\d+)?)D)?T?"
            r"(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?"
            r"(?:(\d+(?:\.\d+)?)S)?",
            text, re.I)
        if match and any(match.groups()):
            days, hours, minutes, seconds = (
                float(part or 0) for part in match.groups())
            total = days * 86400 + hours * 3600 + minutes * 60 + seconds
            return int(total) or None
    return None


def _parse_clock(value: Any) -> Optional[int]:
    return _parse_duration(value)


def _date(value: Any) -> str:
    match = re.search(
        r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", _clean(value))
    if not match:
        return ""
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _strip_site_suffix(value: Any) -> str:
    text = _clean(value)
    text = re.sub(
        r"(?i)\s*[-\u2013\u2014|]\s*(?:max\s*[.\-]?\s*porn|maxporn)"
        r"(?:\.com)?\s*$", "", text)
    return text.strip()


def clean_title(value: Any) -> str:
    """Strip downloader filename noise and MAX.PORN branding from a title."""
    text = str(value or "").strip()
    if "/" in text or "\\" in text:
        text = re.split(r"[/\\]", text)[-1]
    text = _html.unescape(text)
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


def _tag_anchors(doc) -> List[Any]:
    anchors = doc.xpath(
        f"//div[{_xpath_class('tags')}]"
        f"//div[{_xpath_class('list')}]//a[@href]")
    if not anchors:
        anchors = doc.xpath(
            f"//div[{_xpath_class('tags')}]//a[@href]")
    return anchors


def _canonical_scene_target(
        doc, markup: str, video: Optional[Dict[str, Any]] = None) -> str:
    """Return the canonical scene URL from the page metadata."""
    for link in doc.xpath("//link[@href]"):
        rel = (link.get("rel") or "").casefold().split()
        if "canonical" in rel:
            href = _absolute_url(link.get("href"), BASE + "/")
            if _is_video_url(href):
                return scene_url_from(href)
    for key in ("og:url", "twitter:url"):
        href = _absolute_url(_meta(doc, key), BASE + "/")
        if _is_video_url(href):
            return scene_url_from(href)
    if video:
        href = _absolute_url(_url_value(video.get("url")), BASE + "/")
        if _is_video_url(href):
            return scene_url_from(href)
    return ""


def _js_redirect_target(markup: str) -> str:
    for pattern in (
            r"window\.location(?:\.href)?\s*=\s*['\"]([^'\"]+)['\"]",
            r"window\.top\.location(?:\.href)?\s*=\s*['\"]([^'\"]+)['\"]"):
        match = re.search(pattern, markup or "", re.I)
        if match:
            href = _absolute_url(match.group(1), BASE + "/")
            if _is_video_url(href):
                return scene_url_from(href)
    return ""


def _scene_listing_title(doc) -> str:
    nodes = doc.xpath(f"//h1[{_xpath_class('title')}]")
    if not nodes:
        nodes = doc.xpath("//h1")
    return _clean(nodes[0].text_content()) if nodes else ""


def parse_scene(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    """Convert a max.porn video page into a Stash scene fragment."""
    doc = _document(markup)
    objects = _ld_objects(markup)
    video = _video_object(objects)

    title = _scene_listing_title(doc)
    if not title:
        title = _clean(video.get("name"))
    if not title:
        title = _strip_site_suffix(_meta(doc, "og:title"))
    if not title:
        title = _strip_site_suffix(doc.xpath("string(//title)"))
    if not title:
        raise ScraperError("Scene page has no title")

    scene_url = _canonical_scene_target(doc, markup, video)
    if not scene_url and url:
        if _is_video_url(url):
            scene_url = scene_url_from(url)
        elif is_scene_url(url):
            scene_url = scene_url_from(url)
            if _is_embed_url(scene_url):
                scene_url = ""

    date = _date(video.get("uploadDate")) or _date(
        _meta(doc, "og:video:release_date"))

    duration = _parse_duration(video.get("duration"))
    if not duration:
        duration = _parse_duration(_meta(doc, "og:duration"))
    if not duration:
        for node in doc.xpath("//*[@data-duration]"):
            duration = _parse_duration(node.get("data-duration"))
            if duration:
                break

    image = _absolute_url(_url_value(video.get("thumbnailUrl")), BASE + "/")
    if not image:
        image = _absolute_url(_meta(doc, "og:image"), BASE + "/")
    if not image:
        for src in doc.xpath("//img/@data-src | //img/@src"):
            candidate = _absolute_url(src, BASE + "/")
            if candidate and "/videos_screenshots/" in candidate:
                image = candidate
                break

    details = _clean(video.get("description"))
    title_variants = {
        _normalise_title(title),
        _normalise_title(video.get("name")),
        _normalise_title(_strip_site_suffix(_meta(doc, "og:title"))),
        _normalise_title(_meta(doc, "og:description")),
    }
    title_variants.discard("")
    if details and _normalise_title(details) in title_variants:
        details = ""

    studio: Dict[str, Any] = {}
    performers: List[Dict[str, Any]] = []
    tag_names: List[str] = []
    seen_performers = set()
    for anchor in _tag_anchors(doc):
        href = _absolute_url(anchor.get("href"), BASE + "/")
        if not href:
            continue
        path = urllib.parse.urlsplit(href).path
        name = _clean(anchor.text_content())
        if not name:
            continue
        if path.startswith("/channels/"):
            if not studio:
                studio = {"name": name, "urls": [href]}
        elif path.startswith("/models/"):
            try:
                profile_url = performer_url_from(href)
            except ScraperError:
                continue
            key = profile_url.casefold()
            if key in seen_performers:
                continue
            seen_performers.add(key)
            performers.append({"name": name, "urls": [profile_url]})
        elif path.startswith("/tags/"):
            tag_names.append(name)

    if not studio:
        creators = video.get("creator")
        if not isinstance(creators, list):
            creators = [creators] if creators else []
        for creator in creators:
            if not isinstance(creator, dict):
                continue
            name = _clean(creator.get("name"))
            if not name or _slugify(name) in {"max-porn", "maxporn"}:
                continue
            studio = {"name": name}
            creator_url = _absolute_url(_url_value(creator.get("url")), BASE + "/")
            if creator_url:
                studio["urls"] = [creator_url]
            break

    if not performers:
        actors = video.get("actor")
        if not isinstance(actors, list):
            actors = [actors] if actors else []
        for actor in actors:
            name = (_clean(actor.get("name")) if isinstance(actor, dict)
                    else _clean(actor))
            if not name or name.casefold() in seen_performers:
                continue
            seen_performers.add(name.casefold())
            performers.append({"name": name})

    if not tag_names:
        keywords = video.get("keywords")
        if isinstance(keywords, list):
            tag_names = [_clean(item) for item in keywords if _clean(item)]
        elif isinstance(keywords, str):
            tag_names = [
                part.strip() for part in keywords.split(",") if part.strip()]

    return _drop_empty({
        "title": title,
        "urls": [scene_url] if scene_url else [],
        "date": date,
        "duration": duration,
        "image": image,
        "details": details,
        "studio": studio,
        "performers": performers,
        "tags": _normalise_tag_list(tag_names),
    })


def parse_search(markup: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse video cards from a max.porn search or listing page."""
    doc = _document(markup)
    scenes: List[Dict[str, Any]] = []
    seen = set()
    anchors = doc.xpath(
        f"//a[{_xpath_class('video')} and @href]")
    for anchor in anchors:
        href = anchor.get("href") or ""
        try:
            scene_url = scene_url_from(
                _absolute_url(href, BASE + "/") or href)
        except ScraperError:
            continue
        if not _is_video_url(scene_url) or scene_url in seen:
            continue
        title = _clean(anchor.get("title"))
        if not title:
            nodes = anchor.xpath(f".//div[{_xpath_class('title')}]")
            if nodes:
                title = _clean(nodes[0].text_content())
        if not title:
            image_nodes = anchor.xpath(".//img")
            if image_nodes:
                title = _clean(image_nodes[0].get("alt"))
        if not title:
            continue

        image = ""
        for img in anchor.xpath(".//img"):
            for attr in ("data-src", "data-srcset", "src"):
                raw = img.get(attr) or ""
                if raw.startswith("data:"):
                    continue
                candidate = raw.split(",")[0].strip().split(" ")[0]
                image = _absolute_url(candidate, BASE + "/")
                if image:
                    break
            if image:
                break

        duration = None
        for node in anchor.xpath(
                f".//p[{_xpath_class('duration_item')}] | "
                f".//span[{_xpath_class('duration')}]"):
            duration = _parse_clock(node.text_content())
            if duration:
                break
        if not duration:
            for node in anchor.xpath(
                    f".//*[{_xpath_class('duration_item')}]"):
                duration = _parse_clock(node.text_content())
                if duration:
                    break

        seen.add(scene_url)
        scenes.append(_drop_empty({
            "title": title,
            "urls": [scene_url],
            "image": image,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene page from a URL or numeric id."""
    url = scene_url_from(value)
    markup = http_text(url)
    if _is_embed_url(url):
        doc = _document(markup)
        video = _video_object(_ld_objects(markup))
        if video:
            return parse_scene(markup, url)
        target = _canonical_scene_target(doc, markup) or _js_redirect_target(
            markup)
        if not target:
            raise ScraperError("Embed page has no canonical scene URL")
        markup = http_text(target)
        url = target
    return parse_scene(markup, url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def _candidate_queries(title: Any) -> List[str]:
    cleaned = clean_title(title) or _clean(title)
    if not cleaned:
        return []
    tokens = re.findall(
        r"[^\W_]+(?:['\u2019\-][^\W_]+)*", cleaned, re.UNICODE)
    meaningful = [
        token for token in tokens if token.casefold() not in STOPWORDS]
    queries: List[str] = []
    seen = set()

    def add(parts: Iterable[str]) -> None:
        text = " ".join(part for part in parts if part).strip()
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            queries.append(text)

    add([cleaned])

    salient = [
        token for index, token in enumerate(tokens)
        if (index == 0 or token[:1].isupper() or any(
            char.isdigit() for char in token))
        and token.casefold() not in STOPWORDS
    ]
    if len(salient) >= 2:
        add(salient)
    if meaningful:
        add(meaningful)
    for count in (6, 5, 4, 3, 2):
        if len(meaningful) > count:
            add(meaningful[:count])
    for count in (3, 2):
        if len(meaningful) > count:
            add(meaningful[-count:])
    if len(meaningful) >= 4:
        add(meaningful[:2] + meaningful[-2:])
    return queries[:10]


def _search_once(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    url = build_search_url(query)
    if not url:
        return []
    return parse_search(http_text(url), limit=limit)


def search_scenes(
        title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search max.porn by title, falling back to shorter meaningful queries."""
    cleaned = clean_title(title) or _clean(title)
    if not cleaned:
        return []
    fallback: List[Dict[str, Any]] = []
    for query in _candidate_queries(cleaned):
        try:
            results = _search_once(query, limit=limit)
        except ScraperError as exc:
            if exc.status in (404, 429, 503):
                break
            raise
        if not results:
            continue
        if not fallback:
            fallback = results
        if _pick_best_title(results, cleaned, keys=("title",)) is not None:
            return results
    return fallback


def pick_best_scene(
        scenes: List[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title) or _clean(title)
    return _pick_best_title(list(scenes), cleaned, keys=("title",))


def scene_for_title(title: str, limit: int = 20) -> Dict[str, Any]:
    cleaned = clean_title(title) or _clean(title)
    if not cleaned:
        return {}
    results = search_scenes(cleaned, limit=limit)
    best = pick_best_scene(results, cleaned)
    if not best:
        return {}
    urls = best.get("urls") or []
    if urls:
        try:
            return fetch_scene(urls[0])
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def parse_performer(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    """Convert a max.porn model page into a Stash performer fragment."""
    doc = _document(markup)
    name = _scene_listing_title(doc)
    name = re.sub(
        r"(?i)\s*['\u2019]s?\s+new\s+videos\s*$", "", name).strip()
    if not name:
        title = _strip_site_suffix(doc.xpath("string(//title)"))
        match = re.match(
            r"(?i)^free\s+(.+?)['\u2019]s\s+porn\s+videos?\s*$", title)
        if match:
            name = match.group(1).strip()
    profile_url = ""
    if url:
        try:
            profile_url = performer_url_from(url)
        except ScraperError:
            profile_url = ""
    if not name and profile_url:
        slug = urllib.parse.urlsplit(profile_url).path.rstrip("/").rsplit(
            "/", 1)[-1]
        name = urllib.parse.unquote(slug).replace("-", " ").title()
    if not name:
        raise ScraperError("Page is not a max.porn performer profile")

    image = _absolute_url(_meta(doc, "og:image"), BASE + "/")
    if not image:
        for src in doc.xpath("//img/@data-src | //img/@src"):
            candidate = _absolute_url(src, BASE + "/")
            if candidate and "/contents/models/" in candidate:
                image = candidate
                break

    return _drop_empty({
        "name": name,
        "urls": [profile_url] if profile_url else [],
        "image": image,
    })


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a model profile from a URL, slug or name."""
    if is_performer_url(value):
        url = performer_url_from(value)
    else:
        slug = _slugify(value)
        if not slug:
            raise ScraperError("Performer name is empty")
        url = f"{BASE}/models/{slug}/"
    return parse_performer(http_text(url), url)


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    """Resolve a performer by direct model slug, then via scene cast links."""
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
        urls = card.get("urls") or []
        if not urls:
            continue
        try:
            scene = fetch_scene(urls[0])
        except ScraperError:
            continue
        for performer in scene.get("performers") or []:
            if _normalise_title(performer.get("name")) != wanted:
                continue
            profile_urls = performer.get("urls") or []
            if profile_urls:
                try:
                    return fetch_performer(profile_urls[0])
                except ScraperError:
                    pass
            return performer
    return None


def search_performers(
        name: str, limit: int = 20) -> List[Dict[str, Any]]:
    fragment = performer_for_name(name)
    if not fragment:
        return []
    if limit:
        return [fragment][:limit] if limit > 0 else []
    return [fragment]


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
    return scene_for_title(title)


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
    best = pick_best_scene(results, args.title)
    for row in results:
        row["best_match"] = row is best
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_model(args: argparse.Namespace) -> int:
    if is_performer_url(args.target):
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
    out = (sys.stdout if args.out in (None, "-")
           else open(args.out, "w", encoding="utf-8"))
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
        description="Scrape max.porn metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: MAXPORN_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help=("Run as a Stash script scraper: read JSON on stdin, "
              "write JSON on stdout"))
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment")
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

    batch = sub.add_parser("batch", help="Scrape multiple scene URLs")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def _stash_result(value: Any) -> Any:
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
            coerced = _stash_result(item)
            # Stash's ScrapedScene.duration is an integer; keep it numeric.
            if key != "duration":
                coerced = _coerce_stash_field(key, coerced)
            result[key] = coerced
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
            print(json.dumps(
                _stash_result(result), ensure_ascii=False))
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

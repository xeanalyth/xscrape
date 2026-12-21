#!/usr/bin/env python3
"""Scrape scene and performer metadata from sinx.com.

Sinx is a server-rendered adult marketplace.  Scene pages live at
``/<channel>/movie/<id>/<slug>`` and publish the title, description, date,
runtime, channel, cast links, tags, poster and screenshot gallery in plain
HTML.  Performer profiles live at ``/girls/<id>-<slug>`` and the full
performer directory is available at ``/performer`` (with per-letter pages).
Video search runs through ``/videos/all?searchWord=<query>`` and is filtered
by orientation, so title lookups combine the straight, bi and gay catalogues.

Full videos are purchase-gated (Pay-Per-Video or All Access), so the package
is metadata-only and ships no yt-dlp extractor.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array) to stdout.

Proxy support follows the environment Stash runs in: ``SINX_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  ``NO_PROXY`` is honoured.
"""

from __future__ import annotations

import argparse
import datetime as dt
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.images import get_image_data_url as _get_image_data_url
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://www.sinx.com"
SITE_HOSTS = ("sinx.com", "www.sinx.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "SINX_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 40

SCENE_PATH_RE = re.compile(
    r"^/(?P<channel>[^/]+)/movie/(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?/?$",
    re.I)
PERFORMER_PATH_RE = re.compile(
    r"^/girls/(?P<id>\d+)(?:-(?P<slug>[^/?#]*))?/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bsinx\b(?:\s*\.\s*com)?"
    r"\s*[\)\]\}]*\s*", re.I)
RESOLUTION_RE = re.compile(
    r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
    r"4k|uhd)\b)+\s*$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
DURATION_HOUR_RE = re.compile(r"(?i)(\d+)\s*(?:hours?|hrs?|h)\b")
DURATION_MINUTE_RE = re.compile(r"(?i)(\d+)\s*(?:minutes?|mins?|m)\b")
DURATION_SECOND_RE = re.compile(r"(?i)(\d+)\s*(?:seconds?|secs?|s)\b")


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


def _request_headers(referer: Optional[str] = None) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "*/*;q=0.8"),
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or BASE + "/",
    }


def _curl_bytes(url: str, proxy: Optional[str],
                referer: Optional[str]) -> tuple[bytes, str]:
    headers = _request_headers(referer)
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
        "-w", "\n__META__%{http_code}|%{content_type}",
    ]
    if proxy:
        command += ["--proxy", proxy]
    command.append(url)
    try:
        process = subprocess.run(command, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError("curl is required when a proxy is configured") from exc
    stderr = process.stderr.decode("utf-8", "replace").strip()
    stdout = process.stdout
    if process.returncode != 0:
        detail = stderr or f"exit code {process.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, separator, meta = stdout.rpartition(b"\n__META__")
    if not separator:
        body, meta = stdout, b"0|"
    meta_text = meta.decode("latin-1", "replace").strip()
    status_text, _, content_type = meta_text.partition("|")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body, content_type.strip()


def _urllib_bytes(url: str, proxy: Optional[str],
                  referer: Optional[str]) -> tuple[bytes, str]:
    request = urllib.request.Request(
        url, headers=_request_headers(referer))
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            content_type = response.headers.get_content_type() or ""
            return response.read(), content_type
    except urllib.error.HTTPError as exc:
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set SINX_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def _fetch_bytes(url: str, proxy: Optional[str] = None,
                 referer: Optional[str] = None) -> tuple[bytes, str]:
    active_proxy = _proxy() if proxy is None else proxy
    if active_proxy and _bypass_proxy(url):
        active_proxy = None
    if shutil.which("curl"):
        return _curl_bytes(url, active_proxy, referer)
    return _urllib_bytes(url, active_proxy, referer)


def http_text(url: str, proxy: Optional[str] = None,
              referer: Optional[str] = None) -> str:
    """Fetch a page, preferring curl so redirects and SOCKS proxies work."""
    body, content_type = _fetch_bytes(url, proxy=proxy, referer=referer)
    charset = "utf-8"
    match = re.search(r"charset=([^;\s]+)", content_type or "", re.I)
    if match:
        charset = match.group(1).strip().strip('"')
    try:
        return body.decode(charset, "replace")
    except LookupError:
        return body.decode("utf-8", "replace")


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: int = TIMEOUT) -> tuple[bytes, str]:
    referer = (headers or {}).get("Referer") or BASE + "/"
    proxy = _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    if shutil.which("curl"):
        command = [
            "curl", "-sSL", "--compressed", "--max-time", str(timeout),
            "-A", (headers or {}).get("User-Agent") or USER_AGENT,
            "-H", f"Referer: {referer}",
            "-H", f"Accept: {(headers or {}).get('Accept') or '*/*'}",
            "-w", "\n__META__%{http_code}|%{content_type}",
        ]
        if proxy:
            command += ["--proxy", proxy]
        command.append(url)
        process = subprocess.run(command, capture_output=True)
        if process.returncode != 0:
            raise ScraperError(
                "Image request failed for %s: %s" % (
                    url, process.stderr.decode("utf-8", "replace").strip()))
        body, separator, meta = process.stdout.rpartition(b"\n__META__")
        if not separator:
            body, meta = process.stdout, b"0|"
        status_text, _, content_type = meta.decode(
            "latin-1", "replace").strip().partition("|")
        try:
            status = int(status_text or 0)
        except ValueError:
            status = 0
        if status < 200 or status >= 300:
            raise ScraperError(f"HTTP {status} for image {url}", status=status)
        return body, content_type.strip()
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Referer": referer,
                      "Accept": "image/*,*/*;q=0.8"})
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.read(), response.headers.get_content_type() or ""
    except (urllib.error.URLError, OSError) as exc:
        raise ScraperError(f"Image request failed for {url}: {exc}") from exc


def _image_data_url(url: Any, page_url: str,
                    cache: Optional[Dict[str, Optional[str]]] = None
                    ) -> Optional[str]:
    return _get_image_data_url(
        url, client=_image_client, timeout=TIMEOUT,
        referer=page_url, cache=cache)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(_html.unescape(str(value)).split()).strip()


def _document(markup: str):
    if not markup or not markup.strip():
        raise ScraperError("Empty page")
    try:
        return lxml_html.fromstring(markup)
    except (ValueError, TypeError) as exc:
        raise ScraperError(f"Could not parse HTML: {exc}") from exc


def _absolute(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = _clean(value)
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _drop_empty(value: Dict[str, Any]) -> Dict[str, Any]:
    return {key: item for key, item in value.items()
            if item not in (None, "", [], {})}


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").casefold()
    return host in SITE_HOSTS or host.endswith(".sinx.com")


def scene_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if text.startswith("/") and not text.startswith("//"):
        text = urllib.parse.urljoin(BASE + "/", text)
    elif text.startswith("//"):
        text = "https:" + text
    elif "://" not in text:
        text = "https://" + text
    parts = urllib.parse.urlsplit(text)
    if not _host_ok(text):
        raise ScraperError(f"Not a sinx.com scene URL: {value!r}")
    path = parts.path or ""
    match = SCENE_PATH_RE.match(path)
    if not match:
        raise ScraperError(f"Not a sinx.com scene URL: {value!r}")
    channel = match.group("channel")
    scene_id = match.group("id")
    slug = match.group("slug")
    normalized = f"/{channel}/movie/{scene_id}"
    if slug:
        normalized += f"/{slug}"
    return urllib.parse.urlunsplit(("https", "www.sinx.com", normalized,
                                    "", ""))


def is_scene_url(value: Any) -> bool:
    try:
        scene_url_from(value)
        return True
    except ScraperError:
        return False


def performer_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Performer URL is empty")
    if text.startswith("/") and not text.startswith("//"):
        text = urllib.parse.urljoin(BASE + "/", text)
    elif text.startswith("//"):
        text = "https:" + text
    elif "://" not in text:
        text = "https://" + text
    parts = urllib.parse.urlsplit(text)
    if not _host_ok(text):
        raise ScraperError(f"Not a sinx.com performer URL: {value!r}")
    path = parts.path or ""
    match = PERFORMER_PATH_RE.match(path)
    if not match:
        raise ScraperError(f"Not a sinx.com performer URL: {value!r}")
    pid = match.group("id")
    slug = match.group("slug")
    normalized = f"/girls/{pid}"
    if slug is not None and slug != "":
        normalized += f"-{slug}"
    return urllib.parse.urlunsplit(("https", "www.sinx.com", normalized,
                                    "", ""))


def is_performer_url(value: Any) -> bool:
    try:
        performer_url_from(value)
        return True
    except ScraperError:
        return False


def _canonical(doc, fallback: str) -> str:
    values = doc.xpath('//link[@rel="canonical"]/@href')
    if values:
        candidate = _absolute(values[0])
        if candidate:
            return candidate
    return fallback


def clean_title(value: Any) -> str:
    text = EXTENSION_RE.sub("", str(value or "").strip())
    previous = None
    while text != previous:
        previous = text
        text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    previous = None
    while text != previous:
        previous = text
        text = RESOLUTION_RE.sub("", text)
        text = EDGE_SEPARATORS_RE.sub("", text)
    return " ".join(text.split()).strip()


def _normalise_title(value: Any) -> str:
    text = str(value or "").casefold().replace("&", " and ")
    text = "".join(
        char for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char))
    text = re.sub(r"[^\w\s]+", " ", text)
    return " ".join(text.split())


def _parse_date(value: Any) -> Optional[str]:
    text = _clean(value)
    if not text:
        return None
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
                "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    hours = sum(int(item) for item in DURATION_HOUR_RE.findall(text))
    minutes = sum(int(item) for item in DURATION_MINUTE_RE.findall(text))
    seconds = sum(int(item) for item in DURATION_SECOND_RE.findall(text))
    total = hours * 3600 + minutes * 60 + seconds
    if total:
        return total
    match = re.fullmatch(r"(\d+)", text)
    if match:
        return int(match.group(1)) * 60
    return None


def _scene_id(doc, url: str) -> Optional[str]:
    for candidate in (url, _canonical(doc, url)):
        path = urllib.parse.urlsplit(candidate).path or ""
        match = SCENE_PATH_RE.match(path)
        if match:
            return match.group("id")
    return None


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    canonical = _canonical(doc, url)
    if is_scene_url(canonical):
        canonical = scene_url_from(canonical)

    title = ""
    title_nodes = doc.xpath(
        '//h1[contains(concat(" ", normalize-space(@class), " "),'
        ' " title--3 ")] | //div[@id="video-details-page"]//h1')
    for node in title_nodes:
        title = _clean(node.text_content())
        if title:
            break
    if not title:
        meta = doc.xpath('//meta[@property="og:title"]/@content')
        title = _clean(meta[0]) if meta else ""
    if not title:
        raise ScraperError("Scene has no title")

    fields: Dict[str, str] = {}
    for row in doc.xpath(
            '//table[contains(@class,"video-page--table")]//tr'):
        cells = row.xpath("./td")
        if len(cells) >= 2:
            key = _clean(cells[0].text_content()).casefold()
            fields[key] = _clean(cells[1].text_content())

    description_parts: List[str] = []
    for node in doc.xpath(
            '//div[contains(@class,"accordion__content")][1]//p'):
        text = _clean(node.text_content())
        if text:
            description_parts.append(text)
    details = "\n\n".join(description_parts) or None

    date_value = fields.get("date added")
    if not date_value:
        date_nodes = doc.xpath(
            '//ul[contains(@class,"video_info-list")]/li[1]')
        if date_nodes:
            date_value = _clean(date_nodes[0].text_content())
    date = _parse_date(date_value)

    duration = _parse_duration(fields.get("runtime"))
    if duration is None:
        for node in doc.xpath(
                '//div[contains(@class,"read-more-block")]//strong'
                ' | //div[contains(@class,"video-main--info")]//div['
                'contains(normalize-space(.),"Full video:")]'):
            duration = _parse_duration(node.text_content())
            if duration is not None:
                break

    image = None
    poster_nodes = doc.xpath(
        '//div[contains(@class,"show---link")]//img/@src'
        ' | //div[contains(@class,"video_item--player")]//img/@src')
    for raw in poster_nodes:
        image = _absolute(raw, canonical)
        if image:
            break

    studio: Optional[Dict[str, Any]] = None
    channel_links = doc.xpath(
        '//ul[contains(@class,"video_info-list")]//a[@href]'
        ' | //a[contains(@class,"header--title") and @href]')
    for link in channel_links:
        href = _clean(link.get("href"))
        if not href or "/login" in href or "/movie/" in href:
            continue
        name = _clean(link.text_content())
        if not name:
            continue
        studio_url = _absolute(href, canonical)
        if studio_url:
            studio = {"name": name, "url": studio_url}
            break
    if studio is None:
        path = urllib.parse.urlsplit(canonical).path or ""
        match = SCENE_PATH_RE.match(path)
        if match:
            channel = urllib.parse.unquote(match.group("channel"))
            studio = {
                "name": channel.replace("-", " "),
                "url": f"{BASE}/{match.group('channel')}",
            }

    performers: List[Dict[str, Any]] = []
    seen_performers = set()
    for figure in doc.xpath(
            '//figure[contains(@class,"girls-item")]'):
        href_values = figure.xpath(
            './/a[contains(@class,"girls-item--link") and @href]/@href'
            ' | .//a[contains(@href,"/girls/") and @href]/@href')
        name_values = figure.xpath(
            './/div[contains(@class,"girls-item--content")]//*['
            'self::h4 or self::h3 or self::span]/text()'
            ' | .//figcaption//*[self::h4 or self::h3]/text()')
        name = ""
        for raw_name in name_values:
            name = _clean(raw_name)
            if name:
                break
        if not name:
            img_alts = figure.xpath(".//img/@alt")
            for alt in img_alts:
                alt_text = _clean(alt)
                alt_text = re.sub(r"(?i)^top\s+performer\s*:\s*", "",
                                  alt_text)
                if alt_text:
                    name = alt_text
                    break
        if not href_values or not name:
            continue
        try:
            performer_url = performer_url_from(href_values[0])
        except ScraperError:
            continue
        key = (name.casefold(), performer_url)
        if key in seen_performers:
            continue
        seen_performers.add(key)
        performers.append({"name": name, "url": performer_url})

    tag_names: List[str] = []
    for anchor in doc.xpath(
            '//div[contains(@class,"video-page--tag")]//a['
            'contains(@href,"/tag/")]'):
        text = _clean(anchor.text_content()).lstrip("#").strip()
        if text:
            tag_names.append(text)
    tags = _normalise_tag_list(tag_names)

    fragment = {
        "title": title,
        "code": _scene_id(doc, canonical),
        "url": canonical,
        "date": date,
        "duration": duration,
        "details": details,
        "image": image,
        "studio": studio,
        "performers": performers,
        "tags": tags,
    }
    return _drop_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    fragment = parse_scene(
        http_text(url, referer=BASE + "/"), url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], url)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


# ---------------------------------------------------------------------------
# Scene search
# ---------------------------------------------------------------------------


def parse_scene_list(
        markup: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not markup or not markup.strip():
        return []
    try:
        doc = lxml_html.fromstring(markup)
    except (ValueError, TypeError):
        return []
    scenes: List[Dict[str, Any]] = []
    seen = set()
    card_xpath = (
        '//figure[contains(concat(" ", normalize-space(@class), " "),'
        ' " video_item ")]')
    for card in doc.xpath(card_xpath):
        href = ""
        for raw in card.xpath(
                './/a[contains(@class,"let__up-link") and @href]/@href'
                ' | .//a[contains(@class,"link") and @title and @href]/@href'):
            candidate = _absolute(raw) or ""
            if is_scene_url(candidate):
                href = scene_url_from(candidate)
                break
        if not href or href in seen:
            continue
        title = ""
        for raw in card.xpath(
                './/a[contains(@class,"link") and @title]/@title'
                ' | .//h3//text()'):
            title = clean_title(raw)
            if title:
                break
        if not title:
            continue
        seen.add(href)

        image = None
        for raw in card.xpath(
                './/img[contains(@class,"thumb-slide")]/@data-title-image'
                ' | .//img[contains(@class,"thumb-slide")]/@src'
                ' | .//picture//img/@src'):
            image = _absolute(raw)
            if image:
                break

        studio = None
        for link in card.xpath(
                './/div[contains(@class,"video_item--channel-link")]'
                '//a[@href]'):
            name = _clean(link.text_content())
            url_value = _absolute(link.get("href"))
            if name and url_value:
                studio = {"name": name, "url": url_value}
                break

        match = SCENE_PATH_RE.match(
            urllib.parse.urlsplit(href).path or "")
        scene = {
            "title": title,
            "code": match.group("id") if match else None,
            "url": href,
            "image": image,
            "studio": studio,
        }
        scenes.append(_drop_empty(scene))
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_url(query: str, orientation: int = 0) -> str:
    params = {
        "sexualOrientation": str(orientation),
        "searchWord": query.strip(),
    }
    return f"{BASE}/videos/all?{urllib.parse.urlencode(params)}"


def _search_once(query: str, limit: Optional[int] = None
                 ) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    errors: List[ScraperError] = []
    succeeded = False
    for orientation in (0, 1, 2):
        try:
            body = http_text(
                search_url(query, orientation), referer=BASE + "/")
        except ScraperError as exc:
            errors.append(exc)
            continue
        succeeded = True
        for scene in parse_scene_list(body):
            url = str(scene.get("url") or "")
            if not url or url in seen:
                continue
            seen.add(url)
            scenes.append(scene)
            if limit and len(scenes) >= limit:
                return scenes
    if not succeeded and errors:
        raise errors[0]
    return scenes[:limit] if limit else scenes


def _query_variants(title: str) -> List[str]:
    cleaned = clean_title(title)
    if not cleaned:
        return []
    variants = [cleaned]
    simplified = " ".join(re.sub(r"[^\w\s-]", " ", cleaned).split())
    if simplified and simplified.casefold() not in {
            item.casefold() for item in variants}:
        variants.append(simplified)
    words = re.findall(r"[\w'-]+", cleaned)
    for count in (6, 4):
        if len(words) > count:
            tail = " ".join(words[-count:])
            if tail.casefold() not in {item.casefold() for item in variants}:
                variants.append(tail)
    return variants


def search_scenes(
        title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    cleaned = clean_title(title) or " ".join(title.split())
    scenes = _search_once(cleaned)
    if not scenes:
        simplified = " ".join(re.sub(r"[^\w\s-]", " ", cleaned).split())
        if simplified and simplified != cleaned:
            scenes = _search_once(simplified)
    return scenes[:limit] if limit else scenes


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(
        list(scenes), clean_title(title) or title,
        normalise=_normalise_title, keys=("title",))


def scene_for_title(
        title: str, limit: int = 50) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    tried = set()
    for variant in _query_variants(cleaned):
        key = variant.casefold()
        if key in tried:
            continue
        tried.add(key)
        try:
            results = search_scenes(variant, limit=limit)
        except ScraperError:
            continue
        best = pick_best_scene(results, cleaned)
        if not best:
            continue
        try:
            return fetch_scene(str(best.get("url") or ""))
        except ScraperError:
            return best
    return None


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def parse_performer_list(
        markup: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not markup or not markup.strip():
        return []
    try:
        doc = lxml_html.fromstring(markup)
    except (ValueError, TypeError):
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in doc.xpath(
            '//a[@href and contains(@href,"/girls/")]'):
        raw_href = _clean(anchor.get("href"))
        try:
            url = performer_url_from(raw_href)
        except ScraperError:
            continue
        name = " ".join(
            text.strip() for text in anchor.xpath("./text()")
            if text and text.strip())
        name = _clean(name)
        if not name:
            continue
        key = (name.casefold(), url)
        if key in seen:
            continue
        seen.add(key)
        image = None
        for raw in anchor.xpath(".//img/@src"):
            image = _absolute(raw)
            if image:
                break
        item: Dict[str, Any] = {"name": name, "url": url}
        if image:
            item["image"] = image
        results.append(item)
        if limit and len(results) >= limit:
            break
    return results


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    canonical = _canonical(doc, url)
    if is_performer_url(canonical):
        canonical = performer_url_from(canonical)
    name = ""
    for node in doc.xpath(
            '//figure[contains(@class,"performer-info")]//h1'
            ' | //div[contains(@class,"channel-info")]//h1'
            ' | //h1'):
        name = _clean(node.text_content())
        if name:
            break
    if not name:
        raise ScraperError("Performer has no name")
    image = None
    for raw in doc.xpath(
            '//figure[contains(@class,"performer-info")]//img/@src'
            ' | //div[contains(@class,"channel-info--img")]//img/@src'):
        image = _absolute(raw, canonical)
        if image:
            break
    return _drop_empty({
        "name": name,
        "url": canonical,
        "image": image,
    })


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    fragment = parse_performer(
        http_text(url, referer=BASE + "/"), url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], url)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def _performer_letter(query: str) -> str:
    text = _normalise_title(query)
    if not text:
        return "#"
    first = text[0]
    if "a" <= first <= "z":
        return first.upper()
    if first.isdigit():
        return "#"
    letter = query.strip()[:1].upper()
    if "A" <= letter <= "Z":
        return letter
    return "#"


def _performer_directory(query: str) -> List[Dict[str, Any]]:
    letter = _performer_letter(query)
    url = f"{BASE}/performer/{urllib.parse.quote(letter, safe='')}"
    try:
        markup = http_text(url, referer=BASE + "/")
    except ScraperError as exc:
        if exc.status != 404:
            raise
        markup = http_text(BASE + "/performer", referer=BASE + "/")
    return parse_performer_list(markup)


def search_performers(query: str, limit: int = 20
                      ) -> List[Dict[str, Any]]:
    cleaned = _clean(query)
    if not cleaned:
        return []
    wanted = _normalise_title(cleaned)
    wanted_tokens = set(wanted.split())
    try:
        items = _performer_directory(cleaned)
    except ScraperError:
        return []
    scored = []
    for index, item in enumerate(items):
        candidate = _normalise_title(item.get("name"))
        if not candidate:
            continue
        candidate_tokens = set(candidate.split())
        if candidate == wanted:
            score = 4.0
        elif candidate.startswith(wanted) or wanted in candidate:
            score = 3.0
        elif candidate in wanted:
            score = 2.0
        elif wanted_tokens and wanted_tokens.issubset(candidate_tokens):
            score = 1.0
        else:
            continue
        scored.append((-score, index, item))
    scored.sort(key=lambda row: (row[0], row[1]))
    results = []
    for _score, _index, item in scored[:limit]:
        results.append({
            "name": item.get("name"),
            "url": item.get("url"),
        })
    return results


def performer_for_name(name: str, limit: int = 20
                       ) -> Optional[Dict[str, Any]]:
    cleaned = _clean(name)
    if not cleaned:
        return None
    results = search_performers(cleaned, limit=limit)
    best = _pick_best_title(
        results, clean_title(cleaned) or cleaned,
        normalise=_normalise_title, keys=("name",))
    if not best:
        return None
    url = str(best.get("url") or "")
    if url:
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Stash wiring
# ---------------------------------------------------------------------------


def _fragment_urls(payload: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    for key in ("urls", "url"):
        raw = payload.get(key)
        if isinstance(raw, str) and raw:
            urls.append(raw)
        elif isinstance(raw, list):
            urls.extend(str(item) for item in raw if item)
    cleaned: List[str] = []
    for item in urls:
        text = _clean(item)
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if not is_scene_url(url):
            continue
        try:
            return fetch_scene(url)
        except ScraperError:
            continue
    title = _clean(payload.get("title"))
    if not title:
        name = _clean(payload.get("name"))
        if name:
            title = name
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            raw_path = os.path.basename(str(files[0].get("path") or ""))
            title = EXTENSION_RE.sub("", raw_path)
            title = re.sub(r"[._]+", " ", title)
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if not is_performer_url(url):
            continue
        try:
            return fetch_performer(url)
        except ScraperError:
            continue
    name = _clean(payload.get("name") or payload.get("title"))
    if not name:
        return {}
    return performer_for_name(name) or {}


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


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_scenes(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best_scene(results, query)
    for row in results:
        row["best_match"] = row is best
    print(json.dumps(results, indent=2, ensure_ascii=False))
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
        description="Scrape Sinx metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (overrides SINX_PROXY and standard variables)")
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper")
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
    performers = sub.add_parser(
        "performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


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

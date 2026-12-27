#!/usr/bin/env python3
"""Scrape scene, gallery and performer metadata from hegre.com.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``gallery``, ``model``, ``models``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads one
  JSON fragment from stdin and writes one JSON fragment (or array of fragments)
  to stdout.

Hegre renders pages in a locale guessed from the requester's IP, so every page
request explicitly carries ``?locale=en``.  Pages expose OpenGraph metadata,
a small amount of profile/detail markup and an image gallery/film catalogue.

Final scene, gallery and performer results embed their thumbnail image as a
``data:`` URI using the shared ``xscrape_common.images`` helper, fetched through
the same browser-impersonating session as the page.  Search actions return
lightweight cards without embedded images.

Proxy support follows the environment Stash runs in: ``HEGRE_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  ``socks5://`` is normalised to
``socks5h://`` for remote DNS.  Full films are members-only; this package is a
metadata scraper with no yt-dlp extractor.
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
from typing import Any, Dict, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.stash import coerce_stash_field as _coerce_stash_field
from xscrape_common.index import run_index_cli
from xscrape_common.images import get_image_data_url
from xscrape_common.titles import normalise_title as _normalise_title
from xscrape_common.titles import pick_best as _pick_best_title

try:  # pragma: no cover - exercised implicitly when the host has curl_cffi
    from curl_cffi import requests as _curl_requests
except Exception:  # pragma: no cover - optional dependency
    _curl_requests = None

try:
    from lxml import etree as _etree
    from lxml import html as _lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import etree as _etree
    from lxml import html as _lxml_html

BASE = "https://www.hegre.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "HEGRE_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
IMAGE_MAX_BYTES = 2 * 1024 * 1024
SEARCH_LIMIT = 30

SCENE_PATH_RE = re.compile(
    r"^/(?:movies|films|massage|sexed)/[^/?#]+/?$", re.I)
GALLERY_PATH_RE = re.compile(
    r"^/(?:photos|galleries)/[^/?#]+/?$", re.I)
PERFORMER_PATH_RE = re.compile(r"^/models/[^/?#]+/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?hegre(?:\s*[.\-]?\s*com)?"
    r"\s*[\)\]\}]*\s*")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:/]+|[\s\-\u2013\u2014_|:/]+$")
MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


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


def _normalize_proxy(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.casefold() in ("direct", "none", "off"):
        return None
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
            return _normalize_proxy(value)
    return None


def _headers(referer: Optional[str] = None) -> Dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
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


def _curl_text(url: str, proxy: Optional[str],
               headers: Dict[str, str]) -> str:
    if not shutil.which("curl"):
        raise ScraperError("curl is not installed")
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "-A", headers.get("User-Agent", USER_AGENT),
        "-w", "\n__HTTP_STATUS__%{http_code}",
    ]
    if proxy:
        command.extend(["--proxy", proxy])
    else:
        command.extend(["--noproxy", "*"])
    for key, value in headers.items():
        if key.casefold() in ("user-agent", "accept-encoding", "host"):
            continue
        command.extend(["-H", f"{key}: {value}"])
    command.append(url)
    try:
        proc = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError("curl is not installed") from exc
    if proc.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: {proc.stderr.strip()}")
    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int((status_text or "").strip())
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, headers: Dict[str, str],
                 proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=headers)
    proxies = {"http": proxy, "https": proxy} if proxy else {}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}") from exc
    return body.decode(charset, "replace")


def http_text(url: str, proxy: Optional[str] = None,
              referer: Optional[str] = None) -> str:
    """GET *url* with the configured proxy and browser impersonation."""
    proxy = proxy or _proxy()
    headers = _headers(referer or url)
    session = _session(proxy)
    last_error: Optional[Exception] = None
    if session is not None:
        try:
            response = session.get(url, headers=headers, timeout=TIMEOUT)
            if 200 <= response.status_code < 300:
                return response.text
            last_error = ScraperError(
                f"HTTP {response.status_code} for {url}",
                status=response.status_code)
        except Exception as exc:
            last_error = ScraperError(f"Request failed for {url}: {exc}")
    if proxy:
        try:
            return _curl_text(url, proxy, headers)
        except ScraperError as exc:
            last_error = exc
    try:
        return _urllib_text(url, headers, proxy)
    except ScraperError as exc:
        raise last_error or exc


def _curl_image_client(proxy: Optional[str], timeout: float):
    def fetch(url: str, headers: Optional[Dict[str, str]] = None,
              timeout: float = timeout):
        if not shutil.which("curl"):
            return b"", ""
        command = [
            "curl", "-sSL", "--compressed", "--max-time", str(timeout),
            "-A", (headers or {}).get("User-Agent", USER_AGENT),
            "-w", "\n__XSCRAPE_IMAGE_META__%{http_code}\n%{content_type}",
        ]
        if proxy:
            command.extend(["--proxy", proxy])
        else:
            command.extend(["--noproxy", "*"])
        for key, value in (headers or {}).items():
            if key.casefold() in ("user-agent", "accept-encoding", "host"):
                continue
            command.extend(["-H", f"{key}: {value}"])
        command.append(url)
        proc = subprocess.run(command, capture_output=True)
        if proc.returncode != 0:
            return b"", ""
        body, marker, meta = proc.stdout.rpartition(
            b"\n__XSCRAPE_IMAGE_META__")
        if not marker:
            return b"", ""
        status_text, _, content_type = meta.decode(
            "latin-1", "replace").partition("\n")
        try:
            status = int(status_text.strip())
        except ValueError:
            status = 0
        if status < 200 or status >= 300:
            return b"", ""
        return body, content_type.strip()
    return fetch


def _urllib_image_client(proxy: Optional[str], timeout: float):
    def fetch(url: str, headers: Optional[Dict[str, str]] = None,
              timeout: float = timeout):
        request = urllib.request.Request(url, headers=headers or {})
        proxies = {"http": proxy, "https": proxy} if proxy else {}
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler(proxies))
        try:
            with opener.open(request, timeout=timeout) as response:
                return response.read(), response.headers.get("Content-Type", "")
        except Exception:
            return b"", ""
    return fetch


def _image_data_url(url: Optional[str], page_url: str,
                    cache: Optional[Dict[str, Optional[str]]]) -> Optional[str]:
    if not url:
        return None
    proxy = _proxy()
    headers = _headers(referer=page_url)
    headers["Accept"] = "image/avif,image/webp,image/*,*/*;q=0.8"
    kwargs = {
        "timeout": TIMEOUT,
        "max_bytes": IMAGE_MAX_BYTES,
        "headers": headers,
        "referer": page_url,
        "base_url": page_url,
        "cache": cache,
    }
    session = _session(proxy)
    if session is not None:
        return get_image_data_url(url, session=session, **kwargs)
    client = (_curl_image_client(proxy, TIMEOUT) if shutil.which("curl")
              else _urllib_image_client(proxy, TIMEOUT))
    return get_image_data_url(url, client=client, **kwargs)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = _html.unescape(str(value or ""))
    return " ".join(text.split())


def _block_text(node: Any) -> str:
    if node is None:
        return ""
    markup = _etree.tostring(node, encoding="unicode", method="html")
    markup = re.sub(
        r"(?i)<br\s*/?>|</(?:p|div|li|h[1-6])\s*>", "\n", markup)
    text = re.sub(r"<[^>]+>", " ", markup)
    text = _html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line)


def _document(html_text: str):
    try:
        return _lxml_html.fromstring(html_text or "<html></html>")
    except Exception as exc:
        raise ScraperError(f"Could not parse page: {exc}") from exc


def _meta(doc: Any, name: str) -> str:
    for xpath in (
            f'//meta[@property="{name}"]/@content',
            f'//meta[@name="{name}"]/@content'):
        values = doc.xpath(xpath)
        if values:
            return _clean_text(values[0])
    return ""


def _canonical(doc: Any, fallback: str) -> str:
    for xpath in (
            '//link[@rel="alternate"][@hreflang="x-default"]/@href',
            '//link[@rel="canonical"]/@href'):
        values = doc.xpath(xpath)
        if values and _clean_text(values[0]):
            return urllib.parse.urljoin(fallback, _clean_text(values[0]))
    og_url = _meta(doc, "og:url")
    if og_url:
        return urllib.parse.urljoin(fallback, og_url)
    return fallback


def _locale_url(url: str) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    if text.startswith("//"):
        text = "https:" + text
    parts = urllib.parse.urlsplit(text)
    path = parts.path or "/"
    query = urllib.parse.urlencode({"locale": "en"})
    return urllib.parse.urlunsplit((parts.scheme or "https", parts.netloc, path, query, ""))


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(str(url or "")).hostname or "").casefold()
    return host in ("hegre.com", "www.hegre.com")


def is_scene_url(url: str) -> bool:
    if not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(str(url or "")).path or ""
    return bool(SCENE_PATH_RE.match(path))


def is_gallery_url(url: str) -> bool:
    if not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(str(url or "")).path or ""
    return bool(GALLERY_PATH_RE.match(path))


def is_performer_url(url: str) -> bool:
    if not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(str(url or "")).path or ""
    return bool(PERFORMER_PATH_RE.match(path))


def _thumbnail_url(url: str) -> str:
    """Prefer a 640px board/poster thumbnail over a full-size original."""
    text = str(url or "").strip()
    if not text:
        return ""
    return re.sub(
        r"-(board|poster)-image-\d+x(?=\.)", r"-\1-image-640x", text)


def clean_title(value: Any) -> str:
    """Strip downloader noise and site branding from a title."""
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-\u2013\u2014|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _parse_clock(value: Any) -> Optional[int]:
    text = _clean_text(value)
    match = re.search(r"(\d{1,2}:\d{2}(?::\d{2})?)", text)
    if not match:
        return None
    parts = [int(part) for part in match.group(1).split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1] or None
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2] or None
    return None


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if iso:
        return f"{iso.group(1)}-{iso.group(2)}-{iso.group(3)}"
    match = re.search(
        r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b",
        text)
    if match:
        month = MONTHS.get(match.group(1)[:3].casefold())
        if month:
            return f"{match.group(3)}-{month:02d}-{int(match.group(2)):02d}"
    match = re.search(r"\b([A-Za-z]{3,9})\.?,?\s+(\d{4})\b", text)
    if match:
        month = MONTHS.get(match.group(1)[:3].casefold())
        if month:
            return f"{match.group(2)}-{month:02d}-01"
    return None


def _drop_empty(value: Dict[str, Any]) -> Dict[str, Any]:
    return {key: item for key, item in value.items()
            if item not in (None, "", [], {})}


def _parse_performers(doc: Any, canonical: str) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()
    for link in doc.xpath(
            '//div[contains(@class,"record-models")]//a[contains(@class,"record-model")]'):
        name = _clean_text(link.get("title"))
        if not name:
            alt = link.xpath(".//img/@alt")
            name = _clean_text(alt[0] if alt else "")
        href = _clean_text(link.get("href"))
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        row = {"name": name}
        if href:
            row["url"] = urllib.parse.urljoin(canonical, href)
        performers.append(row)
    return performers


def _parse_tags(doc: Any) -> List[Dict[str, str]]:
    names = [
        _clean_text(value)
        for value in doc.xpath(
            '//div[contains(@class,"approved-tags")]//a[contains(@class,"tag")]//text()')
    ]
    return _normalise_tag_list([name for name in names if name])


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Parse a Hegre film/massage/sexed page into a scene fragment."""
    doc = _document(html_text)
    canonical = _canonical(doc, _locale_url(url))
    title = _meta(doc, "og:title")
    if not title:
        values = doc.xpath(
            '//h1[contains(@class,"translated-text")]//text()')
        title = _clean_text(" ".join(values))
    if not title:
        raise ScraperError("Scene has no title")

    details_parts = []
    for xpath in (
            '//div[contains(@class,"film-subtitle")]',
            '//div[contains(@class,"massage-copy")]'):
        for node in doc.xpath(xpath):
            text = _block_text(node)
            if text:
                details_parts.append(text)
    details = "\n\n".join(part for part in details_parts if part)

    duration = None
    for value in doc.xpath(
            '//ul[contains(@class,"format-details")]//li'
            '[span[contains(normalize-space(.),"Runtime")]]/strong//text()'):
        duration = _parse_clock(value)
        if duration:
            break

    image = _meta(doc, "og:image")
    if not image:
        values = doc.xpath(
            '//div[contains(@class,"board_image")]//img/@src'
            '|//div[contains(@class,"poster_image")]//img/@src')
        image = _clean_text(values[0]) if values else ""
    image = _thumbnail_url(urllib.parse.urljoin(canonical, image)) if image else ""

    fragment = {
        "title": title,
        "url": canonical,
        "details": details,
        "duration": duration,
        "image": image,
        "studio": {"name": "Hegre"},
        "performers": _parse_performers(doc, canonical),
        "tags": _parse_tags(doc),
    }
    return _drop_empty(fragment)


def fetch_scene(value: Any, *,
                cache: Optional[Dict[str, Optional[str]]] = None) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(url):
        raise ScraperError(f"Not a Hegre scene URL: {value!r}")
    page_url = _locale_url(url)
    fragment = parse_scene(http_text(page_url, referer=BASE + "/"), page_url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], page_url, cache)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def parse_scene_list(html_text: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    """Parse film result cards from a Hegre search page."""
    doc = _document(html_text)
    results: List[Dict[str, Any]] = []
    for item in doc.xpath(
            '//div[@id="search-results-wrapper"]//div[contains(@class,"item")]'):
        link = None
        for candidate in item.xpath(".//a[@href]"):
            href = str(candidate.get("href") or "")
            if re.match(r"^/(?:movies|films|massage|sexed)/", href):
                link = candidate
                break
        if link is None:
            continue
        href = _clean_text(link.get("href"))
        title = _clean_text(link.get("title"))
        if not title:
            values = item.xpath(
                './/div[contains(@class,"details")]//strong//text()')
            title = _clean_text(" ".join(values))
        if not title:
            continue
        image = ""
        values = item.xpath(
            './/div[contains(@class,"img-holder")]//img/@data-src'
            '|.//div[contains(@class,"img-holder")]//img/@src')
        for value in values:
            value = _clean_text(value)
            if value and "blank" not in value and "loader" not in value:
                image = urllib.parse.urljoin(BASE + "/", value)
                break
        details_values = item.xpath(
            './/div[contains(@class,"details")]//span//text()')
        date = None
        duration = None
        for value in details_values:
            text = _clean_text(value)
            if "Minutes" in text and duration is None:
                duration = _parse_clock(text)
            elif date is None:
                date = _parse_date(text)
        row = _drop_empty({
            "title": title,
            "url": urllib.parse.urljoin(BASE + "/", href),
            "date": date,
            "duration": duration,
            "image": image,
        })
        results.append(row)
        if limit and len(results) >= limit:
            break
    return results


def search_scenes(query: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    cleaned = clean_title(query)
    if not cleaned:
        return []
    url = (
        BASE + "/?types=Film&q=" + urllib.parse.quote_plus(cleaned)
        + "&locale=en")
    try:
        html_text = http_text(url, referer=BASE + "/")
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    return parse_scene_list(html_text, limit=limit)[:limit]


def scene_for_title(title: str, limit: int = SEARCH_LIMIT) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    results = search_scenes(cleaned, limit=limit)
    best = _pick_best_title(results, cleaned, normalise=_normalise_title)
    if not best:
        return None
    url = str(best.get("url") or "")
    if url:
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    fallback = dict(best)
    fallback.pop("image", None)
    return fallback


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and is_scene_url(url):
        return fetch_scene(url)
    title = str(payload.get("title") or payload.get("name") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


# ---------------------------------------------------------------------------
# Galleries
# ---------------------------------------------------------------------------


def parse_gallery(html_text: str, url: str) -> Dict[str, Any]:
    """Parse a Hegre photo gallery page into a gallery fragment."""
    doc = _document(html_text)
    canonical = _canonical(doc, _locale_url(url))
    title = _meta(doc, "og:title")
    if not title:
        values = doc.xpath(
            '//h1[contains(@class,"translated-text")]//text()')
        title = _clean_text(" ".join(values))
    if not title:
        raise ScraperError("Gallery has no title")
    fragment = {
        "title": title,
        "url": canonical,
        "studio": {"name": "Hegre"},
        "performers": _parse_performers(doc, canonical),
        "tags": _parse_tags(doc),
    }
    return _drop_empty(fragment)


def fetch_gallery(value: Any) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Gallery URL is empty")
    if not is_gallery_url(url):
        raise ScraperError(f"Not a Hegre gallery URL: {value!r}")
    page_url = _locale_url(url)
    return parse_gallery(http_text(page_url, referer=BASE + "/"), page_url)


def parse_gallery_list(html_text: str,
                       limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    doc = _document(html_text)
    results: List[Dict[str, Any]] = []
    for item in doc.xpath(
            '//div[@id="search-results-wrapper"]//div[contains(@class,"item")]'):
        link = None
        for candidate in item.xpath(".//a[@href]"):
            href = str(candidate.get("href") or "")
            if re.match(r"^/(?:photos|galleries)/", href):
                link = candidate
                break
        if link is None:
            continue
        href = _clean_text(link.get("href"))
        title = _clean_text(link.get("title"))
        if not title:
            values = item.xpath(
                './/div[contains(@class,"details")]//strong//text()')
            title = _clean_text(" ".join(values))
        if not title:
            continue
        results.append({
            "title": title,
            "url": urllib.parse.urljoin(BASE + "/", href),
        })
        if limit and len(results) >= limit:
            break
    return results


def search_galleries(query: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    cleaned = clean_title(query)
    if not cleaned:
        return []
    url = (
        BASE + "/?types=Gallery&q=" + urllib.parse.quote_plus(cleaned)
        + "&locale=en")
    try:
        html_text = http_text(url, referer=BASE + "/")
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    return parse_gallery_list(html_text, limit=limit)[:limit]


def gallery_for_title(title: str, limit: int = SEARCH_LIMIT) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    results = search_galleries(cleaned, limit=limit)
    best = _pick_best_title(results, cleaned, normalise=_normalise_title)
    if not best:
        return None
    url = str(best.get("url") or "")
    if url:
        try:
            return fetch_gallery(url)
        except ScraperError:
            pass
    return best


def _gallery_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and is_gallery_url(url):
        return fetch_gallery(url)
    title = str(payload.get("title") or payload.get("name") or "")
    if not title:
        return {}
    return gallery_for_title(title) or {}


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def _parse_number(value: str, unit: str) -> Optional[int]:
    match = re.search(r"(\d+(?:\.\d+)?)\s*" + unit, value, re.I)
    if match:
        return int(round(float(match.group(1))))
    match = re.search(r"(\d+(?:\.\d+)?)", value)
    if match:
        return int(round(float(match.group(1))))
    return None


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Parse a Hegre model profile into a performer fragment."""
    doc = _document(html_text)
    canonical = _canonical(doc, _locale_url(url))
    name = _meta(doc, "og:title")
    if not name:
        values = doc.xpath(
            '//div[contains(@class,"profile")]//h2//strong//text()')
        name = _clean_text(" ".join(values))
    if not name:
        raise ScraperError("Performer has no name")

    fields: Dict[str, str] = {}
    for row in doc.xpath('//div[contains(@class,"row")]'):
        labels = row.xpath('.//span[contains(@class,"label")]//text()')
        values = row.xpath('.//span[contains(@class,"value")]//text()')
        label = _clean_text(" ".join(labels)).rstrip(":").casefold()
        value = _clean_text(" ".join(values))
        if label and value:
            fields[label] = value

    image = ""
    values = doc.xpath(
        '//div[contains(@class,"profile")]//div[contains(@class,"poster_image")]'
        '//img/@src')
    if values:
        image = _clean_text(values[0])
    if not image:
        image = _meta(doc, "og:image")
    image = _thumbnail_url(urllib.parse.urljoin(canonical, image)) if image else ""

    details = ""
    values = doc.xpath(
        '//div[contains(@class,"description") and '
        'contains(@class,"translated-text")]')
    if values:
        details = _block_text(values[0])

    fragment = {
        "name": name,
        "url": canonical,
        "gender": "Female",
        "birthdate": _parse_date(fields.get("born")),
        "country": fields.get("country"),
        "height": _parse_number(fields.get("height", ""), "cm")
        if fields.get("height") else None,
        "weight": _parse_number(fields.get("weight", ""), "kg")
        if fields.get("weight") else None,
        "image": image,
        "details": details,
        "tags": _parse_tags(doc),
    }
    return _drop_empty(fragment)


def fetch_performer(value: Any, *,
                    cache: Optional[Dict[str, Optional[str]]] = None) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Performer URL is empty")
    if not is_performer_url(url):
        raise ScraperError(f"Not a Hegre performer URL: {value!r}")
    page_url = _locale_url(url)
    fragment = parse_performer(http_text(page_url, referer=BASE + "/"), page_url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], page_url, cache)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def parse_performer_list(html_text: str,
                         limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    """Parse model result cards from a Hegre model search page."""
    doc = _document(html_text)
    results: List[Dict[str, Any]] = []
    for item in doc.xpath(
            '//div[@id="search-results-wrapper"]//div[contains(@class,"item")]'):
        link = None
        for candidate in item.xpath(".//a[@href]"):
            href = str(candidate.get("href") or "")
            if re.match(r"^/models/", href):
                link = candidate
                break
        if link is None:
            continue
        href = _clean_text(link.get("href"))
        name = _clean_text(link.get("title"))
        if not name:
            values = item.xpath(
                './/div[contains(@class,"details")]//strong//text()')
            name = _clean_text(" ".join(values))
        if not name:
            continue
        results.append({
            "name": name,
            "url": urllib.parse.urljoin(BASE + "/", href),
        })
        if limit and len(results) >= limit:
            break
    return results


def search_performers(query: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    cleaned = _clean_text(query)
    if not cleaned:
        return []
    url = (
        BASE + "/?q=" + urllib.parse.quote_plus(cleaned)
        + "&types=Model&locale=en")
    try:
        html_text = http_text(url, referer=BASE + "/")
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    return parse_performer_list(html_text, limit=limit)[:limit]


def performer_for_name(name: str, limit: int = SEARCH_LIMIT) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    results = search_performers(cleaned, limit=limit)
    best = _pick_best_title(results, cleaned, normalise=_normalise_title)
    if not best:
        return None
    url = str(best.get("url") or "")
    if url:
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    return best


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and is_performer_url(url):
        return fetch_performer(url)
    name = str(payload.get("name") or "")
    if not name:
        return {}
    return performer_for_name(name) or {}


# ---------------------------------------------------------------------------
# Stash entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(
            str(payload.get("name") or payload.get("title") or ""), limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "galleryByURL":
        return fetch_gallery(payload.get("url", ""))
    if action == "galleryByFragment":
        return _gallery_from_fragment(payload)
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
    best = _pick_best_title(results, clean_title(args.title),
                            normalise=_normalise_title)
    for row in results:
        row["best_match"] = row is best
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_gallery(args: argparse.Namespace) -> int:
    if is_gallery_url(args.target):
        result = fetch_gallery(args.target)
    else:
        result = gallery_for_title(args.target)
        if not result:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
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
        description="Scrape hegre.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: HEGRE_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "galleryByURL", "galleryByFragment",
            "performerByURL", "performerByName", "performerByFragment",
        ],
        help=("Run as a Stash script scraper: read JSON on stdin, write JSON "
              "on stdout"))
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    gallery = sub.add_parser("gallery", help="Print a gallery fragment")
    gallery.add_argument("target")
    gallery.set_defaults(func=_cmd_gallery)
    model = sub.add_parser("model", help="Print a performer fragment")
    model.add_argument("target")
    model.set_defaults(func=_cmd_model)
    models = sub.add_parser("models", help="Search performers by name")
    models.add_argument("name")
    models.add_argument("--limit", type=int, default=20)
    models.set_defaults(func=_cmd_models)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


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
            result[key] = _coerce_stash_field(key, _stash_result(item))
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
            print(json.dumps(_stash_result(result if result is not None
                             else ([] if search_action else {})), ensure_ascii=False))
            return 0
        if not getattr(args, "func", None):
            parser.print_help()
            return 2
        return args.func(args)
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except (BrokenPipeError, KeyboardInterrupt):
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

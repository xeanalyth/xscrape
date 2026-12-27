#!/usr/bin/env python3
"""Scrape scene and performer metadata from hobby.porn.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads one
  JSON fragment from stdin and writes one JSON fragment (or array of fragments)
  to stdout.

Hobby.porn is a server-rendered amateur tube.  Video pages expose the title,
upload date, duration, thumbnail, description, author/model, categories and
tags through schema.org item properties and OpenGraph metadata.  Model pages
expose a profile image and a short biography with country, ethnicity, height,
weight and hair colour when present.

Final scene and performer results embed their thumbnail image as a ``data:``
URI using the shared ``xscrape_common.images`` helper, fetched through the same
browser-impersonating session as the page.  Search actions return lightweight
cards without embedded images.

Proxy support follows the environment Stash runs in: ``HOBBYPORN_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  ``socks5://`` is normalised to
``socks5h://`` for remote DNS.  The full videos are hosted through partner
players; this package is a metadata scraper with no yt-dlp extractor.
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

BASE = "https://hobby.porn"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "HOBBYPORN_PROXY",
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

SCENE_PATH_RE = re.compile(r"^/video/[^/?#]+/?$", re.I)
PERFORMER_PATH_RE = re.compile(r"^/model/[^/?#]+/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?hobby(?:\s*[.\-]?\s*porn)?"
    r"\s*[\)\]\}]*\s*")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:/]+|[\s\-\u2013\u2014_|:/]+$")
ISO_DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?(?:T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
    re.I)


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


def _itemprop(doc: Any, name: str) -> str:
    values = doc.xpath(f'//meta[@itemprop="{name}"]/@content')
    if values:
        return _clean_text(values[0])
    values = doc.xpath(
        f'//*[@itemprop="{name}"][not(self::meta)]//text()')
    return _clean_text(" ".join(values)) if values else ""


def _canonical(doc: Any, fallback: str) -> str:
    for xpath in (
            '//link[@rel="canonical"]/@href',
            '//meta[@property="og:url"]/@content'):
        values = doc.xpath(xpath)
        if values and _clean_text(values[0]):
            return urllib.parse.urljoin(fallback, _clean_text(values[0]))
    return fallback


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(str(url or "")).hostname or "").casefold()
    return host in ("hobby.porn", "www.hobby.porn")


def is_scene_url(url: str) -> bool:
    if not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(str(url or "")).path or ""
    return bool(SCENE_PATH_RE.match(path))


def is_performer_url(url: str) -> bool:
    if not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(str(url or "")).path or ""
    return bool(PERFORMER_PATH_RE.match(path))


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


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    match = ISO_DURATION_RE.match(text)
    if match and any(match.groups()):
        days, hours, minutes, seconds = match.groups()
        total = (
            int(days or 0) * 86400 + int(hours or 0) * 3600
            + int(minutes or 0) * 60 + float(seconds or 0))
        return int(total) or None
    return _parse_clock(text)


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    match = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text)
    if match:
        month, day, year = (int(part) for part in match.groups())
        return f"{year:04d}-{month:02d}-{day:02d}"
    return None


def _drop_empty(value: Dict[str, Any]) -> Dict[str, Any]:
    return {key: item for key, item in value.items()
            if item not in (None, "", [], {})}


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _clean_text(value).casefold()).strip("-")


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def _parse_author(doc: Any, canonical: str) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()
    for node in doc.xpath('//span[@itemprop="author"]'):
        values = node.xpath('.//meta[@itemprop="name"]/@content')
        name = _clean_text(values[0]) if values else ""
        if not name:
            name = _clean_text(node.text_content())
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        row = {"name": name}
        href_values = node.xpath('.//a[@href]/@href')
        if href_values:
            row["url"] = urllib.parse.urljoin(canonical, _clean_text(href_values[0]))
        performers.append(row)
    return performers


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Parse a HobbyPorn video page into a Stash scene fragment."""
    doc = _document(html_text)
    canonical = _canonical(doc, url)
    title = ""
    values = doc.xpath('//h1[@itemprop="name"]//text()')
    if values:
        title = _clean_text(" ".join(values))
    if not title:
        title = _meta(doc, "og:title")
    if not title:
        values = doc.xpath(
            '//div[contains(@class,"title-block")]//h1//text()')
        title = _clean_text(" ".join(values))
    if not title:
        raise ScraperError("Scene has no title")

    performers = _parse_author(doc, canonical)
    studio = None
    if performers:
        studio = {"name": performers[0]["name"]}

    date = _parse_date(_itemprop(doc, "uploadDate"))
    if not date:
        for value in doc.xpath(
                '//div[contains(@class,"video-data")]//span'
                '[strong[contains(normalize-space(.),"Published")]]//text()'):
            date = _parse_date(value)
            if date:
                break

    duration = _parse_duration(_itemprop(doc, "duration"))
    if not duration:
        for value in doc.xpath(
                '//div[contains(@class,"video-data")]//span'
                '[strong[contains(normalize-space(.),"Duration")]]//text()'):
            duration = _parse_clock(value)
            if duration:
                break

    image = _itemprop(doc, "thumbnailUrl") or _meta(doc, "og:image")
    image = urllib.parse.urljoin(canonical, image) if image else ""

    details = ""
    nodes = doc.xpath('//div[@itemprop="description"]')
    if nodes:
        details = _block_text(nodes[0])

    tags = _normalise_tag_list([
        _clean_text(value)
        for value in doc.xpath(
            '//div[contains(@class,"video-tags")]'
            '//a[@itemprop="genre"]//text()')
    ])

    urls: List[str] = []
    if canonical:
        urls.append(canonical)
    for src in doc.xpath(
            '//iframe[contains(@src,"pornhub.com")]/@src'):
        src = _clean_text(src)
        if "pornhub.com/embed/" in src:
            src = re.sub(
                r"^https?://(?:www\.)?pornhub\.com/embed/",
                "https://www.pornhub.com/view_video.php?viewkey=",
                src)
        if src and src not in urls:
            urls.append(src)

    fragment = {
        "title": title,
        "urls": urls,
        "date": date,
        "duration": duration,
        "image": image,
        "details": details,
        "studio": studio,
        "performers": performers,
        "tags": tags,
    }
    return _drop_empty(fragment)


def fetch_scene(value: Any, *,
                cache: Optional[Dict[str, Optional[str]]] = None) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(url):
        raise ScraperError(f"Not a HobbyPorn scene URL: {value!r}")
    fragment = parse_scene(http_text(url, referer=BASE + "/"), url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], url, cache)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def parse_scene_list(html_text: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    """Parse video result cards from a HobbyPorn listing or search page."""
    doc = _document(html_text)
    results: List[Dict[str, Any]] = []
    seen = set()
    for item in doc.xpath(
            '//div[contains(@class,"item") and contains(@class,"item-video")]'):
        link = None
        for candidate in item.xpath(".//a[@href]"):
            href = str(candidate.get("href") or "")
            if re.search(r"/video/[^/?#]+/?$", href):
                link = candidate
                break
        if link is None:
            continue
        href = _clean_text(link.get("href"))
        url = urllib.parse.urljoin(BASE + "/", href)
        if url in seen:
            continue
        title_values = item.xpath(
            './/div[contains(@class,"item-title")]//text()')
        title = _clean_text(" ".join(title_values))
        if not title:
            title = _clean_text(link.get("title"))
        if not title:
            continue
        image = ""
        values = item.xpath(
            './/div[contains(@class,"img-holder")]//img/@src'
            '|.//div[contains(@class,"img-holder")]//img/@data-src')
        for value in values:
            value = _clean_text(value)
            if not value or value.startswith("data:"):
                continue
            if "loader" in value or "blank" in value:
                continue
            image = urllib.parse.urljoin(BASE + "/", value)
            break
        seen.add(url)
        results.append(_drop_empty({
            "title": title,
            "url": url,
            "image": image,
        }))
        if limit and len(results) >= limit:
            break
    return results


def _search_url(query: str) -> str:
    slug = _slugify(query)
    return BASE + "/search/" + urllib.parse.quote(slug, safe="-") + "/"


def search_scenes(query: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    cleaned = clean_title(query)
    if not cleaned:
        return []
    try:
        html_text = http_text(_search_url(cleaned), referer=BASE + "/")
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
# Performers
# ---------------------------------------------------------------------------


def _parse_model_fields(text: str) -> Dict[str, Any]:
    fields: Dict[str, Any] = {}
    country = re.search(r"originally from ([^.]+)", text, re.I)
    if not country:
        country = re.search(r"\bfrom ([A-Z][^.]+?)(?:\.|,)", text)
    if country:
        fields["country"] = _clean_text(country.group(1))
    ethnicity = re.search(
        r"ethnicity is ([A-Za-z-]+(?: [A-Za-z-]+)?)"
        r"(?=\s+and\b|\s+but\b|,|\.|;|$)", text, re.I)
    if ethnicity:
        fields["ethnicity"] = _clean_text(ethnicity.group(1)).title()
    height = re.search(r"\((\d+(?:\.\d+)?)\s*cm\)", text, re.I)
    if not height:
        height = re.search(r"height is [^.]*?(\d+(?:\.\d+)?)\s*cm", text, re.I)
    if height:
        fields["height"] = int(round(float(height.group(1))))
    weight = re.search(r"\((\d+(?:\.\d+)?)\s*kg\)", text, re.I)
    if not weight:
        weight = re.search(r"weight is [^.]*?(\d+(?:\.\d+)?)\s*kg", text, re.I)
    if weight:
        fields["weight"] = int(round(float(weight.group(1))))
    hair = re.search(r"usually has ([A-Za-z -]+?) hair", text, re.I)
    if hair:
        fields["hair_color"] = _clean_text(hair.group(1)).title()
    return fields


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Parse a HobbyPorn model page into a performer fragment."""
    doc = _document(html_text)
    canonical = _canonical(doc, url)
    name = ""
    for xpath in (
            '//div[contains(@class,"model-headavatar")]//img/@alt',
            '//div[contains(@class,"model-avatar")]//img/@alt'):
        values = doc.xpath(xpath)
        if values and _clean_text(values[0]):
            name = _clean_text(values[0])
            break
    if not name:
        values = doc.xpath(
            '//div[contains(@class,"title-model")]//h1//text()')
        text = _clean_text(" ".join(values))
        name = re.sub(r"\s+porn videos.*$", "", text, flags=re.I).strip()
    if not name:
        raise ScraperError("Performer has no name")

    image = ""
    for xpath in (
            '//div[contains(@class,"model-avatar")]//img/@src',
            '//div[contains(@class,"model-headavatar")]//img/@src'):
        values = doc.xpath(xpath)
        if values and _clean_text(values[0]):
            image = urllib.parse.urljoin(canonical, _clean_text(values[0]))
            break

    details = ""
    nodes = doc.xpath('//div[contains(@class,"model-info")]')
    if nodes:
        details = _block_text(nodes[0])

    fields = _parse_model_fields(details)
    fragment = {
        "name": name,
        "url": canonical,
        "image": image,
        "details": details,
        "country": fields.get("country"),
        "ethnicity": fields.get("ethnicity"),
        "height": fields.get("height"),
        "weight": fields.get("weight"),
        "hair_color": fields.get("hair_color"),
    }
    return _drop_empty(fragment)


def fetch_performer(value: Any, *,
                    cache: Optional[Dict[str, Optional[str]]] = None) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Performer URL is empty")
    if not is_performer_url(url):
        raise ScraperError(f"Not a HobbyPorn performer URL: {value!r}")
    fragment = parse_performer(http_text(url, referer=BASE + "/"), url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], url, cache)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def parse_performer_list(html_text: str,
                         limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    """Parse model cards from a HobbyPorn model listing page."""
    doc = _document(html_text)
    results: List[Dict[str, Any]] = []
    seen = set()
    for item in doc.xpath(
            '//div[contains(@class,"item") and contains(@class,"item-model")]'):
        link = None
        for candidate in item.xpath(".//a[@href]"):
            href = str(candidate.get("href") or "")
            if re.search(r"/model/[^/?#]+/?$", href):
                link = candidate
                break
        if link is None:
            continue
        href = _clean_text(link.get("href"))
        url = urllib.parse.urljoin(BASE + "/", href)
        if url in seen:
            continue
        title_values = item.xpath(
            './/div[contains(@class,"item-title")]//text()')
        name = _clean_text(" ".join(title_values))
        if not name:
            name = _clean_text(link.get("title"))
        if not name:
            continue
        seen.add(url)
        results.append({"name": name, "url": url})
        if limit and len(results) >= limit:
            break
    return results


def search_performers(query: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    cleaned = _clean_text(query)
    if not cleaned:
        return []
    wanted = _normalise_title(cleaned)
    wanted_tokens = set(wanted.split())
    slug = _slugify(cleaned)
    letter = slug[:1] if slug[:1].isalpha() else "a"
    url = BASE + "/models/" + urllib.parse.quote(letter) + "/"
    try:
        html_text = http_text(url, referer=BASE + "/")
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    items = parse_performer_list(html_text, limit=500)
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
    return [row[2] for row in scored[:limit]]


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
        description="Scrape hobby.porn metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: HOBBYPORN_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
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

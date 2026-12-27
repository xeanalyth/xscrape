#!/usr/bin/env python3
"""Scrape scene and performer metadata from gay.bingo.

Gay.Bingo is an itube catalogue of gay scenes.  Scene pages expose schema.org
microdata, a hidden ``videoInfo`` JSON object and links to the models, tags and
categories.  Model profile pages live at ``/model/<name>`` and model search at
``/models/search/<query>``.  Scene title search is a server-rendered route at
``/search/<query>``.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``batch``, ``model``, ``models``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array) to stdout.

Proxy support follows the environment Stash runs in: ``GAYBINGO_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).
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
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.stash import coerce_stash_field as _coerce_stash_field
from xscrape_common.titles import pick_best as _pick_best_title

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://gay.bingo"
SITE_HOSTS = ("gay.bingo", "www.gay.bingo")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "GAYBINGO_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 40

SCENE_PATH_RE = re.compile(
    r"^/(?:video|embed)/(?P<id>\d+)(?:/)?$", re.I)
MODEL_PATH_RE = re.compile(
    r"^/model/(?P<name>[^/]+)/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bgay\s*\.?\s*bingo\b"
    r"\s*[\)\]\}]*\s*",
    re.I,
)
RESOLUTION_RE = re.compile(
    r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
    r"4k|uhd)\b)+\s*$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)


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
        "Accept": (
            "text/html,application/xhtml+xml,application/json;q=0.9,"
            "*/*;q=0.8"),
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
            f"Request failed for {url}: {exc.reason}. Set GAYBINGO_PROXY, "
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
    text = _html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(text.split())


def _document(markup: str):
    try:
        return lxml_html.fromstring(markup)
    except (ValueError, TypeError) as exc:
        raise ScraperError(f"Could not parse page HTML: {exc}") from exc


def _absolute(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = _clean(value)
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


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


def _canonical(doc, fallback: str) -> str:
    for href in doc.xpath('//link[@rel="canonical"]/@href'):
        value = _clean(href)
        if value:
            return _absolute(value, fallback) or fallback
    return fallback


def _itemprop(doc, prop: str) -> str:
    for xpath in (
            f'//*[@itemprop="{prop}"]/@content',
            f'//*[@itemprop="{prop}"]/@href',
            f'//*[@itemprop="{prop}"]/@src'):
        for value in doc.xpath(xpath):
            text = _clean(value)
            if text:
                return text
    return ""


def _parse_date(value: Any) -> Optional[str]:
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "-".join(match.groups()) if match else None


def _date_from_created(value: Any) -> Optional[str]:
    seconds = None
    if isinstance(value, dict):
        seconds = value.get("seconds")
    elif isinstance(value, (int, float)):
        seconds = value
    try:
        if seconds is not None:
            return dt.datetime.fromtimestamp(
                float(seconds), tz=dt.timezone.utc).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return None
    return None


def _parse_duration(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        total = int(value)
        return total if total > 0 else None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        total = int(float(text))
        return total if total > 0 else None
    iso = re.fullmatch(
        r"P(?:(?P<days>\d+)D)?"
        r"(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?"
        r"(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?",
        text,
        re.I,
    )
    if iso and any(iso.groups()):
        parts = {key: float(val or 0) for key, val in iso.groupdict().items()}
        total = int(
            parts["days"] * 86400 + parts["hours"] * 3600
            + parts["minutes"] * 60 + parts["seconds"]
        )
        return total or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    match = re.match(r"(\d+)\s*min", text, re.I)
    if match:
        return int(match.group(1)) * 60
    return None


def _dedupe(values: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for value in values:
        text = _clean(value)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _drop_empty(value: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: item for key, item in value.items()
        if item not in (None, "", [], {})
    }


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").casefold()
    return host in SITE_HOSTS or host.endswith(".gay.bingo")


def _model_url(name: str) -> str:
    return f"{BASE}/model/{urllib.parse.quote(_clean(name), safe='')}"


def _scene_url_from_path(path: str) -> Optional[str]:
    match = SCENE_PATH_RE.match(path or "")
    if not match:
        return None
    return f"{BASE}/video/{match.group('id')}"


def scene_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if re.fullmatch(r"\d+", text):
        return f"{BASE}/video/{text}"
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    absolute = _absolute(text, BASE + "/") or ""
    if not _host_ok(absolute):
        raise ScraperError(f"Not a Gay.Bingo URL: {value!r}")
    path = urllib.parse.urlsplit(absolute).path or ""
    scene_url = _scene_url_from_path(path)
    if not scene_url:
        raise ScraperError(f"Not a Gay.Bingo scene URL: {value!r}")
    return scene_url


def is_scene_url(value: Any) -> bool:
    try:
        scene_url_from(value)
    except ScraperError:
        return False
    return True


def performer_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Performer URL is empty")
    if "://" not in text and text.startswith("/"):
        text = BASE + text
    elif "://" not in text and "gay.bingo" in text.casefold():
        text = "https://" + text.lstrip("/")
    if "://" in text:
        absolute = _absolute(text, BASE + "/") or ""
        if not _host_ok(absolute):
            raise ScraperError(f"Not a Gay.Bingo URL: {value!r}")
        path = urllib.parse.urlsplit(absolute).path or ""
        match = MODEL_PATH_RE.match(path)
        if not match:
            raise ScraperError(f"Not a Gay.Bingo model URL: {value!r}")
        return _model_url(urllib.parse.unquote(match.group("name")))
    return _model_url(text)


def is_performer_url(value: Any) -> bool:
    text = _clean(value)
    if not text:
        return False
    if "://" not in text and not text.startswith("/"):
        return False
    try:
        performer_url_from(text)
    except ScraperError:
        return False
    return True


def clean_title(value: Any) -> str:
    text = EXTENSION_RE.sub("", str(value or "").strip())
    previous = None
    while text != previous:
        previous = text
        text = SITE_NOISE_RE.sub(" ", text)
        text = re.sub(r"(?i)^\s*Video:\s*", "", text)
    text = re.sub(r"\s*[-–—|]\s*$", "", text)
    text = RESOLUTION_RE.sub("", text)
    text = re.sub(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$", "", text)
    return " ".join(text.split()).strip()


def normalize_title(value: Any) -> str:
    cleaned = (str(value or "").casefold().replace("&", " and "))
    cleaned = TITLE_NOISE_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())


def _video_info(doc) -> Dict[str, Any]:
    for raw in doc.xpath('//input[@ref="videoInfo"]/@value'):
        try:
            data = json.loads(_html.unescape(raw))
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def _video_id_from(doc, info: Dict[str, Any], url: str) -> str:
    for candidate_url in (url, _canonical(doc, url)):
        path = urllib.parse.urlsplit(candidate_url).path or ""
        match = SCENE_PATH_RE.match(path)
        if match:
            return match.group("id")
    value = _clean(info.get("id"))
    if value:
        return value
    match = re.search(r"(\d+)", url)
    return match.group(1) if match else ""


def _scene_title(doc, info: Dict[str, Any]) -> str:
    for text in (
            doc.xpath(
                '//h1[contains(@class,"player-actions__title")]/text()'),
            doc.xpath(
                '//h1[contains(@class,"player-actions__title")]//text()'),
            doc.xpath("//h1//text()")):
        title = _clean(" ".join(text))
        if title:
            return clean_title(title)
    for candidate in (
            info.get("title"),
            _itemprop(doc, "name"),
            _meta(doc, "og:title")):
        title = clean_title(candidate)
        if title:
            return title
    return ""


def _scene_image(doc, info: Dict[str, Any], url: str) -> str:
    for candidate in (
            _itemprop(doc, "thumbnail"),
            _itemprop(doc, "thumbnailUrl"),
            _meta(doc, "og:image"),
            _meta(doc, "twitter:image")):
        value = _absolute(candidate, url)
        if value:
            return value
    return ""


def _scene_performers(doc, info: Dict[str, Any], url: str) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()

    def add(name: Any, link: Any = None) -> None:
        cleaned = _clean(name)
        if not cleaned:
            return
        key = cleaned.casefold()
        if key in seen:
            return
        performer_url = _model_url(cleaned)
        if link:
            absolute = _absolute(link, url)
            if absolute and is_performer_url(absolute):
                performer_url = performer_url_from(absolute)
        seen.add(key)
        performers.append({"name": cleaned, "url": performer_url})

    models = info.get("models")
    if isinstance(models, list):
        for model in models:
            if isinstance(model, dict):
                add(model.get("title") or model.get("name"), model.get("url"))
            else:
                add(model)
    for anchor in doc.xpath("//a[@href]"):
        href = anchor.get("href") or ""
        path = urllib.parse.urlsplit(href).path or ""
        match = MODEL_PATH_RE.match(path)
        if not match:
            continue
        name = _clean(anchor.text_content()) or urllib.parse.unquote(
            match.group("name"))
        add(name, href)
    return performers


def _scene_tags(doc, info: Dict[str, Any]) -> List[Dict[str, str]]:
    names: List[str] = []
    raw_tags = info.get("tags")
    if isinstance(raw_tags, list):
        for tag in raw_tags:
            if isinstance(tag, dict):
                value = tag.get("title") or tag.get("name")
            else:
                value = tag
            if value:
                names.append(str(value))
    categories = info.get("categories")
    if isinstance(categories, list):
        for category in categories:
            if isinstance(category, dict):
                value = category.get("title") or category.get("name")
                if value:
                    names.append(str(value))
    if not names:
        for anchor in doc.xpath("//a[@href]"):
            path = urllib.parse.urlsplit(
                anchor.get("href") or "").path or ""
            if path.startswith(("/tag/", "/categories/")):
                text = _clean(anchor.text_content())
                if text:
                    names.append(text)
    return _normalise_tag_list(names)


def _scene_details(doc, info: Dict[str, Any], title: str) -> Optional[str]:
    description = _meta(doc, "description") or _clean(
        info.get("description"))
    if not description:
        return None
    if re.search(
            r"(?i)(?:\s*-\s*(?:porn video at\s+)?Gay\.Bingo\.?\s*)$",
            description):
        return None
    cleaned = re.sub(
        r"\s*[-–—|]\s*Gay\.Bingo\s*$", "", description,
        flags=re.I).strip()
    if not cleaned or normalize_title(cleaned) == normalize_title(title):
        return None
    return cleaned


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    """Convert a Gay.Bingo scene page into a Stash scene fragment."""
    doc = _document(markup)
    info = _video_info(doc)
    scene_url = scene_url_from(url)
    canonical = _canonical(doc, scene_url)
    if _host_ok(canonical):
        try:
            canonical = scene_url_from(canonical)
        except ScraperError:
            pass

    title = _scene_title(doc, info)
    if not title:
        raise ScraperError("Scene has no title")

    date = _parse_date(_itemprop(doc, "uploadDate"))
    if not date:
        date = _parse_date(_meta(doc, "video:release_date"))
    if not date:
        date = _date_from_created(info.get("created"))

    duration = _parse_duration(_itemprop(doc, "duration"))
    if duration is None:
        duration = _parse_duration(info.get("duration"))
    if duration is None:
        duration = _parse_duration(_meta(doc, "video:duration"))

    fragment = {
        "title": title,
        "code": _video_id_from(doc, info, canonical),
        "url": canonical,
        "date": date,
        "image": _scene_image(doc, info, canonical),
        "details": _scene_details(doc, info, title),
        "duration": duration,
        "performers": _scene_performers(doc, info, canonical),
        "tags": _scene_tags(doc, info),
    }
    return _drop_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    return parse_scene(http_text(url), url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def parse_scene_list(
        markup: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not markup or not markup.strip():
        return []
    try:
        doc = lxml_html.fromstring(markup)
    except (ValueError, TypeError):
        return []
    card_xpath = (
        '//div[contains(concat(" ", normalize-space(@class), " "),'
        ' " video ")]')
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for card in doc.xpath(card_xpath):
        links = card.xpath(
            './/a[contains(@class,"video__title") and @href]'
            ' | .//a[contains(@class,"video__preview") and @href]')
        href = ""
        title = ""
        for link in links:
            candidate = _absolute(link.get("href")) or ""
            try:
                scene_url = scene_url_from(candidate)
            except ScraperError:
                continue
            href = scene_url
            title = clean_title(
                link.get("title") or _clean(link.text_content()))
            if title:
                break
        if not href or not title:
            for img in card.xpath(".//img"):
                title = title or clean_title(
                    img.get("alt") or img.get("title"))
                break
        if not href or not title or href in seen:
            continue
        seen.add(href)

        image = ""
        preview = card.xpath(".//img/@src")
        if not preview:
            preview = card.xpath(
                './/a[contains(@class,"video__preview")]/@data-poster')
        if preview:
            image = _absolute(preview[0]) or ""

        duration = None
        for raw_duration in card.xpath(
                './/*[@data-duration]/@data-duration'):
            duration = _parse_duration(_clean(raw_duration))
            if duration is not None:
                break

        names: List[str] = []
        for raw_categories in card.xpath("./@data-categories"):
            try:
                categories = json.loads(_html.unescape(raw_categories))
            except (TypeError, ValueError):
                continue
            if isinstance(categories, list):
                for category in categories:
                    if isinstance(category, dict):
                        value = category.get("title") or category.get("name")
                        if value:
                            names.append(str(value))
        scenes.append(_drop_empty({
            "title": title,
            "url": href,
            "image": image,
            "duration": duration,
            "tags": _normalise_tag_list(names),
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_url(query: str) -> str:
    return f"{BASE}/search/{urllib.parse.quote(query.strip(), safe='')}"


def _search_once(text: str) -> List[Dict[str, Any]]:
    try:
        return parse_scene_list(http_text(search_url(text)))
    except ScraperError as exc:
        if exc.status in (400, 404, 429, 503):
            return []
        raise


def _query_variants(title: str) -> List[str]:
    cleaned = clean_title(title)
    if not cleaned:
        return []
    variants = [cleaned]
    simplified = " ".join(
        re.sub(r"[^\w\s-]", " ", cleaned).split())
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
        simplified = " ".join(
            re.sub(r"[^\w\s-]", " ", cleaned).split())
        if simplified and simplified != cleaned:
            scenes = _search_once(simplified)
    return scenes[:limit] if limit else scenes


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(list(scenes), clean_title(title) or title,
                            keys=("title",))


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
            '//a[contains(concat(" ", normalize-space(@class), " "),'
            ' " model ") and @href]'):
        href = anchor.get("href") or ""
        path = urllib.parse.urlsplit(href).path or ""
        if not MODEL_PATH_RE.match(path):
            continue
        url = performer_url_from(href)
        if url in seen:
            continue
        names = anchor.xpath(
            './/*[contains(@class,"model-preview__name")]/text()'
            ' | .//*[contains(@class,"model-preview__name")]//text()')
        name = _clean(" ".join(names))
        if not name:
            name = _clean(
                urllib.parse.unquote(MODEL_PATH_RE.match(path).group("name")))
        if not name:
            continue
        images = anchor.xpath('.//img/@src | .//img/@data-src')
        image = _absolute(images[0]) if images else None
        seen.add(url)
        results.append(_drop_empty({
            "name": name,
            "url": url,
            "image": image,
        }))
        if limit and len(results) >= limit:
            break
    return results


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    model_url = performer_url_from(url)
    canonical = _canonical(doc, model_url)
    if _host_ok(canonical):
        try:
            canonical = performer_url_from(canonical)
        except ScraperError:
            pass

    name = ""
    for values in (
            doc.xpath('//h1[contains(@class,"model-header__name")]//text()'),
            doc.xpath('//*[@itemprop="name"]//text()'),
            doc.xpath("//h1//text()")):
        name = _clean(" ".join(values))
        if name:
            break
    if not name:
        raise ScraperError("Performer has no name")
    name = clean_title(name)

    bio_values = doc.xpath(
        '//*[contains(@class,"model-info__bio-text")]//text()')
    bio = _clean(" ".join(bio_values))

    params: List[tuple] = []
    for item in doc.xpath(
            '//li[contains(@class,"model-info__params-item")]'):
        label = item.xpath(
            './/*[contains(@class,"model-info__param")]//text()')
        value = item.xpath(
            './/*[contains(@class,"model-info__value")]//text()')
        label_text = _clean(" ".join(label))
        value_text = _clean(" ".join(value))
        if label_text and value_text:
            params.append((label_text, value_text))

    details_parts = []
    if bio:
        details_parts.append(bio)
    if params:
        details_parts.append("\n".join(
            f"{label}: {value}" for label, value in params))
    details = "\n\n".join(details_parts).strip() or None

    fields = {label.casefold(): value for label, value in params}

    def field(*names: str) -> Optional[str]:
        for item in names:
            value = fields.get(item.casefold())
            if value:
                return value
        return None

    image = ""
    for values in (
            doc.xpath('//div[contains(@class,"model-header")]//img/@src'),
            doc.xpath('//meta[@property="og:image"]/@content')):
        if values and _clean(values[0]):
            image = _absolute(values[0]) or ""
            if image:
                break

    gender = field("Gender")
    if gender:
        gender = _clean(gender).title()

    circumcised = None
    foreskin = (field("Foreskin") or "").casefold()
    if foreskin in {"cut", "circumcised"}:
        circumcised = True
    elif foreskin in {"uncut", "uncircumcised"}:
        circumcised = False

    def yes_only(value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        return "Yes" if value.strip().casefold() in {
            "yes", "true", "1"} else None

    height = field("Height (cm)", "Height")
    weight = field("Weight (kg)", "Weight")
    fragment = {
        "name": name,
        "url": canonical,
        "image": image,
        "details": details,
        "gender": gender,
        "country": field("Country of Birth", "Country"),
        "ethnicity": field("Ethnicity"),
        "hair_color": field("Hair Color", "Hair Colour"),
        "eye_color": field("Eye Color", "Eye Colour"),
        "height": str(height) if height else None,
        "weight": str(weight) if weight else None,
        "tattoos": yes_only(field("Tattoos")),
        "piercings": yes_only(field("Piercings")),
        "circumcised": circumcised,
    }
    return _drop_empty(fragment)


def _model_image_from_search(
        name: str, url: str, cache: Optional[Dict[str, str]] = None) -> Optional[str]:
    key = url.casefold()
    if cache is not None and key in cache:
        return cache[key] or None
    found = None
    try:
        markup = http_text(
            f"{BASE}/models/search/{urllib.parse.quote(name, safe='')}")
    except ScraperError:
        markup = ""
    for item in parse_performer_list(markup):
        same_url = str(item.get("url") or "").casefold() == key
        same_name = normalize_title(item.get("name")) == normalize_title(name)
        if same_url or same_name:
            found = item.get("image")
            break
    if cache is not None:
        cache[key] = found or ""
    return found


def fetch_performer(
        value: Any, *, cache: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    url = performer_url_from(value)
    fragment = parse_performer(http_text(url), url)
    if not fragment.get("image"):
        image = _model_image_from_search(
            str(fragment.get("name") or ""), url, cache=cache)
        if image:
            fragment["image"] = image
    return fragment


def search_performers(
        name: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(name)
    if not query:
        return []
    url = f"{BASE}/models/search/{urllib.parse.quote(query, safe='')}"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (400, 404, 429, 503):
            return []
        raise
    results = parse_performer_list(markup, limit=limit)
    for item in results:
        if "url" in item:
            item["urls"] = [item.pop("url")]
    return results


def performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    urls: List[str] = []
    raw_urls = payload.get("urls")
    if isinstance(raw_urls, str):
        urls.append(raw_urls)
    elif isinstance(raw_urls, list):
        urls.extend(str(item) for item in raw_urls if item)
    raw_url = payload.get("url")
    if isinstance(raw_url, str) and raw_url:
        urls.append(raw_url)
    for url in urls:
        if not is_performer_url(url):
            continue
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    name = _clean(payload.get("name") or payload.get("title"))
    if not name:
        return {}
    try:
        results = search_performers(name, limit=10)
    except ScraperError:
        return {}
    best = _pick_best_title(results, clean_title(name) or name,
                            keys=("name",))
    if not best:
        return {}
    try:
        return fetch_performer(str((best.get("urls") or [""])[0]))
    except ScraperError:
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
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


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
        return search_performers(str(payload.get("name") or ""))
    if action == "performerByFragment":
        return performer_from_fragment(payload)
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


def _cmd_model(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2,
                     ensure_ascii=False))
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
        description="Scrape Gay.Bingo metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (overrides GAYBINGO_PROXY and standard variables)")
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

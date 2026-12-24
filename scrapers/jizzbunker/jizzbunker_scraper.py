#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scrape scene metadata from jizzbunker.com.

JizzBunker is an adult tube with server-rendered scene pages at
``/<id>/<slug>.html`` and embed pages at ``/embed/<id>``. Scene pages carry a
schema.org ``VideoObject`` JSON-LD block (title, duration, upload date and
thumbnail), a tag row with channel links, and a signed direct MP4 source in
the player script. Embed pages link back to the canonical scene URL. Title
search runs through ``/search?query=<query>``.

The site has no performer profile pages, so only scene actions are declared.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or ``[]`` for search
  lookups) to stdout.

A miss returns ``{}`` (not ``null``). Stash 0.32 panics in
``scrapeSingleScene`` when a script fragment scraper prints JSON null, so the
empty object is deliberate.

Proxy support follows the environment Stash runs in: ``JIZZBUNKER_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case). ``NO_PROXY`` is honoured.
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
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.images import (
    get_image_data_url as _get_image_data_url,
)
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://jizzbunker.com"
SITE_HOSTS = (
    "jizzbunker.com", "www.jizzbunker.com",
    "jizzbunker2.com", "www.jizzbunker2.com",
)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "JIZZBUNKER_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 40

SCENE_PATH_RE = re.compile(
    r"^/(?:[a-z]{2}/)?(?P<id>\d+)/(?P<slug>[^/]+)\.html$", re.I)
EMBED_PATH_RE = re.compile(
    r"^/(?:[a-z]{2}/)?embed/(?P<id>\d+)/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
RESOLUTION_RE = re.compile(
    r"(?i)[\s._-]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)\s*$")
SITE_NOISE_RE = re.compile(
    r"\s*[|\-\u2013\u2014]\s*(?:www\.)?Jizz\s*Bunker(?:\.com)?\s*$", re.I)
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
ISO_DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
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
        "-H", "Accept: %s" % headers["Accept"],
        "-H", "Accept-Language: %s" % headers["Accept-Language"],
        "-H", "Referer: %s" % headers["Referer"],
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
        detail = stderr or "exit code %s" % process.returncode
        raise ScraperError("Request failed for %s: %s" % (url, detail))
    body, _, status_text = stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError("HTTP %s for %s" % (status, url), status=status)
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
            "HTTP %s for %s" % (exc.code, url), status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            "Request failed for %s: %s. Set JIZZBUNKER_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
            % (url, exc.reason)) from exc


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """Fetch a page, preferring curl so redirects and SOCKS proxies work."""
    active_proxy = _proxy() if proxy is None else proxy
    if active_proxy and _bypass_proxy(url):
        active_proxy = None
    if shutil.which("curl"):
        return _curl_text(url, active_proxy)
    return _urllib_text(url, active_proxy)


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: Optional[float] = None):
    """Fetch image bytes through the configured proxy."""
    active_proxy = _proxy()
    if active_proxy and _bypass_proxy(url):
        active_proxy = None
    headers = headers or {}
    timeout = timeout or TIMEOUT
    referer = headers.get("Referer") or BASE + "/"
    accept = headers.get("Accept") or "image/avif,image/webp,image/*,*/*;q=0.8"
    if shutil.which("curl"):
        command = [
            "curl", "-sSL", "--compressed", "--max-time", str(timeout),
            "-A", USER_AGENT,
            "-H", "Referer: %s" % referer,
            "-H", "Accept: %s" % accept,
            "-w", "\n__META__%{http_code}|%{content_type}",
        ]
        if active_proxy:
            command += ["--proxy", active_proxy]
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
            raise ScraperError(
                "HTTP %s for image %s" % (status, url), status=status)

        class _Response:
            def __init__(self, data, mime):
                self.content = data
                self.headers = {"content-type": mime}
                self.status_code = status

        return _Response(body, content_type.strip())
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT, "Referer": referer, "Accept": accept})
    if active_proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": active_proxy,
                                         "https": active_proxy}))
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read()
            mime = response.headers.get_content_type() or ""

            class _Response:
                def __init__(self, data, content_type):
                    self.content = data
                    self.headers = {"content-type": content_type}
                    self.status_code = getattr(response, "status", 200)

            return _Response(body, mime)
    except (urllib.error.URLError, OSError) as exc:
        raise ScraperError(
            "Image request failed for %s: %s" % (url, exc)) from exc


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
    text = _html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(text.split())


def _document(markup: str):
    if not markup or not markup.strip():
        raise ScraperError("Empty page")
    try:
        return lxml_html.fromstring(markup)
    except (ValueError, TypeError) as exc:
        raise ScraperError("Could not parse page HTML: %s" % exc) from exc


def _absolute(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = _clean(value)
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _host_ok(url: Any) -> bool:
    try:
        host = (urllib.parse.urlsplit(str(url or "")).hostname or "").casefold()
    except ValueError:
        return False
    return host in SITE_HOSTS


def _drop_empty(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean(value).casefold()).split())


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", _clean(value))
    text = RESOLUTION_RE.sub("", text)
    text = SITE_NOISE_RE.sub("", text)
    text = re.sub(r"[._]+", " ", text)
    return " ".join(text.split()).strip()


def _parse_iso_duration(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    match = ISO_DURATION_RE.match(text)
    if not match or not any(match.groups()):
        return None
    days, hours, minutes, seconds = match.groups()
    total = (
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + float(seconds or 0))
    return int(total) or None


def _parse_clock(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    match = re.search(r"(\d+)\s*(?:min|m)\b", text, re.I)
    if match:
        return int(match.group(1)) * 60
    return None


def _video_object(doc) -> Dict[str, Any]:
    for node in doc.xpath('//script[@type="application/ld+json"]'):
        raw = (node.text_content() or "").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = list(items) + list(data["@graph"])
        for item in items:
            if not isinstance(item, dict):
                continue
            kind = item.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if any(str(value or "").casefold() == "videoobject"
                   for value in kinds):
                return item
    return {}


def _meta_content(doc, *keys: str) -> Optional[str]:
    wanted = {key.casefold() for key in keys}
    for node in doc.xpath("//meta"):
        names = {
            _clean(node.get("property")).casefold(),
            _clean(node.get("name")).casefold(),
            _clean(node.get("itemprop")).casefold(),
        }
        if names & wanted:
            value = _clean(node.get("content"))
            if value:
                return value
    return None


def _is_not_found(doc, markup: str) -> bool:
    if 'data-page="404"' in (markup or ""):
        return True
    for heading in doc.xpath("//h1"):
        text = _clean(heading.text_content()).casefold()
        if text in {"404 not found", "not found", "404"}:
            return True
    return False


# ---------------------------------------------------------------------------
# URLs
# ---------------------------------------------------------------------------


def is_scene_url(value: Any) -> bool:
    try:
        parsed = urllib.parse.urlsplit(_clean(value))
    except ValueError:
        return False
    if parsed.hostname and not _host_ok(parsed.scheme + "://" + parsed.netloc):
        return False
    path = parsed.path or ""
    return bool(SCENE_PATH_RE.match(path) or EMBED_PATH_RE.match(path))


def scene_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if not text.startswith(("http://", "https://")):
        if text.startswith("/"):
            text = BASE + text
        elif re.fullmatch(r"\d+", text):
            text = "%s/embed/%s" % (BASE, text)
        else:
            text = "https://" + text
    parsed = urllib.parse.urlsplit(text)
    if parsed.hostname and not _host_ok(text):
        raise ScraperError("Not a JizzBunker scene URL: %s" % value)
    path = parsed.path or ""
    if not (SCENE_PATH_RE.match(path) or EMBED_PATH_RE.match(path)):
        raise ScraperError("Not a JizzBunker scene URL: %s" % value)
    return BASE + path


def _canonical_scene_url(doc, fallback: str) -> str:
    for href in doc.xpath('//link[@rel="canonical"]/@href'):
        href = _clean(href)
        if href and is_scene_url(href):
            try:
                return scene_url_from(href)
            except ScraperError:
                pass
    for href in (
            doc.xpath('//h1//a/@href') +
            doc.xpath('//*[@id="player6"]/@data-href')):
        href = _clean(href)
        if href and is_scene_url(href):
            try:
                return scene_url_from(href)
            except ScraperError:
                pass
    return scene_url_from(fallback)


def _scene_id(canonical: str, doc) -> Optional[str]:
    path = urllib.parse.urlsplit(canonical).path
    match = SCENE_PATH_RE.match(path) or EMBED_PATH_RE.match(path)
    if match:
        return match.group("id")
    for value in doc.xpath('//input[@id="video-id"]/@value'):
        value = _clean(value)
        if value.isdigit():
            return value
    return None


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def _title_from_doc(doc, vo: Dict[str, Any]) -> str:
    for values in (
            doc.xpath('//h1[contains(@class,"vp-title")]//text()'),
            doc.xpath("//h1//text()")):
        title = _clean(" ".join(values))
        if title:
            return title
    title = _clean(vo.get("name"))
    if title:
        return title
    title = _clean(_meta_content(doc, "og:title", "twitter:title"))
    if title:
        return SITE_NOISE_RE.sub("", title).strip()
    title = _clean(" ".join(doc.xpath("//title//text()")))
    return SITE_NOISE_RE.sub("", title).strip()


def _image_from_doc(doc, vo: Dict[str, Any], markup: str,
                    canonical: str) -> Optional[str]:
    candidates = [
        _meta_content(doc, "og:image", "twitter:image"),
        _clean(vo.get("thumbnailUrl")),
    ]
    for value in candidates:
        if value:
            image = _absolute(value, canonical)
            if image:
                return image
    match = re.search(
        r"splashUrl\s*=\s*[\"']([^\"']+)[\"']", markup or "", re.I)
    if match:
        value = match.group(1).replace("\\/", "/")
        image = _absolute(value, canonical)
        if image:
            return image
    for value in doc.xpath("//*[@id=\"player6\"]/@style"):
        match = re.search(r"url\(([^)]+)\)", value or "")
        if match:
            image = _absolute(match.group(1).strip("\"' "), canonical)
            if image:
                return image
    return None


def _date_from_doc(doc, vo: Dict[str, Any]) -> Optional[str]:
    for key in ("uploadDate", "datePublished"):
        match = re.search(
            r"(\d{4})-(\d{2})-(\d{2})", _clean(vo.get(key)))
        if match:
            return "%s-%s-%s" % match.groups()
    raw_date = _meta_content(
        doc, "uploadDate", "article:published_time",
        "video:release_date")
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw_date or "")
    return "%s-%s-%s" % match.groups() if match else None


def _duration_from_doc(doc, vo: Dict[str, Any]) -> Optional[int]:
    duration = _parse_iso_duration(vo.get("duration"))
    if duration:
        return duration
    for value in doc.xpath(
            '//div[contains(@class,"video-desc")]//time/@datetime'):
        duration = _parse_iso_duration(value)
        if duration:
            return duration
    for value in doc.xpath(
            '//div[contains(@class,"video-desc")]//time//text()'):
        duration = _parse_clock(value)
        if duration:
            return duration
    return None


def _tags_from_doc(doc) -> List[Dict[str, str]]:
    names: List[str] = []
    seen = set()
    for anchor in doc.xpath(
            '//a[contains(@class,"tag-row__item")]'):
        name = _clean(anchor.text_content())
        if not name:
            name = _clean(anchor.get("title") or anchor.get("data-en"))
        if not name:
            continue
        key = name.casefold()
        if key not in seen:
            seen.add(key)
            names.append(name)
    return _normalise_tag_list(names)


def parse_scene(markup: str, url: str,
                now: Optional[Any] = None) -> Dict[str, Any]:
    doc = _document(markup)
    if _is_not_found(doc, markup):
        raise ScraperError("Scene not found: %s" % url)
    vo = _video_object(doc)
    canonical = _canonical_scene_url(doc, url)
    code = _scene_id(canonical, doc)
    title = _title_from_doc(doc, vo)
    if not title:
        raise ScraperError("Scene has no title")
    fragment = {
        "title": title,
        "code": code,
        "url": canonical,
        "image": _image_from_doc(doc, vo, markup, canonical),
        "date": _date_from_doc(doc, vo),
        "duration": _duration_from_doc(doc, vo),
        "tags": _tags_from_doc(doc),
    }
    return _drop_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    fragment = parse_scene(http_text(url), url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], url)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def parse_scene_list(markup: str, limit: Optional[int] = None
                     ) -> List[Dict[str, Any]]:
    if not markup or not markup.strip():
        return []
    try:
        doc = lxml_html.fromstring(markup)
    except (ValueError, TypeError):
        return []
    if _is_not_found(doc, markup):
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for card in doc.xpath('//a[contains(@class,"video-card")][@href]'):
        href = _clean(card.get("href"))
        if not href:
            continue
        try:
            url = scene_url_from(href)
        except ScraperError:
            continue
        if url in seen:
            continue
        title = _clean(" ".join(
            card.xpath('.//*[contains(@class,"video-card__title")]//text()')))
        if not title:
            title = _clean(" ".join(card.xpath(".//img/@alt")))
        if not title:
            title = _clean(card.get("title"))
        if not title:
            continue
        image = None
        for value in card.xpath(".//img/@src | .//img/@data-src"):
            candidate = _clean(value)
            if candidate and not candidate.startswith("data:"):
                image = _absolute(candidate, BASE + "/")
                if image:
                    break
        duration = _parse_clock(" ".join(card.xpath(
            './/*[contains(@class,"video-card__duration")]//text()')))
        seen.add(url)
        results.append(_drop_empty({
            "title": title,
            "url": url,
            "image": image,
            "duration": duration,
        }))
        if limit and len(results) >= limit:
            break
    return results


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean(title)
    if not query:
        return []
    url = "%s/search?query=%s" % (BASE, urllib.parse.quote_plus(query))
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (400, 404):
            return []
        raise
    return parse_scene_list(markup, limit=limit)


def pick_best_scene(items: List[Dict[str, Any]],
                    title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(
        items, title, normalise=_normalise_title, keys=("title",))


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return None
    best = pick_best_scene(search_scenes(query, limit=limit), query)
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
        return search_scenes(clean_title(name) or name, limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    raise ScraperError("Unsupported Stash action: %s" % action)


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


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        raise ScraperError("Could not read %s: %s" % (args.input, exc)) from exc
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
                print("skip %s: %s" % (target, exc), file=sys.stderr)
                continue
            out.write(json.dumps(fragment, ensure_ascii=False) + "\n")
            ok += 1
    finally:
        if out is not sys.stdout:
            out.close()
    print("wrote %s scene(s), skipped %s" % (ok, failed), file=sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape JizzBunker metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (overrides JIZZBUNKER_PROXY and standard variables)")
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment",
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
                print("error: %s" % exc, file=sys.stderr)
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
        print("error: %s" % exc, file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print("error: invalid JSON input: %s" % exc, file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

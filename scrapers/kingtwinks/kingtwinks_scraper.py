#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scrape scene and performer metadata from kingtwinks.com.

King Twinks is a gay tube built on a server-rendered gallery template. Scene
pages live at ``/view/gallery-<id>-<slug>.html`` and expose the title, poster,
player source, tags/categories, linked pornstars, channel studio and relative
upload date. Performer pages live at ``/pornstar/<slug>`` and title search runs
through ``/search/<query>``.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array) to stdout.

Proxy support follows the environment Stash runs in: ``KINGTWINKS_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case). ``NO_PROXY`` is honoured.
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
from typing import Any, Dict, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.index import run_index_cli
from xscrape_common.images import (
    get_image_data_url as _get_image_data_url,
)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://www.kingtwinks.com"
SITE_HOSTS = ("kingtwinks.com", "www.kingtwinks.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "KINGTWINKS_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"^/view/gallery-(?P<id>\d+)(?:-[^/]*)?\.html$", re.I)
PERFORMER_PATH_RE = re.compile(r"^/pornstar/(?P<slug>[^/]+)/?$", re.I)
SEARCH_PATH_RE = re.compile(r"^/search/(?P<query>[^/?#]+)/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b(?:king\s*twinks|king\s*gay\s*twinks)"
    r"\b\s*(?:gay\s*tube)?\s*[\)\]\}]*\s*", re.I)
RELATIVE_DATE_RE = re.compile(
    r"\b(\d+|a|an|one)\s+(second|minute|hour|day|week|month|year)s?\s+ago\b",
    re.I)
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
            "Request failed for %s: %s. Set KINGTWINKS_PROXY, "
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
                  timeout: Optional[float] = None) -> Tuple[bytes, str]:
    """Fetch image bytes through the configured proxy; return body and MIME."""
    active_proxy = _proxy()
    if active_proxy and _bypass_proxy(url):
        active_proxy = None
    headers = headers or {}
    timeout = timeout or TIMEOUT
    referer = headers.get("Referer") or BASE + "/"
    accept = headers.get("Accept") or "image/*,*/*;q=0.8"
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
        return body, content_type.strip()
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
            return response.read(), response.headers.get_content_type() or ""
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


def _canonical(doc, fallback: str) -> str:
    for href in doc.xpath('//link[@rel="canonical"]/@href'):
        value = _clean(href)
        if value:
            return _absolute(value, fallback) or fallback
    return fallback


def _drop_empty(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean(value).casefold()).split())


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", _clean(value))
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _relative_date(value: str, now: Optional[dt.datetime] = None
                   ) -> Optional[str]:
    text = _clean(value).casefold()
    if not text:
        return None
    now = now or dt.datetime.now()
    if text in {"today", "just now"}:
        return now.date().isoformat()
    if text == "yesterday":
        return (now.date() - dt.timedelta(days=1)).isoformat()
    match = RELATIVE_DATE_RE.search(text)
    if not match:
        return None
    amount_text, unit = match.groups()
    amount = 1 if amount_text in {"a", "an", "one"} else int(amount_text)
    moments = {
        "second": dt.timedelta(seconds=amount),
        "minute": dt.timedelta(minutes=amount),
        "hour": dt.timedelta(hours=amount),
        "day": dt.timedelta(days=amount),
        "week": dt.timedelta(weeks=amount),
        "month": dt.timedelta(days=30 * amount),
        "year": dt.timedelta(days=365 * amount),
    }
    return (now - moments[unit]).date().isoformat()


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    match = re.search(r"(\d+)\s*(?:min|m)\b", text, re.I)
    if match:
        return int(match.group(1)) * 60
    return None


def _template_json(doc, template_id: str) -> Any:
    for node in doc.xpath('//template[@id=$tid]', tid=template_id):
        raw = _clean(node.text_content())
        if not raw or raw.casefold() == "null":
            return None
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return None
    return None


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
    return bool(SCENE_PATH_RE.match(parsed.path or ""))


def scene_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if not text.startswith(("http://", "https://")):
        if text.startswith("/"):
            text = BASE + text
        elif re.fullmatch(r"\d+", text):
            text = "%s/view/gallery-%s.html" % (BASE, text)
        else:
            text = "https://" + text
    parsed = urllib.parse.urlsplit(text)
    if parsed.hostname and not _host_ok(text):
        raise ScraperError("Not a King Twinks scene URL: %s" % value)
    match = SCENE_PATH_RE.match(parsed.path or "")
    if not match:
        raise ScraperError("Not a King Twinks scene URL: %s" % value)
    return "%s%s" % (BASE, parsed.path)


def is_performer_url(value: Any) -> bool:
    try:
        parsed = urllib.parse.urlsplit(_clean(value))
    except ValueError:
        return False
    if parsed.hostname and not _host_ok(parsed.scheme + "://" + parsed.netloc):
        return False
    return bool(PERFORMER_PATH_RE.match(parsed.path or ""))


def slugify(value: Any) -> str:
    text = _clean(value).casefold()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text


def performer_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Performer URL is empty")
    if not text.startswith(("http://", "https://")):
        if text.startswith("/"):
            text = BASE + text
        elif "/" in text:
            text = "https://" + text
        else:
            slug = slugify(text)
            if not slug:
                raise ScraperError("Could not find a performer slug")
            return "%s/pornstar/%s" % (BASE, slug)
    parsed = urllib.parse.urlsplit(text)
    if parsed.hostname and not _host_ok(text):
        raise ScraperError("Not a King Twinks performer URL: %s" % value)
    match = PERFORMER_PATH_RE.match(parsed.path or "")
    if not match:
        raise ScraperError("Not a King Twinks performer URL: %s" % value)
    slug = match.group("slug").strip("/")
    return "%s/pornstar/%s" % (BASE, slug)


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def _is_not_found(doc, markup: str) -> bool:
    for heading in doc.xpath("//h1"):
        text = _clean(heading.text_content()).casefold()
        if text in {"not found", "no search results.", "no search results"}:
            return True
    return "data-page=\"404\"" in (markup or "")


def parse_scene(markup: str, url: str,
                now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    doc = _document(markup)
    if _is_not_found(doc, markup):
        raise ScraperError("Scene not found: %s" % url)
    canonical = scene_url_from(url)
    path_match = SCENE_PATH_RE.match(urllib.parse.urlsplit(canonical).path)
    code = path_match.group("id") if path_match else None
    if not code:
        for value in doc.xpath('//video/@data-gallery-id'):
            if _clean(value).isdigit():
                code = _clean(value)
                break

    title = ""
    for values in (
            doc.xpath('//div[contains(@class,"b-video")]//h1//text()'),
            doc.xpath("//h1//text()")):
        title = _clean(" ".join(values))
        if title:
            break
    if not title:
        title = _clean(
            " ".join(doc.xpath('//meta[@property="og:title"]/@content')))
    if not title:
        title = _clean(" ".join(doc.xpath("//title//text()")))
        title = re.sub(r"\s+at\s+King\s+Twinks.*$", "", title,
                       flags=re.I).strip()
    if not title:
        raise ScraperError("Scene has no title")

    image = None
    for value in (
            doc.xpath("//video/@poster"),
            doc.xpath('//meta[@property="og:image"]/@content')):
        if value and _clean(value[0]):
            image = _absolute(value[0], canonical)
            if image:
                break

    details_node = doc.xpath('//*[@id="details"]')

    performers = []
    seen_performers = set()
    for anchor in (details_node[0].xpath(
            './/a[contains(@href,"/pornstar/")]') if details_node else []):
        href = _clean(anchor.get("href"))
        if not href:
            continue
        performer_url = _absolute(href, canonical)
        if not performer_url:
            continue
        name = _clean(anchor.text_content())
        if not name:
            name = _clean(urllib.parse.unquote(
                PERFORMER_PATH_RE.match(
                    urllib.parse.urlsplit(performer_url).path)["slug"]))
        key = performer_url.casefold()
        if name and key not in seen_performers:
            seen_performers.add(key)
            performers.append({"name": name, "url": performer_url})

    category_names: List[str] = []
    tag_names: List[str] = []
    scopes = details_node if details_node else [doc]

    def _collect_links(prefix: str) -> List[str]:
        names: List[str] = []
        seen = set()
        for scope in scopes:
            for anchor in scope.xpath(
                    './/a[starts-with(@href,$prefix)]', prefix=prefix):
                name = _clean(anchor.text_content())
                key = name.casefold()
                if name and key not in seen:
                    seen.add(key)
                    names.append(name)
        return names

    category_names = _collect_links("/category/")
    tag_names = _collect_links("/search/")
    tags: List[str] = []
    seen_tags = set()
    for name in category_names + tag_names:
        key = name.casefold()
        if key not in seen_tags:
            seen_tags.add(key)
            tags.append(name)

    studio = None
    channel = _template_json(doc, "galleryChannel-data-template")
    if isinstance(channel, dict) and _clean(channel.get("title")):
        channel_url = _absolute(channel.get("href"), canonical)
        studio = {
            "name": _clean(channel.get("title")),
            "url": channel_url or (BASE + "/"),
        }
    if not studio:
        studio = {"name": "King Twinks", "url": BASE + "/"}

    date = None
    for node in doc.xpath('//*[@id="details"]//div'):
        title_span = node.xpath(
            './span[contains(@class,"b-info__title")]['
            'contains(translate(normalize-space(.),'
            '"ABCDEFGHIJKLMNOPQRSTUVWXYZ","abcdefghijklmnopqrstuvwxyz"),'
            '"added")]')
        if title_span:
            text_nodes = node.xpath(
                './span[contains(@class,"b-info__text")]//text()')
            date = _relative_date(" ".join(text_nodes), now=now)
            if date:
                break

    fragment = {
        "title": title,
        "code": code,
        "url": canonical,
        "image": image,
        "date": date,
        "studio": studio,
        "performers": performers,
        "tags": [{"name": name} for name in tags],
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
    root = doc.xpath('//*[@id="galleries"]')
    scope = root[0] if root else doc
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in scope.xpath('.//a[starts-with(@href,"/view/gallery-")]'):
        href = _clean(anchor.get("href"))
        if not href:
            continue
        try:
            url = scene_url_from(href)
        except ScraperError:
            continue
        if url in seen:
            continue
        title = _clean(anchor.get("title"))
        if not title:
            title = _clean(" ".join(
                anchor.xpath('.//*[contains(@class,"b-thumb-item__title")]'
                             '//text()')))
        if not title:
            title = _clean(" ".join(
                anchor.xpath(".//img/@alt")))
        if not title:
            continue
        card = anchor.xpath(
            'ancestor::div[contains(@class,"b-thumb-item-inner")][1]')
        card_node = card[0] if card else anchor
        images = card_node.xpath(
            './/picture/source[contains(@srcset,".jpg")]/@srcset'
            ' | .//img/@data-src | .//img/@src')
        image = None
        for value in images:
            text = _clean(value).split()[0] if _clean(value) else ""
            if text:
                image = _absolute(text, BASE + "/")
                if image:
                    break
        duration = _parse_duration(" ".join(
            card_node.xpath('.//*[contains(@class,"b-thumb-item__duration")]'
                            '//text()')))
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
    url = "%s/search/%s" % (BASE, urllib.parse.quote(query, safe=""))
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
# Performers
# ---------------------------------------------------------------------------


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    if _is_not_found(doc, markup):
        raise ScraperError("Performer not found: %s" % url)
    performer_url = performer_url_from(url)
    canonical = _canonical(doc, performer_url)

    name = ""
    for values in (
            doc.xpath("//h1//text()"),
            doc.xpath('//meta[@property="og:title"]/@content')):
        name = _clean(" ".join(values))
        if name:
            break
    if not name:
        raise ScraperError("Performer has no name")
    name = clean_title(name)

    image = None
    for values in (
            doc.xpath("//h1/ancestor::*[contains(@class,'b-pornstar')]"
                      "//img/@src"),
            doc.xpath('//meta[@property="og:image"]/@content')):
        if values and _clean(values[0]):
            image = _absolute(values[0], canonical)
            if image:
                break

    fragment = {
        "name": name,
        "url": performer_url,
        "image": image,
    }
    return _drop_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    fragment = parse_performer(http_text(url), url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], url)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = _clean(name)
    if not cleaned:
        return []
    slug = slugify(cleaned)
    if not slug:
        return []
    url = "%s/pornstar/%s" % (BASE, slug)
    try:
        markup = http_text(url)
        performer = parse_performer(markup, url)
    except ScraperError as exc:
        if exc.status in (400, 404):
            return []
        raise
    performer["urls"] = [performer.pop("url")]
    return [performer][:limit]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    try:
        results = search_performers(name, limit=10)
    except ScraperError:
        return None
    best = _pick_best_title(
        results, name, normalise=_normalise_title, keys=("name",))
    if not best:
        return None
    url = (best.get("urls") or [""])[0]
    if url:
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    return None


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
        name = _clean(payload.get("name") or payload.get("title"))
        return search_scenes(clean_title(name) or name, limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""))
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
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


def _cmd_performer(args: argparse.Namespace) -> int:
    if is_performer_url(args.target) or "/" in args.target:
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
        description="Scrape King Twinks metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (overrides KINGTWINKS_PROXY and standard "
              "variables)"))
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

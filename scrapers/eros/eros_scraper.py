#!/usr/bin/env python3
"""Scrape scene and performer metadata from eros.ws.

eros.ws is a catalogue that links free previews to paid videos on external
stores (Xvideos Red, XNXX Gold, MetArt, ...).  Scene pages live at
``/<slug>/<YYYY-MM-DD>/`` and expose schema.org ``VideoObject`` JSON-LD plus
server-rendered tags, cast and studio links.  Model pages live at
``/model/<slug>/``.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``), which reads one
  JSON fragment from stdin and writes one JSON fragment (or array of fragments)
  to stdout.

Proxy support: ``EROS_PROXY`` or ``EROSWS_PROXY`` (or ``--proxy``), then the
standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title
from xscrape_common.index import run_index_cli

BASE = "https://eros.ws"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "EROS_PROXY",
    "EROSWS_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"^/(?P<slug>[^/]+)/(?P<date>\d{4}-\d{2}-\d{2})/?$")
MODEL_PATH_RE = re.compile(r"^/model/(?P<slug>[^/]+)/?$")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:eros\b\s*(?:[.\-]?\s*(?:ws|dot\s+ws))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*", re.IGNORECASE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:/]+|[\s\-–—_|:/]+$")


class ScraperError(RuntimeError):
    """Raised when the page cannot be read or returns unexpected data."""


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
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError("curl is required when a proxy is configured") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise ScraperError(
            f"Request failed for {url}: {detail or proc.returncode}")
    return proc.stdout.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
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
            f"Request failed for {url}: {exc.reason}. Set EROS_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    return body.decode("utf-8", "replace")


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit:
        host = urllib.parse.urlsplit(url).hostname
        if host and urllib.request.proxy_bypass(host):
            proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
    return _urllib_text(url, proxy)


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _strip_tags(value: Any) -> str:
    return _clean_text(re.sub(r"<[^>]+>", " ", str(value or "")))


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "",
        re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _absolute(value: Any, base: str) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    return urllib.parse.urljoin(base, text)


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    return fallback


def _meta_content(html_text: str, *names: str) -> Optional[str]:
    wanted = {name.casefold() for name in names}
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I):
        key = _attr(tag, "property") or _attr(tag, "name") or ""
        if key.casefold() in wanted:
            content = _attr(tag, "content")
            if content:
                return content
    return None


def _json_ld_objects(html_text: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    scripts = re.findall(
        r'<script\b[^>]*type\s*=\s*["\']application/ld\+json["\'][^>]*>'
        r"(.*?)</script>", html_text or "", re.S | re.I)
    for script in scripts:
        try:
            data = json.loads(script.strip())
        except (TypeError, ValueError):
            continue
        queue = [data]
        while queue:
            item = queue.pop(0)
            if isinstance(item, dict):
                objects.append(item)
                graph = item.get("@graph")
                if isinstance(graph, list):
                    queue.extend(graph)
                elif isinstance(graph, dict):
                    queue.append(graph)
            elif isinstance(item, list):
                queue.extend(item)
    return objects


def _types(item: Dict[str, Any]) -> List[str]:
    value = item.get("@type")
    if isinstance(value, list):
        return [str(entry) for entry in value]
    return [str(value)] if value else []


def _video_object(html_text: str) -> Optional[Dict[str, Any]]:
    for item in _json_ld_objects(html_text):
        if "VideoObject" in _types(item):
            return item
    return None


def _profile_person(html_text: str) -> Optional[Dict[str, Any]]:
    for item in _json_ld_objects(html_text):
        if "ProfilePage" in _types(item):
            entity = item.get("mainEntity")
            if isinstance(entity, dict) and "Person" in _types(entity):
                return entity
    for item in _json_ld_objects(html_text):
        if "Person" in _types(item):
            return item
    return None


def _iso_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    if text.isdigit():
        return int(text)
    match = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        text, re.I)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    total = 0
    if days:
        total += int(days) * 86400
    if hours:
        total += int(hours) * 3600
    if minutes:
        total += int(minutes) * 60
    if seconds:
        total += int(float(seconds))
    return total or None


def _clock_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    match = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", text)
    if not match:
        return None
    first, second, third = match.groups()
    if third is not None:
        return int(first) * 3600 + int(second) * 60 + int(third)
    return int(first) * 60 + int(second)


def _iso_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    match = re.search(r"(\d{4}-\d{2}-\d{2})", text)
    return match.group(1) if match else None


def clean_title(value: Any) -> str:
    text = _clean_text(value)
    text = EXTENSION_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = TITLE_NOISE_RE.sub(" ", text)
    text = EDGE_SEPARATORS_RE.sub("", text)
    return " ".join(text.split())


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(str(url or "")).hostname or "").lower()
    return host in {"eros.ws", "www.eros.ws"}


def is_scene_url(value: Any) -> bool:
    url = str(value or "").strip()
    if not url or not _host_ok(url):
        return False
    return bool(SCENE_PATH_RE.match(urllib.parse.urlsplit(url).path or ""))


def is_model_url(value: Any) -> bool:
    url = str(value or "").strip()
    if not url or not _host_ok(url):
        return False
    return bool(MODEL_PATH_RE.match(urllib.parse.urlsplit(url).path or ""))


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _scene_tags(html_text: str, video: Dict[str, Any]) -> List[Dict[str, Any]]:
    tags: List[str] = []
    block = re.search(
        r'<ul\b[^>]*class\s*=\s*["\'][^"\']*\bchips\b[^"\']*\btags\b[^"\']*'
        r'["\'][^>]*>(.*?)</ul>', html_text or "", re.S | re.I)
    if block:
        for match in re.finditer(
                r'<a\b[^>]*href\s*=\s*["\']/tag/[^"\']*["\'][^>]*>(.*?)</a>',
                block.group(1), re.S | re.I):
            name = _strip_tags(match.group(1))
            if name:
                tags.append(name)
    if not tags:
        raw = video.get("genre")
        if isinstance(raw, list):
            tags = [_strip_tags(item) for item in raw if _strip_tags(item)]
        elif isinstance(raw, str) and raw.strip():
            tags = [_strip_tags(raw)]
    return _normalise_tag_list(tags)


def _scene_performers(html_text: str, video: Dict[str, Any],
                      base: str) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    section = re.search(
        r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bsc-by\b[^"\']*["\'][^>]*>'
        r"(.*?)</p>", html_text or "", re.S | re.I)
    if section:
        for match in re.finditer(
                r'<a\b([^>]*href\s*=\s*["\']/model/[^"\']+["\'][^>]*)>'
                r"(.*?)</a>", section.group(1), re.S | re.I):
            href = _attr(match.group(1), "href")
            name = _strip_tags(match.group(2))
            if name:
                entry: Dict[str, Any] = {"name": name}
                if href:
                    entry["url"] = urllib.parse.urljoin(base, href)
                performers.append(entry)
    if not performers:
        actors = video.get("actor")
        if isinstance(actors, dict):
            actors = [actors]
        if isinstance(actors, list):
            for actor in actors:
                if isinstance(actor, str):
                    name = _strip_tags(actor)
                    entry = {"name": name} if name else None
                elif isinstance(actor, dict):
                    name = _strip_tags(actor.get("name"))
                    entry = {"name": name} if name else None
                    if entry and actor.get("url"):
                        entry["url"] = urllib.parse.urljoin(
                            base, str(actor["url"]))
                else:
                    entry = None
                if entry:
                    performers.append(entry)
    seen = set()
    unique = []
    for entry in performers:
        key = (entry.get("url") or entry.get("name") or "").casefold()
        if key and key not in seen:
            seen.add(key)
            unique.append(entry)
    return unique


def _scene_studio(html_text: str, video: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    company = video.get("productionCompany")
    if isinstance(company, list):
        company = company[0] if company else None
    name = ""
    if isinstance(company, dict):
        name = _strip_tags(company.get("name"))
    elif isinstance(company, str):
        name = _strip_tags(company)
    if not name:
        match = re.search(
            r'<a\b[^>]*href\s*=\s*["\']/studio/[^"\']+["\'][^>]*>'
            r"(.*?)</a>", html_text or "", re.S | re.I)
        if match:
            name = _strip_tags(match.group(1))
    return {"name": name} if name else None


def _scene_image(html_text: str, video: Dict[str, Any],
                 base: str) -> Optional[str]:
    image = _meta_content(html_text, "og:image", "twitter:image",
                          "twitter:image:src")
    if not image:
        video_tag = re.search(r"<video\b[^>]*>", html_text or "", re.I)
        if video_tag:
            image = _attr(video_tag.group(0), "poster")
    if not image:
        thumb = video.get("thumbnailUrl")
        if isinstance(thumb, list):
            thumb = thumb[0] if thumb else None
        if isinstance(thumb, dict):
            thumb = thumb.get("url") or thumb.get("contentUrl")
        if isinstance(thumb, str):
            image = thumb
    return _absolute(image, base)


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    canonical = _canonical(html_text, url)
    video = _video_object(html_text) or {}

    title = ""
    match = re.search(r"<h1[^>]*>(.*?)</h1>", html_text or "", re.S | re.I)
    if match:
        title = _strip_tags(match.group(1))
    if not title:
        title = _strip_tags(video.get("name"))
    if not title:
        raise ScraperError("Scene has no title")

    path_match = SCENE_PATH_RE.match(urllib.parse.urlsplit(url).path or "")
    date = _iso_date(video.get("uploadDate"))
    if not date and path_match:
        date = path_match.group("date")

    duration = _iso_duration(video.get("duration"))
    if duration is None:
        length = re.search(
            r'Length</span>\s*<b>\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*</b>',
            html_text or "", re.S | re.I)
        if length:
            duration = _clock_duration(length.group(1))

    details = _strip_tags(video.get("description")) or None
    fragment: Dict[str, Any] = {
        "title": title,
        "details": details,
        "url": canonical,
        "date": date,
        "duration": duration,
        "studio": _scene_studio(html_text, video),
        "performers": _scene_performers(html_text, video, canonical),
        "tags": _scene_tags(html_text, video),
        "image": _scene_image(html_text, video, canonical),
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# Listing card and search parsing
# ---------------------------------------------------------------------------


CARD_RE = re.compile(
    r'<article\b[^>]*class\s*=\s*["\'][^"\']*\bcard\b[^"\']*["\'][^>]*>'
    r"(.*?)</article>", re.S | re.I)


def _parse_card(markup: str) -> Optional[Dict[str, Any]]:
    link_tag = None
    for tag in re.findall(r"<a\b[^>]*>", markup, re.I):
        classes = (_attr(tag, "class") or "").split()
        if "cl" in classes:
            link_tag = tag
            break
    href = _attr(link_tag, "href") if link_tag else None
    if not href:
        for tag in re.findall(r"<a\b[^>]*>", markup, re.I):
            candidate = _attr(tag, "href")
            if candidate and is_scene_url(urllib.parse.urljoin(BASE, candidate)):
                href = candidate
                break
    if not href:
        return None
    url = urllib.parse.urljoin(BASE, href)
    if not is_scene_url(url):
        return None

    title_match = re.search(
        r'<span\b[^>]*class\s*=\s*["\'][^"\']*\btt\b[^"\']*["\'][^>]*>'
        r"(.*?)</span>", markup, re.S | re.I)
    if not title_match:
        return None
    title = _strip_tags(title_match.group(1))
    if not title:
        return None

    path_match = SCENE_PATH_RE.match(urllib.parse.urlsplit(url).path or "")
    result: Dict[str, Any] = {"title": title, "urls": [url]}
    if path_match:
        result["date"] = path_match.group("date")

    duration_match = re.search(
        r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bd\b[^"\']*["\'][^>]*>'
        r"(.*?)</span>", markup, re.S | re.I)
    if duration_match:
        duration = _clock_duration(duration_match.group(1))
        if duration:
            result["duration"] = duration

    by_match = re.search(
        r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bby\b[^"\']*["\'][^>]*>'
        r"(.*?)</p>", markup, re.S | re.I)
    if by_match:
        inner = by_match.group(1)
        studio_match = re.search(r"<span[^>]*>(.*?)</span>", inner,
                                 re.S | re.I)
        studio = _strip_tags(studio_match.group(1)) if studio_match else ""
        if studio:
            result["studio"] = {"name": studio}
        cast_match = re.search(r"<i[^>]*>(.*?)</i>", inner, re.S | re.I)
        if cast_match:
            performers = []
            for name in _strip_tags(cast_match.group(1)).split(","):
                name = name.strip()
                if name:
                    performers.append({"name": name})
            if performers:
                result["performers"] = performers

    image_match = re.search(
        r'<img\b[^>]*\bsrc\s*=\s*["\']([^"\']+)["\']', markup, re.S | re.I)
    if image_match:
        image = _absolute(image_match.group(1), url)
        if image:
            result["image"] = image
    return result


def parse_scene_cards(html_text: str, limit: int = 50) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen = set()
    for card in CARD_RE.finditer(html_text or ""):
        entry = _parse_card(card.group(1))
        if not entry:
            continue
        url = entry["urls"][0]
        if url in seen:
            continue
        seen.add(url)
        results.append(entry)
        if len(results) >= limit:
            break
    return results


def parse_model_cards(html_text: str, limit: int = 50) -> List[Dict[str, Any]]:
    section = ""
    match = re.search(
        r'<ol\b[^>]*class\s*=\s*["\'][^"\']*\brank\b[^"\']*["\'][^>]*>'
        r"(.*?)</ol>", html_text or "", re.S | re.I)
    if match:
        section = match.group(1)
    else:
        section = html_text or ""
    results: List[Dict[str, Any]] = []
    seen = set()
    for item in re.finditer(
            r"<li[^>]*>\s*<a\b([^>]*)>(.*?)</a>", section, re.S | re.I):
        tag, inner = item.groups()
        href = _attr(tag, "href")
        if not href:
            continue
        url = urllib.parse.urljoin(BASE, href)
        if not is_model_url(url):
            continue
        name_match = re.search(r"<b[^>]*>(.*?)</b>", inner, re.S | re.I)
        name = _strip_tags(name_match.group(1) if name_match else inner)
        if not name or url in seen:
            continue
        seen.add(url)
        results.append({"name": name, "urls": [url]})
        if len(results) >= limit:
            break
    return results


# ---------------------------------------------------------------------------
# Fetch and search
# ---------------------------------------------------------------------------


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(url):
        raise ScraperError(f"Not an eros.ws scene URL: {url!r}")
    return parse_scene(http_text(url), url)


def parse_model(html_text: str, url: str) -> Dict[str, Any]:
    canonical = _canonical(html_text, url)
    name = ""
    match = re.search(r"<h1[^>]*>(.*?)</h1>", html_text or "", re.S | re.I)
    if match:
        name = _strip_tags(match.group(1))
    if not name:
        person = _profile_person(html_text) or {}
        name = _strip_tags(person.get("name"))
    if not name:
        raise ScraperError("Performer has no name")
    return {"name": name, "url": canonical}


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Performer URL is empty")
    if not is_model_url(url):
        raise ScraperError(f"Not an eros.ws performer URL: {url!r}")
    return parse_model(http_text(url), url)


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean_text(query)
    if not query:
        return []
    url = f"{BASE}/?" + urllib.parse.urlencode({"s": query})
    return parse_scene_cards(http_text(url), limit=limit)


def search_performers(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean_text(query)
    if not query:
        return []
    url = f"{BASE}/models/?" + urllib.parse.urlencode({"name": query})
    return parse_model_cards(http_text(url), limit=limit)


# ---------------------------------------------------------------------------
# Stash actions
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and is_scene_url(url):
        return fetch_scene(url)

    title = str(payload.get("title") or payload.get("name") or "").strip()
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            path = str(files[0].get("path") or "")
            if path:
                title = os.path.basename(path)
    if not title:
        return {}

    cleaned = clean_title(title) or title
    results = search_scenes(cleaned, limit=20)
    best = _pick_best_title(results, cleaned)
    if not best:
        return {}
    return fetch_scene(best["urls"][0])


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and is_model_url(url):
        return fetch_performer(url)
    name = str(payload.get("name") or "").strip()
    if not name:
        return {}
    results = search_performers(name, limit=20)
    best = _pick_best_title(results, name, keys=("name",))
    if not best:
        return {}
    return fetch_performer(best["urls"][0])


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        return search_scenes(clean_title(name) or name, limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""), limit=20)
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    raise ScraperError(f"Unsupported Stash action: {action}")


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


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    results = search_scenes(clean_title(args.title) or args.title,
                            limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2,
                     ensure_ascii=False))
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
        description="Scrape eros.ws scene and performer metadata.")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (default: EROS_PROXY, EROSWS_PROXY, HTTPS_PROXY, "
             "HTTP_PROXY or ALL_PROXY)")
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

    batch = sub.add_parser("batch", help="Scrape scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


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
            try:
                result = stash_action(args.stash, payload)
            except Exception as exc:
                print(f"error: {exc}", file=sys.stderr)
                result = {}
            print(json.dumps(
                _stash_result(result if result is not None else {}),
                ensure_ascii=False))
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

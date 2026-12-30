#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash scene and performer scraper for bdsmstreak.com.

BDSMStreak serves server-rendered video pages under
``/video/<numeric-id>/<slug>`` (the old ``/playertw/<id>`` embed page links
back to the canonical video URL).  Video pages carry a schema.org
``VideoObject`` JSON-LD block, a ``<video><source>`` direct MP4 URL, a meta
row with category and performer links, and tag chips.  Performer profiles live
at ``/performer/<slug>`` and expose a schema.org ``Person`` block, a bio and a
profile photo.  Name search uses ``/search?q=<query>`` for scenes and
``/performers?q=<query>`` for performers.

Final scene and performer lookups embed artwork as a ``data:`` URI through the
shared image helper.  Search results keep remote thumbnail URLs so Scrape
Orchestrator can display candidate artwork.

Proxy support follows the standard environment Stash runs in:
``BDSMSTREAK_PROXY`` overrides, then ``HTTPS_PROXY``, ``HTTP_PROXY`` and
``ALL_PROXY`` (upper or lower case).  ``NO_PROXY`` is honoured by the shared
HTTP helpers.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

for _base in (Path(__file__).resolve().parent,
              Path(__file__).resolve().parents[1]):
    _shared = _base / "_xscrape_shared"
    if (_shared / "xscrape_common").is_dir():
        if str(_shared) not in sys.path:
            sys.path.insert(0, str(_shared))
        break

from xscrape_common.images import get_image_data_url
from xscrape_common.index import run_index_cli
from xscrape_common.stash import normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.titles import pick_best
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, get_text, normalise_proxy,
    parse_html, proxy_for,
)

try:  # pragma: no cover - optional dependency, fallback uses curl/urllib
    from curl_cffi import requests as _curl_requests
except Exception:  # pragma: no cover
    _curl_requests = None

BASE = "https://v3.bdsmstreak.com"
SITE = "bdsmstreak"
SITE_HOST_RE = re.compile(r"^(?:(?:www|v\d+)\.)?bdsmstreak\.com$", re.I)
TIMEOUT = 30.0
IMAGE_MAX_BYTES = 5 * 1024 * 1024
SEARCH_LIMIT = 20

STASH_ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
)
SEARCH_ACTIONS = ("sceneByName", "performerByName")

SCENE_PATH_RE = re.compile(
    r"^/(?:video|playertw)/(?P<id>\d+)(?:/[^/]*)?/?$", re.I)
EMBED_PATH_RE = re.compile(r"^/playertw/\d+(?:/)?$", re.I)
PERFORMER_PATH_RE = re.compile(
    r"^/performer/(?P<slug>[A-Za-z0-9][A-Za-z0-9._-]*)/?$", re.I)
JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
RESOLUTION_RE = re.compile(
    r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
    r"\b)+\s*$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*(?:[-–—|]\s*)?(?:www\s*[.\-]?\s*)?bdsm[\s\-_.]*streak"
    r"(?:\.com)?\s*$")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _normalise_url(url: Any) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    if text.startswith("//"):
        text = "https:" + text
    elif "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def is_site_url(url: Any) -> bool:
    try:
        host = (urllib.parse.urlsplit(
            _normalise_url(url)).hostname or "").lower()
    except ValueError:
        return False
    return bool(SITE_HOST_RE.match(host))


def _path(value: Any) -> str:
    try:
        return urllib.parse.urlsplit(_normalise_url(value)).path or ""
    except ValueError:
        return ""


def scene_url_parts(url: Any) -> Optional[Tuple[str, bool]]:
    """Return ``(video_id, is_embed)`` for a BDSMStreak video URL."""
    if not is_site_url(url):
        return None
    path = _path(url)
    match = SCENE_PATH_RE.match(path)
    if not match:
        return None
    return match.group("id"), bool(EMBED_PATH_RE.match(path))


def is_scene_url(url: Any) -> bool:
    return scene_url_parts(url) is not None


def is_embed_url(url: Any) -> bool:
    parts = scene_url_parts(url)
    return bool(parts and parts[1])


def performer_slug(value: Any) -> str:
    text = _normalise_url(value)
    if is_site_url(text):
        match = PERFORMER_PATH_RE.match(_path(text))
        if match:
            return match.group("slug").lower()
        return ""
    slug = clean_text(value)
    return slug.lower() if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", slug) else ""


def performer_url(slug: Any) -> str:
    value = performer_slug(slug)
    return BASE + "/performer/" + urllib.parse.quote(value, safe="") if value else ""


def is_performer_url(url: Any) -> bool:
    return bool(performer_slug(url))


def clean_title(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    text = EXTENSION_RE.sub("", text).strip()
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = RESOLUTION_RE.sub("", text)
    text = SITE_NOISE_RE.sub("", text)
    text = re.sub(r"[._]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _payload_urls(payload: Dict[str, Any]) -> List[str]:
    values: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
        elif isinstance(value, list):
            values.extend(
                str(item).strip() for item in value
                if isinstance(item, str) and item.strip())
    return values


def _fragment_title(payload: Dict[str, Any]) -> str:
    for key in ("title", "name", "query"):
        value = clean_text(payload.get(key))
        if value:
            return value
    files = payload.get("files")
    if isinstance(files, list) and files and isinstance(files[0], dict):
        path = files[0].get("path")
        if path:
            return clean_title(Path(str(path)).name)
    return ""


def _json_ld(markup: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for raw in JSON_LD_RE.findall(markup or ""):
        try:
            data = json.loads(raw.strip())
        except (TypeError, ValueError):
            continue
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                items.append(item)
                graph = item.get("@graph")
                if isinstance(graph, list):
                    stack.extend(graph)
            elif isinstance(item, list):
                stack.extend(item)
    return items


def _json_ld_type(items: Sequence[Dict[str, Any]], kind: str
                  ) -> Dict[str, Any]:
    for item in items:
        item_type = item.get("@type")
        if item_type == kind or (
                isinstance(item_type, list) and kind in item_type):
            return item
    return {}


def _duration_seconds(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        number = int(text)
        return number if number > 0 else None
    match = re.fullmatch(
        r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
        text, re.I)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    total = (
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + int(float(seconds or 0))
    )
    return total if total > 0 else None


def _parse_clock(value: Any) -> Optional[int]:
    parts = [part for part in str(value or "").strip().split(":")]
    if len(parts) not in (2, 3) or not all(part.isdigit() for part in parts):
        return None
    numbers = [int(part) for part in parts]
    if len(numbers) == 2:
        return numbers[0] * 60 + numbers[1]
    return numbers[0] * 3600 + numbers[1] * 60 + numbers[2]


def _date_part(value: Any) -> str:
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", str(value or "").strip())
    return match.group(1) if match else ""


def _base_for(url: Any) -> str:
    text = _normalise_url(url)
    parts = urllib.parse.urlsplit(text)
    if parts.scheme and parts.netloc and "bdsmstreak.com" in parts.netloc:
        return "{}://{}".format(parts.scheme, parts.netloc)
    return BASE


# ---------------------------------------------------------------------------
# Image embedding
# ---------------------------------------------------------------------------


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: float = TIMEOUT) -> Tuple[bytes, str]:
    request_headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
        "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
        "Referer": BASE + "/",
    }
    request_headers.update(headers or {})
    proxy = proxy_for(SITE)
    if _curl_requests is not None:
        kwargs: Dict[str, Any] = {
            "impersonate": "chrome",
            "timeout": timeout,
            "headers": request_headers,
            "allow_redirects": True,
        }
        if proxy:
            kwargs["proxies"] = {"http": proxy, "https": proxy}
        try:
            response = _curl_requests.get(url, **kwargs)
            if 200 <= response.status_code < 300:
                return (
                    bytes(response.content or b""),
                    str(response.headers.get("content-type", "")),
                )
            return b"", ""
        except Exception:
            pass
    if shutil.which("curl"):
        command = [
            "curl", "-sSL", "--max-time", str(int(timeout)),
            "-A", request_headers["User-Agent"],
            "-H", "Accept: " + request_headers["Accept"],
            "-H", "Referer: " + request_headers["Referer"],
        ]
        if proxy:
            command.extend(["--proxy", normalise_proxy(proxy) or proxy])
        command.append(url)
        try:
            proc = subprocess.run(command, capture_output=True)
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout, ""
        except OSError:
            pass
    request = urllib.request.Request(url, headers=request_headers)
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler(
            {"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(request, timeout=timeout) as response:
            return (
                response.read(IMAGE_MAX_BYTES + 1),
                response.headers.get("Content-Type", ""),
            )
    except (urllib.error.URLError, OSError):
        return b"", ""


def _embed_image(url: Any, referer: Optional[str] = None) -> Optional[str]:
    if not url:
        return None
    if str(url).casefold().startswith("data:"):
        return str(url)
    return get_image_data_url(
        str(url),
        client=_image_client,
        timeout=TIMEOUT,
        max_bytes=IMAGE_MAX_BYTES,
        referer=referer or BASE + "/",
        base_url=BASE + "/",
    )


# ---------------------------------------------------------------------------
# Scene parsing and fetching
# ---------------------------------------------------------------------------


def first_attr_from_markup(markup: str, attr_name: str,
                           attr_value: str) -> str:
    pattern = re.compile(
        r'<meta\b[^>]*' + re.escape(attr_name) + r'=["\']'
        + re.escape(attr_value) + r'["\'][^>]*content=["\']([^"\']*)["\']|'
        r'<meta\b[^>]*content=["\']([^"\']*)["\'][^>]*'
        + re.escape(attr_name) + r'=["\']' + re.escape(attr_value) + r'["\']',
        re.I | re.S)
    match = pattern.search(markup or "")
    if not match:
        return ""
    return (match.group(1) or match.group(2) or "").strip()


def parse_scene(markup: str, url: Any = None) -> Dict[str, Any]:
    """Convert a BDSMStreak video page into a Stash scene fragment."""
    tree = parse_html(markup)
    if tree is None:
        return {}
    items = _json_ld(markup)
    video = _json_ld_type(items, "VideoObject")
    h1 = tree.xpath("//h1")
    title = clean_text(h1[0].text_content()) if h1 else ""
    if not title:
        title = clean_text(video.get("name"))
    if not title:
        title = clean_text(first_attr_from_markup(markup, "property", "og:title"))
        title = re.sub(r"\s*-\s*Bdsmstreak$", "", title, flags=re.I).strip()
    if not title:
        return {}

    result: Dict[str, Any] = {"title": title}
    parts = scene_url_parts(url) if url else None
    video_id = parts[0] if parts else ""
    if not video_id:
        video_id = first_attr(tree, ["//video[@data-vid]/@data-vid"])
    if video_id:
        result["code"] = str(video_id)

    canonical = first_attr(tree, [
        '//link[@rel="canonical"]/@href',
        '//meta[@property="og:url"]/@content',
    ]) or _normalise_url(url)
    if canonical:
        result["urls"] = [absolute_url(_base_for(url) + "/", canonical)]

    date = _date_part(video.get("uploadDate"))
    if date:
        result["date"] = date
    duration = _duration_seconds(video.get("duration"))
    if duration is None:
        raw_duration = first_attr(tree, ["//video[@data-main-duration]/@data-main-duration"])
        duration = _duration_seconds(raw_duration)
    if duration:
        result["duration"] = duration
    details = clean_text(video.get("description"))
    if details:
        result["details"] = details

    image = (
        clean_text(video.get("thumbnailUrl"))
        or first_attr(tree, ["//video[@poster]/@poster"])
        or first_attr_from_markup(markup, "property", "og:image")
    )
    if image:
        result["image"] = absolute_url(_base_for(url) + "/", image)

    meta_row = None
    if h1:
        sibling = h1[0].getnext()
        while sibling is not None:
            if sibling.tag in ("div", "section") and (
                    sibling.xpath('.//a[contains(@href,"/performer/")]')
                    or sibling.xpath('.//a[contains(@href,"/c/")]')):
                meta_row = sibling
                break
            sibling = sibling.getnext()
    if meta_row is None:
        meta_row = tree

    performers: List[Dict[str, Any]] = []
    seen_performers = set()
    for anchor in meta_row.xpath('.//a[contains(@href,"/performer/")]'):
        name = clean_text(anchor.text_content())
        if not name or name.casefold() in seen_performers:
            continue
        seen_performers.add(name.casefold())
        href = absolute_url(_base_for(url) + "/", anchor.get("href"))
        performer: Dict[str, Any] = {"name": name}
        if is_performer_url(href):
            performer["urls"] = [href]
        performers.append(performer)
    if performers:
        result["performers"] = performers

    tag_names: List[str] = []
    for anchor in meta_row.xpath('.//a[contains(@href,"/c/")]'):
        name = clean_text(anchor.text_content())
        if name:
            tag_names.append(name)
    main_nodes = tree.xpath("//main")
    tag_scope = main_nodes[-1] if main_nodes else tree
    for anchor in tag_scope.xpath(
            './/a[contains(concat(" ", normalize-space(@class), " "), '
            '" v2-tag ")]'):
        name = clean_text(anchor.text_content()).lstrip("#").strip()
        if name:
            tag_names.append(name)
    tags = normalise_tag_list(tag_names) if tag_names else []
    if tags:
        result["tags"] = tags
    return result


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = _normalise_url(value)
    parts = scene_url_parts(url)
    if not parts:
        return {}
    if parts[1]:
        try:
            embed_markup = get_text(url, site=SITE, timeout=TIMEOUT)
        except WebError:
            return {}
        embed_tree = parse_html(embed_markup)
        canonical = first_attr(embed_tree, [
            '//link[@rel="canonical"]/@href',
        ]) if embed_tree is not None else ""
        if canonical and is_scene_url(canonical) and not is_embed_url(canonical):
            url = absolute_url(_base_for(url) + "/", canonical)
    try:
        markup = get_text(url, site=SITE, timeout=TIMEOUT)
    except WebError:
        return {}
    scene = parse_scene(markup, url)
    if scene.get("image"):
        embedded = _embed_image(scene["image"], (scene.get("urls") or [url])[0])
        if embedded:
            scene["image"] = embedded
        else:
            scene.pop("image", None)
    return scene


def parse_search_cards(markup: str, limit: int = SEARCH_LIMIT
                       ) -> List[Dict[str, Any]]:
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    anchors = tree.xpath('//main//a[contains(@href,"/video/")]') or tree.xpath(
        '//a[contains(@href,"/video/")]')
    for anchor in anchors:
        href = absolute_url(BASE + "/", anchor.get("href"))
        if not is_scene_url(href) or is_embed_url(href):
            continue
        key = href.casefold()
        if key in seen:
            continue
        titles = [
            clean_text(node.text_content())
            for node in anchor.xpath(".//h3")
            if clean_text(node.text_content())
        ]
        image_node = anchor.xpath(".//img")
        if not titles and image_node:
            titles = [clean_text(image_node[0].get("alt"))]
        title = titles[0] if titles else ""
        if not title:
            continue
        seen.add(key)
        entry: Dict[str, Any] = {"title": title, "urls": [href]}
        parts = scene_url_parts(href)
        if parts:
            entry["code"] = parts[0]
        image = ""
        if image_node:
            image = (
                image_node[0].get("src")
                or image_node[0].get("data-src")
                or ""
            )
        if image:
            entry["image"] = absolute_url(BASE + "/", image)
        durations = anchor.xpath(".//*[contains(@class,'duration-pill')]")
        if durations:
            duration = _parse_clock(clean_text(durations[0].text_content()))
            if duration:
                entry["duration"] = duration
        results.append(entry)
        if limit and len(results) >= limit:
            break
    return results


def search_scenes(title: Any, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return []
    url = BASE + "/search?" + urllib.parse.urlencode({"q": query})
    try:
        markup = get_text(url, site=SITE, timeout=TIMEOUT)
    except WebError:
        return []
    return parse_search_cards(markup, limit=limit)


def scene_for_title(title: Any, limit: int = SEARCH_LIMIT) -> Dict[str, Any]:
    cleaned = clean_title(title)
    if not cleaned:
        return {}
    results = search_scenes(cleaned, limit=limit)
    best = pick_best(results, cleaned, keys=("title",))
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        scene = fetch_scene(url)
        if scene:
            return scene
    return best


def scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _payload_urls(payload):
        if is_scene_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    title = _fragment_title(payload)
    if title:
        return scene_for_title(title)
    return {}


# ---------------------------------------------------------------------------
# Performer parsing and fetching
# ---------------------------------------------------------------------------


def parse_performer(markup: str, url: Any = None) -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    person = _json_ld_type(_json_ld(markup), "Person")
    h1 = tree.xpath("//h1")
    name = clean_text(h1[0].text_content()) if h1 else ""
    if not name:
        name = clean_text(person.get("name"))
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    canonical = (
        first_attr(tree, ['//link[@rel="canonical"]/@href'])
        or clean_text(person.get("url"))
        or _normalise_url(url)
    )
    if canonical:
        result["urls"] = [absolute_url(_base_for(url) + "/", canonical)]
    image = (
        clean_text(person.get("image"))
        or first_attr(tree, ['.//img[contains(@src,"/media/models/")]/@src'])
    )
    if image:
        result["images"] = [absolute_url(_base_for(url) + "/", image)]
    details = ""
    if h1:
        header = h1[0].xpath("ancestor::header[1]")
        if header:
            for node in header[0].xpath(
                    './/div[contains(@class,"leading-relaxed")]/p'):
                text = clean_text(node.text_content())
                if text and not text.casefold().startswith("most watched:"):
                    details = text
                    break
    if not details:
        details = clean_text(person.get("description"))
    if details:
        result["details"] = details
    return result


def fetch_performer(value: Any) -> Dict[str, Any]:
    slug = performer_slug(value)
    if not slug:
        return {}
    url = performer_url(slug)
    if is_site_url(value):
        url = absolute_url(_base_for(value) + "/", "/performer/" + slug)
    try:
        markup = get_text(url, site=SITE, timeout=TIMEOUT)
    except WebError:
        return {}
    performer = parse_performer(markup, url)
    if performer.get("images"):
        embedded = _embed_image(
            performer["images"][0], (performer.get("urls") or [url])[0])
        if embedded:
            performer["images"] = [embedded]
        else:
            performer.pop("images", None)
    return performer


def parse_performer_cards(markup: str, limit: int = SEARCH_LIMIT
                          ) -> List[Dict[str, Any]]:
    tree = parse_html(markup)
    if tree is None:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    anchors = tree.xpath(
        '//a[contains(concat(" ", normalize-space(@class), " "), " perf-card ")]')
    if not anchors:
        anchors = tree.xpath('//a[contains(@href,"/performer/")]')
    for anchor in anchors:
        href = absolute_url(BASE + "/", anchor.get("href"))
        if not is_performer_url(href):
            continue
        key = href.casefold()
        if key in seen:
            continue
        names = [
            clean_text(node.text_content())
            for node in anchor.xpath(
                './/*[contains(@class,"perf-name")]')
            if clean_text(node.text_content())
        ]
        img = anchor.xpath(".//img")
        if not names and img:
            names = [clean_text(img[0].get("alt"))]
        name = names[0] if names else ""
        if not name:
            continue
        seen.add(key)
        entry: Dict[str, Any] = {"name": name, "urls": [href]}
        if img:
            image = img[0].get("src") or img[0].get("data-src") or ""
            if image:
                entry["images"] = [absolute_url(BASE + "/", image)]
        results.append(entry)
        if limit and len(results) >= limit:
            break
    return results


def search_performers(name: Any, limit: int = SEARCH_LIMIT
                      ) -> List[Dict[str, Any]]:
    query = clean_text(name)
    if not query:
        return []
    url = BASE + "/performers?" + urllib.parse.urlencode({"q": query})
    try:
        markup = get_text(url, site=SITE, timeout=TIMEOUT)
    except WebError:
        return []
    return parse_performer_cards(markup, limit=limit)


def performer_for_name(name: Any) -> Dict[str, Any]:
    cleaned = clean_text(name)
    if not cleaned:
        return {}
    results = search_performers(cleaned)
    best = pick_best(results, cleaned, keys=("name",))
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        performer = fetch_performer(url)
        if performer:
            return performer
    return best


def performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _payload_urls(payload):
        if is_performer_url(url):
            performer = fetch_performer(url)
            if performer:
                return performer
    name = clean_text(
        payload.get("name") or payload.get("title") or payload.get("query"))
    if name:
        return performer_for_name(name)
    return {}


# ---------------------------------------------------------------------------
# Action dispatch and standalone CLI
# ---------------------------------------------------------------------------


def run_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene((_payload_urls(payload) or [""])[0])
    if action == "sceneByName":
        return search_scenes(payload.get("name") or payload.get("title") or "")
    if action == "sceneByFragment":
        return scene_from_fragment(payload)
    if action == "sceneByQueryFragment":
        return scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer((_payload_urls(payload) or [""])[0])
    if action == "performerByName":
        return search_performers(payload.get("name") or payload.get("title") or "")
    if action == "performerByFragment":
        return performer_from_fragment(payload)
    raise ValueError("unsupported operation: {}".format(action))


def _index_entries(index_url: str, timeout: float, limit: Optional[int],
                   kind: str) -> List[Dict[str, str]]:
    if kind == "performer":
        page_url = index_url or (BASE + "/performers")
        if "/performers" not in page_url:
            page_url = BASE + "/performers"
        markup = get_text(page_url, site=SITE, timeout=timeout or TIMEOUT)
        cards = parse_performer_cards(markup, limit=limit or 0)
        return [
            {"url": card["urls"][0], "title": card["name"]}
            for card in cards
            if card.get("urls") and card.get("name")
        ]
    page_url = index_url or (BASE + "/")
    markup = get_text(page_url, site=SITE, timeout=timeout or TIMEOUT)
    cards = parse_search_cards(markup, limit=limit or 0)
    return [
        {"url": card["urls"][0], "title": card["title"]}
        for card in cards
        if card.get("urls") and card.get("title")
    ]


def _cmd_scene(args: argparse.Namespace) -> int:
    result = fetch_scene(args.target)
    if not result:
        print("No scene found.", file=sys.stderr)
        return 1
    print(json.dumps(normalise_stash_result(result), indent=2,
                     ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    results = search_scenes(args.title, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(normalise_stash_result(results), indent=2,
                     ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    result = fetch_performer(args.target)
    if not result:
        print("No performer found.", file=sys.stderr)
        return 1
    print(json.dumps(normalise_stash_result(result), indent=2,
                     ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    results = search_performers(args.name, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(normalise_stash_result(results), indent=2,
                     ensure_ascii=False))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        print("Could not read {}: {}".format(args.input, exc),
              file=sys.stderr)
        return 1
    out = sys.stdout if args.out in (None, "-") else open(
        args.out, "w", encoding="utf-8")
    ok = failed = 0
    try:
        for target in targets:
            if target.startswith("#"):
                continue
            result = (
                fetch_performer(target) if is_performer_url(target)
                else fetch_scene(target)
            )
            if not result:
                failed += 1
                print("skip {}".format(target), file=sys.stderr)
                continue
            out.write(json.dumps(
                normalise_stash_result(result), ensure_ascii=False) + "\n")
            ok += 1
    finally:
        if out is not sys.stdout:
            out.close()
    print("wrote {} result(s), skipped {}".format(ok, failed),
          file=sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape BDSMStreak metadata (Stash-compatible).")
    parser.add_argument(
        "--stash",
        choices=STASH_ACTIONS,
        help="Run as a Stash script scraper (JSON on stdin/stdout)",
    )
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=SEARCH_LIMIT)
    search.set_defaults(func=_cmd_search)
    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=SEARCH_LIMIT)
    performers.set_defaults(func=_cmd_performers)
    batch = sub.add_parser("batch", help="Scrape many URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(
        arguments, __file__, entries_provider=_index_entries)
    if index_result is not None:
        return index_result
    parser = build_parser()
    args = parser.parse_args(arguments)
    if args.stash:
        try:
            payload = json.load(sys.stdin)
        except json.JSONDecodeError as error:
            print("ERROR: invalid Stash input JSON: {}".format(error),
                  file=sys.stderr)
            return 1
        if not isinstance(payload, dict):
            print("ERROR: Stash input must be a JSON object", file=sys.stderr)
            return 1
        search_action = args.stash in SEARCH_ACTIONS
        try:
            result = run_action(args.stash, payload)
        except Exception as error:  # keep Stash batches alive on failure
            print("ERROR: operation {} failed: {}".format(args.stash, error),
                  file=sys.stderr)
            result = None
        if result is None:
            result = [] if search_action else {}
        print(json.dumps(
            normalise_stash_result(result), ensure_ascii=False))
        return 0
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

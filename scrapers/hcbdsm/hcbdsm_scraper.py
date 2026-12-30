#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash scene and performer scraper for hcbdsm.com.

hcBDSM is a Next.js BDSM tube.  Scene pages live at
``/video/<numeric-id>/<slug>/`` and embed players at ``/embed/<numeric-id>/``.
The site exposes a public JSON API that carries the clean scene metadata:

* ``/api/videos/<id>`` for a scene (title, description, duration, date,
  artwork, direct MP4 URL, categories, tags, models and an optional site/studio)
* ``/api/search?q=<query>`` for title search
* ``/api/videos?sort=newest&per_page=<n>`` for latest scene discovery

Performer profiles live at ``/models/<slug>/`` and are server-rendered with a
schema.org ``Person`` JSON-LD block, a full biography and a profile photo.  The
site has no model-search API, so performer lookup tries the direct slug first
and falls back to scanning the paginated ``/models/`` index.

Proxy support follows the standard environment Stash runs in:
``HCBDSM_PROXY`` overrides, then ``HTTPS_PROXY``, ``HTTP_PROXY`` and
``ALL_PROXY`` (upper or lower case).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

for _base in (Path(__file__).resolve().parent,
              Path(__file__).resolve().parents[1]):
    _shared = _base / "_xscrape_shared"
    if (_shared / "xscrape_common").is_dir():
        if str(_shared) not in sys.path:
            sys.path.insert(0, str(_shared))
        break

from xscrape_common.index import run_index_cli
from xscrape_common.stash import normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.titles import (
    normalise_title, pick_best, title_match_score,
)
from xscrape_common.web import (
    WebError, clean_text, get_json, get_text, parse_html,
)

BASE = "https://hcbdsm.com"
SITE = "hcbdsm"
SITE_HOSTS = {"hcbdsm.com", "www.hcbdsm.com"}
TIMEOUT = 30.0
SEARCH_LIMIT = 20
MAX_MODEL_PAGES = 100
MODEL_FETCH_WORKERS = 4

SCENE_PATH_RE = re.compile(r"^/(?:video|embed)/(?P<id>\d+)(?:/|$)")
MODEL_PATH_RE = re.compile(r"^/models/(?P<slug>[^/]+)/?$")
PAGE_PATH_RE = re.compile(r"^/models/(?P<page>\d+)/?$")
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
RESOLUTION_RE = re.compile(
    r"(?i)[\s\-–_\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
    r"[\s\]\)\}]*$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*(?:[-–—|]\s*)?(?:www\.)?hc[\s_.-]*bdsm(?:\.com)?\s*$")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")
ISO_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$", re.I)

SEARCH_STOPWORDS = {
    "a", "an", "and", "about", "after", "again", "at", "before", "by",
    "clip", "com", "for", "from", "full", "hd", "her", "him", "his", "in",
    "into", "it", "more", "much", "of", "off", "on", "onto", "or", "our",
    "out", "over", "porn", "scene", "she", "than", "that", "the", "their",
    "them", "then", "they", "this", "to", "under", "very", "video", "when",
    "while", "with", "xxx", "you", "your",
}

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


# ---------------------------------------------------------------------------
# URL and text helpers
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


def _absolute(value: Any, base: str = BASE + "/") -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith("//"):
        text = "https:" + text
    if text.startswith(("http://", "https://", "data:")):
        return text
    return urllib.parse.urljoin(base, text)


def is_site_url(url: Any) -> bool:
    try:
        host = (urllib.parse.urlsplit(
            _normalise_url(url)).hostname or "").lower()
    except ValueError:
        return False
    return host in SITE_HOSTS


def scene_id_from_url(url: Any) -> str:
    if not is_site_url(url):
        return ""
    try:
        path = urllib.parse.urlsplit(_normalise_url(url)).path or ""
    except ValueError:
        return ""
    match = SCENE_PATH_RE.match(path)
    return match.group("id") if match else ""


def is_scene_url(url: Any) -> bool:
    return bool(scene_id_from_url(url))


def performer_slug(url: Any) -> str:
    if not is_site_url(url):
        return ""
    try:
        path = urllib.parse.urlsplit(_normalise_url(url)).path or ""
    except ValueError:
        return ""
    match = MODEL_PATH_RE.match(path)
    if not match:
        return ""
    slug = urllib.parse.unquote(match.group("slug") or "").strip().strip("/")
    if not slug or slug.isdigit():
        return ""
    return slug


def is_performer_url(url: Any) -> bool:
    return bool(performer_slug(url))


def performer_url(slug: Any) -> str:
    text = clean_text(slug)
    if not text:
        return ""
    return "{}/models/{}/".format(
        BASE, urllib.parse.quote(text.strip("/"), safe=""))


def _slugify_name(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = text.encode("ascii", "ignore").decode("ascii").casefold()
    text = text.replace("'", "").replace("\u2019", "")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def clean_title(value: Any) -> str:
    text = clean_text(value)
    text = EXTENSION_RE.sub("", text)
    text = SITE_NOISE_RE.sub("", text)
    text = RESOLUTION_RE.sub("", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _query_variants(title: Any) -> List[str]:
    cleaned = clean_title(title)
    if not cleaned:
        return []
    punct = " ".join(re.findall(r"[A-Za-z0-9]+", cleaned))
    tokens = punct.split()
    significant = [
        word for word in tokens
        if len(word) >= 2 and word.casefold() not in SEARCH_STOPWORDS
    ]
    candidates = [
        cleaned,
        punct,
        " ".join(significant),
        " ".join(significant[:6]),
    ]
    result: List[str] = []
    seen = set()
    for candidate in candidates:
        text = " ".join(candidate.split())
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _date_value(value: Any) -> str:
    match = ISO_DATE_RE.search(str(value or ""))
    if not match:
        return ""
    return "{}-{}-{}".format(*match.groups())


def _duration_seconds(value: Any) -> Optional[int]:
    if isinstance(value, bool) or value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        total = int(round(float(value)))
        return total if total > 0 else None
    text = clean_text(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        total = int(round(float(text)))
        return total if total > 0 else None
    match = DURATION_RE.fullmatch(text)
    if match:
        days, hours, minutes, seconds = match.groups()
        total = int(round(
            int(days or 0) * 86400 + int(hours or 0) * 3600
            + int(minutes or 0) * 60 + float(seconds or 0)))
        return total if total > 0 else None
    if ":" in text:
        try:
            total = 0
            for part in text.split(":"):
                total = total * 60 + int(part)
        except ValueError:
            return None
        return total if total > 0 else None
    return None


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def _http_json(url: str, *, timeout: float = TIMEOUT,
               referer: Optional[str] = None) -> Any:
    return get_json(
        url, site=SITE, timeout=timeout,
        headers={"Accept": "application/json, text/plain, */*"},
        referer=referer or BASE + "/")


def _http_text(url: str, *, timeout: float = TIMEOUT,
               referer: Optional[str] = None) -> str:
    return get_text(url, site=SITE, timeout=timeout,
                    referer=referer or BASE + "/")


# ---------------------------------------------------------------------------
# Scene parsing and API access
# ---------------------------------------------------------------------------


def _canonical_scene_url(data: Dict[str, Any]) -> str:
    path = clean_text(data.get("path"))
    if path:
        return urllib.parse.urljoin(BASE + "/", path)
    video_id = data.get("id")
    slug = clean_text(data.get("slug"))
    if video_id not in (None, ""):
        if slug:
            return "{}/video/{}/{}/".format(BASE, video_id, slug)
        return "{}/video/{}/".format(BASE, video_id)
    return ""


def parse_video_payload(payload: Any) -> Dict[str, Any]:
    """Turn an ``/api/videos/<id>`` payload into a Stash scene fragment."""
    data = payload
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        data = payload["data"]
    if not isinstance(data, dict):
        return {}
    title = clean_text(data.get("title"))
    if not title:
        return {}

    result: Dict[str, Any] = {"title": title}
    video_id = data.get("id")
    if video_id not in (None, ""):
        result["code"] = str(video_id)

    canonical = _canonical_scene_url(data)
    if canonical:
        result["urls"] = [canonical]

    description = clean_text(data.get("description"))
    if description:
        result["details"] = description

    date = _date_value(data.get("published_at") or data.get("uploaded_at"))
    if date:
        result["date"] = date

    duration = _duration_seconds(data.get("duration"))
    if duration:
        result["duration"] = duration

    image = (
        clean_text(data.get("cover"))
        or clean_text(data.get("hero_image"))
        or clean_text(data.get("cover_alt"))
    )
    if image:
        result["image"] = _absolute(image, canonical or BASE + "/")

    performers: List[Dict[str, Any]] = []
    seen_performers = set()
    for item in data.get("models") or []:
        if not isinstance(item, dict):
            continue
        name = clean_text(item.get("name"))
        if not name or name.casefold() in seen_performers:
            continue
        seen_performers.add(name.casefold())
        entry: Dict[str, Any] = {"name": name}
        slug = clean_text(item.get("url"))
        if slug:
            entry["urls"] = [performer_url(slug)]
        performers.append(entry)
    if performers:
        result["performers"] = performers

    site = data.get("site")
    studio: Optional[Dict[str, Any]] = None
    if isinstance(site, dict) and clean_text(site.get("name")):
        studio = {"name": clean_text(site.get("name"))}
        site_slug = clean_text(site.get("url"))
        if site_slug:
            studio["urls"] = [
                "{}/sites/{}/".format(
                    BASE, urllib.parse.quote(site_slug.strip("/"), safe=""))]
    elif isinstance(site, str) and clean_text(site):
        studio = {"name": clean_text(site)}
    if studio:
        result["studio"] = studio

    tag_names: List[str] = []
    for key in ("categories", "tags"):
        for item in data.get(key) or []:
            if isinstance(item, dict):
                name = clean_text(item.get("name"))
            else:
                name = clean_text(item)
            if name:
                tag_names.append(name)
    tags = normalise_tag_list(tag_names)
    if tags:
        result["tags"] = tags
    return result


def fetch_scene(value: Any) -> Dict[str, Any]:
    video_id = scene_id_from_url(value)
    if not video_id:
        return {}
    url = "{}/api/videos/{}".format(BASE, video_id)
    try:
        payload = _http_json(url, referer=_normalise_url(value))
    except WebError as error:
        if error.status == 404:
            return {}
        raise
    return parse_video_payload(payload)


def parse_search_row(row: Any) -> Dict[str, Any]:
    if not isinstance(row, dict):
        return {}
    title = clean_text(row.get("title"))
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    if row.get("id") not in (None, ""):
        result["code"] = str(row["id"])
    url = _canonical_scene_url(row)
    if url:
        result["urls"] = [url]
    image = clean_text(row.get("cover")) or clean_text(
        row.get("hero_image"))
    if image:
        result["image"] = _absolute(image, url or BASE + "/")
    date = _date_value(row.get("published_at"))
    if date:
        result["date"] = date
    duration = _duration_seconds(row.get("duration"))
    if duration:
        result["duration"] = duration
    return result


def _search_api(query: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    if not query:
        return []
    url = "{}/api/search?{}".format(
        BASE, urllib.parse.urlencode({"q": query, "per_page": limit}))
    try:
        payload = _http_json(url)
    except WebError:
        return []
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _search_rows_to_results(rows: Iterable[Dict[str, Any]],
                            limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen = set()
    for row in rows:
        item = parse_search_row(row)
        if not item:
            continue
        key = ((item.get("urls") or [""])[0]
               or item.get("code") or item["title"]).casefold()
        if key in seen:
            continue
        seen.add(key)
        results.append(item)
        if limit and len(results) >= limit:
            break
    return results


def search_scenes(title: Any, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    for query in _query_variants(title):
        results = _search_rows_to_results(
            _search_api(query, limit=limit), limit=limit)
        if results:
            return results
    return []


def scene_for_title(title: Any, limit: int = SEARCH_LIMIT) -> Dict[str, Any]:
    cleaned = clean_title(title)
    if not cleaned:
        return {}
    for query in _query_variants(title):
        results = _search_rows_to_results(
            _search_api(query, limit=limit), limit=limit)
        best = pick_best(results, cleaned, keys=("title",))
        if not best:
            continue
        url = (best.get("urls") or [""])[0]
        if url:
            scene = fetch_scene(url)
            if scene:
                return scene
        return best
    return {}


# ---------------------------------------------------------------------------
# Performer parsing, listing and search
# ---------------------------------------------------------------------------


def _json_ld_objects(tree: Any) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    if tree is None:
        return objects
    for raw in tree.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            continue
        stack: List[Any] = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                objects.append(item)
                for value in item.values():
                    if isinstance(value, (dict, list)):
                        stack.append(value)
    return objects


def _ld_type(objects: Iterable[Dict[str, Any]], wanted: str) -> Dict[str, Any]:
    for item in objects:
        value = item.get("@type")
        types = value if isinstance(value, list) else [value]
        if any(str(kind).casefold() == wanted.casefold() for kind in types):
            return item
    return {}


def _image_value(value: Any) -> str:
    if isinstance(value, list):
        for item in value:
            text = _image_value(item)
            if text:
                return text
        return ""
    if isinstance(value, dict):
        return (
            clean_text(value.get("url"))
            or clean_text(value.get("contentUrl"))
        )
    return clean_text(value)


def parse_performer(markup: str, url: Any = None) -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    person = _ld_type(_json_ld_objects(tree), "Person")
    name = clean_text(person.get("name"))
    if not name:
        name = clean_text(" ".join(tree.xpath("//h1//text()")))
    if not name:
        return {}

    result: Dict[str, Any] = {"name": name}
    canonical = (
        clean_text(person.get("url"))
        or clean_text(" ".join(tree.xpath(
            '//link[@rel="canonical"]/@href')))
        or (_normalise_url(url) if is_performer_url(url) else "")
    )
    if canonical:
        canonical = _absolute(canonical)
        result["urls"] = [canonical]

    image = _image_value(person.get("image")) or clean_text(
        " ".join(tree.xpath('//meta[@property="og:image"]/@content')))
    if image:
        result["images"] = [
            _absolute(image, canonical or BASE + "/")]

    paragraphs: List[str] = []
    for node in tree.xpath(
            '//div[contains(concat(" ", normalize-space(@class), " "), '
            '" max-w-3xl ")]//p'):
        text = clean_text(node.text_content())
        if not text:
            continue
        if text.casefold().startswith("often seen with"):
            continue
        paragraphs.append(text)
    details = "\n\n".join(paragraphs) or clean_text(
        person.get("description"))
    if details:
        result["details"] = details
    return result


def fetch_performer(value: Any) -> Dict[str, Any]:
    slug = performer_slug(value)
    if not slug:
        return {}
    url = performer_url(slug)
    try:
        markup = _http_text(url, referer=url)
    except WebError as error:
        if error.status == 404:
            return {}
        raise
    return parse_performer(markup, url)


def parse_models_page(markup: str) -> Tuple[List[Dict[str, Any]], int]:
    tree = parse_html(markup)
    if tree is None:
        return [], 0
    cards: List[Dict[str, Any]] = []
    seen = set()
    for anchor in tree.xpath('//main//a[starts-with(@href, "/models/")]'):
        href = str(anchor.get("href") or "").strip()
        if not href:
            continue
        url = _absolute(href)
        slug = performer_slug(url)
        if not slug:
            continue
        key = url.casefold()
        if key in seen:
            continue
        alt = anchor.xpath(".//img/@alt")
        name = clean_text(alt[0]) if alt else ""
        if not name:
            spans = [
                clean_text(" ".join(span.xpath(".//text()")))
                for span in anchor.xpath(".//span[not(.//span)]")
            ]
            spans = [
                item for item in spans
                if item and not re.fullmatch(r"[\d,\s]+videos?", item, re.I)
            ]
            name = spans[0] if spans else ""
        if not name:
            continue
        card: Dict[str, Any] = {
            "name": name,
            "urls": [performer_url(slug)],
        }
        src = anchor.xpath(".//img/@src")
        if src and clean_text(src[0]):
            card["images"] = [_absolute(clean_text(src[0]))]
        seen.add(key)
        cards.append(card)

    max_page = 1
    for href in tree.xpath('//a[starts-with(@href, "/models/")]/@href'):
        match = PAGE_PATH_RE.match(str(href or "").strip())
        if match:
            max_page = max(max_page, int(match.group("page")))
    return cards, max_page


def _fetch_models_page(page: int) -> Tuple[List[Dict[str, Any]], int]:
    number = max(1, int(page))
    url = "{}/models/".format(BASE)
    if number > 1:
        url = "{}/models/{}/".format(BASE, number)
    try:
        markup = _http_text(url, referer=BASE + "/models/")
    except WebError as error:
        if error.status == 404:
            return [], 0
        raise
    return parse_models_page(markup)


def _performer_search_card(performer: Dict[str, Any]) -> Dict[str, Any]:
    card: Dict[str, Any] = {"name": performer["name"]}
    if performer.get("urls"):
        card["urls"] = list(performer["urls"])
    if performer.get("images"):
        card["images"] = list(performer["images"])
    return card


def _performer_matches(cards: Iterable[Dict[str, Any]],
                       query: str) -> List[Dict[str, Any]]:
    wanted = normalise_title(query)
    exact: List[Dict[str, Any]] = []
    scored: List[Tuple[float, int, Dict[str, Any]]] = []
    for index, card in enumerate(cards):
        name = card.get("name") or ""
        if normalise_title(name) == wanted:
            exact.append(card)
            continue
        score = title_match_score(name, query)
        if score >= 0.7:
            scored.append((score, index, card))
    if exact:
        return exact[:1]
    scored.sort(key=lambda item: (-item[0], item[1]))
    results: List[Dict[str, Any]] = []
    seen = set()
    for _score, _index, card in scored:
        key = card["urls"][0] if card.get("urls") else card["name"]
        if key.casefold() in seen:
            continue
        seen.add(key.casefold())
        results.append(card)
    return results


def search_performers(name: Any, limit: int = SEARCH_LIMIT
                      ) -> List[Dict[str, Any]]:
    query = clean_text(name)
    if not query:
        return []

    slug = _slugify_name(query)
    if slug and not slug.isdigit():
        try:
            performer = fetch_performer(performer_url(slug))
        except WebError:
            performer = {}
        if performer and normalise_title(
                performer.get("name")) == normalise_title(query):
            return [_performer_search_card(performer)]

    try:
        first_cards, max_page = _fetch_models_page(1)
    except WebError:
        return []
    exact = _performer_matches(first_cards, query)
    if exact and normalise_title(exact[0].get("name")) == \
            normalise_title(query):
        return exact[:1]

    all_cards: List[Dict[str, Any]] = list(first_cards)
    last_page = min(max_page, MAX_MODEL_PAGES)
    if last_page > 1:
        futures = {}
        with ThreadPoolExecutor(max_workers=MODEL_FETCH_WORKERS) as pool:
            for page in range(2, last_page + 1):
                futures[pool.submit(_fetch_models_page, page)] = page
            for future in as_completed(futures):
                try:
                    cards, _ = future.result()
                except Exception:
                    continue
                all_cards.extend(cards)

    matches = _performer_matches(all_cards, query)
    return matches[:limit] if limit else matches


def performer_for_name(name: Any) -> Dict[str, Any]:
    query = clean_text(name)
    if not query:
        return {}
    slug = _slugify_name(query)
    if slug and not slug.isdigit():
        try:
            performer = fetch_performer(performer_url(slug))
        except WebError:
            performer = {}
        if performer and normalise_title(
                performer.get("name")) == normalise_title(query):
            return performer

    results = search_performers(query)
    best = pick_best(results, query, keys=("name",))
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        try:
            performer = fetch_performer(url)
        except WebError:
            performer = {}
        if performer:
            return performer
    return best


# ---------------------------------------------------------------------------
# Stash actions and fragments
# ---------------------------------------------------------------------------


def _payload_urls(payload: Dict[str, Any]) -> List[str]:
    values: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
        elif isinstance(value, list):
            values.extend(str(item).strip() for item in value
                          if str(item).strip())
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


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _payload_urls(payload):
        if is_scene_url(url):
            scene = fetch_scene(url)
            if scene:
                return scene
    title = _fragment_title(payload)
    if title:
        return scene_for_title(title)
    return {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _payload_urls(payload):
        if is_performer_url(url):
            performer = fetch_performer(url)
            if performer:
                return performer
    name = _fragment_title(payload)
    if name:
        return performer_for_name(name)
    return {}


def run_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url") or "")
    if action == "sceneByName":
        return search_scenes(payload.get("name") or payload.get("title") or "")
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url") or "")
    if action == "performerByName":
        return search_performers(
            payload.get("name") or payload.get("title") or "")
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    raise ValueError("unsupported operation: {}".format(action))


# ---------------------------------------------------------------------------
# Index discovery
# ---------------------------------------------------------------------------


def _index_entries(_index_url: str, timeout: float, limit: Optional[int],
                   kind: str) -> List[Dict[str, str]]:
    if kind == "performer":
        try:
            cards, _max_page = _fetch_models_page(1)
        except WebError:
            return []
        entries = [
            {"url": card["urls"][0], "title": card["name"]}
            for card in cards if card.get("urls")
        ]
        return entries[:limit] if limit else entries

    per_page = min(limit or 24, 50)
    url = "{}/api/videos?{}".format(
        BASE, urllib.parse.urlencode({
            "sort": "newest", "page": 1, "per_page": per_page}))
    try:
        payload = _http_json(url, timeout=timeout)
    except WebError:
        return []
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    entries: List[Dict[str, str]] = []
    seen = set()
    for row in rows:
        item = parse_search_row(row)
        url_value = (item.get("urls") or [""])[0]
        if not url_value or url_value in seen:
            continue
        seen.add(url_value)
        entries.append({"url": url_value, "title": item["title"]})
    return entries[:limit] if limit else entries


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _stash_result(value: Any) -> Any:
    return normalise_stash_result(value)


def main(argv: Optional[Sequence[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(
        arguments, __file__, entries_provider=_index_entries)
    if index_result is not None:
        return index_result

    parser = argparse.ArgumentParser(
        description="Scrape hcBDSM metadata for Stash script scrapers.")
    parser.add_argument("--stash", required=True, choices=STASH_ACTIONS)
    args = parser.parse_args(arguments)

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
    except Exception as error:  # keep Stash batches alive
        print("ERROR: operation {} failed: {}".format(args.stash, error),
              file=sys.stderr)
        result = None
    if result is None:
        result = [] if search_action else {}
    print(json.dumps(_stash_result(result), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

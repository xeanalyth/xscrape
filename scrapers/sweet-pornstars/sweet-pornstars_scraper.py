#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash scene, gallery and performer scraper for sweet-pornstars.com.

Sweet Pornstars is a React single-page index of pornstar scene photo
galleries.  The rendered HTML is an empty application shell, so metadata comes
from the site's public JSON API:

* scene/gallery detail: ``/api/scene/<model-slug>/<scene-slug>/``
* scene search: ``/api/search/scenes/?q=<query>``
* latest scenes index: ``/api/filter/scenes/?o=-date_added&page=1``
* female performer profile: ``/api/model/<slug>/``
* male performer profile: ``/api/actor/<slug>/``
* performer search: ``/api/search/models/?q=<query>`` and
  ``/api/filter/actors/?o=-date_added&q=<query>``

The site indexes photo galleries copied from third-party studios; it does not
host its own video stream, so this package is metadata-only and has no yt-dlp
extractor.

Final scene and performer lookups embed artwork as a ``data:`` URI through the
shared image helper.  Search results keep remote thumbnail URLs so Scrape
Orchestrator can display candidate artwork.

Proxy support follows the standard environment Stash runs in:
``SWEET_PORNSTARS_PROXY`` overrides, then ``HTTPS_PROXY``, ``HTTP_PROXY`` and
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
    WebError, get_json, normalise_proxy, proxy_for,
)

try:  # pragma: no cover - optional dependency, fallback uses urllib
    from curl_cffi import requests as _curl_requests
except Exception:  # pragma: no cover
    _curl_requests = None

BASE = "https://sweet-pornstars.com"
SITE = "sweet-pornstars"
SITE_HOSTS = {"sweet-pornstars.com", "www.sweet-pornstars.com"}
TIMEOUT = 30.0
IMAGE_MAX_BYTES = 5 * 1024 * 1024
SEARCH_LIMIT = 20

RESERVED_SEGMENTS = {
    "actors", "api", "assets", "browserconfig.xml", "cat", "categories",
    "category", "co-star", "favicon.ico", "feedback", "manifest.json",
    "niches", "porn-sites", "pornstars", "redirect", "robots.txt", "scene",
    "scenes", "search", "site", "sitemap.xml", "static", "tags", "2257",
}

EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
RESOLUTION_RE = re.compile(
    r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
    r"\b)+\s*$")
SITE_SUFFIX_RE = re.compile(
    r"(?i)\s*(?:[-–—|]\s*)?(?:www\s*[.\-]?\s*)?sweet[\s\-_.]*"
    r"pornstars(?:\.com)?\s*$")
DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")

STASH_ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "galleryByURL",
    "galleryByFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
)
SEARCH_ACTIONS = ("sceneByName", "performerByName")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").split())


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


def _path_segments(url: Any) -> Optional[List[str]]:
    if not is_site_url(url):
        return None
    try:
        path = urllib.parse.urlsplit(_normalise_url(url)).path or ""
    except ValueError:
        return None
    return [
        urllib.parse.unquote(segment)
        for segment in path.split("/")
        if segment
    ]


def scene_url_parts(url: Any) -> Optional[Tuple[str, str]]:
    segments = _path_segments(url)
    if not segments or len(segments) != 2:
        return None
    model_slug, scene_slug = segments[0].lower(), segments[1].lower()
    if model_slug in RESERVED_SEGMENTS or scene_slug in RESERVED_SEGMENTS:
        return None
    if not model_slug or not scene_slug:
        return None
    return model_slug, scene_slug


def performer_url_parts(url: Any) -> Optional[Tuple[str, str]]:
    """Return ``(kind, slug)`` where kind is ``model`` or ``actor``."""
    segments = _path_segments(url)
    if not segments:
        return None
    if len(segments) == 2 and segments[0].lower() == "actors":
        slug = segments[1].lower()
        if slug and slug not in RESERVED_SEGMENTS:
            return "actor", slug
        return None
    if len(segments) == 1:
        slug = segments[0].lower()
        if slug and slug not in RESERVED_SEGMENTS:
            return "model", slug
    return None


def is_scene_url(url: Any) -> bool:
    return scene_url_parts(url) is not None


def is_gallery_url(url: Any) -> bool:
    return is_scene_url(url)


def is_performer_url(url: Any) -> bool:
    return performer_url_parts(url) is not None


def _scene_url_for(model_slug: Any, scene_slug: Any) -> str:
    model = _clean_text(model_slug).lower()
    slug = _clean_text(scene_slug).lower()
    if not model or not slug:
        return ""
    return "{}/{}/{}/".format(
        BASE,
        urllib.parse.quote(model, safe=""),
        urllib.parse.quote(slug, safe=""),
    )


def _scene_url_from_item(item: Dict[str, Any]) -> str:
    return _scene_url_for(item.get("slug_parent"), item.get("slug"))


def _performer_url_for(kind: str, slug: Any) -> str:
    slug_text = _clean_text(slug).lower()
    if not slug_text:
        return ""
    if kind == "actor":
        return "{}/actors/{}/".format(
            BASE, urllib.parse.quote(slug_text, safe=""))
    return "{}/{}/".format(BASE, urllib.parse.quote(slug_text, safe=""))


def clean_title(value: Any) -> str:
    text = _clean_text(value)
    if not text:
        return ""
    text = EXTENSION_RE.sub("", text).strip()
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = RESOLUTION_RE.sub("", text)
    text = SITE_SUFFIX_RE.sub("", text)
    text = re.sub(r"[._]+", " ", text)
    return _clean_text(text).strip(" -–—_|:")


def _date_part(value: Any) -> str:
    match = DATE_PREFIX_RE.match(_clean_text(value))
    return match.group(1) if match else ""


def _first_url(payload: Dict[str, Any]) -> str:
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str) and item.strip():
                    return item.strip()
    return ""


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


def _api_json(path: str) -> Any:
    url = path if path.startswith(("http://", "https://")) else BASE + path
    return get_json(
        url,
        site=SITE,
        headers={"Accept": "application/json"},
        referer=BASE + "/",
        timeout=TIMEOUT,
    )


# ---------------------------------------------------------------------------
# Image embedding
# ---------------------------------------------------------------------------


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: float = TIMEOUT) -> Tuple[bytes, str]:
    """Fetch image bytes through the configured proxy for data-URI embedding."""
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
# Scene and gallery parsing
# ---------------------------------------------------------------------------


def _scene_title(payload: Dict[str, Any]) -> str:
    return (
        _clean_text(payload.get("longtitle"))
        or _clean_text(payload.get("pagetitle"))
        or _clean_text(payload.get("scene_title"))
    )


def _poster_url(payload: Dict[str, Any], *, search: bool = False) -> str:
    poster = payload.get("poster")
    if not isinstance(poster, dict):
        return ""
    keys = ("image_600w", "image", "thumb") if search else (
        "image", "image_600w", "thumb")
    for key in keys:
        value = _absolute(poster.get(key))
        if value:
            return value
    return ""


def _studio(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    site = payload.get("site") if isinstance(payload.get("site"), dict) else {}
    subsite = (
        payload.get("studio_subsite")
        if isinstance(payload.get("studio_subsite"), dict) else {}
    )
    name = ""
    url = ""
    if subsite.get("has_own_page") and _clean_text(subsite.get("site_name")):
        name = _clean_text(subsite.get("site_name"))
        site_slug = _clean_text(site.get("slug"))
        sub_slug = _clean_text(subsite.get("slug"))
        if site_slug and sub_slug:
            url = "{}/porn-sites/{}/{}/".format(
                BASE,
                urllib.parse.quote(site_slug, safe=""),
                urllib.parse.quote(sub_slug, safe=""),
            )
    else:
        name = _clean_text(site.get("site_name"))
        site_slug = _clean_text(site.get("slug"))
        if site_slug:
            url = "{}/porn-sites/{}/".format(
                BASE, urllib.parse.quote(site_slug, safe=""))
    if not name:
        return None
    studio: Dict[str, Any] = {"name": name}
    if url:
        studio["urls"] = [url]
    return studio


def _performer_ref(kind: str, item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(item, dict):
        return None
    name = _clean_text(item.get("model_name") or item.get("name"))
    if not name:
        return None
    slug = item.get("slug")
    ref: Dict[str, Any] = {"name": name}
    url = _performer_url_for(kind, slug) if slug else ""
    if url:
        ref["urls"] = [url]
    return ref


def _scene_performers(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    seen = set()
    for key, kind in (("pornstars", "model"), ("actors", "actor")):
        entries = payload.get(key)
        if not isinstance(entries, list):
            continue
        for item in entries:
            ref = _performer_ref(kind, item)
            if not ref:
                continue
            key_text = ref["name"].casefold()
            if key_text in seen:
                continue
            seen.add(key_text)
            performers.append(ref)
    return performers


def _scene_tags(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    names: List[str] = []
    for key, name_key in (("categories", "pagetitle"), ("tags", "name")):
        entries = payload.get(key)
        if not isinstance(entries, list):
            continue
        for item in entries:
            if isinstance(item, dict):
                name = _clean_text(
                    item.get(name_key) or item.get("name")
                    or item.get("pagetitle") or item.get("slug"))
            else:
                name = _clean_text(item)
            if name:
                names.append(name)
    return normalise_tag_list(names) if names else []


def parse_scene(payload: Dict[str, Any], url: Any = None) -> Dict[str, Any]:
    """Convert a scene API payload into a Stash scene fragment."""
    if not isinstance(payload, dict):
        return {}
    title = _scene_title(payload)
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    scene_id = payload.get("id")
    if scene_id not in (None, ""):
        result["code"] = str(scene_id)
    canonical = _scene_url_from_item(payload)
    if not canonical:
        parts = scene_url_parts(url)
        if parts:
            canonical = _scene_url_for(parts[0], parts[1])
    if canonical:
        result["urls"] = [canonical]
    date = _date_part(payload.get("release_date")) or _date_part(
        payload.get("date_added"))
    if date:
        result["date"] = date
    scene_title = _clean_text(payload.get("scene_title"))
    if scene_title and scene_title.casefold() != title.casefold():
        result["details"] = "Original title: " + scene_title
    image = _poster_url(payload)
    if image:
        result["image"] = image
    studio = _studio(payload)
    if studio:
        result["studio"] = studio
    performers = _scene_performers(payload)
    if performers:
        result["performers"] = performers
    tags = _scene_tags(payload)
    if tags:
        result["tags"] = tags
    return result


def parse_search_scene(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    title = _scene_title(payload)
    if not title:
        return {}
    result: Dict[str, Any] = {"title": title}
    scene_id = payload.get("id")
    if scene_id not in (None, ""):
        result["code"] = str(scene_id)
    canonical = _scene_url_from_item(payload)
    if canonical:
        result["urls"] = [canonical]
    image = _poster_url(payload, search=True)
    if image:
        result["image"] = image
    date = _date_part(payload.get("release_date")) or _date_part(
        payload.get("date_added"))
    if date:
        result["date"] = date
    studio = _studio(payload)
    if studio:
        result["studio"] = studio
    performers = _scene_performers(payload)
    if performers:
        result["performers"] = performers
    return result


def parse_gallery(payload: Dict[str, Any], url: Any = None) -> Dict[str, Any]:
    """Convert a scene API payload into a Stash gallery fragment."""
    scene = parse_scene(payload, url)
    keys = (
        "title", "code", "details", "urls", "date", "studio", "tags",
        "performers",
    )
    return {key: scene[key] for key in keys if scene.get(key)}


def fetch_scene(value: Any) -> Dict[str, Any]:
    parts = scene_url_parts(value)
    if not parts:
        return {}
    model_slug, scene_slug = parts
    path = "/api/scene/{}/{}/".format(
        urllib.parse.quote(model_slug, safe=""),
        urllib.parse.quote(scene_slug, safe=""),
    )
    try:
        payload = _api_json(path)
    except WebError:
        return {}
    scene = parse_scene(payload, value)
    if scene.get("image"):
        embedded = _embed_image(scene["image"], _first_url(scene) or BASE + "/")
        if embedded:
            scene["image"] = embedded
        else:
            scene.pop("image", None)
    return scene


def fetch_gallery(value: Any) -> Dict[str, Any]:
    parts = scene_url_parts(value)
    if not parts:
        return {}
    model_slug, scene_slug = parts
    path = "/api/scene/{}/{}/".format(
        urllib.parse.quote(model_slug, safe=""),
        urllib.parse.quote(scene_slug, safe=""),
    )
    try:
        payload = _api_json(path)
    except WebError:
        return {}
    return parse_gallery(payload, value)


def search_scenes(title: Any, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return []
    path = "/api/search/scenes/?" + urllib.parse.urlencode({"q": query})
    try:
        data = _api_json(path)
    except WebError:
        return []
    if isinstance(data, dict):
        rows = data.get("results")
    else:
        rows = data
    if not isinstance(rows, list):
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for item in rows:
        result = parse_search_scene(item)
        if not result:
            continue
        url = (result.get("urls") or [""])[0]
        key = url.casefold() if url else result["title"].casefold()
        if key in seen:
            continue
        seen.add(key)
        results.append(result)
        if limit and len(results) >= limit:
            break
    return results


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


def _fragment_title(payload: Dict[str, Any]) -> str:
    for key in ("title", "name", "query"):
        value = _clean_text(payload.get(key))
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


def _gallery_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _payload_urls(payload):
        if is_gallery_url(url):
            gallery = fetch_gallery(url)
            if gallery:
                return gallery
    title = _fragment_title(payload)
    if not title:
        return {}
    cleaned = clean_title(title)
    results = search_scenes(cleaned)
    best = pick_best(results, cleaned, keys=("title",))
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        gallery = fetch_gallery(url)
        if gallery:
            return gallery
    return {key: best[key] for key in (
        "title", "code", "urls", "date", "studio", "performers"
    ) if best.get(key)}


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def parse_performer(payload: Dict[str, Any], url: Any = None,
                    kind: Optional[str] = None) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    name = _clean_text(payload.get("model_name") or payload.get("name"))
    if not name:
        return {}
    parts = performer_url_parts(url) if url else None
    if kind not in ("model", "actor"):
        kind = parts[0] if parts else "model"
    gender = "Male" if kind == "actor" else "Female"
    slug = _clean_text(payload.get("slug"))
    canonical = _performer_url_for(kind, slug) if slug else ""
    if not canonical and is_performer_url(url):
        canonical = _performer_url_for(kind, parts[1])

    urls: List[str] = []
    if canonical:
        urls.append(canonical)
    for account in payload.get("twitter_accounts") or []:
        handle = _clean_text(account).lstrip("@")
        if handle:
            twitter_url = "https://twitter.com/" + handle
            if twitter_url not in urls:
                urls.append(twitter_url)

    result: Dict[str, Any] = {"name": name, "gender": gender}
    performer_id = payload.get("id")
    if performer_id not in (None, ""):
        result["remote_site_id"] = str(performer_id)
    if urls:
        result["urls"] = urls
    aliases = _clean_text(payload.get("model_aliases"))
    if aliases:
        result["aliases"] = aliases

    country = payload.get("country")
    if isinstance(country, dict):
        country_name = _clean_text(
            country.get("country_name") or country.get("slug"))
    else:
        country_name = _clean_text(country)
    if country_name:
        result["country"] = country_name

    ethnicity = payload.get("ethnicity")
    if isinstance(ethnicity, dict):
        ethnicity_name = _clean_text(
            ethnicity.get("ethnicity_name") or ethnicity.get("slug"))
    else:
        ethnicity_name = _clean_text(ethnicity)
    if ethnicity_name:
        result["ethnicity"] = ethnicity_name

    photo = _absolute(payload.get("photo"))
    if photo:
        result["images"] = [photo]
    return result


def parse_search_performer(payload: Dict[str, Any],
                           kind: str) -> Dict[str, Any]:
    performer = parse_performer(payload, kind=kind)
    if not performer:
        return {}
    # Search results stay lightweight: keep artwork, identity and country.
    keep = ("name", "urls", "images", "country", "gender")
    return {key: performer[key] for key in keep if performer.get(key)}


def fetch_performer(value: Any) -> Dict[str, Any]:
    parts = performer_url_parts(value)
    if not parts:
        return {}
    kind, slug = parts
    resource = "actor" if kind == "actor" else "model"
    path = "/api/{}/{}/".format(
        resource, urllib.parse.quote(slug, safe=""))
    try:
        payload = _api_json(path)
    except WebError:
        return {}
    performer = parse_performer(payload, value, kind=kind)
    if performer.get("images"):
        embedded = _embed_image(
            performer["images"][0], _first_url(performer) or BASE + "/")
        if embedded:
            performer["images"] = [embedded]
        else:
            performer.pop("images", None)
    return performer


def search_performers(name: Any, limit: int = SEARCH_LIMIT
                      ) -> List[Dict[str, Any]]:
    query = _clean_text(name)
    if not query:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()

    def add(rows: Any, kind: str) -> None:
        if not isinstance(rows, list):
            return
        for item in rows:
            entry = parse_search_performer(item, kind)
            if not entry:
                continue
            url = (entry.get("urls") or [""])[0]
            key = url.casefold() if url else entry["name"].casefold()
            if key in seen:
                continue
            seen.add(key)
            results.append(entry)

    try:
        add(
            _api_json("/api/search/models/?" + urllib.parse.urlencode(
                {"q": query})),
            "model",
        )
    except WebError:
        pass
    if len(query) >= 2 and (not limit or len(results) < limit):
        try:
            actors = _api_json(
                "/api/filter/actors/?" + urllib.parse.urlencode(
                    {"o": "-date_added", "q": query}))
            rows = actors.get("results") if isinstance(actors, dict) else actors
            add(rows, "actor")
        except WebError:
            pass
    return results[:limit] if limit else results


def performer_for_name(name: Any) -> Dict[str, Any]:
    cleaned = _clean_text(name)
    if not cleaned:
        return {}
    results = search_performers(cleaned)
    best = pick_best(results, cleaned, keys=("name", "title"))
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        performer = fetch_performer(url)
        if performer:
            return performer
    return best


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _payload_urls(payload):
        if is_performer_url(url):
            performer = fetch_performer(url)
            if performer:
                return performer
    name = _clean_text(
        payload.get("name") or payload.get("title") or payload.get("query"))
    if name:
        return performer_for_name(name)
    return {}


# ---------------------------------------------------------------------------
# Action dispatch and standalone CLI
# ---------------------------------------------------------------------------


def run_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(_first_url(payload))
    if action == "sceneByName":
        name = _clean_text(payload.get("name") or payload.get("title"))
        return search_scenes(name)
    if action == "sceneByFragment":
        return _scene_from_fragment(payload)
    if action == "sceneByQueryFragment":
        return _scene_from_fragment(payload)
    if action == "galleryByURL":
        return fetch_gallery(_first_url(payload))
    if action == "galleryByFragment":
        return _gallery_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(_first_url(payload))
    if action == "performerByName":
        name = _clean_text(payload.get("name") or payload.get("title"))
        return search_performers(name)
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    raise ValueError("unsupported operation: {}".format(action))


def _index_entries(_index_url: str, _timeout: float, limit: Optional[int],
                   kind: str) -> List[Dict[str, str]]:
    entries: List[Dict[str, str]] = []
    seen = set()
    if kind == "performer":
        data = _api_json("/api/filter/models/?o=-date_added&page=1")
        rows = data.get("results") if isinstance(data, dict) else data
        for item in rows if isinstance(rows, list) else []:
            if not isinstance(item, dict):
                continue
            url = _performer_url_for("model", item.get("slug"))
            title = _clean_text(item.get("model_name"))
            if url and title and url not in seen:
                seen.add(url)
                entries.append({"url": url, "title": title})
            if limit and len(entries) >= limit:
                break
        return entries

    data = _api_json("/api/filter/scenes/?o=-date_added&page=1")
    rows = data.get("results") if isinstance(data, dict) else data
    for item in rows if isinstance(rows, list) else []:
        if not isinstance(item, dict):
            continue
        url = _scene_url_from_item(item)
        title = _scene_title(item)
        if url and title and url not in seen:
            seen.add(url)
            entries.append({"url": url, "title": title})
        if limit and len(entries) >= limit:
            break
    return entries


def _cmd_scene(args: argparse.Namespace) -> int:
    result = fetch_scene(args.target)
    if not result:
        print("No scene found.", file=sys.stderr)
        return 1
    print(json.dumps(normalise_stash_result(result), indent=2,
                     ensure_ascii=False))
    return 0


def _cmd_gallery(args: argparse.Namespace) -> int:
    result = fetch_gallery(args.target)
    if not result:
        print("No gallery found.", file=sys.stderr)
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
        description="Scrape Sweet Pornstars metadata (Stash-compatible).")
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
    gallery = sub.add_parser("gallery", help="Print a gallery fragment")
    gallery.add_argument("target")
    gallery.set_defaults(func=_cmd_gallery)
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

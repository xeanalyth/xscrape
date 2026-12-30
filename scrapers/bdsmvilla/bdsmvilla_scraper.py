#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for BdsmVilla (bdsmvilla.com).

BdsmVilla is a Next.js tube covering BDSM scenes, performers and member photo
albums.  Every page is backed by a public JSON API, so this script reads the
API directly instead of parsing HTML:

* ``/api/videos/<id>`` - full scene metadata, tagging, models and the media
  pointer (a direct MP4 or an embed player URL).
* ``/api/search?q=<query>`` - title search.
* ``/api/models/<slug>`` and ``/sitemap/0.xml`` - performer metadata and the
  model index used for name lookup.
* ``/api/albums/<id>`` and ``/api/albums?page=<n>`` - member photo albums.

Two interfaces are provided:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``gallery``,
  ``galleries``, ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment to stdout.

Proxy support follows the environment Stash runs in: ``BDSMVILLA_PROXY`` (or
``--proxy``) overrides, then ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY``
(upper or lower case).  SOCKS proxies are handled through ``curl``.
"""

from __future__ import annotations

import argparse
import concurrent.futures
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
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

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

BASE = "https://bdsmvilla.com"
SITE = "bdsmvilla"
TIMEOUT = 30.0
SEARCH_LIMIT = 20
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
# Checked in order; the first non-empty value wins.
PROXY_ENV_VARS = (
    "BDSMVILLA_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)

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

VIDEO_PATH_RE = re.compile(
    r"(?:bdsmvilla\.com/video|bdsmstreak\.com/embed)/(?P<id>\d+)",
    re.IGNORECASE,
)
VIDEO_ID_RE = re.compile(r"^\d+$")
MODEL_PATH_RE = re.compile(r"/models/(?P<slug>[A-Za-z0-9._-]+)")
MODEL_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+$")
ALBUM_PATH_RE = re.compile(r"/album/(?P<id>\d+)")
ALBUM_ID_RE = re.compile(r"^\d+$")
SITEMAP_MODEL_RE = re.compile(
    r"<loc>\s*(https?://(?:www\.)?bdsmvilla\.com/models/[^<\s]+)\s*</loc>",
    re.IGNORECASE,
)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
BRACKETED_ID_RE = re.compile(r"(?i)\s*[\[\(\{]\s*\d{3,12}\s*[\]\)\}]\s*")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?"
    r"bdsm[\s\-_.]*villa(?:\.com)?\b\s*[\)\]\}]*\s*")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SEARCH_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from",
    "in", "into", "is", "it", "of", "on", "or", "the", "to", "with",
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP helpers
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


def _curl_text(url: str, proxy: str, accept: str, timeout: float) -> str:
    command = [
        "curl",
        "-fsSL",
        "--max-time",
        str(max(1, int(timeout))),
        "--proxy",
        proxy,
        "-A",
        USER_AGENT,
        "-H",
        "Accept: {}".format(accept),
        "-H",
        "Referer: {}/".format(BASE),
        url,
    ]
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset BDSMVILLA_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or "exit code {}".format(proc.returncode)
        raise ScraperError("Request failed for {}: {}".format(url, detail))
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str], accept: str,
                 timeout: float) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "{}/".format(BASE),
        },
    )
    mappings = {"http": proxy, "https": proxy} if proxy else {}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(mappings))
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError("HTTP {} for {}".format(exc.code, url)) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            "Request failed for {}: {}. Set BDSMVILLA_PROXY, HTTPS_PROXY or "
            "HTTP_PROXY if the site is blocked in your region.".format(
                url, exc.reason)
        ) from exc
    except (OSError, ValueError) as exc:
        raise ScraperError("Request failed for {}: {}".format(url, exc)) from exc
    return body.decode("utf-8", errors="replace")


def http_text(url: str, proxy: Optional[str] = None,
              accept: str = "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
              timeout: Optional[float] = None) -> str:
    """Fetch *url* as text, using the configured proxy when present."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if timeout is None:
        timeout = TIMEOUT
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy, accept, timeout)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset "
                "the proxy environment variables"
            )
        return _urllib_text(url, proxy, accept, timeout)
    return _urllib_text(url, None, accept, timeout)


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    """GET *url* and decode JSON."""
    text = http_text(url, proxy=proxy, accept="application/json, text/plain;q=0.8, */*;q=0.5")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ScraperError("Invalid JSON from {}".format(url)) from exc


# ---------------------------------------------------------------------------
# Site identifiers and API calls
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> int:
    """Accept a video id, a bdsmvilla video URL or a bdsmstreak embed URL."""
    if isinstance(value, bool):
        raise ScraperError("Invalid BdsmVilla video id: {!r}".format(value))
    if isinstance(value, int):
        if value > 0:
            return value
        raise ScraperError("Invalid BdsmVilla video id: {!r}".format(value))
    text = str(value or "").strip()
    if VIDEO_ID_RE.match(text):
        number = int(text)
        if number > 0:
            return number
    match = VIDEO_PATH_RE.search(text)
    if match:
        return int(match.group("id"))
    raise ScraperError("Could not find a BdsmVilla video id in {!r}".format(value))


def fetch_video(value: Any) -> Dict[str, Any]:
    """Fetch the full JSON object for a video id or URL."""
    video_id = video_id_from(value)
    payload = http_json("{}/api/videos/{}".format(BASE, video_id))
    video = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(video, dict) or not video.get("id"):
        raise ScraperError("No video found for id {}".format(video_id))
    return video


def search_videos(query: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    """Return scene search results in site relevance order."""
    query = str(query or "").strip()
    if not query:
        return []
    count = max(1, int(limit or SEARCH_LIMIT))
    url = "{}/api/search?{}".format(
        BASE, urllib.parse.urlencode({"q": query}))
    payload = http_json(url)
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)][:count]


def model_slug_from(value: Any) -> str:
    """Accept a model slug or a /models/<slug> URL."""
    text = str(value or "").strip()
    match = MODEL_PATH_RE.search(text)
    if match:
        slug = match.group("slug")
        if MODEL_SLUG_RE.match(slug):
            return slug
    stripped = text.strip("/")
    if stripped and "/" not in stripped and MODEL_SLUG_RE.match(stripped):
        return stripped
    raise ScraperError("Could not find a BdsmVilla performer in {!r}".format(value))


def fetch_model(value: Any) -> Dict[str, Any]:
    """Fetch the full JSON object for a model slug or URL."""
    slug = model_slug_from(value)
    payload = http_json(
        "{}/api/models/{}".format(BASE, urllib.parse.quote(slug, safe="")))
    model = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(model, dict) or not model.get("name"):
        raise ScraperError("No performer found for {!r}".format(slug))
    return model


def _compact(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "", text)


def _model_slugs_from_sitemap() -> List[str]:
    markup = http_text("{}/sitemap/0.xml".format(BASE))
    slugs: List[str] = []
    seen = set()
    for raw_url in SITEMAP_MODEL_RE.findall(markup or ""):
        path = urllib.parse.urlsplit(raw_url).path
        slug = path.rstrip("/").rsplit("/", 1)[-1]
        if slug and slug not in seen:
            seen.add(slug)
            slugs.append(slug)
    return slugs


def _model_slug_candidates(name: str, slugs: Iterable[str],
                           limit: int = SEARCH_LIMIT) -> List[str]:
    query = _compact(name)
    if not query:
        return []
    ranked = []
    seen = set()
    for slug in slugs:
        compact = _compact(slug)
        if not compact or slug in seen:
            continue
        if compact == query:
            rank = 0
        elif compact.startswith(query):
            rank = 1
        elif query in compact:
            rank = 2
        else:
            continue
        seen.add(slug)
        ranked.append((rank, len(compact), slug))
    ranked.sort()
    return [slug for _rank, _length, slug in ranked[:limit]]


def search_models(name: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    """Return full model objects matching *name* via the model sitemap."""
    name = str(name or "").strip()
    if not name:
        return []
    slugs = _model_slugs_from_sitemap()
    candidates = _model_slug_candidates(name, slugs, limit=limit)
    if not candidates:
        return []

    def fetch_one(slug: str) -> Optional[Dict[str, Any]]:
        try:
            return fetch_model(slug)
        except ScraperError:
            return None

    if len(candidates) == 1:
        results = [fetch_one(candidates[0])]
    else:
        workers = min(6, len(candidates))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(fetch_one, candidates))
    return [model for model in results if isinstance(model, dict)]


def album_id_from(value: Any) -> int:
    if isinstance(value, bool):
        raise ScraperError("Invalid BdsmVilla album id: {!r}".format(value))
    if isinstance(value, int):
        if value > 0:
            return value
        raise ScraperError("Invalid BdsmVilla album id: {!r}".format(value))
    text = str(value or "").strip()
    if ALBUM_ID_RE.match(text):
        number = int(text)
        if number > 0:
            return number
    match = ALBUM_PATH_RE.search(text)
    if match:
        return int(match.group("id"))
    raise ScraperError("Could not find a BdsmVilla album id in {!r}".format(value))


def fetch_album(value: Any) -> Dict[str, Any]:
    album_id = album_id_from(value)
    payload = http_json("{}/api/albums/{}".format(BASE, album_id))
    album = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(album, dict) or not album.get("id"):
        raise ScraperError("No album found for id {}".format(album_id))
    return album


def fetch_albums_page(page: int = 1) -> Dict[str, Any]:
    payload = http_json("{}/api/albums?page={}".format(BASE, max(1, int(page))))
    return payload if isinstance(payload, dict) else {}


def search_albums(title: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    title = str(title or "").strip()
    if not title:
        return []
    wanted = normalize_title(title)
    matches: List[Dict[str, Any]] = []
    page = 1
    last_page = 1
    while page <= last_page and page <= 10:
        payload = fetch_albums_page(page)
        rows = payload.get("data")
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict):
                    continue
                candidate = normalize_title(str(row.get("name") or ""))
                if not candidate:
                    continue
                if candidate == wanted or wanted in candidate or candidate in wanted:
                    matches.append(row)
                    if len(matches) >= limit:
                        return matches
        meta = payload.get("meta")
        if isinstance(meta, dict):
            try:
                last_page = max(page, int(meta.get("last_page") or page))
            except (TypeError, ValueError):
                last_page = page
        else:
            last_page = page
        page += 1
    return matches


# ---------------------------------------------------------------------------
# Fragment conversion (Stash script-scraper shape)
# ---------------------------------------------------------------------------


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


def _date(value: Any) -> Optional[str]:
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", str(value or "").strip())
    return match.group(1) if match else None


def _duration_seconds(value: Any) -> Optional[int]:
    if value in (None, "") or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = int(round(float(value)))
        return number if number > 0 else None
    text = str(value).strip()
    if not text:
        return None
    try:
        number = int(round(float(text)))
        return number if number > 0 else None
    except ValueError:
        pass
    total = 0
    for part in text.split(":"):
        try:
            total = total * 60 + int(part)
        except ValueError:
            return None
    return total or None


def _video_url(video: Dict[str, Any]) -> str:
    path = str(video.get("path") or "").strip()
    if path:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return BASE + (path if path.startswith("/") else "/" + path)
    video_id = video.get("id") or video.get("video_id") or ""
    slug = str(video.get("slug") or "").strip("/")
    if slug:
        return "{}/video/{}/{}".format(BASE, video_id, slug)
    return "{}/video/{}/".format(BASE, video_id)


def _scene_performers(video: Dict[str, Any]) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    seen = set()
    for item in video.get("models") or []:
        if isinstance(item, str):
            name, slug = item.strip(), ""
        elif isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            slug = str(item.get("url") or item.get("slug") or "").strip("/")
        else:
            continue
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        entry: Dict[str, Any] = {"name": name}
        if slug:
            entry["url"] = "{}/models/{}".format(BASE, urllib.parse.quote(slug, safe=""))
        performers.append(entry)
    return performers


def _video_tag_names(video: Dict[str, Any]) -> List[str]:
    names: List[str] = []
    for category in video.get("categories") or []:
        if isinstance(category, dict):
            name = str(category.get("name") or "").strip()
        else:
            name = str(category or "").strip()
        if name:
            names.append(name)
    for tag in video.get("tags") or []:
        if isinstance(tag, dict):
            name = str(tag.get("name") or "").strip()
        else:
            name = str(tag or "").strip()
        if name:
            names.append(name)
    return names


def scene_fragment(video: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a BdsmVilla API video object into a Stash scene fragment."""
    title = str(video.get("title") or "").strip()
    if not title:
        raise ScraperError("Video has no title")
    fragment: Dict[str, Any] = {
        "title": title,
        "url": _video_url(video),
        "date": _date(video.get("published_at")),
        "image": video.get("cover") or video.get("hero_image"),
        "details": str(video.get("description") or "").strip() or None,
        "duration": _duration_seconds(video.get("duration")),
        "performers": _scene_performers(video),
        "tags": normalise_tag_list(_video_tag_names(video)),
    }
    return _without_empty(fragment)


def performer_fragment(model: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a BdsmVilla API model object into a Stash performer fragment."""
    name = str(model.get("name") or "").strip()
    if not name:
        raise ScraperError("Model has no name")
    slug = str(model.get("url") or "").strip("/")
    fragment: Dict[str, Any] = {
        "name": name,
        "url": (
            "{}/models/{}".format(BASE, urllib.parse.quote(slug, safe=""))
            if slug else None
        ),
        "image": model.get("image") or None,
        "details": str(model.get("description") or "").strip() or None,
    }
    return _without_empty(fragment)


def gallery_fragment(album: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a BdsmVilla API album object into a Stash gallery fragment."""
    title = str(album.get("name") or "").strip()
    if not title:
        raise ScraperError("Album has no title")
    photos = album.get("photos")
    image = album.get("thumb")
    if not image and isinstance(photos, list) and photos:
        first = photos[0]
        if isinstance(first, dict):
            image = first.get("url")
    tags = [
        {"name": tag} if isinstance(tag, str) else tag
        for tag in (album.get("tags") or [])
        if isinstance(tag, (str, dict))
    ]
    album_id = album.get("id")
    fragment: Dict[str, Any] = {
        "title": title,
        "url": "{}/album/{}".format(BASE, album_id) if album_id else None,
        "date": _date(album.get("created_at")),
        "details": str(album.get("description") or "").strip() or None,
        "image": image,
        "tags": normalise_tag_list(tags),
    }
    return _without_empty(fragment)


# ---------------------------------------------------------------------------
# Title and filename matching
# ---------------------------------------------------------------------------


def clean_title(value: str) -> str:
    """Strip paths, extensions, ids and site branding from a title/filename."""
    text = re.split(r"[\\/]", str(value or "").strip())[-1]
    text = EXTENSION_RE.sub("", text)
    text = BRACKETED_ID_RE.sub(" ", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"(?<=[A-Za-z0-9])\.(?=[A-Za-z0-9])", " ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = str(value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def filename_video_id(value: str) -> Optional[int]:
    """Extract a BdsmVilla video id from a downloaded file name."""
    base = re.split(r"[\\/]", str(value or ""))[-1]
    patterns = (
        # yt-dlp's default "<title> [<id>].mp4"
        r"\[(\d{3,12})\]",
        # JDownloader's "<id>_<title>.mp4"
        r"^(\d{4,12})[_\-. ]",
        # Titles that carry the id after the site name.
        r"(?i)\bbdsm[\s_.-]*villa(?:\.com)?[_\-. ]*(\d{3,12})\b",
    )
    for pattern in patterns:
        match = re.search(pattern, base)
        if match:
            return int(match.group(1))
    return None


def pick_best(items: Iterable[Dict[str, Any]], title: str,
             key: str = "title") -> Optional[Dict[str, Any]]:
    """Pick the exact title match, then a prefix match, else the first item."""
    candidates = [item for item in items if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = normalize_title(title)
    if not wanted:
        return candidates[0]
    for item in candidates:
        if normalize_title(str(item.get(key) or "")) == wanted:
            return item
    for item in candidates:
        candidate = normalize_title(str(item.get(key) or ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return item
    return candidates[0]


def _with_stopwords_removed(query: str) -> str:
    tokens = [token for token in query.split()
              if token.casefold().strip(".,;:!?") not in SEARCH_STOPWORDS]
    return " ".join(tokens)


def search_queries(value: str) -> List[str]:
    """Return progressively simpler queries for the site's search endpoint.

    The API returns nothing when a title contains common stopwords such as
    "with" or "and", so a full downloaded title needs a fallback query without
    them before giving up.
    """
    cleaned = clean_title(value) or str(value or "").strip()
    if not cleaned:
        return []
    queries: List[str] = []

    def add(query: str) -> None:
        query = query.strip()
        if query and query.casefold() not in {item.casefold() for item in queries}:
            queries.append(query)

    add(cleaned)
    meaningful = _with_stopwords_removed(cleaned)
    add(meaningful)
    tokens = cleaned.split()
    for source in (meaningful.split(), tokens):
        for count in (4, 3, 2):
            if len(source) > count:
                add(" ".join(source[:count]))
    return queries


def search_scene_rows(title: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    for query in search_queries(title):
        rows = search_videos(query, limit=limit)
        if rows:
            return rows
    return []


def _enrich_video(video: Dict[str, Any]) -> Dict[str, Any]:
    video_id = video.get("id")
    if not video_id:
        return video
    try:
        return fetch_video(video_id)
    except ScraperError:
        return video


def _enrich_videos(videos: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not videos:
        return []
    if len(videos) == 1:
        return [_enrich_video(videos[0])]
    workers = min(6, len(videos))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_enrich_video, videos))


def scene_search(name: str, limit: int = SEARCH_LIMIT) -> List[Dict[str, Any]]:
    """Search scenes by title and return scene fragments."""
    query = clean_title(name) or str(name or "").strip()
    if not query:
        return []
    rows = search_scene_rows(query, limit=limit)
    if not rows:
        return []
    enriched = _enrich_videos(rows[:limit])
    results: List[Dict[str, Any]] = []
    for video in enriched:
        try:
            results.append(scene_fragment(video))
        except ScraperError:
            continue
    return results


def scene_for_title(title: str, limit: int = SEARCH_LIMIT) -> Optional[Dict[str, Any]]:
    """Search by title and return the best matching full scene fragment."""
    cleaned = clean_title(title) or str(title or "").strip()
    if not cleaned:
        return None
    rows = search_scene_rows(cleaned, limit=limit)
    best = pick_best(rows, cleaned)
    if not best:
        return None
    if best.get("id"):
        try:
            return scene_fragment(fetch_video(best["id"]))
        except ScraperError:
            pass
    try:
        return scene_fragment(best)
    except ScraperError:
        return None


def scene_for_filename(value: str) -> Optional[Dict[str, Any]]:
    """Try an embedded video id first, then fall back to a title search."""
    video_id = filename_video_id(value)
    if video_id:
        try:
            return scene_fragment(fetch_video(video_id))
        except ScraperError:
            pass
    return scene_for_title(value)


def _fragment_urls(payload: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            urls.append(value.strip())
        elif isinstance(value, list):
            urls.extend(str(item).strip() for item in value
                        if isinstance(item, str) and item.strip())
    return urls


def _fragment_title(payload: Dict[str, Any]) -> str:
    for key in ("title", "name", "query"):
        value = str(payload.get(key) or "").strip()
        if value:
            return value
    files = payload.get("files")
    if isinstance(files, list) and files and isinstance(files[0], dict):
        path = str(files[0].get("path") or "")
        if path:
            return os.path.basename(path)
    return ""


# ---------------------------------------------------------------------------
# Action handlers
# ---------------------------------------------------------------------------


def _scene_from_url(url: str) -> Dict[str, Any]:
    return scene_fragment(fetch_video(url))


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if VIDEO_PATH_RE.search(url):
            try:
                return _scene_from_url(url)
            except ScraperError:
                continue
    title = _fragment_title(payload)
    if not title:
        return {}
    return scene_for_filename(title) or {}


def _performer_from_url(url: str) -> Dict[str, Any]:
    return performer_fragment(fetch_model(url))


def _performer_search(name: str) -> List[Dict[str, Any]]:
    name = str(name or "").strip()
    if not name:
        return []
    results: List[Dict[str, Any]] = []
    for model in search_models(name):
        entry: Dict[str, Any] = {"name": str(model.get("name") or "").strip()}
        slug = str(model.get("url") or "").strip("/")
        if slug:
            entry["url"] = "{}/models/{}".format(
                BASE, urllib.parse.quote(slug, safe=""))
        if entry["name"]:
            results.append(entry)
    return results[:SEARCH_LIMIT]


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if MODEL_PATH_RE.search(url):
            try:
                return _performer_from_url(url)
            except ScraperError:
                continue
    name = str(payload.get("name") or payload.get("title") or "").strip()
    if not name:
        return {}
    models = search_models(name)
    best = pick_best(models, name, key="name")
    if not best:
        return {}
    return performer_fragment(best)


def _gallery_from_url(url: str) -> Dict[str, Any]:
    return gallery_fragment(fetch_album(url))


def _gallery_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if ALBUM_PATH_RE.search(url):
            try:
                return _gallery_from_url(url)
            except ScraperError:
                continue
    title = _fragment_title(payload)
    if not title:
        return {}
    matches = search_albums(title)
    best = pick_best(matches, title, key="name")
    if not best:
        return {}
    if best.get("id"):
        try:
            return gallery_fragment(fetch_album(best["id"]))
        except ScraperError:
            pass
    try:
        return gallery_fragment(best)
    except ScraperError:
        return {}


def run_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return _scene_from_url(str(payload.get("url") or ""))
    if action == "sceneByName":
        return scene_search(
            str(payload.get("name") or payload.get("title") or ""),
            limit=SEARCH_LIMIT)
    if action == "sceneByFragment":
        return _scene_from_fragment(payload)
    if action == "sceneByQueryFragment":
        return _scene_from_fragment(payload) or None
    if action == "galleryByURL":
        return _gallery_from_url(str(payload.get("url") or ""))
    if action == "galleryByFragment":
        return _gallery_from_fragment(payload) or None
    if action == "performerByURL":
        return _performer_from_url(str(payload.get("url") or ""))
    if action == "performerByName":
        return _performer_search(
            str(payload.get("name") or payload.get("title") or ""))
    if action == "performerByFragment":
        return _performer_from_fragment(payload) or None
    raise ValueError("unsupported operation: {}".format(action))


# ---------------------------------------------------------------------------
# Index discovery and CLI
# ---------------------------------------------------------------------------


def _index_entries(index_url: str, timeout: float, limit: Optional[int],
                   kind: str) -> List[Dict[str, str]]:
    if kind not in {"scene", "auto", "all"}:
        return []
    count = max(1, min(int(limit or 20), 100))
    payload = http_json(
        "{}/api/videos?page=1&per_page={}".format(BASE, count))
    videos = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(videos, list):
        return []
    entries: List[Dict[str, str]] = []
    seen = set()
    for video in videos:
        if not isinstance(video, dict):
            continue
        scene_url = _video_url(video)
        title = str(video.get("title") or "").strip()
        if not scene_url or not title or scene_url in seen:
            continue
        seen.add(scene_url)
        entries.append({"url": scene_url, "title": title})
    return entries


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(scene_fragment(fetch_video(args.target)),
                     indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_scene_rows(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best(results, query)
    rows = []
    for video in results:
        rows.append({
            "id": video.get("id"),
            "title": video.get("title"),
            "url": _video_url(video),
            "date": _date(video.get("published_at")),
            "duration": _duration_seconds(video.get("duration")),
            "best_match": video is best,
        })
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_model(args: argparse.Namespace) -> int:
    print(json.dumps(performer_fragment(fetch_model(args.target)),
                     indent=2, ensure_ascii=False))
    return 0


def _cmd_models(args: argparse.Namespace) -> int:
    models = search_models(args.name, limit=args.limit)
    if not models:
        print("No matches.", file=sys.stderr)
        return 1
    rows = [{
        "slug": model.get("url"),
        "name": model.get("name"),
        "url": (
            "{}/models/{}".format(BASE, model["url"])
            if model.get("url") else None
        ),
    } for model in models[:args.limit]]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_gallery(args: argparse.Namespace) -> int:
    print(json.dumps(gallery_fragment(fetch_album(args.target)),
                     indent=2, ensure_ascii=False))
    return 0


def _cmd_galleries(args: argparse.Namespace) -> int:
    albums = search_albums(args.title, limit=args.limit)
    if not albums:
        print("No matches.", file=sys.stderr)
        return 1
    rows = [{
        "id": album.get("id"),
        "title": album.get("name"),
        "url": "{}/album/{}".format(BASE, album["id"]),
    } for album in albums[:args.limit]]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        raise ScraperError("Could not read {}: {}".format(args.input, exc)) from exc

    out = sys.stdout if args.out in (None, "-") else open(args.out, "w", encoding="utf-8")
    ok = 0
    failed = 0
    try:
        for target in targets:
            if target.startswith("#"):
                continue
            try:
                fragment = scene_fragment(fetch_video(target))
            except ScraperError as exc:
                failed += 1
                print("skip {}: {}".format(target, exc), file=sys.stderr)
                continue
            out.write(json.dumps(fragment, ensure_ascii=False) + "\n")
            ok += 1
    finally:
        if out is not sys.stdout:
            out.close()
    print("wrote {} scene(s), skipped {}".format(ok, failed), file=sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape BdsmVilla metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: BDSMVILLA_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
        ),
    )
    parser.add_argument(
        "--stash",
        choices=list(STASH_ACTIONS),
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout",
    )
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL or id")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by (full) title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=SEARCH_LIMIT)
    search.set_defaults(func=_cmd_search)

    model = sub.add_parser("model", help="Print a performer fragment for a URL or slug")
    model.add_argument("target")
    model.set_defaults(func=_cmd_model)

    models = sub.add_parser("models", help="Search performers by name")
    models.add_argument("name")
    models.add_argument("--limit", type=int, default=SEARCH_LIMIT)
    models.set_defaults(func=_cmd_models)

    gallery = sub.add_parser("gallery", help="Print a gallery fragment for a URL or id")
    gallery.add_argument("target")
    gallery.set_defaults(func=_cmd_gallery)

    galleries = sub.add_parser("galleries", help="Search photo albums by title")
    galleries.add_argument("title")
    galleries.add_argument("--limit", type=int, default=SEARCH_LIMIT)
    galleries.set_defaults(func=_cmd_galleries)

    batch = sub.add_parser("batch", help="Scrape many scene URLs/ids into JSONL")
    batch.add_argument("input", help="Text file with one URL/id per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


def _stash_result(value: Any) -> Any:
    return normalise_stash_result(value)


def main(argv: Optional[Sequence[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(
        arguments, __file__, entries_provider=_index_entries)
    if index_result is not None:
        return index_result

    global _proxy_override  # noqa: PLW0603 - simple module-level option
    parser = build_parser()
    args = parser.parse_args(arguments)
    _proxy_override = args.proxy

    try:
        if args.stash:
            try:
                payload = json.load(sys.stdin)
            except json.JSONDecodeError as error:
                print("ERROR: invalid Stash input JSON: {}".format(error),
                      file=sys.stderr)
                return 1
            if not isinstance(payload, dict):
                print("ERROR: Stash input must be a JSON object",
                      file=sys.stderr)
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

        if not getattr(args, "func", None):
            parser.print_help()
            return 2
        return args.func(args)
    except ScraperError as exc:
        print("ERROR: {}".format(exc), file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())

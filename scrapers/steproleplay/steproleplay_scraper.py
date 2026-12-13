#!/usr/bin/env python3
"""Scrape scene and performer metadata from steproleplay.com.

Steproleplay is a KVS-style tube.  Scene pages publish a schema.org
``VideoObject`` JSON-LD block with the title, description, cover, duration,
upload date and an HLS ``embedUrl``/``contentURL``.  The on-page player itself
is loaded by an ad SDK, so the JSON-LD media URL is the only direct source the
page exposes.  Model pages are tag pages under ``/models/<id>/<slug>/`` and the
tag list is inline on each scene page.

Two ways to use this module:

* Standalone CLI (``scene``, ``performer``).
* Stash script scraper mode (``--stash <action>``), which reads one JSON
  fragment from stdin and writes one JSON fragment to stdout.

Proxy support: ``STEPROLEPLAY_PROXY`` (or ``--proxy``), then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import difflib
import html as _html
import json
import os
import re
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
from xscrape_common.index import run_index_cli

BASE = "https://steproleplay.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "STEPROLEPLAY_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
# Keep a stalled request inside the orchestrator's 45 s per-scraper budget:
# a page normally answers in a few seconds, and a second request may follow.
TIMEOUT = 20

SCENE_RE = re.compile(
    r"^https?://(?:www\.)?steproleplay\.com/(?:videos/[^/?#]+|video/[^/?#]+)",
    re.I)
MODEL_RE = re.compile(
    r"^https?://(?:www\.)?steproleplay\.com/models/[^/?#]+/[^/?#]+", re.I)
SEARCH_INDEX_URL = BASE + "/css/lunr-search-all.js"
PAGES_MARKER = "window.pages"
LD_JSON_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
SITE_SUFFIX_RE = re.compile(
    r"\s*\|\s*steproleplay\.com\s*$", re.I)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def http_text(url: str, timeout: int = TIMEOUT) -> str:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": BASE + "/",
    }
    request = urllib.request.Request(url, headers=headers)
    proxy = _proxy()
    if proxy:
        handler = urllib.request.ProxyHandler({
            "http": proxy,
            "https": proxy,
        })
        opener = urllib.request.build_opener(handler)
    else:
        opener = urllib.request.build_opener()
    try:
        with opener.open(request, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, errors="replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(
            f"{url} returned HTTP {exc.code}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(f"Could not reach {url}: {exc.reason}") from exc


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    text = _html.unescape(text)
    return " ".join(text.split()).strip() or None


def _strip_suffix(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    return SITE_SUFFIX_RE.sub("", value).strip() or None


def _parse_duration(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if ":" in text:
        try:
            total = 0
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    match = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?",
        text,
        re.I,
    )
    if match:
        days, hours, minutes, seconds = (
            int(part or 0) for part in match.groups())
        return (days * 86400 + hours * 3600 + minutes * 60 + seconds) or None
    return None


def _parse_date(value: Any) -> Optional[str]:
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    if not match:
        return None
    return "-".join(match.groups())


def _is_scene_url(value: Any) -> bool:
    return bool(SCENE_RE.match(str(value or "").strip()))


def _is_model_url(value: Any) -> bool:
    return bool(MODEL_RE.match(str(value or "").strip()))


def _json_ld(html_text: str) -> List[Dict[str, Any]]:
    items = []
    for match in LD_JSON_RE.finditer(html_text):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            items.append(data)
        elif isinstance(data, list):
            items.extend(item for item in data if isinstance(item, dict))
    return items


def _video_object(html_text: str) -> Optional[Dict[str, Any]]:
    for item in _json_ld(html_text):
        if str(item.get("@type", "")).casefold() == "videoobject":
            return item
    return None


def _anchors(html_text: str, href_part: str) -> List[Dict[str, str]]:
    results = []
    seen = set()
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
        href_match = re.search(
            r'\bhref\s*=\s*["\']([^"\']+)["\']', match.group(1), re.I)
        if not href_match:
            continue
        href = _html.unescape(href_match.group(1)).strip()
        if href_part not in href:
            continue
        name = _clean(match.group(2))
        if not name:
            continue
        url = urllib.parse.urljoin(BASE, href)
        key = url.casefold()
        if key in seen:
            continue
        seen.add(key)
        results.append({"name": name, "url": url})
    return results


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    data = _video_object(html_text)
    if not data:
        raise ScraperError("Scene page has no VideoObject metadata")

    title = _strip_suffix(_clean(data.get("name")))
    if not title:
        title = _strip_suffix(_clean(
            re.search(r"<title>(.*?)</title>", html_text, re.S | re.I)
            and re.search(
                r"<title>(.*?)</title>", html_text, re.S | re.I).group(1)))
    if not title:
        raise ScraperError("Scene has no title")

    thumbnail = data.get("thumbnailUrl")
    if isinstance(thumbnail, list):
        thumbnail = next(iter(thumbnail), None)
    image = urllib.parse.urljoin(BASE, str(thumbnail)) if thumbnail else None

    description = _clean(data.get("description"))
    if description and description.casefold() == title.casefold():
        description = None

    tags = [item["name"] for item in _anchors(html_text, "/tags/")]
    performers = [
        item for item in _anchors(html_text, "/models/")
        if _is_model_url(item.get("url"))
    ]

    fragment = {
        "title": title,
        "url": urllib.parse.urljoin(BASE, str(data.get("url") or url)),
        "date": _parse_date(data.get("uploadDate")),
        "image": image,
        "duration": _parse_duration(data.get("duration")),
        "details": description,
        "performers": performers,
        "tags": [{"name": name} for name in tags],
    }
    return {key: value for key, value in fragment.items() if value}


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    title = re.search(r"<title>(.*?)</title>", html_text, re.S | re.I)
    h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", html_text, re.S | re.I)
    name = _clean(h1.group(1)) if h1 else None
    if name:
        name = re.sub(r"(?i)^tag:\s*", "", name)
        name = re.sub(r"^#+", "", name).strip()
    if not name and title:
        name = _strip_suffix(_clean(title.group(1)))
        name = re.sub(r"^#+", "", name or "").strip()
    name = _strip_suffix(name)
    if not name:
        raise ScraperError("Performer page has no name")

    fragment = {
        "name": name,
        "url": url,
    }
    return {key: value for key, value in fragment.items() if value}


def performer_url(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").casefold()).strip("-")
    if not slug:
        raise ScraperError(f"Could not build a performer slug from {name!r}")
    return f"{BASE}/models/89glwc/{slug}/"


def _search_title_key(value: Any) -> str:
    text = _strip_suffix(_clean(value)) or ""
    text = re.sub(r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$", "", text)
    text = re.sub(
        r"(?i)\b(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)\b", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text.casefold())
    return " ".join(text.split())


def _title_score(query: str, title: str) -> float:
    query_key = _search_title_key(query)
    title_key = _search_title_key(title)
    if not query_key or not title_key:
        return 0.0
    query_words = set(query_key.split())
    title_words = set(title_key.split())
    overlap = len(query_words & title_words) / max(1, len(query_words))
    ratio = difflib.SequenceMatcher(None, query_key, title_key).ratio()
    return max(overlap, ratio)


def _load_search_pages() -> Dict[str, Any]:
    """Load the client-side search index embedded in ``lunr-search-all.js``."""
    script = http_text(SEARCH_INDEX_URL)
    marker = script.find(PAGES_MARKER)
    if marker < 0:
        raise ScraperError("StepRoleplay search index is missing window.pages")
    start = script.find("{", marker)
    if start < 0:
        raise ScraperError("StepRoleplay search index has no pages object")
    try:
        pages, _ = json.JSONDecoder().raw_decode(script[start:])
    except ValueError as exc:
        raise ScraperError(
            f"Could not parse StepRoleplay search index: {exc}") from exc
    if not isinstance(pages, dict):
        raise ScraperError("StepRoleplay search index is not an object")
    return pages


def scene_search(name: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Search the client-side index by title and fetch the best matches."""
    if not _search_title_key(name):
        return []

    candidates = []
    for entry in _load_search_pages().values():
        if not isinstance(entry, dict):
            continue
        raw = str(entry.get("d") or "")
        parts = [part.strip() for part in raw.split(" | ")]
        if len(parts) < 2:
            continue
        title = parts[1]
        score = _title_score(name, title)
        if score < 0.55:
            continue
        duration = parts[2] if len(parts) > 2 else None
        candidates.append((score, title, duration))

    candidates.sort(key=lambda item: (-item[0], item[1].casefold()))
    results: List[Dict[str, Any]] = []
    for _, title, duration in candidates[:max(1, limit)]:
        slug = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")
        if not slug:
            continue
        url = f"{BASE}/video/{slug}/"
        try:
            results.append(parse_scene(http_text(url), url))
        except ScraperError:
            item: Dict[str, Any] = {"title": title, "url": url}
            seconds = _parse_duration(duration)
            if seconds:
                item["duration"] = seconds
            results.append(item)
    return results


# ---------------------------------------------------------------------------
# Stash protocol
# ---------------------------------------------------------------------------


def _read_payload() -> Dict[str, Any]:
    raw = sys.stdin.read().strip()
    if not raw:
        return {}
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def _emit(value: Any) -> None:
    json.dump(_stash_result(value), sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")


def stash_scene_by_url(payload: Dict[str, Any]) -> None:
    url = str(payload.get("url") or "").strip()
    if not url or not _is_scene_url(url):
        raise ScraperError(f"Not a Steproleplay scene URL: {url!r}")
    _emit(parse_scene(http_text(url), url))


def stash_scene_by_name(payload: Dict[str, Any]) -> None:
    name = str(payload.get("name") or "").strip()
    _emit(scene_search(name) if name else [])


def stash_scene_by_query_fragment(payload: Dict[str, Any]) -> None:
    url = str(payload.get("url") or "").strip()
    if url and _is_scene_url(url):
        _emit(parse_scene(http_text(url), url))
        return

    title = str(payload.get("title") or payload.get("name") or "").strip()
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    results = scene_search(title, limit=1) if title else []
    _emit(results[0] if results else {})


def stash_performer_by_url(payload: Dict[str, Any]) -> None:
    url = str(payload.get("url") or "").strip()
    if not url or not _is_model_url(url):
        raise ScraperError(f"Not a Steproleplay performer URL: {url!r}")
    _emit(parse_performer(http_text(url), url))


def stash_performer_by_name(payload: Dict[str, Any]) -> None:
    name = str(payload.get("name") or "").strip()
    if not name:
        _emit([])
        return
    url = performer_url(name)
    try:
        _emit([parse_performer(http_text(url), url)])
    except ScraperError as exc:
        if exc.status == 404:
            _emit([])
            return
        raise


def stash_performer_by_fragment(payload: Dict[str, Any]) -> None:
    url = str(payload.get("url") or "").strip()
    if url:
        stash_performer_by_url({"url": url})
        return
    stash_performer_by_name({"name": str(payload.get("name") or "")})


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proxy")
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL",
            "sceneByName",
            "sceneByFragment",
            "sceneByQueryFragment",
            "performerByURL",
            "performerByName",
            "performerByFragment",
        ],
    )
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene")
    scene.add_argument("url")
    performer = sub.add_parser("performer")
    performer.add_argument("url")
    args = parser.parse_args(argv)

    global _proxy_override
    if args.proxy:
        _proxy_override = args.proxy

    try:
        if args.stash:
            payload = _read_payload()
            if args.stash == "sceneByURL":
                stash_scene_by_url(payload)
            elif args.stash == "sceneByName":
                stash_scene_by_name(payload)
            elif args.stash in ("sceneByFragment", "sceneByQueryFragment"):
                stash_scene_by_query_fragment(payload)
            elif args.stash == "performerByURL":
                stash_performer_by_url(payload)
            elif args.stash == "performerByName":
                stash_performer_by_name(payload)
            else:
                stash_performer_by_fragment(payload)
            return 0

        if args.command == "scene":
            _emit(parse_scene(http_text(args.url), args.url))
        elif args.command == "performer":
            _emit(parse_performer(http_text(args.url), args.url))
        else:
            parser.error("a command is required")
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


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
            result[key] = _stash_result(item)
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


if __name__ == "__main__":
    raise SystemExit(main())

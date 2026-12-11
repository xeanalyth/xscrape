#!/usr/bin/env python3
"""Scrape scene and performer metadata from kinkytom.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Kinky Tom is an affiliate catalogue. Scene pages publish a schema.org
``VideoObject`` graph with the title, description, duration, upload date,
actors, studio and direct MP4 URL. Model pages publish a ``CollectionPage``
and a small profile block.

Proxy support follows the environment Stash runs in: ``KINKYTOM_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case). SOCKS proxies are supported
through ``curl``.
"""

from __future__ import annotations

import argparse
import datetime as _dt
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
from xscrape_common.index import run_index_cli

BASE = "https://www.kinkytom.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "KINKYTOM_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"^/(?P<date>\d{8})/(?P<slug>[^/?#]+)(?:/videos/\d+/auto)?/?$", re.I)
MODEL_PATH_RE = re.compile(
    r"^/model/(?P<key>[A-Za-z0-9]+)/(?P<slug>[^/?#]+)/?", re.I)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:kinkytom\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|free\s+porn\s+xxx\b"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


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


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "KINKYTOM_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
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
            f"Request failed for {url}: {exc.reason}. Set KINKYTOM_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
        ) from exc
    return body.decode("utf-8", "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return text, using the configured proxy when present."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    return fallback


def _parse_duration(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if text.startswith("P"):
        match = re.fullmatch(
            r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
            text, re.I)
        if match:
            days, hours, minutes, seconds = match.groups()
            total = (int(days or 0) * 86400 + int(hours or 0) * 3600
                     + int(minutes or 0) * 60 + float(seconds or 0))
            return int(total) or None
    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    return None


def _date(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _dedupe(values: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for value in values:
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def clean_title(value: str) -> str:
    """Strip downloader noise and site branding from a title."""
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)",
        "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


# ---------------------------------------------------------------------------
# JSON-LD helpers
# ---------------------------------------------------------------------------


def _ld_graph(html_text: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", html_text or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        if isinstance(data, list):
            objects.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            graph = data.get("@graph")
            if isinstance(graph, list):
                objects.extend(item for item in graph if isinstance(item, dict))
            objects.append(data)
    return objects


def _typed(graph: Iterable[Dict[str, Any]],
           type_name: str) -> List[Dict[str, Any]]:
    wanted = type_name.casefold()
    return [
        item for item in graph
        if str(item.get("@type", "")).casefold() == wanted
    ]


def _image_url(value: Any, base: str) -> Optional[str]:
    if isinstance(value, list) and value:
        value = value[0]
    if isinstance(value, dict):
        value = value.get("url")
    text = _clean_text(value)
    return urllib.parse.urljoin(base, text) if text else None


def _keyword_tags(video: Dict[str, Any]) -> List[str]:
    return [
        part.strip()
        for part in str(video.get("keywords") or "").split(",")
        if part.strip()
    ]


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a Kinky Tom scene page into a Stash scene fragment."""
    videos = _typed(_ld_graph(html_text), "VideoObject")
    if not videos:
        raise ScraperError("Scene page has no VideoObject metadata")
    video = videos[0]
    canonical = _canonical(html_text, url)

    title = _clean_text(video.get("name"))
    if not title:
        title = _clean_text(_match(html_text, r"<h1\b[^>]*>(.*?)</h1>"))
    if not title:
        raise ScraperError("Scene has no title")

    performers: List[Dict[str, Any]] = []
    seen = set()
    for actor in video.get("actor") or []:
        if isinstance(actor, dict):
            name = _clean_text(actor.get("name"))
            actor_url = _clean_text(actor.get("url"))
        else:
            name = _clean_text(actor)
            actor_url = ""
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        entry: Dict[str, Any] = {"name": name}
        if actor_url:
            entry["url"] = actor_url
        performers.append(entry)

    author = video.get("author")
    if isinstance(author, dict):
        studio_name = _clean_text(author.get("name"))
    else:
        studio_name = _clean_text(author)
    studio: Optional[Dict[str, Any]] = None
    if studio_name:
        studio = {"name": studio_name}
        channel = _match(
            html_text,
            r'href=[\"\']https?://(?:www\.)?kinkytom\.com/channel/([^/\"\']+)',
        )
        if channel:
            studio["url"] = f"{BASE}/channel/{channel}"

    details = _clean_text(video.get("description"))
    tags = [
        {"name": name}
        for name in _dedupe(_keyword_tags(video))
        if name.casefold() not in {p["name"].casefold() for p in performers}
    ]

    fragment: Dict[str, Any] = {
        "title": title,
        "url": canonical,
        "date": _date(video.get("uploadDate")),
        "image": _image_url(video.get("thumbnailUrl"), canonical),
        "duration": _parse_duration(video.get("duration")),
        "details": details,
        "studio": studio,
        "performers": performers,
        "tags": tags,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    parsed = urllib.parse.urlsplit(text)
    path = parsed.path
    match = SCENE_PATH_RE.match(path)
    if match:
        return f"{BASE}/{match.group('date')}/{match.group('slug')}"
    raise ScraperError(f"Not a Kinky Tom scene URL: {value!r}")


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = _scene_url_from(value)
    return parse_scene(http_text(url), url)


# ---------------------------------------------------------------------------
# Listing/search
# ---------------------------------------------------------------------------


def _scene_cards(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for match in re.finditer(
            r"<a\b([^>]*class=['\"][^'\"]*feedEntry[^'\"]*['\"][^>]*)>"
            r"(.*?)</a>", html_text or "", re.S | re.I):
        tag, inner = match.groups()
        href = _attr(tag, "href")
        if not href:
            continue
        parsed = urllib.parse.urlsplit(href)
        scene_match = SCENE_PATH_RE.match(parsed.path)
        if not scene_match:
            continue
        slug = scene_match.group("slug")
        if slug in seen:
            continue
        title = _clean_text(_match(inner, r"<span[^>]*class=['\"]thbTitle['\"][^>]*>(.*?)</span>"))
        if not title:
            title = _clean_text(_match(inner, r"<img\b[^>]*\balt=['\"]([^'\"]+)"))
        if not title:
            continue
        seen.add(slug)
        image = _match(inner, r"\bdata-echo=['\"]([^'\"]+)")
        if not image:
            image = _match(inner, r"\bsrc=['\"]([^'\"]+)")
        entry: Dict[str, Any] = {
            "title": title,
            "url": urllib.parse.urljoin(BASE, href),
        }
        if image and not image.startswith("data:"):
            entry["image"] = urllib.parse.urljoin(BASE, image)
        scenes.append(entry)
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    # The site's live search is a CSRF-protected AJAX endpoint.  Fall back to
    # the latest-videos feed and match locally; this covers recent releases.
    try:
        scenes = _scene_cards(http_text(f"{BASE}/updates"), limit=200)
    except ScraperError:
        return []
    wanted = _normalise_title(query)
    if not wanted:
        return []
    matches = []
    for scene in scenes:
        normalised = _normalise_title(scene["title"])
        if wanted == normalised:
            rank = 0
        elif wanted in normalised or normalised in wanted:
            rank = 1
        else:
            overlap = len(set(wanted.split()) & set(normalised.split()))
            if overlap < max(2, len(set(wanted.split())) // 2):
                continue
            rank = 2
        matches.append((rank, scene["title"].casefold(), scene))
    matches.sort(key=lambda item: (item[0], item[1]))
    return [scene for _, _, scene in matches[:limit]]


def pick_best(
        items: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    candidates = [item for item in items if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = _normalise_title(title)
    if not wanted:
        return candidates[0]
    for item in candidates:
        if _normalise_title(item.get("title", "")) == wanted:
            return item
    for item in candidates:
        candidate = _normalise_title(item.get("title", ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return item
    return candidates[0]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return None
    best = pick_best(search_scenes(query, limit=limit), query)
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
# Performer parsing
# ---------------------------------------------------------------------------


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a Kinky Tom model page into a Stash performer fragment."""
    graph = _ld_graph(html_text)
    pages = _typed(graph, "CollectionPage")
    page = pages[0] if pages else {}
    canonical = _canonical(html_text, url)

    name = _clean_text(page.get("name"))
    name = re.sub(
        r"\s*-\s*Free Porn.*$", "", name, flags=re.I).strip()
    if not name:
        name = _clean_text(_match(
            html_text, r"<h1\b[^>]*>\s*<span>(.*?)</span>"))
    if not name:
        raise ScraperError("Performer has no name")

    image = _match(
        html_text,
        r"<span[^>]*class=['\"]modelImg['\"][^>]*>.*?<img\b[^>]*"
        r"(?:data-echo|src)=['\"]([^'\"]+)",
    )
    if image:
        image = urllib.parse.urljoin(canonical, image)

    descs = [
        _clean_text(re.sub(r"<[^>]+>", " ", inner))
        for inner in re.findall(
            r"<p\b[^>]*class=['\"]desc['\"][^>]*>(.*?)</p>",
            html_text, re.S | re.I)
    ]
    details = "\n\n".join(name for name in _dedupe(descs) if name)

    slug = ""
    match = MODEL_PATH_RE.search(urllib.parse.urlsplit(canonical).path)
    if match:
        slug = match.group("slug")
    aliases: List[str] = []
    if "-aka-" in slug.casefold():
        parts = re.split(r"-aka-", slug, flags=re.I)
        if parts:
            primary = parts[0].replace("-", " ").title()
            if primary.casefold() != name.casefold():
                aliases.append(primary)
            aliases.extend(
                part.replace("-", " ").title() for part in parts[1:] if part)

    fragment: Dict[str, Any] = {
        "name": name,
        "url": canonical,
        "image": image,
        "details": details or None,
        "aliases": ", ".join(_dedupe(aliases)) or None,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _model_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    parsed = urllib.parse.urlsplit(text)
    if MODEL_PATH_RE.search(parsed.path):
        return f"{BASE}{parsed.path.rstrip('/')}/"
    slug = re.sub(r"[^A-Za-z0-9]+", "-", _clean_text(text)).strip("-")
    raise ScraperError(
        f"Kinky Tom model URLs need the model hash; use the model page URL "
        f"or search by name ({value!r})")


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = _model_url_from(value)
    return parse_performer(http_text(url), url)


def _model_entries(html_text: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    seen = set()
    for tag, inner in re.findall(
            r"(<a\b[^>]*href=['\"][^'\"]*/model/[^'\"]+['\"][^>]*>)(.*?)</a>",
            html_text or "", re.S | re.I):
        href = _attr(tag, "href")
        if not href:
            continue
        parsed = urllib.parse.urlsplit(href)
        if not MODEL_PATH_RE.search(parsed.path):
            continue
        name = _clean_text(_match(
            inner, r"<span[^>]*class=['\"]pName['\"][^>]*>(.*?)</span>"))
        if not name:
            name = _clean_text(_match(
                inner, r"<div[^>]*class=['\"]pNames['\"][^>]*>.*?<p>(.*?)</p>"))
        if not name:
            name = _clean_text(re.sub(r"<[^>]+>", " ", inner))
        if not name:
            continue
        key = urllib.parse.urljoin(BASE, href).casefold()
        if key in seen:
            continue
        seen.add(key)
        entry: Dict[str, Any] = {
            "name": name,
            "url": urllib.parse.urljoin(BASE, href),
        }
        image = _match(inner, r"(?:data-echo|src)=['\"]([^'\"]+)")
        if image and not image.startswith("data:"):
            entry["image"] = urllib.parse.urljoin(BASE, image)
        entries.append(entry)
    return entries


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    wanted = _normalise_title(name)
    if not wanted:
        return []
    entries = _model_entries(http_text(f"{BASE}/search/model"))
    matches = []
    for entry in entries:
        normalised = _normalise_title(entry["name"])
        if normalised == wanted:
            rank = 0
        elif normalised.startswith(wanted):
            rank = 1
        elif wanted in normalised:
            rank = 2
        elif normalised in wanted:
            rank = 3
        else:
            continue
        matches.append((rank, entry["name"].casefold(), entry))
    matches.sort(key=lambda item: (item[0], item[1]))
    return [entry for _, _, entry in matches[:limit]]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    entries = search_performers(cleaned)
    for entry in entries:
        try:
            performer = fetch_performer(entry["url"])
        except ScraperError:
            continue
        if (_normalise_title(performer.get("name", ""))
                == _normalise_title(cleaned)):
            return performer
    if entries:
        try:
            return fetch_performer(entries[0]["url"])
        except ScraperError:
            pass
    return None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and SCENE_PATH_RE.match(urllib.parse.urlsplit(url).path):
        return fetch_scene(url)
    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and MODEL_PATH_RE.search(urllib.parse.urlsplit(url).path):
        return fetch_performer(url)
    name = str(payload.get("name") or "")
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or ""), limit=20)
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
    best = pick_best(results, clean_title(args.title))
    for row in results:
        row["best_match"] = row is best
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_model(args: argparse.Namespace) -> int:
    if MODEL_PATH_RE.search(urllib.parse.urlsplit(str(args.target)).path):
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
        description=(
            "Scrape kinkytom.com metadata (Stash-compatible fragments)."))
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: KINKYTOM_PROXY, HTTPS_PROXY, HTTP_PROXY or "
              "ALL_PROXY)"))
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
    search = sub.add_parser("search", help="Search the latest scenes by title")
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


def _index_entries(_index_url, _timeout, limit, kind):
    """Return the latest scenes from the site's updates feed."""
    if kind not in {"scene", "auto", "all"}:
        return []
    scenes = _scene_cards(http_text(f"{BASE}/updates"), limit=limit or 20)
    return [{"url": scene["url"], "title": scene["title"]} for scene in scenes]


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(
        argv, __file__, entries_provider=_index_entries)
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

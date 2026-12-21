#!/usr/bin/env python3
"""Scrape scene metadata from niceporn.tv.

NicePorn is an index of videos hosted by other tube sites, plus a smaller set
of hosted ``/xid/<id>/`` videos.  Scene pages expose a schema.org
``VideoObject`` JSON-LD block, a visible info card with the source tube and
categories, and a ``video_data`` JavaScript object.  The site has no performer
pages.

Search results are served by the site's AJAX endpoint:

    /cache/find/1/?format=ajax&s=<query>

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array) to stdout.

Proxy support follows the environment Stash runs in: ``NICEPORN_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).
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
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://niceporn.tv"
SITE_HOSTS = ("niceporn.tv", "www.niceporn.tv")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "NICEPORN_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 40

MOV_PATH_RE = re.compile(
    r"^/mov/(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?/?$", re.I)
XID_PATH_RE = re.compile(r"^/xid/(?P<id>\d+)/?$", re.I)
EMBED_PATH_RE = re.compile(r"^/embed/(?P<id>\d+)/?$", re.I)
EMBEDX_PATH_RE = re.compile(r"^/embedx/(?P<id>\d+)/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bniceporn\b"
    r"(?:\s*[.\-]?\s*tv)?\s*[\)\]\}]*\s*",
    re.I,
)
GENERIC_DESCRIPTION_RE = re.compile(
    r"(?i)(?:live\s+on\s+niceporn|fresh\s+scenes\s+added\s+daily\s+to\s+"
    r"niceporn|quality\s+porn\s+on\s+niceporn\.tv)")
GENERIC_META_DESCRIPTION_RE = re.compile(
    r"(?i)^.*?\s+-\s+\d+\s+min\s+video\.\s+Categories:\s+.*?"
    r"Quality\s+porn\s+on\s+Niceporn\.tv\.?$")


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
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": BASE + "/",
        "X-Requested-With": "XMLHttpRequest",
    }


def _curl_text(url: str, proxy: Optional[str]) -> str:
    headers = _request_headers()
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
        "-H", f"X-Requested-With: {headers['X-Requested-With']}",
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
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set NICEPORN_PROXY, "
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
    return " ".join(_html.unescape(str(value or "")).split())


def _document(markup: str):
    try:
        return lxml_html.fromstring(markup)
    except (ValueError, TypeError) as exc:
        raise ScraperError(f"Could not parse page HTML: {exc}") from exc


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


def _ld_nodes(doc) -> List[Dict[str, Any]]:
    nodes: List[Dict[str, Any]] = []
    for script in doc.xpath('//script[@type="application/ld+json"]'):
        try:
            data = json.loads(script.text or "")
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            items = data.get("@graph") or data
        else:
            items = data
        if isinstance(items, dict):
            items = [items]
        for node in items or []:
            if isinstance(node, dict):
                nodes.append(node)
    return nodes


def _ld_of_type(doc, wanted: str) -> Dict[str, Any]:
    for node in _ld_nodes(doc):
        node_type = node.get("@type")
        if node_type == wanted or (
                isinstance(node_type, list) and wanted in node_type):
            return node
    return {}


def _canonical(doc, fallback: str) -> str:
    value = _meta(doc, "og:url")
    if value.startswith("http"):
        return value
    for href in doc.xpath('//link[@rel="canonical"]/@href'):
        value = _clean(href)
        if value.startswith("http"):
            return value
    return _clean(fallback)


def _absolute(value: Any, base: str = BASE + "/") -> str:
    text = _clean(value)
    if not text:
        return ""
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _video_data(html_text: str) -> Dict[str, Any]:
    match = re.search(
        r"var\s+video_data\s*=\s*'(\{.*?\})'\s*;", html_text or "", re.S)
    if not match:
        return {}
    try:
        data = json.loads(match.group(1))
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _parse_date(value: Any) -> str:
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", _clean(value))
    return "-".join(match.groups()) if match else ""


def _parse_duration(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = _clean(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    iso = re.fullmatch(
        r"P(?:(?P<days>\d+)D)?"
        r"(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?"
        r"(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?",
        text, re.I)
    if iso and any(iso.groups()):
        parts = {key: float(val or 0) for key, val in iso.groupdict().items()}
        return int(
            parts["days"] * 86400 + parts["hours"] * 3600
            + parts["minutes"] * 60 + parts["seconds"]) or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    units = {
        "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
        "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
        "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    }
    parts = re.findall(
        r"(\d+(?:\.\d+)?)\s*"
        r"(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
        text, re.I)
    if parts:
        total = sum(float(amount) * units[unit.lower()] for amount, unit in parts)
        return int(total) or None
    return None


def _drop_empty(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in fragment.items()
        if value not in (None, "", [], {})
    }


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    return any(host == site or host.endswith("." + site) for site in SITE_HOSTS)


def _scene_kind_and_id(path: str) -> tuple:
    for kind, pattern in (("mov", MOV_PATH_RE), ("xid", XID_PATH_RE)):
        match = pattern.match(path or "")
        if match:
            return kind, match.group("id")
    return "", ""


def is_scene_url(url: str) -> bool:
    if not url or not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(url).path or ""
    return bool(
        MOV_PATH_RE.match(path) or XID_PATH_RE.match(path)
        or EMBED_PATH_RE.match(path) or EMBEDX_PATH_RE.match(path))


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", _clean(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
        r"4k|uhd)\b)+\s*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _scene_title(doc, video_ld: Dict[str, Any]) -> str:
    title = _clean(" ".join(doc.xpath(
        '//h1[@id="videotitle"]//span[contains(@class,"play-title__text")]'
        '//text()')))
    if title:
        return title
    title = _clean(" ".join(doc.xpath('//h1[@id="videotitle"]//text()')))
    if title:
        return title
    title = _clean(video_ld.get("name"))
    if title:
        return title
    title = _meta(doc, "og:title")
    if title:
        return title
    for text in doc.xpath("//title/text()"):
        title = _clean(str(text).split(" - ", 1)[0])
        if title:
            return title
    return ""


def _scene_image(doc, video_ld: Dict[str, Any], base: str) -> str:
    image = video_ld.get("thumbnailUrl")
    if isinstance(image, list):
        image = next((item for item in image if item), "")
    image = _clean(image) or _meta(doc, "og:image")
    return _absolute(image, base)


def _scene_studio(doc, data: Dict[str, Any]) -> Dict[str, str]:
    for link in doc.xpath('//*[@id="video_tube_show"]//a'):
        name = _clean(link.text_content())
        if name:
            return {"name": name}
    for key in ("partner", "source"):
        name = _clean(data.get(key))
        if name and "." not in name:
            return {"name": name}
    return {}


def _scene_tags(doc) -> List[Dict[str, str]]:
    names: List[str] = []
    for link in doc.xpath('//*[@id="video-page_details"]//a[@href]'):
        path = urllib.parse.urlsplit(link.get("href") or "").path or ""
        if not any(path.startswith(prefix) for prefix in (
                "/movs/", "/search/", "/tag/")):
            continue
        name = _clean(link.text_content())
        if name:
            names.append(name)
    return _normalise_tag_list(names)


def _scene_details(doc, video_ld: Dict[str, Any]) -> str:
    details = ""
    for node in doc.xpath('//*[@id="video-desc"]'):
        details = _clean(node.text_content())
        if details:
            break
    if not details:
        details = _clean(video_ld.get("description"))
    if not details:
        return ""
    if GENERIC_DESCRIPTION_RE.search(details):
        return ""
    if GENERIC_META_DESCRIPTION_RE.match(details):
        return ""
    return details


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a NicePorn scene page into a Stash scene fragment."""
    doc = _document(html_text)
    video_ld = _ld_of_type(doc, "VideoObject")
    data = _video_data(html_text)
    canonical = _canonical(doc, url)

    title = _scene_title(doc, video_ld)
    if not title:
        raise ScraperError("Scene has no title")

    path = urllib.parse.urlsplit(canonical).path or ""
    _, video_id = _scene_kind_and_id(path)
    if not video_id:
        video_id = _clean(data.get("video_id"))
    if not video_id:
        video_id = _clean(url)

    date = _parse_date(video_ld.get("uploadDate"))
    if not date:
        date = _parse_date(data.get("joindate"))

    duration = _parse_duration(video_ld.get("duration"))
    if not duration:
        duration = _parse_duration(data.get("duration"))
    if not duration:
        for text in doc.xpath('//*[@id="video_duration"]//text()'):
            duration = _parse_duration(text)
            if duration:
                break

    fragment = {
        "title": title,
        "code": video_id,
        "url": canonical,
        "date": date,
        "image": _scene_image(doc, video_ld, canonical),
        "details": _scene_details(doc, video_ld),
        "duration": duration,
        "studio": _scene_studio(doc, data),
        "tags": _scene_tags(doc),
    }
    return _drop_empty(fragment)


def scene_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    absolute = _absolute(text, BASE + "/")
    if not _host_ok(absolute):
        raise ScraperError(f"Not a NicePorn URL: {value!r}")
    path = urllib.parse.urlsplit(absolute).path or ""
    mov = MOV_PATH_RE.match(path)
    if mov:
        slug = mov.group("slug")
        if slug:
            return f"{BASE}/mov/{mov.group('id')}/{slug}/"
        return f"{BASE}/mov/{mov.group('id')}/x/"
    xid = XID_PATH_RE.match(path)
    if xid:
        return f"{BASE}/xid/{xid.group('id')}/"
    embed = EMBED_PATH_RE.match(path)
    if embed:
        return f"{BASE}/embed/{embed.group('id')}/"
    embedx = EMBEDX_PATH_RE.match(path)
    if embedx:
        return f"{BASE}/embedx/{embedx.group('id')}/"
    raise ScraperError(f"Not a NicePorn scene URL: {value!r}")


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    path = urllib.parse.urlsplit(url).path or ""
    embedx = EMBEDX_PATH_RE.match(path)
    if embedx:
        target = f"{BASE}/xid/{embedx.group('id')}/"
        return parse_scene(http_text(target), target)
    embed = EMBED_PATH_RE.match(path)
    if embed:
        video_id = embed.group("id")
        try:
            target = f"{BASE}/mov/{video_id}/x/"
            return parse_scene(http_text(target), target)
        except ScraperError as exc:
            if exc.status not in (403, 404, 410):
                raise
        target = f"{BASE}/xid/{video_id}/"
        return parse_scene(http_text(target), target)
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
    scenes: List[Dict[str, Any]] = []
    seen = set()
    anchors = doc.xpath(
        '//a[contains(concat(" ", normalize-space(@class), " "), " item_a ")'
        ' and @href]')
    for anchor in anchors:
        href = _clean(anchor.get("href"))
        path = urllib.parse.urlsplit(href).path or ""
        if not (MOV_PATH_RE.match(path) or XID_PATH_RE.match(path)):
            continue
        scene_url = _absolute(href, BASE + "/")
        if not scene_url or scene_url in seen:
            continue
        cards = anchor.xpath("ancestor::*[starts-with(@id,'post-')][1]")
        card = cards[0] if cards else anchor.getparent()
        title = ""
        if card is not None:
            for node in card.xpath(
                    './/*[contains(@class,"item_title_text")]'
                    ' | .//*[contains(@class,"item_title")]'):
                title = _clean(node.text_content())
                if title:
                    break
        if not title:
            title = _clean(anchor.get("title"))
        if not title and card is not None:
            for img in card.xpath(".//img"):
                title = _clean(img.get("alt"))
                if title:
                    break
        if not title:
            continue
        image = ""
        if card is not None:
            for node in card.xpath(".//img"):
                image = _absolute(
                    node.get("src") or node.get("data-src") or "", BASE + "/")
                if image:
                    break
        duration = None
        if card is not None:
            for node in card.xpath(
                    './/*[contains(concat(" ", normalize-space(@class), " "),'
                    ' " duration ")]'):
                duration = _parse_duration(node.text_content())
                if duration:
                    break
        studio = ""
        tags: List[Dict[str, str]] = []
        if card is not None:
            names: List[str] = []
            for link in card.xpath(
                    './/*[contains(@class,"item_info_link")]//a[@href]'):
                link_path = urllib.parse.urlsplit(
                    link.get("href") or "").path or ""
                name = _clean(link.text_content())
                if not name:
                    continue
                if link_path.startswith("/tube/") and not studio:
                    studio = name
                elif any(link_path.startswith(prefix) for prefix in (
                        "/movs/", "/search/", "/tag/")):
                    names.append(name)
            tags = _normalise_tag_list(names)
        seen.add(scene_url)
        scenes.append(_drop_empty({
            "title": title,
            "url": scene_url,
            "image": image,
            "duration": duration,
            "studio": {"name": studio} if studio else {},
            "tags": tags,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _search_once(text: str) -> List[Dict[str, Any]]:
    query = urllib.parse.urlencode({"format": "ajax", "s": text})
    try:
        return parse_scene_list(
            http_text(f"{BASE}/cache/find/1/?{query}"))
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise


def search_scenes(
        title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    cleaned = " ".join(title.split())
    scenes = _search_once(cleaned)
    if not scenes:
        simplified = " ".join(re.sub(r"[^\w\s-]", " ", cleaned).split())
        if simplified and simplified != cleaned:
            scenes = _search_once(simplified)
    return scenes[:limit] if limit else scenes


def pick_best_scene(
        scenes: List[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(list(scenes), title, keys=("title",))


def scene_for_title(
        title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
    if not best:
        return None
    try:
        return fetch_scene(str(best.get("url") or ""))
    except ScraperError:
        return best


# ---------------------------------------------------------------------------
# Stash wiring
# ---------------------------------------------------------------------------


def _fragment_urls(payload: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    raw = payload.get("urls")
    if isinstance(raw, str):
        urls.append(raw)
    elif isinstance(raw, list):
        urls.extend(str(item) for item in raw if item)
    url = payload.get("url")
    if isinstance(url, str) and url:
        urls.append(url)
    cleaned: List[str] = []
    for item in urls:
        text = _clean(item)
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_scene_url(url):
            return fetch_scene(url)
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape NicePorn metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: NICEPORN_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment",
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
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override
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

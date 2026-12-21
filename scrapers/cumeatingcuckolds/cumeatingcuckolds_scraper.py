#!/usr/bin/env python3
"""Scrape scene and performer metadata from cumeatingcuckolds.com.

The tour exposes legacy clip pages under
``/fhgs/flash/<model-slug>/<id>`` (sometimes with an extra trailing numeric
segment), full movie pages under ``/fhgs/movies/<model-slug>/<id>`` and
current update pages under ``/tour/updates/<id>``.  Scene pages carry a
schema.org ``VideoObject`` block plus the visible description and a free
trailer, while performer profiles live under ``/tour/models/<id>``.  There is
no text search on the tour; performers are browsed alphabetically and title
lookups are not supported.

The full scenes are members-only, so this is a metadata-only Stash scraper
with no yt-dlp extractor.

Two ways to use the module:

* Standalone CLI (``scene``, ``performer``, ``performers``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array) to stdout.

Proxy support follows the environment Stash runs in:
``CUMEATINGCUCKOLDS_PROXY`` (or ``--proxy``) overrides, then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or lower case).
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
from xscrape_common.titles import normalise_title
from xscrape_common.titles import pick_best as _pick_best_title

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://www.cumeatingcuckolds.com"
SITE_HOSTS = ("cumeatingcuckolds.com", "www.cumeatingcuckolds.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "CUMEATINGCUCKOLDS_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 40
PERFORMER_PAGE_LIMIT = 4

LEGACY_SCENE_PATH_RE = re.compile(
    r"^/fhgs/(?:flash|movies)/(?P<slug>[^/]+)/(?P<id>\d+)"
    r"(?:/[^/?#]+)?/?$", re.I)
UPDATE_SCENE_PATH_RE = re.compile(
    r"^/tour/updates/(?P<id>\d+)/?$", re.I)
PERFORMER_PATH_RE = re.compile(
    r"^/tour/models/(?P<id>\d+)/?$", re.I)
ISO_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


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
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": BASE + "/",
    }


def _curl_text(url: str, proxy: Optional[str]) -> str:
    headers = _request_headers()
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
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
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set "
            "CUMEATINGCUCKOLDS_PROXY, HTTPS_PROXY or HTTP_PROXY if the site "
            "is blocked.") from exc


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """Fetch a page, preferring curl so SOCKS proxies work too."""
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
    return " ".join(str(value or "").split())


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


def _absolute(value: Any, base: str) -> str:
    text = _clean(value)
    if not text:
        return ""
    return urllib.parse.urljoin(base, text)


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    return any(host == site or host.endswith("." + site) for site in SITE_HOSTS)


def is_scene_url(url: str) -> bool:
    if not url or not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(url).path or ""
    return bool(
        LEGACY_SCENE_PATH_RE.match(path) or UPDATE_SCENE_PATH_RE.match(path))


def is_performer_url(url: str) -> bool:
    if not url or not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(url).path or ""
    return bool(PERFORMER_PATH_RE.match(path))


def _iso_date(value: Any) -> str:
    match = ISO_DATE_RE.match(_clean(value))
    return match.group(1) if match else ""


def _drop_empty(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in fragment.items()
        if value not in (None, "", [], {})
    }


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _scene_title(doc, video_ld: Dict[str, Any]) -> str:
    title = _clean(video_ld.get("name"))
    if title:
        return title
    for heading in doc.xpath("//h1"):
        text = _clean(heading.text_content())
        if text and text.casefold() not in {
                "the #1 cuckolding site in the world!"}:
            return text.rstrip("!")
    return _meta(doc, "og:title").split(" - ", 1)[0].strip()


def _scene_details(doc, video_ld: Dict[str, Any]) -> str:
    for selector in (
            '//p[contains(@class, "blurb")]',
            '//p[contains(@class, "text-lg") and contains(@class, "mb-4")]'):
        for paragraph in doc.xpath(selector):
            text = _clean(paragraph.text_content())
            if text:
                return text
    return _clean(_html.unescape(str(video_ld.get("description") or "")))


def _scene_image(doc, video_ld: Dict[str, Any], base: str) -> str:
    image = _clean(video_ld.get("thumbnailUrl"))
    if not image:
        image = _meta(doc, "og:image")
    if not image:
        for video in doc.xpath("//video[@poster]"):
            image = _clean(video.get("poster"))
            if image:
                break
    return _absolute(image, base)


def _scene_performers(doc, video_ld: Dict[str, Any],
                      base: str) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()
    actors = video_ld.get("actor")
    if isinstance(actors, dict):
        actors = [actors]
    for actor in actors or []:
        if not isinstance(actor, dict):
            continue
        name = _clean(actor.get("name"))
        if not name:
            continue
        url = _absolute(actor.get("url"), base)
        key = (url or name).casefold()
        if key in seen:
            continue
        seen.add(key)
        entry: Dict[str, str] = {"name": name}
        if url:
            entry["url"] = url
        performers.append(entry)
    if performers:
        return performers
    # Fallback: the "Starring:" row on preview pages.
    for link in doc.xpath(
            '//div[contains(@class, "meta") and '
            'contains(., "Starring:")]/a[contains(@href, "/tour/models/")]'):
        name = _clean(link.text_content())
        url = _absolute(link.get("href"), base)
        if not name or (url or name).casefold() in seen:
            continue
        seen.add((url or name).casefold())
        entry = {"name": name}
        if url:
            entry["url"] = url
        performers.append(entry)
    return performers


def _scene_studio(video_ld: Dict[str, Any]) -> Dict[str, str]:
    publisher = video_ld.get("publisher")
    if isinstance(publisher, dict):
        name = _clean(publisher.get("name"))
        if name:
            studio: Dict[str, str] = {"name": name}
            url = _absolute(publisher.get("url"), BASE + "/")
            if url:
                studio["url"] = url
            return studio
    return {"name": "Cum Eating Cuckolds", "url": BASE + "/"}


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    doc = _document(html_text)
    video_ld = _ld_of_type(doc, "VideoObject")
    canonical = _canonical(doc, url)

    title = _scene_title(doc, video_ld)
    if not title:
        raise ScraperError("Scene has no title")

    fragment = {
        "title": title,
        "details": _scene_details(doc, video_ld),
        "url": canonical,
        "image": _scene_image(doc, video_ld, canonical),
        "date": _iso_date(video_ld.get("uploadDate")),
        "performers": _scene_performers(doc, video_ld, canonical),
        "studio": _scene_studio(video_ld),
    }
    return _drop_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = _clean(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(text):
        raise ScraperError(f"Not a Cum Eating Cuckolds scene URL: {value!r}")
    return parse_scene(http_text(text), text)


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    doc = _document(html_text)
    canonical = _canonical(doc, url)

    name = ""
    for node in doc.xpath('//h2[contains(@class, "model-name")]'):
        name = _clean(node.text_content())
        if name:
            break
    if not name:
        heading = doc.xpath("//h1")
        if heading:
            name = _clean(heading[0].text_content()).split(" - ", 1)[0].strip()
    if not name:
        name = _meta(doc, "og:title").split(" - ", 1)[0].strip()
    if not name:
        raise ScraperError("Performer has no name")

    details = ""
    for node in doc.xpath('//p[contains(@class, "model-summary")]'):
        details = _clean(node.text_content())
        if details:
            break

    image = _meta(doc, "og:image")
    if not image:
        image = " ".join(
            doc.xpath('//div[contains(@class, "model-overview-image")]'
                      '//img/@src'))
    image = _absolute(image, canonical)

    fragment = {
        "name": name,
        "url": canonical,
        "details": details,
        "image": image,
    }
    return _drop_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = _clean(value)
    if not text:
        raise ScraperError("Performer URL is empty")
    if not is_performer_url(text):
        raise ScraperError(f"Not a Cum Eating Cuckolds performer URL: {value!r}")
    return parse_performer(http_text(text), text)


def parse_performer_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    doc = _document(html_text)
    performers: List[Dict[str, Any]] = []
    seen = set()
    for link in doc.xpath(
            '//div[contains(@class, "star-card")]'
            '//a[contains(@class, "star-card-link")]'):
        url = _absolute(link.get("href"), BASE + "/")
        if not url or not is_performer_url(url):
            continue
        if url.casefold() in seen:
            continue
        images = link.xpath(".//img/@alt")
        name = _clean(images[0]) if images else ""
        if not name:
            text = _clean(link.text_content())
            name = re.sub(r"\s+\d+\s+updates?\s*$", "", text).strip()
        if not name:
            continue
        seen.add(url.casefold())
        performers.append({"name": name, "url": url})
        if limit and len(performers) >= limit:
            break
    return performers


def _next_performer_page(html_text: str, current_url: str) -> Optional[str]:
    doc = _document(html_text)
    for href in doc.xpath(
            '//a[contains(@class, "pagination-next") and @href]/@href'
            ' | //link[@rel="next"]/@href'):
        url = _absolute(href, current_url)
        if url and "page=" in url:
            return url
    return None


def search_performers(
        name: str, limit: int = 20,
        max_pages: int = PERFORMER_PAGE_LIMIT,
        stop_on_exact: bool = False) -> List[Dict[str, Any]]:
    query = _clean(name)
    if not query:
        return []
    wanted = normalise_title(query)
    letter = query[:1].upper()
    params: Dict[str, str] = {"sort": "alpha"}
    if letter.isalpha() and letter.isascii():
        params["k"] = letter
    url: Optional[str] = BASE + "/tour/models?" + urllib.parse.urlencode(params)
    performers: List[Dict[str, Any]] = []
    seen = set()
    page = 0
    while url and page < max(1, max_pages):
        markup = http_text(url)
        for entry in parse_performer_list(markup, limit=limit):
            key = entry["url"].casefold()
            if key in seen:
                continue
            seen.add(key)
            performers.append(entry)
            if limit and len(performers) >= limit:
                return performers[:limit]
        if stop_on_exact and any(
                normalise_title(entry.get("name")) == wanted
                for entry in performers):
            break
        page += 1
        url = _next_performer_page(markup, url)
    return performers[:limit] if limit else performers


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean(name)
    if not cleaned:
        return None
    entries = search_performers(
        cleaned, limit=100, max_pages=PERFORMER_PAGE_LIMIT,
        stop_on_exact=True)
    best = _pick_best_title(entries, cleaned, keys=("name", "title"))
    if not best:
        return None
    try:
        return fetch_performer(best.get("url"))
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


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_performer_url(url):
            return fetch_performer(url)
    name = _clean(payload.get("name")) or _clean(payload.get("title"))
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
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


def _cmd_performer(args: argparse.Namespace) -> int:
    if is_performer_url(args.target):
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
        description="Scrape Cum Eating Cuckolds metadata "
                    "(Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: CUMEATINGCUCKOLDS_PROXY, HTTPS_PROXY, "
              "HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)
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

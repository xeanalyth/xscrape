#!/usr/bin/env python3
"""Scrape scene metadata from YouJizz.

YouJizz scene pages carry a schema.org ``VideoObject`` block (title, duration,
upload date and thumbnail) plus a ``div.tag-list`` with the category tags. The
site has no usable performer profiles any more: the ``/pornstars`` directory
renders empty and scene pages do not link models, so only scene actions are
declared.

Two ways to use it:

* Standalone CLI (``scene``, ``search``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or ``{}`` on a miss) to
  stdout.

A miss returns ``{}`` (not ``null``). Stash 0.32 panics in
``scrapeSingleScene`` when a script fragment scraper prints JSON null, so the
empty object is deliberate.

Proxy support follows the environment Stash runs in: ``YOUJIZZ_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.tags import split_compound_tag_name as _split_compound_tag_name
from xscrape_common.index import run_index_cli
from xscrape_common.titles import pick_best as _pick_best_title
from xscrape_common.titles import title_match_score

try:  # pragma: no cover - depends on the host environment
    from curl_cffi import requests as _curl_cffi_requests
except Exception:  # pragma: no cover
    _curl_cffi_requests = None

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

SITE = "YouJizz"
BASE = "https://www.youjizz.com"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
PROXY_ENV_VARS = (
    "YOUJIZZ_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 40
SCENE_PATH_RE = re.compile(r"/videos/(?P<slug>[^/?#]+?)-(?P<id>\d{5,12})\.html")
EMBED_PATH_RE = re.compile(r"/videos/embed/(?P<id>\d{5,12})")
ID_RE = re.compile(r"(?<!\d)(\d{6,12})(?!\d)")
ISO_DURATION_RE = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")

_proxy_override: Optional[str] = None


RETRY_STATUSES = (403, 429, 503)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value:
            return value
    return None


def _urllib_page(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": proxy, "https": proxy})
    ) if proxy else urllib.request.build_opener()
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ScraperError(f"Not found: {url}", status=404) from exc
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        status = None
        if "403" in str(exc.reason):
            status = 403
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set YOUJIZZ_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.",
            status=status) from exc


def _curl_cffi_page(url: str, proxy: Optional[str]) -> str:
    """Fetch *url* with Chrome TLS impersonation via optional curl_cffi."""
    if _curl_cffi_requests is None:
        raise ScraperError("curl_cffi is not installed")
    kwargs: Dict[str, Any] = {}
    if proxy:
        kwargs["proxies"] = {"http": proxy, "https": proxy}
    try:
        response = _curl_cffi_requests.get(
            url,
            impersonate="chrome",
            timeout=TIMEOUT,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "en-US,en;q=0.9",
            },
            **kwargs,
        )
    except Exception as exc:  # curl_cffi raises its own request exceptions
        raise ScraperError(f"Request failed for {url}: {exc}") from exc
    if response.status_code >= 400:
        raise ScraperError(
            f"HTTP {response.status_code} for {url}",
            status=response.status_code)
    return response.text


def fetch_page(url: str) -> str:
    """Download a page, honouring the configured proxy.

    The site and its proxy egress occasionally answer a transient HTTP 403
    (or tunnel 403). Retry those, preferring a browser-impersonated request
    when ``curl_cffi`` is available.
    """
    proxy = _proxy()
    last_error: Optional[ScraperError] = None
    for attempt in range(3):
        try:
            return _urllib_page(url, proxy)
        except ScraperError as exc:
            last_error = exc
            if exc.status is not None and exc.status not in RETRY_STATUSES:
                raise
        if attempt == 0 and _curl_cffi_requests is not None:
            try:
                return _curl_cffi_page(url, proxy)
            except ScraperError as exc:
                last_error = exc
        time.sleep(1 + attempt)
    assert last_error is not None
    raise last_error


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _document(markup: str):
    return lxml_html.fromstring(markup)


def _json_ld_video(doc) -> Dict[str, Any]:
    for script in doc.xpath('//script[@type="application/ld+json"]'):
        try:
            data = json.loads(script.text or "")
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            items = data.get("@graph") or [data]
        else:
            items = data
        if isinstance(items, dict):
            items = [items]
        for node in items or []:
            if isinstance(node, dict) and node.get("@type") == "VideoObject":
                return node
    return {}


def _duration_seconds(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    match = ISO_DURATION_RE.fullmatch(str(value).strip())
    if not match:
        return None
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _canonical(doc, fallback: str) -> str:
    video = _json_ld_video(doc)
    url = str(video.get("url") or "").strip()
    if url.startswith("http"):
        return url
    og_url = doc.xpath('//meta[@property="og:url"]/@content')
    if og_url and og_url[0].startswith("http"):
        return og_url[0]
    canonical = doc.xpath('//link[@rel="canonical"]/@href')
    if canonical and canonical[0].startswith("http"):
        return canonical[0]
    return fallback


def _tags(doc) -> List[Dict[str, str]]:
    wrappers = doc.xpath(
        '//div[contains(concat(" ", normalize-space(@class), " "), '
        '" tag-list ")]')
    if not wrappers:
        return []
    names = [
        _split_compound_tag_name(_clean(anchor.text_content()))
        for anchor in wrappers[0].xpath('.//a[contains(@href,"/tags/")]')
        if _clean(anchor.text_content())
    ]
    return _normalise_tag_list(names)


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    doc = _document(markup)
    video = _json_ld_video(doc)
    title = _clean(video.get("name"))
    if not title:
        og_title = doc.xpath('//meta[@property="og:title"]/@content')
        title = _clean(og_title[0]) if og_title else ""
    if not title:
        return {}
    image = video.get("thumbnailUrl")
    if isinstance(image, list):
        image = image[0] if image else None
    if not image:
        og_image = doc.xpath('//meta[@property="og:image"]/@content')
        image = og_image[0] if og_image else None
    if isinstance(image, str) and image.startswith("//"):
        image = f"https:{image}"
    upload = _clean(video.get("uploadDate"))
    fragment: Dict[str, Any] = {
        "title": title,
        "details": _clean(video.get("description")) or None,
        "date": upload[:10] if upload else None,
        "duration": _duration_seconds(video.get("duration")),
        "tags": _tags(doc),
        "image": image,
        "urls": [_canonical(doc, url)],
    }
    return _pruned(fragment)


def _pruned(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _scene_url(value: Any) -> Optional[str]:
    text = _clean(value)
    match = SCENE_PATH_RE.search(text)
    if match:
        return f"{BASE}/videos/{match.group('slug')}-{match.group('id')}.html"
    return None


def _embed_id(value: Any) -> Optional[str]:
    match = EMBED_PATH_RE.search(_clean(value))
    return match.group("id") if match else None


def _search_results(markup: str) -> List[Dict[str, Any]]:
    doc = _document(markup)
    found: Dict[str, Dict[str, Any]] = {}
    for anchor in doc.xpath('//a[contains(@href,"/videos/") and '
                            'contains(@href,".html")]'):
        href = anchor.get("href") or ""
        match = SCENE_PATH_RE.search(href)
        if not match:
            continue
        scene_id = match.group("id")
        # Result cards have a duration/quality anchor ("HD", "12:34") and a
        # separate title anchor; keep the longest label per scene.
        title = _clean(anchor.text_content())
        node = anchor
        for _ in range(3):
            node = node.getparent()
            if node is None:
                break
            images = node.xpath('.//img[@alt]')
            if images:
                alt = _clean(images[0].get("alt"))
                if len(alt) > len(title):
                    title = alt
                break
        existing = found.get(scene_id)
        if existing and len(existing["title"]) >= len(title):
            continue
        found[scene_id] = {
            "id": scene_id,
            "title": title,
            "url": urllib.parse.urljoin(BASE, href),
        }
    return list(found.values())


def search_scenes(title: str, limit: int = 10) -> List[Dict[str, Any]]:
    query = urllib.parse.quote(_clean(title).replace(" ", "-"), safe="")
    markup = fetch_page(f"{BASE}/search/{query}-1.html")
    results = _search_results(markup)
    for result in results:
        result["score"] = title_match_score(title, result["title"])
    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:limit]


def _fetch_scene(url: str) -> Dict[str, Any]:
    return parse_scene(fetch_page(url), url)


def _scene_from_embed(scene_id: str) -> Dict[str, Any]:
    """Resolve ``/videos/embed/<id>`` to its canonical scene page."""
    try:
        embed = fetch_page(f"{BASE}/videos/embed/{scene_id}")
    except ScraperError:
        return {}
    doc = _document(embed)
    og_title = doc.xpath('//meta[@property="og:title"]/@content')
    title = _clean(og_title[0]) if og_title else ""
    if not title:
        return {}
    for result in search_scenes(title):
        if result["id"] == scene_id:
            return _fetch_scene(result["url"])
    return {}


def scene_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    candidates = [payload.get("url"), *(payload.get("urls") or [])]
    for candidate in candidates:
        url = _scene_url(candidate)
        if url:
            return _fetch_scene(url)
        scene_id = _embed_id(candidate)
        if scene_id:
            return _scene_from_embed(scene_id)
    query = _clean(payload.get("title")) or _clean(payload.get("filename"))
    if query:
        identifier = ID_RE.search(query)
        if identifier and not _scene_url(query):
            return _scene_from_embed(identifier.group(1))
        results = search_scenes(query)
        best = _pick_best_title(results, query, keys=("title",))
        if best:
            return _fetch_scene(best["url"])
    return {}


def scene_search(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return sceneByName results; Stash expects a list for search actions."""
    query = _clean(payload.get("name")) or _clean(payload.get("title"))
    if not query:
        return []
    results = search_scenes(query, limit=5)
    best = _pick_best_title(results, query, keys=("title",))
    if not best:
        return []
    scene = _fetch_scene(best["url"])
    return [scene] if scene else []


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByName":
        return scene_search(payload)
    if action in ("sceneByURL", "sceneByFragment", "sceneByQueryFragment"):
        return scene_fragment(payload)
    raise ScraperError(f"Unsupported Stash action: {action}")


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


def _stash(action: str) -> int:
    search_action = action.endswith("ByName")
    try:
        payload = json.load(sys.stdin)
    except ValueError as exc:
        print(f"error: invalid JSON on stdin: {exc}", file=sys.stderr)
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    try:
        result = _stash_result(stash_action(action, payload))
    except Exception as exc:  # always emit JSON so Stash does not see EOF
        print(f"error: {exc}", file=sys.stderr)
        result = [] if search_action else {}
    if result is None:
        result = [] if search_action else {}
    print(json.dumps(result, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape YouJizz scene metadata for Stash.")
    parser.add_argument("--proxy", help=(
        "Proxy URL (default: YOUJIZZ_PROXY, HTTPS_PROXY, HTTP_PROXY "
        "or ALL_PROXY)"))
    parser.add_argument("--stash", metavar="OPERATION", help=(
        "Run as a Stash script scraper: read JSON on stdin and write JSON on "
        "stdout. Operations: sceneByURL, sceneByName, sceneByFragment, "
        "sceneByQueryFragment"))
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment by URL or id")
    scene.add_argument("target")
    search = sub.add_parser("search", help="Print scene search results")
    search.add_argument("query")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.proxy:
        _proxy_override = args.proxy
    try:
        if args.stash:
            return _stash(args.stash)
        if args.command == "scene":
            url = _scene_url(args.target)
            if not url:
                print("error: not a YouJizz scene URL", file=sys.stderr)
                return 2
            print(json.dumps(parse_scene(fetch_page(url), url),
                             indent=2, ensure_ascii=False))
            return 0
        if args.command == "search":
            print(json.dumps(search_scenes(args.query), indent=2,
                             ensure_ascii=False))
            return 0
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Scrape GayHDPorno scene metadata for Stash.

GayHDPorno is a server-rendered tube. Scene pages expose OpenGraph/Yandex
metadata and direct MP4 sources; the search page is ``/se/?query=<text>``.
There are no performer/profile pages.

Stash mode:

    gayhdporno_scraper.py --stash sceneByURL

Proxy support follows Stash's environment: ``GAYHDPORNO_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case). SOCKS proxies are supported
through ``curl``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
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
from xscrape_common.flaresolverr import request_with_session
from xscrape_common.flaresolverr import solver_default_url as _solver_default_url
from xscrape_common.flaresolverr import persist_solution as _persist_solution

BASE = "https://gayhdporno.com"
STUDIO = "GayHDPorno"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
HTML_ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
)
PROXY_ENV_VARS = (
    "GAYHDPORNO_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
FLARESOLVERR_URL = (
    os.environ.get("GAYHDPORNO_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or _solver_default_url()
)
FLARESOLVERR_TIMEOUT = int(
    os.environ.get("GAYHDPORNO_FLARESOLVERR_TIMEOUT_MS") or 25000)
FLARESOLVERR_SESSION = (
    os.environ.get("GAYHDPORNO_FLARESOLVERR_SESSION") or "gayhdporno")
SOLVER_STATUSES = (403, 429, 503)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:gayhdporno(?:\s*[.\-]?\s*com)?|xxx\s+videos?)\b"
    r"\s*[\)\]\}]*\s*")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:/]+|[\s\-\u2013\u2014_|:/]+$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
VIDEO_PATH_RE = re.compile(r"/videos/[^/?#]+", re.I)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


# Cloudflare answers 448 for its custom block page; 429/503 are rate limits.
TRANSIENT_STATUSES = (429, 448, 503)
RETRY_DELAYS = (2.0, 4.0)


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
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", f"Accept: {HTML_ACCEPT}",
        "-H", f"Referer: {BASE}/",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        process = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured") from exc
    if process.returncode != 0:
        detail = process.stderr.strip() or f"exit code {process.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = process.stdout.rpartition("\n__HTTP_STATUS__")
    status = int(status_text or 0)
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": HTML_ACCEPT,
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": f"{BASE}/",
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
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(f"Request failed for {url}: {exc.reason}") from exc
    return body.decode(charset, "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _request(url: str, proxy: Optional[str]) -> str:
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


def _flaresolverr_text(url: str, proxy: Optional[str] = None) -> Optional[str]:
    """Fetch *url* through the configured solver, or return None."""
    if not FLARESOLVERR_URL:
        return None
    proxy = proxy if proxy is not None else _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": FLARESOLVERR_TIMEOUT,
    }
    data = request_with_session(
        FLARESOLVERR_URL, payload, FLARESOLVERR_TIMEOUT / 1000 + 10,
        session=FLARESOLVERR_SESSION, proxy=proxy)
    if not isinstance(data, dict):
        return None
    if str(data.get("status") or "").casefold() != "ok":
        return None
    _persist_solution(url, data, proxy)
    solution = data.get("solution") or {}
    body = solution.get("response")
    return str(body) if body else None


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    # The WAF intermittently answers 448/429/503 under load; one or two short
    # retries clear it without stalling a scan for the full request timeout.
    last_error: Optional[ScraperError] = None
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            return _request(url, proxy)
        except ScraperError as exc:
            last_error = exc
            if exc.status not in TRANSIENT_STATUSES or attempt >= len(RETRY_DELAYS):
                break
            time.sleep(RETRY_DELAYS[attempt])
    # The configured direct/proxy egress gets a plain nginx 403 while the
    # solver clears the site's edge filter.  Prefer a solved page when the
    # direct route was blocked.
    if last_error is not None and last_error.status in SOLVER_STATUSES:
        solved = _flaresolverr_text(url, proxy)
        if solved:
            return solved
    if last_error is not None:
        raise last_error
    raise AssertionError("unreachable")


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _document(markup: str):
    from lxml import html as lxml_html

    if not markup or not markup.strip():
        raise ScraperError("Empty page")
    return lxml_html.fromstring(markup)


def _text(node) -> str:
    return " ".join(node.text_content().split()) if node is not None else ""


def _first(doc, xpath: str) -> Optional[str]:
    for value in doc.xpath(xpath):
        text = _text(value) if hasattr(value, "text_content") else str(value or "")
        text = text.strip()
        if text:
            return text
    return None


def _meta(doc, prop: str) -> Optional[str]:
    return _first(doc, f"//meta[@property='{prop}']/@content")


def _scene_url(value: str, doc=None) -> Optional[str]:
    url = (value or "").strip()
    if not url and doc is not None:
        url = _meta(doc, "og:url") or ""
    if not url:
        return None
    return urllib.parse.urljoin(BASE + "/", url)


def _date(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    match = re.match(r"(\d{4}-\d{2}-\d{2})", value.strip())
    return match.group(1) if match else None


def _duration(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    try:
        seconds = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return seconds or None


def parse_scene(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    doc = _document(markup)
    title = _first(
        doc,
        "//div[contains(@class, 'fulfilled')]/div[contains(@class, 'footjob')]",
    )
    if not title:
        title = _meta(doc, "og:title")
    if not title:
        raise ScraperError("Scene page has no title")

    tags = [part.strip() for part in (_meta(doc, "video:tag") or "").split(",")]
    tags = _normalise_tag_list([{"name": name} for name in tags if name])

    scene: Dict[str, Any] = {
        "title": title,
        "code": _meta(doc, "ya:ovs:content_id"),
        "date": _date(_meta(doc, "ya:ovs:upload_date")),
        "image": _meta(doc, "og:image"),
        "url": _scene_url(url or "", doc),
        "duration": _duration(_meta(doc, "video:duration")),
        "tags": tags,
        "studio": {"name": STUDIO},
    }
    return {key: value for key, value in scene.items()
            if value not in (None, "", [], {})}


def parse_search_results(markup: str) -> List[Dict[str, Any]]:
    doc = _document(markup)
    cards = doc.xpath(
        "(//ul[contains(@class, 'leggings')])[1]/li[contains(@class, 'giovanni')]")
    results: List[Dict[str, Any]] = []
    for card in cards:
        title = _first(card, ".//div[contains(@class, 'destroy')]")
        href = _first(card, ".//a[contains(@href, '/videos/')][1]/@href")
        image = _first(card, ".//img/@data-src")
        url = _scene_url(href or "")
        if not title or not url:
            continue
        result: Dict[str, Any] = {"title": title, "url": url}
        if image and image.startswith("http"):
            result["image"] = image
        results.append(result)
    return results


# ---------------------------------------------------------------------------
# Fetching and search helpers
# ---------------------------------------------------------------------------


def clean_title(value: Any) -> str:
    text = str(value or "").strip()
    text = EXTENSION_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = EDGE_SEPARATORS_RE.sub("", text)
    return " ".join(text.split()).strip()


def normalize_title(value: str) -> str:
    return " ".join(TITLE_NOISE_RE.sub(" ", (value or "").casefold()).split())


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Could not find a GayHDPorno scene URL")
    if url.startswith("/"):
        url = urllib.parse.urljoin(BASE + "/", url)
    return parse_scene(http_text(url), url)


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return []
    url = f"{BASE}/se/?" + urllib.parse.urlencode({"query": query})
    results = parse_search_results(http_text(url))
    return results[:limit]


def pick_best(results: List[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    if not results:
        return None
    wanted = normalize_title(clean_title(title))
    if not wanted:
        return results[0]
    for result in results:
        if normalize_title(str(result.get("title") or "")) == wanted:
            return result
    return results[0]


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    best = pick_best(search_scenes(title), title)
    if not best:
        return None
    return fetch_scene(best["url"])


def _fragment_url(payload: Dict[str, Any]) -> Optional[str]:
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, list) and value:
            value = value[0]
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _fragment_title(payload: Dict[str, Any]) -> str:
    title = str(payload.get("title") or payload.get("name") or "").strip()
    if title:
        return title
    files = payload.get("files")
    if isinstance(files, list) and files and isinstance(files[0], dict):
        return os.path.basename(str(files[0].get("path") or ""))
    return ""


def scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = _fragment_url(payload)
    if url and VIDEO_PATH_RE.search(urllib.parse.urlsplit(url).path or url):
        return fetch_scene(url)
    title = _fragment_title(payload)
    if not title:
        return {}
    scene = scene_for_title(title)
    return scene or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(_fragment_url(payload) or "")
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or payload.get("title") or ""))
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return scene_from_fragment(payload)
    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment"],
        help="Run as a Stash script scraper",
    )
    return parser


def _stash_result(value):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            result[key] = _stash_result(item)
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override
    args = build_parser().parse_args(argv)
    _proxy_override = args.proxy
    try:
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
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON input: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Scrape scene and uploader metadata from avexxx.com.

AveXXX moved from a KVS layout to a gtube-rendered tube.  Scene pages are
``/watch/<slug>_<id>``; search is a GET to ``/search/<query>``; uploader
profiles live at ``/members/<numeric id>``.  There is no member directory or
member search, so only ``performerByURL`` is provided.

Stash mode:

    avexxx_scraper.py --stash sceneByURL

Proxy support follows Stash's environment: ``AVEXXX_PROXY`` (or ``--proxy``)
overrides, then ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` (upper or lower
case).  SOCKS proxies use ``curl`` (with remote DNS for ``socks5://``).
"""

from __future__ import annotations

import argparse
import datetime as _dt
import html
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

_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list

BASE = "https://avexxx.com"
HOSTS = ("avexxx.com", "www.avexxx.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "AVEXXX_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
SCENE_PATH_RE = re.compile(
    r"^/watch/(?P<slug>[^/?#]+?)_(?P<id>\d+)/?$", re.I)
MEMBER_PATH_RE = re.compile(r"^/members/(?P<id>\d+)/?$", re.I)
RELATIVE_DATE_RE = re.compile(
    r"\b(\d+|an?|one)\s+"
    r"(second|minute|hour|day|week|month|year)s?\s+ago\b", re.I)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


def _normalize_proxy(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    folded = text.casefold()
    if folded.startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if folded.startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _normalize_proxy(_proxy_override)
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value)
    return None


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _curl_text(url: str, proxy: str) -> str:
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        process = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError("curl is required when a proxy is configured") from exc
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
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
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


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _clean(value: Any) -> str:
    return " ".join(html.unescape(str(value or "")).split())


def _strip_tags(value: str) -> str:
    return _clean(re.sub(r"<[^>]+>", " ", value or ""))


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _absolute(value: str) -> str:
    value = _clean(value)
    if not value:
        return ""
    return urllib.parse.urljoin(BASE + "/", value)


def _relative_date(value: str, now: Optional[_dt.datetime] = None) -> Optional[str]:
    text = _clean(value).casefold()
    if not text:
        return None
    now = now or _now()
    if text in {"today", "just now"}:
        return now.date().isoformat()
    if text == "yesterday":
        return (now.date() - _dt.timedelta(days=1)).isoformat()
    match = RELATIVE_DATE_RE.search(text)
    if not match:
        return None
    amount_text, unit = match.groups()
    amount = 1 if amount_text in {"a", "an", "one"} else int(amount_text)
    moments = {
        "second": _dt.timedelta(seconds=amount),
        "minute": _dt.timedelta(minutes=amount),
        "hour": _dt.timedelta(hours=amount),
        "day": _dt.timedelta(days=amount),
        "week": _dt.timedelta(weeks=amount),
        "month": _dt.timedelta(days=30 * amount),
        "year": _dt.timedelta(days=365 * amount),
    }
    return (now - moments[unit]).date().isoformat()


def scene_url(value: str) -> str:
    url = _clean(value)
    if not url:
        return ""
    parsed = urllib.parse.urlsplit(url)
    if parsed.hostname and parsed.hostname.lower() not in HOSTS:
        raise ScraperError(f"Not an AveXXX URL: {url}")
    return url


def is_scene_url(value: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(_clean(value))
    except ValueError:
        return False
    return (parsed.hostname or "").lower() in HOSTS and bool(
        SCENE_PATH_RE.match(parsed.path or ""))


def is_performer_url(value: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(_clean(value))
    except ValueError:
        return False
    return (parsed.hostname or "").lower() in HOSTS and bool(
        MEMBER_PATH_RE.match(parsed.path or ""))


def _parse_tags(webpage: str) -> List[Dict[str, str]]:
    block = _match(
        webpage,
        r'<div\b[^>]*class="[^"]*tube-watch-tags[^"]*"[^>]*>(.*?)</div>')
    if not block:
        return []
    tags: List[Dict[str, str]] = []
    seen = set()
    for match in re.finditer(
            r'<a\b[^>]*href="/(?:categories|tags)/[^"]*"[^>]*>(.*?)</a>',
            block, re.S | re.I):
        name = _strip_tags(match.group(1)).lstrip("#").strip()
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        tags.append({"name": name})
    return tags


def _parse_performer_link(webpage: str) -> List[Dict[str, str]]:
    block = _match(
        webpage,
        r'<div\b[^>]*class="[^"]*tube-channel-row[^"]*"[^>]*>(.*?)'
        r'<div\b[^>]*class="[^"]*tube-watch-tags', re.S | re.I)
    if not block:
        block = _match(
            webpage, r'(<a\b[^>]*class="[^"]*tube-author-link[^"]*"[^>]*>.*?</a>)')
    if not block:
        return []
    href = _match(block, r'<a\b[^>]*class="[^"]*tube-author-link[^"]*"[^>]*href="([^"]+)"')
    if not href:
        href = _match(block, r'<a\b[^>]*href="(/members/\d+)"')
    name = _match(
        block,
        r'<strong\b[^>]*class="[^"]*tube-uploader[^"]*"[^>]*>(.*?)</strong>')
    name = _strip_tags(name or "")
    url = _absolute(href or "")
    if not name or not url:
        return []
    return [{"name": name, "url": url}]


def parse_scene(webpage: str, url: Optional[str] = None) -> Dict[str, Any]:
    title = _strip_tags(_match(
        webpage, r'<h1\b[^>]*id="video-title"[^>]*>(.*?)</h1>') or "")
    if not title:
        title = _clean(_match(
            webpage, r'<meta\b[^>]*property="og:title"[^>]*content="([^"]*)"'))
    if not title:
        title = _clean(_match(webpage, r"<title>(.*?)</title>"))
        title = re.sub(r"\s+[—|-]\s*AveXXX\s*$", "", title, flags=re.I).strip()
    if not title:
        raise ScraperError("Scene page has no title")

    image = _clean(_match(
        webpage,
        r'<video\b[^>]*\bposter="([^"]+)"') or "")
    if not image:
        image = _clean(_match(
            webpage, r'<meta\b[^>]*property="og:image"[^>]*content="([^"]*)"'))

    date = None
    meta_block = _match(
        webpage,
        r'<div\b[^>]*class="[^"]*tube-watch-meta[^"]*"[^>]*>(.*?)</div>')
    if meta_block:
        for raw in re.findall(r"<span[^>]*>(.*?)</span>", meta_block, re.S | re.I):
            text = _strip_tags(raw)
            if "ago" in text.casefold():
                date = _relative_date(text)
                if date:
                    break

    canonical = url or ""
    if canonical:
        canonical = _absolute(canonical)
    else:
        canonical = _clean(_match(
            webpage, r'<meta\b[^>]*property="og:url"[^>]*content="([^"]*)"') or "")

    scene: Dict[str, Any] = {
        "title": title,
        "url": canonical,
        "image": image,
        "date": date,
        "tags": _parse_tags(webpage),
        "performers": _parse_performer_link(webpage),
    }
    return {key: value for key, value in scene.items()
            if value not in (None, "", [], {})}


def parse_scene_list(webpage: str, limit: int = 20) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen = set()
    for match in re.finditer(
            r'<article\b[^>]*class="[^"]*\btube-card\b[^"]*"[^>]*>(.*?)</article>',
            webpage or "", re.S | re.I):
        card = match.group(1)
        href = _match(
            card, r'<a\b[^>]*class="[^"]*tube-thumbnail[^"]*"[^>]*href="(/watch/[^"]+)"')
        if not href:
            href = _match(card, r'href="(/watch/[^"]+)"')
        title = _strip_tags(
            _match(card, r"<h2[^>]*>.*?<a\b[^>]*>(.*?)</a>") or "")
        if not title:
            title = _clean(_match(card, r'<a\b[^>]*title="([^"]+)"'))
        url = _absolute(href or "")
        if not title or not url or url in seen:
            continue
        seen.add(url)
        result: Dict[str, Any] = {"title": title, "url": url}
        image = _clean(_match(card, r'<img\b[^>]*\bsrc="([^"]+)"') or "")
        if image:
            result["image"] = _absolute(image)
        results.append(result)
        if len(results) >= limit:
            break
    return results


def parse_performer(webpage: str, url: str = "") -> Dict[str, Any]:
    name = _strip_tags(_match(
        webpage, r'<h1\b[^>]*id="latest"[^>]*>(.*?)</h1>') or "")
    if not name:
        name = _clean(_match(webpage, r"<title>(.*?)</title>"))
        name = re.sub(r"\s+[—|-]\s*AveXXX\s*$", "", name, flags=re.I).strip()
    if not name:
        raise ScraperError("Member page has no name")
    performer: Dict[str, Any] = {"name": name}
    if url:
        performer["url"] = _absolute(url)
    image = _clean(_match(
        webpage, r'<meta\b[^>]*property="og:image"[^>]*content="([^"]*)"') or "")
    if image:
        performer["image"] = _absolute(image)
    return performer


def clean_title(value: Any) -> str:
    text = _clean(value)
    text = re.sub(r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$", "", text)
    return " ".join(text.split()).strip()


def _normalize(value: Any) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", str(value or "").casefold()).split())


def pick_best(results: List[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    if not results:
        return None
    wanted = _normalize(clean_title(title))
    if not wanted:
        return results[0]
    for result in results:
        if _normalize(result.get("title")) == wanted:
            return result
    return results[0]


# ---------------------------------------------------------------------------
# Fetching and search helpers
# ---------------------------------------------------------------------------


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url(str(value or ""))
    if not url:
        raise ScraperError("Could not find an AveXXX scene URL")
    if not is_scene_url(url):
        raise ScraperError(f"Not an AveXXX scene URL: {url}")
    return parse_scene(http_text(url), url)


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return []
    url = f"{BASE}/search/{urllib.parse.quote(query, safe='')}"
    return parse_scene_list(http_text(url), limit=limit)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = _clean(value)
    if not url:
        raise ScraperError("Could not find an AveXXX performer URL")
    url = _absolute(url)
    if not is_performer_url(url):
        raise ScraperError(f"Not an AveXXX performer URL: {url}")
    return parse_performer(http_text(url), url)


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
        path = str(files[0].get("path") or "")
        return os.path.splitext(os.path.basename(path))[0]
    return ""


def scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = _fragment_url(payload)
    if url and is_scene_url(url):
        return fetch_scene(url)
    title = _fragment_title(payload)
    if not title:
        return {}
    best = pick_best(search_scenes(title), title)
    if not best:
        return {}
    return fetch_scene(best["url"])


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        url = _fragment_url(payload) or ""
        if not is_scene_url(url):
            return {}
        return fetch_scene(url)
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or payload.get("title") or ""))
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return scene_from_fragment(payload)
    if action == "performerByURL":
        url = _fragment_url(payload) or ""
        if not is_performer_url(url):
            return {}
        return fetch_performer(url)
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
                 "sceneByQueryFragment", "performerByURL"],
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
            if key == "tags" and isinstance(item, list):
                result[key] = _normalise_tag_list(item)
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

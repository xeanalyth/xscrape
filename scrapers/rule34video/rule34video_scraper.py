#!/usr/bin/env python3
"""Scrape scene and artist metadata from rule34video.com.

Rule34Video is a KVS site.  Scene pages expose a schema.org ``VideoObject``
block, the category/tag markup and the artist/uploader columns used by the
official yt-dlp extractor.  Search pages use the standard KVS video cards.

The site is protected by DDoS-Guard.  This scraper accepts a browser cookie
header through ``RULE34VIDEO_COOKIES`` (or ``RULE34VIDEO_COOKIE``) and, when
configured, an optional FlareSolverr endpoint through
``RULE34VIDEO_FLARESOLVERR_URL``/``FLARESOLVERR_URL``.  Without one of those
the site returns HTTP 403 from this host.

Both fragment operations accept a URL, a numeric video id/code or a title.  A
miss returns ``{}`` rather than ``null``.
"""

from __future__ import annotations

import argparse
import html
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
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "_xscrape_shared",
)
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.cookies import CookieStore
from xscrape_common.index import run_index_cli
from xscrape_common.flaresolverr import note_response as _note_response
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.flaresolverr import request_with_session
from xscrape_common.flaresolverr import solver_default_url as _solver_default_url
from xscrape_common.flaresolverr import (
    clearance_headers as _clearance_headers,
    persist_solution as _persist_solution,
)

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://rule34video.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,"
    "image/avif,image/webp,*/*;q=0.8"
)
PROXY_ENV_VARS = (
    "RULE34VIDEO_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
SCENE_PATH_RE = re.compile(
    r"^https?://(?:[^/]+\.)?rule34video\.com/videos?/"
    r"(?P<id>\d+)(?:/|$)", re.I)
VIDEO_ID_RE = re.compile(r"(?<!\d)(\d{5,18})(?!\d)")
FLARESOLVERR_URL = (
    os.environ.get("RULE34VIDEO_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
)
FLARESOLVERR_TIMEOUT = 45000
FLARESOLVERR_SESSION = (
    os.environ.get("RULE34VIDEO_FLARESOLVERR_SESSION") or "rule34video")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


def _proxy() -> Optional[str]:
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _cookie_store() -> CookieStore:
    return CookieStore()


def _cookie_header(url: Optional[str] = None) -> Optional[str]:
    target = url or BASE
    store = _cookie_store()
    value = store.seed_from_env(
        ("RULE34VIDEO_COOKIES", "RULE34VIDEO_COOKIE"), target)
    if value:
        return value
    return store.header(target)


def _headers(accept: str = ACCEPT, url: Optional[str] = None) -> Dict[str, str]:
    target = url or BASE
    headers = {
        "User-Agent": os.environ.get(
            "RULE34VIDEO_USER_AGENT", USER_AGENT),
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
    }
    clearance = _clearance_headers(target, _proxy())
    if clearance.get("User-Agent"):
        headers["User-Agent"] = clearance["User-Agent"]
    cookie = _cookie_header(target)
    if clearance.get("Cookie"):
        cookie = "; ".join(
            part for part in (cookie, clearance["Cookie"]) if part)
    if cookie:
        headers["Cookie"] = cookie
    return headers


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _curl_text(url: str, proxy: str) -> str:
    headers = _headers(url=url)
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", "Accept-Language: en-US,en;q=0.9",
    ]
    if cookie := headers.get("Cookie"):
        cmd.extend(["-H", f"Cookie: {cookie}"])
    cmd.append(url)
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace")
    except FileNotFoundError as exc:  # pragma: no cover - host specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset RULE34VIDEO_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers(url=url))
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            set_cookies = response.headers.get_all("Set-Cookie") or []
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            raise ScraperError(
                f"HTTP 403 for {url}; Rule34Video is behind DDoS-Guard. "
                "Set RULE34VIDEO_COOKIES from a browser session or configure "
                "RULE34VIDEO_FLARESOLVERR_URL") from exc
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}") from exc
    _cookie_store().update_from_url(url, set_cookies)
    return body.decode("utf-8", "replace")


def _flaresolverr_text(url: str, proxy: Optional[str] = None) -> Optional[str]:
    if not FLARESOLVERR_URL:
        return None
    proxy = proxy or _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": FLARESOLVERR_TIMEOUT,
    }
    data = request_with_session(
        FLARESOLVERR_URL, payload, FLARESOLVERR_TIMEOUT / 1000 + 20,
        session=FLARESOLVERR_SESSION, proxy=proxy)
    if not isinstance(data, dict):
        return None
    solution = data.get("solution") if isinstance(data, dict) else None
    if (data.get("status") == "ok" and isinstance(solution, dict)
            and solution.get("status") == 200):
        _persist_solution(url, data, proxy)
        return solution.get("response")
    return None


def _transient_error(exc: ScraperError) -> bool:
    text = str(exc).casefold()
    return any(marker in text for marker in (
        "http 429", "http 500", "http 502", "http 503", "http 504",
        "timed out", "timeout", "temporary failure", "connection reset",
        "tls connect error",
    ))


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    last: Optional[ScraperError] = None
    for attempt in range(2):
        try:
            if proxy:
                if shutil.which("curl"):
                    body = _curl_text(url, proxy)
                    _note_response(url, 200, proxy)
                    return body
                if proxy.lower().startswith("socks"):
                    raise ScraperError(
                        "curl is required for SOCKS proxies; install curl or "
                        "unset the proxy environment variables")
            body = _urllib_text(url, proxy)
            _note_response(url, 200, proxy)
            return body
        except ScraperError as exc:
            last = exc
            _note_response(
                url, 403 if "http 403" in str(exc).casefold() else None, proxy)
            if "http 403" in str(exc).casefold():
                if solved := _flaresolverr_text(url):
                    return solved
                raise
            if attempt >= 1 or not _transient_error(exc):
                raise
            time.sleep(1.5)
    raise last  # pragma: no cover - loop always returns or raises


def parse_page(text: str) -> Any:
    try:
        return lxml_html.fromstring(text)
    except Exception as exc:
        raise ScraperError(f"Could not parse HTML: {exc}") from exc


def _clean(value: Any) -> Optional[str]:
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = " ".join(text.split())
    return text or None


def _node_text(node: Any) -> Optional[str]:
    return _clean(" ".join(node.itertext())) if node is not None else None


def _absolute(value: Optional[str], base: str = BASE) -> Optional[str]:
    if not value:
        return None
    return urllib.parse.urljoin(base, html.unescape(str(value)))


def _title(value: Any) -> Optional[str]:
    text = _clean(value)
    if not text:
        return None
    text = re.sub(r"(?i)\s*[|]\s*Rule34Video(?:\.com)?\s*$", "", text).strip()
    text = re.sub(r"\s*[-–—|:]\s*$", "", text).strip()
    return text or None


def _first(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return next((item for item in value if item), None)
    return value


def _flashvars(text: str) -> Dict[str, str]:
    """Read the KVS player's ``flashvars`` object.

    The 2026-10 redesign moved categories, tags, models, preview and duration
    out of the old ``.col``/``.label`` markup and into this object.
    """
    match = re.search(
        r"(?:var\s+)?flashvars\s*=\s*\{(?P<body>.*?)\}\s*;",
        text, re.S | re.I)
    if not match:
        return {}
    values = {}
    for item in re.finditer(
            r"(?P<key>[A-Za-z0-9_]+)\s*:\s*(?P<quote>['\"])"
            r"(?P<value>.*?)(?P=quote)", match.group("body"), re.S):
        values[item.group("key")] = html.unescape(item.group("value"))
    return values


def _list_value(value: Any) -> List[str]:
    text = str(value or "").strip()
    if not text:
        return []
    if text.startswith("[") and text.endswith("]"):
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            data = None
        if isinstance(data, list):
            return [str(item) for item in data if str(item).strip()]
    return [
        part.strip().strip("'\"")
        for part in re.split(r"\s*[,;|]\s*", text)
        if part.strip().strip("'\"")
    ]


def _json_ld(tree: Any) -> Dict[str, Any]:
    for script in tree.xpath('//script[@type="application/ld+json"]'):
        text = script.text or script.text_content() or ""
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        for item in items:
            if (isinstance(item, dict)
                    and str(item.get("@type", "")).casefold()
                    == "videoobject"):
                return item
    return {}


def _iso_duration(value: Any) -> Optional[int]:
    match = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?",
        str(value or "").strip(), re.I)
    if not match:
        return None
    days, hours, minutes, seconds = (
        int(part or 0) for part in match.groups())
    total = days * 86400 + hours * 3600 + minutes * 60 + seconds
    return total or None


def _date(value: Any) -> Optional[str]:
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "-".join(match.groups()) if match else None


def _epoch_date(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not re.fullmatch(r"\d{9,11}", text):
        return _date(text)
    import datetime

    try:
        moment = datetime.datetime.fromtimestamp(
            int(text), datetime.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return moment.strftime("%Y-%m-%d")


def _duration_value(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    if text.isdigit():
        return int(text)
    return _duration_text(text)


def _duration_text(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    match = re.search(r"(?:(\d+):)?(\d{1,2}):(\d{2})", text)
    if not match:
        return None
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def scene_id_from_url(url: str) -> Optional[str]:
    match = SCENE_PATH_RE.search(str(url or "").strip())
    return match.group("id") if match else None


def is_scene_url(url: str) -> bool:
    return scene_id_from_url(url) is not None


def _label_values(tree: Any, label: str) -> List[str]:
    wanted = re.sub(r":\s*$", "", label).strip().casefold()
    values = []
    for col in tree.xpath('//div[contains(@class,"col")]'):
        labels = col.xpath('.//*[contains(@class,"label")]')
        if not labels:
            continue
        found = re.sub(
            r":\s*$", "", _node_text(labels[0]) or "").strip().casefold()
        if found != wanted:
            continue
        for item in col.xpath('.//*[contains(@class,"item")]'):
            if value := _node_text(item):
                values.append(value)
    return values


def parse_scene(text: str, url: str) -> Dict[str, Any]:
    tree = parse_page(text)
    ld = _json_ld(tree)
    flash = _flashvars(text)

    title = _title(flash.get("video_title")) or _title(ld.get("name"))
    if not title:
        for xpath in (
                '//div[contains(@class,"heading")]//h1',
                '//h1',
                '//meta[@property="og:title"]/@content'):
            value = tree.xpath(xpath)
            if value:
                title = _title(
                    value[0] if isinstance(value[0], str)
                    else _node_text(value[0]))
                if title:
                    break
    if not title:
        raise ScraperError("Scene page has no video title")

    canonical = (
        _clean(tree.xpath('string(//link[@rel="canonical"]/@href)'))
        or _clean(tree.xpath('string(//meta[@property="og:url"]/@content)'))
        or url
    )
    scene: Dict[str, Any] = {"title": title, "urls": [canonical]}

    image = (
        _clean(flash.get("preview_url"))
        or _clean(_first(ld.get("thumbnailUrl")))
        or _clean(tree.xpath(
            'string(//meta[@property="og:image"]/@content)'))
        or _clean(tree.xpath(
            'string(//video/@poster)'))
    )
    if not image:
        match = re.search(
            r"preview_url:\s*['\"]([^'\"]+)", text)
        image = _clean(match.group(1)) if match else None
    if image:
        scene["image"] = _absolute(image)

    description = (
        _clean(flash.get("video_description"))
        or _clean(ld.get("description"))
        or _node_text(tree.xpath(
            '//div[contains(@class,"vp-desc")]')[0]
            if tree.xpath('//div[contains(@class,"vp-desc")]') else None)
    )
    if description:
        scene["details"] = description

    date = (
        _epoch_date(flash.get("video_date"))
        or _date(ld.get("uploadDate"))
    )
    if date:
        scene["date"] = date

    duration = (
        _duration_value(flash.get("video_duration"))
        or _iso_duration(ld.get("duration"))
    )
    if duration is None:
        duration = _duration_text(
            _node_text(tree.xpath(
                '//*[contains(@class,"icon-clock")]/following-sibling::span'
            )[0] if tree.xpath(
                '//*[contains(@class,"icon-clock")]/following-sibling::span'
            ) else None))
    if duration:
        scene["duration"] = duration

    tags = _list_value(flash.get("video_categories"))
    tags.extend(_list_value(flash.get("video_tags")))
    tags.extend(_label_values(tree, "Categories:"))
    tags.extend([
        _node_text(anchor)
        for anchor in tree.xpath(
            '//a[contains(@class,"tag_item") and contains(@href,"/tags/")]')
    ])
    tags = _normalise_tag_list(tags)
    if tags:
        scene["tags"] = tags

    artists = _list_value(flash.get("video_models"))
    if not artists:
        artists = _label_values(tree, "Artist:")
    if artists:
        scene["studio"] = {
            "name": artists[0],
            "parent": {"name": "Rule34Video"},
        }
    else:
        uploaders = _label_values(tree, "Uploaded By:")
        if uploaders:
            scene["studio"] = {"name": uploaders[0]}

    return scene


def parse_scene_cards(text: str, limit: int = 0) -> List[Dict[str, Any]]:
    tree = parse_page(text)
    scenes = []
    for item in tree.xpath(
            '//div[contains(@class,"item") and contains(@class,"thumb")]'):
        links = item.xpath(
            './/a[contains(@href,"/video") and '
            'contains(@class,"js-open-popup")]')
        if not links:
            links = item.xpath('.//a[contains(@href,"/video")]')
        if not links:
            continue
        href = _absolute(links[0].get("href"))
        if not href:
            continue
        title_node = item.xpath('.//div[contains(@class,"thumb_title")]')
        title = _title(_node_text(title_node[0]) if title_node else None)
        if not title:
            title = _title(links[0].get("title"))
        if not title:
            continue
        scene: Dict[str, Any] = {"title": title, "urls": [href]}
        image = item.xpath('.//img/@data-original | .//img/@src')
        if image:
            scene["image"] = _absolute(image[0])
        duration = item.xpath(
            './/*[contains(@class,"duration")]')
        if duration:
            if seconds := _duration_text(_node_text(duration[0])):
                scene["duration"] = seconds
        scenes.append(scene)
        if limit and len(scenes) >= limit:
            break
    return scenes


def _score(query: str, title: str) -> float:
    wanted = " ".join(query.casefold().split())
    candidate = " ".join(title.casefold().split())
    if not wanted or not candidate:
        return 0.0
    score = SequenceMatcher(None, wanted, candidate).ratio()
    if wanted in candidate:
        score = max(score, 0.9)
    return score


def _best(query: str, items: List[Dict[str, Any]],
          key: str = "title", minimum: float = 0.55) -> Optional[Dict[str, Any]]:
    scored = [
        (_score(query, str(item.get(key) or "")), item) for item in items
    ]
    if not scored:
        return None
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored[0][1] if scored[0][0] >= minimum else None


def scene_search(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = " ".join(str(query or "").split())
    if not query:
        return []
    url = f"{BASE}/search/{urllib.parse.quote_plus(query)}/"
    return parse_scene_cards(http_text(url), limit=limit)


def scene_from_url(url: str) -> Dict[str, Any]:
    return parse_scene(http_text(url), url)


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    title = " ".join(str(title or "").split())
    if not title:
        return None
    best = _best(title, scene_search(title, limit=30))
    if not best:
        return None
    return scene_from_url(str(best["urls"][0]))


def _fragment_candidates(fragment: Dict[str, Any]) -> List[str]:
    candidates = []
    if isinstance(fragment.get("url"), str):
        candidates.append(fragment["url"])
    urls = fragment.get("urls")
    if isinstance(urls, list):
        candidates.extend(url for url in urls if isinstance(url, str))
    return candidates


def scene_from_fragment(fragment: Dict[str, Any]) -> Dict[str, Any]:
    for candidate in _fragment_candidates(fragment):
        if is_scene_url(candidate):
            return scene_from_url(candidate)
    code = str(fragment.get("code") or "").strip()
    if code.isdigit():
        return scene_from_url(f"{BASE}/video/{code}/")
    filename = fragment.get("filename")
    if filename:
        match = VIDEO_ID_RE.search(str(filename))
        if match:
            return scene_from_url(f"{BASE}/video/{match.group(1)}/")
    title = fragment.get("title") or fragment.get("name")
    if title:
        title = str(title)
        # A title that is only a numeric id is an id; a title with words and a
        # trailing number ("... cock 8382530") must go through the search.
        bare = title.strip()
        if bare.isdigit() and 5 <= len(bare) <= 18:
            return scene_from_url(f"{BASE}/video/{bare}/")
        scene = scene_for_title(title)
        if scene:
            return scene
    return {}


def parse_performer(text: str, url: str) -> Dict[str, Any]:
    tree = parse_page(text)
    name = None
    for xpath in (
            '//div[contains(@class,"brand_inform")]'
            '//div[contains(@class,"title")]',
            '//*[contains(@class,"model_name")]',
            '//div[contains(@class,"model_info")]//h1',
            '//meta[@property="og:title"]/@content',
            '//title'):
        nodes = tree.xpath(xpath)
        if nodes:
            name = _clean(
                nodes[0] if isinstance(nodes[0], str)
                else _node_text(nodes[0]))
            if name:
                break
    if name:
        name = re.sub(r"(?i)\s*'s Videos\s*$", "", name).strip()
        name = re.sub(
            r"(?i)\s*[-|]\s*Rule34Video(?:\.com)?\s*$", "", name).strip()
    if not name:
        raise ScraperError("Performer page has no name")

    canonical = (
        _clean(tree.xpath('string(//link[@rel="canonical"]/@href)'))
        or url
    )
    performer: Dict[str, Any] = {"name": name, "urls": [canonical]}
    image = (
        _clean(tree.xpath(
            'string(//div[contains(@class,"brand_image_wrapper")]//img/@src)'))
        or _clean(tree.xpath('string(//meta[@property="og:image"]/@content)'))
        or _clean(tree.xpath(
            'string(//div[contains(@class,"model_info")]//img/@src)'))
        or _clean(tree.xpath(
            'string(//div[contains(@class,"model")]//img/@src)'))
    )
    if image:
        performer["image"] = _absolute(image)
    details = _node_text(tree.xpath(
        '//div[contains(@class,"model_about")]')[0]
        if tree.xpath('//div[contains(@class,"model_about")]') else None)
    if details:
        performer["details"] = details
    return performer


def _name_matches(query: str, name: str) -> bool:
    wanted = re.findall(r"[a-z0-9]+", query.casefold())
    candidates = set(re.findall(r"[a-z0-9]+", name.casefold()))
    if not wanted or not candidates:
        return False
    return all(
        token in candidates
        or any(token in candidate for candidate in candidates)
        for token in wanted
    )


def _model_name(anchor: Any) -> Optional[str]:
    nodes = anchor.xpath('.//div[contains(@class,"name")]')
    name = _node_text(nodes[0]) if nodes else _node_text(anchor)
    if not name:
        image = anchor.xpath('.//img/@alt')
        name = _clean(image[0]) if image else None
    if not name:
        return None
    name = re.sub(r"^\d+\s+", "", name)
    name = re.sub(r"\s+\d+%$", "", name)
    return name.strip() or None


def performer_search(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = " ".join(str(query or "").split())
    if not query:
        return []
    performers = []
    seen = set()
    slug = _model_slug(query)
    if slug:
        try:
            direct = performer_from_url(f"{BASE}/models/{slug}/")
        except ScraperError:
            direct = None
        if direct and _name_matches(query, direct.get("name", "")):
            performers.append(direct)
            seen.add(str(direct["urls"][0]).casefold())
    for url in (
            f"{BASE}/models/?q={urllib.parse.quote_plus(query)}",
            f"{BASE}/search/{urllib.parse.quote_plus(query)}/"):
        try:
            tree = parse_page(http_text(url))
        except ScraperError:
            continue
        for anchor in tree.xpath('//a[contains(@href,"/models/")]'):
            name = _model_name(anchor)
            if not name:
                continue
            if not _name_matches(query, name):
                continue
            href = _absolute(anchor.get("href"))
            if not href:
                continue
            key = href.casefold()
            if key in seen:
                continue
            seen.add(key)
            performers.append({"name": name, "urls": [href]})
            if len(performers) >= limit:
                return performers
        if performers:
            break
    return performers


def performer_from_url(url: str) -> Dict[str, Any]:
    return parse_performer(http_text(url), url)


def _model_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    name = " ".join(str(name or "").split())
    if not name:
        return None
    slug = _model_slug(name)
    if slug:
        try:
            performer = performer_from_url(f"{BASE}/models/{slug}/")
        except ScraperError:
            performer = None
        if (performer
                and _score(name, performer.get("name", "")) >= 0.55):
            return performer
    candidates = performer_search(name, limit=30)
    best = _best(name, candidates, key="name", minimum=0.55)
    if not best:
        return None
    return performer_from_url(str(best["urls"][0]))


def performer_from_fragment(fragment: Dict[str, Any]) -> Dict[str, Any]:
    for candidate in _fragment_candidates(fragment):
        if "/models/" in candidate:
            return performer_from_url(candidate)
    title = fragment.get("name") or fragment.get("title")
    if title:
        performer = performer_for_name(str(title))
        if performer:
            return performer
    return {}


def _stash_result(value: Any) -> Any:
    """Recursively normalise tag names in the fragment sent to Stash."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url" and "urls" not in value:
                if item not in (None, "", []):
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


STASH_ACTIONS = {
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
}
SEARCH_ACTIONS = {"sceneByName", "performerByName"}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        url = str(payload.get("url") or "")
        return scene_from_url(url) if is_scene_url(url) else None
    if action == "sceneByName":
        return scene_search(str(payload.get("name") or ""))
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return scene_from_fragment(payload)
    if action == "performerByURL":
        url = str(payload.get("url") or "")
        return performer_from_url(url) if "/models/" in url else None
    if action == "performerByName":
        return performer_search(str(payload.get("name") or ""))
    if action == "performerByFragment":
        return performer_from_fragment(payload)
    return None


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    parser = argparse.ArgumentParser(
        description="Scrape Rule34Video metadata for Stash script scrapers.")
    parser.add_argument(
        "--stash", required=True, choices=sorted(STASH_ACTIONS),
        help="Stash operation to run; reads a JSON fragment from stdin")
    args = parser.parse_args(argv)

    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as exc:
        print(f"Invalid Stash input JSON: {exc}", file=sys.stderr)
        return 1
    if not isinstance(payload, dict):
        print("Stash input must be a JSON object", file=sys.stderr)
        return 1

    try:
        result = stash_action(args.stash, payload)
    except ScraperError as exc:
        print(f"Operation {args.stash} failed: {exc}", file=sys.stderr)
        result = None

    if result is None:
        result = [] if args.stash in SEARCH_ACTIONS else {}
    print(json.dumps(_stash_result(result)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

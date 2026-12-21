#!/usr/bin/env python3
"""Scrape scene metadata from classicretrosex.com.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

ClassicRetroSex is a free tube aggregator running a custom "phono" theme.
Scene pages are query URLs, ``/?v=<token>&cat=<name>``, and expose the
thumbnail and stream through the Fluid Player markup. The visible ``<h1>``
carries the title and the ``Tags:`` block lists the scene tags; the
``data-a-k`` JSON array on the ``data-a="v:s"`` advertising hook is a fallback.
Search uses ``/?search=<text>`` and returns cards that carry only a thumbnail,
duration and scene URL, so name lookups hydrate the leading results from their
scene pages before matching. Related-video links use ``/c/?...``, which
redirects to the canonical ``/?v=...`` URL. There are no performer pages, so
only scene actions are provided.

The site is behind a Cloudflare managed challenge that rejects the configured
datacentre proxy's browser fingerprint. When ``curl_cffi`` is available the
scraper makes direct browser-impersonated requests (the path that clears the
challenge without a solver); the proxy is still tried first. FlareSolverr is a
last resort. Proxy support follows the environment Stash runs in:
``CLASSICRETROSEX_PROXY`` (or ``--proxy``) overrides, then the standard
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli
from xscrape_common.flaresolverr import note_response as _note_response
from xscrape_common.flaresolverr import request_with_session
from xscrape_common.flaresolverr import solver_default_url as _solver_default_url
from xscrape_common.flaresolverr import (
    clearance_headers as _clearance_headers,
    persist_solution as _persist_solution,
)

BASE = "https://www.classicretrosex.com"
HOSTS = ("classicretrosex.com", "www.classicretrosex.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "CLASSICRETROSEX_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
FLARESOLVERR_URL = (
    os.environ.get("CLASSICRETROSEX_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or _solver_default_url()
)
# Keep the solver attempts inside the orchestrator's 45 s per-scraper budget.
FLARESOLVERR_TIMEOUT = int(
    os.environ.get("CLASSICRETROSEX_FLARESOLVERR_TIMEOUT_MS") or 25000)
_FLARESOLVERR_EXPLICIT = bool(
    os.environ.get("CLASSICRETROSEX_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL"))
FLARESOLVERR_SESSION = (
    os.environ.get("CLASSICRETROSEX_FLARESOLVERR_SESSION")
    or "classicretrosex")

SCENE_TOKEN_RE = re.compile(r"^[A-Za-z0-9]+$")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
CARD_SPLIT_RE = re.compile(
    r'(?=<li\b[^>]*\bclass=(?:"ymx"|\'ymx\'|ymx)(?=[\s>]))', re.I)
TAG_BLOCK_RE = re.compile(
    r"<strong>\s*Tags:\s*</strong>(?P<body>.*?)</p>", re.I | re.S)
TAG_HOOK_RE = re.compile(
    r'<div\b[^>]*\bdata-a="v:s"[^>]*>', re.I | re.S)
TAG_KEY_RE = re.compile(
    r'\bdata-a-k=(?:"([^"]*)"|\'([^\']*)\')', re.I | re.S)
# Hydrating a search card costs one page request. Keep the budget well inside
# Stash's 60 s scraper timeout even when the model is reached through a proxy.
MAX_SEARCH_FETCHES = 12
MAX_SEARCH_QUERIES = 5


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class BlockedError(ScraperError):
    """The site is behind a challenge that this egress cannot clear."""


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


def _headers(url: str, proxy: Optional[str]) -> Dict[str, str]:
    clearance = _clearance_headers(url, proxy)
    headers = {
        "User-Agent": clearance.get("User-Agent") or USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    }
    if clearance.get("Cookie"):
        headers["Cookie"] = clearance["Cookie"]
    return headers


def _impersonated_text(url: str, proxy: Optional[str]) -> Optional[str]:
    """Fetch *url* with curl_cffi's browser fingerprint, or return None.

    The site rejects the configured proxy's fingerprint, so callers retry the
    same request without a proxy when the proxied attempt is challenged.
    ``trust_env=False`` keeps a deliberately direct request from picking the
    proxy environment back up.
    """
    try:
        from curl_cffi import requests as cffi_requests
    except ImportError:
        return None
    session = cffi_requests.Session(trust_env=False)
    options: Dict[str, Any] = {
        "impersonate": "chrome",
        "timeout": TIMEOUT,
        "allow_redirects": True,
    }
    if proxy:
        options["proxy"] = proxy
    try:
        response = session.get(url, **options)
    except Exception as exc:  # curl_cffi exposes its own error hierarchy
        raise ScraperError(f"Request failed for {url}: {exc}") from exc
    if response.status_code >= 400:
        raise ScraperError(
            f"HTTP {response.status_code} for {url}",
            status=response.status_code)
    return response.text


def _curl_text(url: str, proxy: str) -> str:
    headers = _headers(url, proxy)
    cmd = [
        "curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
    ]
    if headers.get("Cookie"):
        cmd += ["-H", f"Cookie: {headers['Cookie']}"]
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "CLASSICRETROSEX_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: "
            f"{proc.stderr.strip() or proc.returncode}")
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers(url, proxy))
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
        open_request = opener.open
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set CLASSICRETROSEX_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    return body.decode("utf-8", "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    return bool(host) and urllib.request.proxy_bypass(host)


def _looks_like_challenge(text: str) -> bool:
    head = (text or "")[:30000]
    return bool(
        "cf-chl-" in head
        or "challenges.cloudflare.com" in head
        or "Just a moment..." in head
        or re.search(
            r"(?is)<title>\s*(?:just a moment|attention required|access denied)",
            head,
        )
    )


def _flaresolverr_text(url: str, proxy: Optional[str],
                       timeout_ms: Optional[int] = None) -> Optional[str]:
    """Fetch *url* through FlareSolverr, or return None when unavailable.

    The solver's browser does not inherit the proxy environment, so the
    resolved proxy is forwarded in the payload. The solver API itself is
    always called directly.
    """
    if not FLARESOLVERR_URL:
        return None
    proxy = proxy or _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    max_timeout = timeout_ms or FLARESOLVERR_TIMEOUT
    payload_ = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": max_timeout,
    }
    data = request_with_session(
        FLARESOLVERR_URL, payload_, max_timeout / 1000 + 5,
        session=FLARESOLVERR_SESSION, proxy=proxy)
    if not isinstance(data, dict):
        return None
    if str(data.get("status") or "").casefold() != "ok":
        return None
    _persist_solution(url, data, proxy)
    solution = data.get("solution") or {}
    html_text = solution.get("response")
    return str(html_text) if html_text else None


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    body: Optional[str] = None
    last_error: Optional[ScraperError] = None

    # curl_cffi's browser fingerprint is the only client that clears this
    # site's challenge reliably. Try the configured proxy first, then repeat
    # directly because the proxy egress is rejected by Cloudflare.
    for attempt_proxy in ([proxy, None] if proxy else [None]):
        try:
            candidate = _impersonated_text(url, attempt_proxy)
        except ScraperError as exc:
            last_error = exc
            candidate = None
        if candidate is not None:
            if not _looks_like_challenge(candidate):
                _note_response(url, 200, proxy)
                return candidate
            body = candidate

    # Plain HTTP clients as a fallback when curl_cffi is unavailable.
    if body is None:
        try:
            if proxy:
                if shutil.which("curl"):
                    body = _curl_text(url, proxy)
                elif proxy.lower().startswith("socks"):
                    raise ScraperError(
                        "curl is required for SOCKS proxies; install curl or "
                        "unset the proxy environment variables")
                else:
                    body = _urllib_text(url, proxy)
            else:
                body = _urllib_text(url, None)
        except ScraperError as exc:
            _note_response(url, exc.status, proxy)
            if exc.status not in (403, 429, 503) and not _FLARESOLVERR_EXPLICIT:
                raise
            body = None
        if body is not None and not _looks_like_challenge(body):
            _note_response(url, 200, proxy)
            return body

    solved = _flaresolverr_text(url, proxy)
    if solved is not None:
        return solved
    if proxy and not explicit:
        solved = _flaresolverr_text(url, None, timeout_ms=40000)
        if solved is not None:
            return solved
    if body is not None and not _looks_like_challenge(body):
        return body
    detail = f" ({last_error})" if last_error else ""
    raise BlockedError(
        f"Request failed for {url}; Cloudflare did not clear and FlareSolverr "
        f"is unavailable{detail}")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _match(pattern: str, text: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "",
        re.S | re.I)
    if not match:
        match = re.search(
            rf"(?<![\w-]){re.escape(name)}\s*=\s*([^\s>]+)", tag or "",
            re.S | re.I)
    return _html.unescape(match.group(2) if match.lastindex == 2
                          else match.group(1)).strip() if match else None


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    return fallback


def _absolute(value: Optional[str], base: str) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _parse_duration(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    match = re.match(r"(\d+)\s*min", text, re.I)
    return int(match.group(1)) * 60 if match else None


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-\u2013\u2014|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _scene_token(url: str) -> Optional[str]:
    """Return the scene token for a canonical or ``/c/`` scene URL."""
    parts = urllib.parse.urlsplit(str(url or "").strip())
    if (parts.hostname or "").casefold() not in HOSTS:
        return None
    query = urllib.parse.parse_qs(parts.query)
    for key in ("v", "t", "g"):
        for value in query.get(key) or []:
            value = value.strip()
            if value and SCENE_TOKEN_RE.match(value):
                return value
    if parts.path.rstrip("/").endswith("/c") and query.get("g"):
        return query["g"][0].strip() or None
    return None


def is_scene_url(url: str) -> bool:
    return _scene_token(url) is not None


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _hook_values(html_text: str) -> List[str]:
    """Return the ``data-a="v:s"`` advertisement key values."""
    hook = TAG_HOOK_RE.search(html_text or "")
    if not hook:
        return []
    key = TAG_KEY_RE.search(hook.group(0))
    if not key:
        return []
    raw = _html.unescape(key.group(1) if key.group(1) is not None
                         else key.group(2))
    try:
        values = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(values, list):
        return []
    return [str(value).strip() for value in values if str(value).strip()]


def _block_tags(html_text: str) -> List[str]:
    """Return the tag names from the visible ``Tags:`` block."""
    block = TAG_BLOCK_RE.search(html_text or "")
    if not block:
        return []
    return [
        _clean_text(name)
        for name in re.findall(r"<a\b[^>]*>(.*?)</a>", block.group("body"),
                               re.S | re.I)
        if _clean_text(name)
    ]


def _scene_category(url: str) -> Optional[str]:
    query = urllib.parse.parse_qs(
        urllib.parse.urlsplit(str(url or "")).query)
    values = query.get("cat") or query.get("category") or []
    for value in values:
        value = _clean_text(value)
        if value:
            return value
    return None


def _scene_duration(html_text: str) -> Optional[int]:
    text = _match(
        r'fluid_fluid_control_duration"[^>]*>\s*[^<]*?/\s*([\d:]+)',
        html_text)
    duration = _parse_duration(text)
    if duration:
        return duration
    known = _match(r"\bknownDuration\s*:\s*(\d+)", html_text)
    return _parse_duration(known)


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a ClassicRetroSex scene page into a Stash scene fragment."""
    if not is_scene_url(url):
        raise ScraperError(f"Not a classicretrosex scene URL: {url!r}")

    hook = _hook_values(html_text)
    hook_title = hook[-1] if hook else ""
    hook_tags = hook[:-1] if hook else []

    title = _clean_text(
        _match(r"<h1\b[^>]*>(.*?)</h1>", html_text))
    if not title:
        title = _clean_text(_match(r"<title>(.*?)</title>", html_text))
    if not title:
        title = _clean_text(hook_title)
    if not title:
        description = _match(
            r'<meta\s+name="description"\s+content="([^"]*)"', html_text)
        title = _clean_text(description.split("|", 1)[0])
    if not title:
        raise ScraperError("Video has no title")

    canonical = _canonical(html_text, url)
    poster = None
    for tag in re.findall(r"<video\b[^>]*>", html_text or "", re.I | re.S):
        poster = _attr(tag, "poster")
        if poster:
            break

    tags = _block_tags(html_text) or hook_tags
    category = _scene_category(canonical) or _scene_category(url)
    if category:
        tags = [category] + tags

    fragment: Dict[str, Any] = {
        "title": title,
        "url": canonical,
        "image": _absolute(poster, canonical),
        "duration": _scene_duration(html_text),
    }
    if tags:
        fragment["tags"] = _normalise_tag_list(tags)
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse result cards from a ClassicRetroSex search page.

    Cards carry a scene URL, thumbnail and duration but no title.  Titles are
    filled in later by :func:`search_scenes`, which reads the scene pages.
    """
    scenes: List[Dict[str, Any]] = []
    for chunk in CARD_SPLIT_RE.split(html_text or ""):
        if not re.match(
                r'<li\b[^>]*\bclass=(?:"ymx"|\'ymx\'|ymx)(?=[\s>])',
                chunk, re.I):
            continue
        href = _attr(_match(r"(<a\b[^>]*>)", chunk) or "", "href")
        if not href:
            continue
        url = urllib.parse.urljoin(BASE + "/", _html.unescape(href))
        if not is_scene_url(url):
            continue
        image_tag = _match(r"(<img\b[^>]*>)", chunk) or ""
        image = _attr(image_tag, "data-src") or _attr(image_tag, "src")
        duration = _parse_duration(_clean_text(
            _match(r'<span\b[^>]*\bclass=["\']bsx["\'][^>]*>(.*?)</span>',
                   chunk)))
        scene: Dict[str, Any] = {
            "url": url,
            "image": _absolute(image, BASE + "/"),
            "duration": duration,
        }
        scenes.append({key: value for key, value in scene.items()
                       if value not in (None, "", [], {})})
        if limit and len(scenes) >= limit:
            break
    return scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(text):
        raise ScraperError(f"Not a classicretrosex scene URL: {value!r}")
    return parse_scene(http_text(text), text)


def _search_url(title: str, page: int = 1) -> str:
    query = f"{BASE}/?search={urllib.parse.quote_plus(title)}"
    return f"{query}&p={page}" if page and page > 1 else query


def _search_queries(title: str) -> List[str]:
    """Return the site queries to try, broadest first.

    The site's search is noisy: a full title can return a short catch-all
    listing that omits the target, while a shorter leading-word query finds
    it.  Callers try the full title first and then progressively shorter
    prefixes, keeping the first result set that contains a matching title.
    """
    tokens = (clean_title(title) or _clean_text(title)).split()
    queries: List[str] = []
    for count in range(len(tokens), 0, -1):
        query = " ".join(tokens[:count])
        if query and query not in queries:
            queries.append(query)
        if count <= 2 or len(queries) >= MAX_SEARCH_QUERIES:
            break
    return queries


def _order_matches(
        scenes: List[Dict[str, Any]], title: str) -> List[Dict[str, Any]]:
    wanted = _normalise_title(title)

    def rank(scene: Dict[str, Any]) -> tuple:
        candidate = _normalise_title(str(scene.get("title") or ""))
        if wanted and candidate == wanted:
            return (0, 0)
        if wanted and (candidate.startswith(wanted)
                       or wanted.startswith(candidate)):
            return (1, len(candidate))
        return (2, len(candidate))

    return sorted(scenes, key=rank)


def search_scenes(
        title: str, limit: int = 20,
        max_fetch: int = MAX_SEARCH_FETCHES) -> List[Dict[str, Any]]:
    """Search the site and hydrate the leading cards with their scene pages.

    Search cards have no title, so each candidate is fetched until the exact
    title is found or the hydration budget runs out.  Returning hydrated
    scenes keeps ``sceneByName`` useful without downloading every thumbnail.
    """
    wanted = _normalise_title(title)
    scenes: List[Dict[str, Any]] = []
    fallback: List[Dict[str, Any]] = []
    seen = set()
    budget = max_fetch

    for query in _search_queries(title):
        cards = parse_scene_list(http_text(_search_url(query)), limit=limit)
        for card in cards:
            url = str(card.get("url") or "")
            if not url or url in seen:
                continue
            if budget <= 0:
                break
            seen.add(url)
            budget -= 1
            try:
                scene = fetch_scene(url)
            except ScraperError:
                continue
            for key in ("duration", "image"):
                if not scene.get(key) and card.get(key):
                    scene[key] = card[key]
            scenes.append(scene)
            if wanted and _normalise_title(
                    str(scene.get("title") or "")) == wanted:
                return _order_matches(scenes, title)
        if scenes and not fallback:
            fallback = list(scenes)
        if budget <= 0:
            break
    return _order_matches(fallback or scenes, title)


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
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
    return best or None


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if not url:
        urls = payload.get("urls")
        if isinstance(urls, list) and urls:
            url = str(urls[0] or "").strip()
    if url and is_scene_url(url):
        return fetch_scene(url)
    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


# ---------------------------------------------------------------------------
# Stash entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or ""), limit=20)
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
    results = search_scenes(args.title, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best(results, clean_title(args.title))
    for row in results:
        row["best_match"] = row is best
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
        description="Scrape classicretrosex.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: CLASSICRETROSEX_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment"],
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
            except BlockedError:
                # The orchestrator treats an empty result as "no match"; a
                # per-lookup ERROR line only inflates the error count.
                result = [] if search_action else {}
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
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON input: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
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
    sys.exit(main())

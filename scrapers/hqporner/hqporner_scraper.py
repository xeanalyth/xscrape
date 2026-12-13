#!/usr/bin/env python3
"""Scrape scene and performer metadata from hqporner.com.

HQPorner is server-rendered.  A video page carries the title, duration,
performers, categories and the partner-player iframe.  The thumbnail lives on
the partner page (usually ``mydaddy.cc``) as the ``poster`` attribute of the
player's ``<video>`` tag, so scene scraping follows that iframe.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``HQPORNER_PROXY`` (or ``--proxy``) overrides, then
the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or
lower case).  SOCKS proxies are supported through ``curl``.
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli
from xscrape_common.flaresolverr import apply_solver_proxy
from xscrape_common.flaresolverr import (
    clearance_headers as _clearance_headers,
    persist_solution as _persist_solution,
)

BASE = "https://hqporner.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "HQPORNER_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
FLARESOLVERR_URL = (
    os.environ.get("HQPORNER_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or "http://flaresolverr:8191/v1"
)
# A cold solve has to start Chrome and clear the challenge; keep the direct
# request plus that attempt under the orchestrator's 45 s per-scraper budget.
FLARESOLVERR_TIMEOUT = int(
    os.environ.get("HQPORNER_FLARESOLVERR_TIMEOUT_MS") or 20000)

VIDEO_PATH_RE = re.compile(r"/hdporn/(\d+)(?:-[^/?#]+)?\.html", re.IGNORECASE)
ACTRESS_PATH_RE = re.compile(r"/actress/([^/?#]+)")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

# Site branding and suffix noise that downloaders append to file names.
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:hq\s*porner\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")

_IFRAME_RE = re.compile(
    r'<iframe\b[^>]*\bsrc=(["\'])(?P<src>[^"\']+)\1[^>]*>', re.IGNORECASE
)
_IGNORED_IFRAME_HOSTS = (
    "adtng.com",
    "magsrv.com",
    "greentrafsa.com",
    "mayzaent.com",
    "mavrtracktor.com",
    "zline0.com",
    "google",
    "doubleclick",
)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class BlockedError(ScraperError):
    """The site is behind a challenge that this egress cannot clear."""


_proxy_override: Optional[str] = None


def _normalize_proxy(value):
    """Use remote DNS for SOCKS proxies (curl/socks5h) inside containers."""
    text = str(value or "").strip()
    if text.casefold().startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if text.casefold().startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _normalize_proxy(_proxy_override)

    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value.strip())

    return None


def _headers(url: Optional[str] = None) -> Dict[str, str]:
    target = url or BASE
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }
    clearance = _clearance_headers(target, _proxy())
    if clearance.get("User-Agent"):
        headers["User-Agent"] = clearance["User-Agent"]
    if clearance.get("Cookie"):
        headers["Cookie"] = clearance["Cookie"]
    return headers


def _curl_text(url: str, proxy: str) -> str:
    clearance = _clearance_headers(url, proxy)
    cmd = [
        "curl",
        "-fsSL",
        "--compressed",
        "--max-time",
        str(TIMEOUT),
        "--proxy",
        proxy,
        "-A",
        clearance.get("User-Agent") or USER_AGENT,
        "-H",
        "Accept: text/html,application/xhtml+xml",
        "-H",
        "Accept-Language: en-US,en;q=0.9",
        "-H",
        f"Referer: {BASE}/",
    ]
    if clearance.get("Cookie"):
        cmd += ["-H", f"Cookie: {clearance['Cookie']}"]
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "HQPORNER_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}"
        )
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers(url))

    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen

    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set HQPORNER_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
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


def _looks_like_challenge(text: str) -> bool:
    head = (text or "")[:30000]
    return bool(
        "data-pow=" in head
        or "Establishing a secure connection" in head
        or "shield-challenge.js" in head
        or re.search(
            r"(?is)<title>\s*(?:just a moment|attention required|access denied)",
            head,
        )
    )


def _flaresolverr_text(url: str, proxy: Optional[str] = None) -> Optional[str]:
    """Fetch *url* through FlareSolverr, or return None when unavailable.

    The solver's browser does not inherit the proxy environment, so the
    resolved proxy is forwarded in the payload.  The solver API itself is
    always called directly.
    """
    if not FLARESOLVERR_URL:
        return None
    proxy = proxy or _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    payload = json.dumps(apply_solver_proxy({
        "cmd": "request.get",
        "url": url,
        "maxTimeout": FLARESOLVERR_TIMEOUT,
    }, proxy)).encode("utf-8")
    request = urllib.request.Request(
        FLARESOLVERR_URL, data=payload,
        headers={"Content-Type": "application/json"})
    # FlareSolverr is a local service; never send it through the external proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(
                request, timeout=FLARESOLVERR_TIMEOUT / 1000 + 5) as response:
            data = json.load(response)
    except (OSError, ValueError, urllib.error.URLError):
        return None
    if str(data.get("status") or "").casefold() != "ok":
        return None
    _persist_solution(url, data, proxy)
    solution = data.get("solution") or {}
    html_text = solution.get("response")
    return str(html_text) if html_text else None


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return the decoded body, using the configured proxy.

    HQPorner currently answers Cloudflare challenges on this egress. When the
    direct request fails or returns a challenge page, retry through
    FlareSolverr before giving up.
    """
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    try:
        if proxy:
            if shutil.which("curl"):
                body = _curl_text(url, proxy)
            elif proxy.lower().startswith("socks"):
                raise ScraperError(
                    "curl is required for SOCKS proxies; install curl or unset "
                    "the proxy environment variables"
                )
            else:
                body = _urllib_text(url, proxy)
        else:
            body = _urllib_text(url, None)
    except ScraperError as exc:
        if exc.status not in (None, 403, 429, 503):
            raise
        body = None

    if body is not None and not _looks_like_challenge(body):
        return body

    solved = _flaresolverr_text(url)
    if solved is not None:
        return solved
    # A challenge page is not usable content; report a block so the Stash path
    # can return an empty result instead of failing to parse it.
    raise BlockedError(
        f"Request failed for {url}; Cloudflare did not clear and FlareSolverr "
        "is unavailable")


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    return " ".join(text.split())


def _match(html_text: str, pattern: str, flags: int = re.S) -> Optional[str]:
    match = re.search(pattern, html_text, flags)
    return match.group(1) if match else None


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.casefold() in ("today", "yesterday", "n/a"):
        return None
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_duration(value: Any) -> Optional[int]:
    """Parse ``21m 48s``, ``1h 2m 3s`` and ``44:54`` into seconds."""
    text = _clean_text(value)
    if not text:
        return None

    match = re.fullmatch(r"(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?", text)
    if match and any(match.groups()):
        hours, minutes, seconds = (int(part or 0) for part in match.groups())
        return hours * 3600 + minutes * 60 + seconds

    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    return None


def _anchors(markup: str, href_pattern: str) -> List[Dict[str, str]]:
    """Return anchors whose href matches *href_pattern* as dicts."""
    entries = []
    for match in re.finditer(r"<a\b[^>]*>.*?</a>", markup, re.S | re.I):
        tag = match.group(0)
        href = re.search(r'\bhref=["\']([^"\']+)["\']', tag, re.I)
        if not href or not re.search(href_pattern, html.unescape(href.group(1)), re.I):
            continue
        entries.append({
            "href": html.unescape(href.group(1)),
            "text": _clean_text(tag),
            "tag": tag,
        })
    return entries


def _dedupe_names(names: Iterable[str]) -> List[Dict[str, str]]:
    seen = set()
    result = []
    for name in names:
        cleaned = name.strip()
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            result.append({"name": cleaned})
    return result


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> Optional[str]:
    text = str(value).strip()
    if re.fullmatch(r"\d+", text):
        return text
    match = VIDEO_PATH_RE.search(text)
    return match.group(1) if match else None


def scene_url_from(value: Any) -> str:
    """Normalise an id or HQPorner URL to a canonical desktop URL."""
    text = str(value).strip()
    if re.fullmatch(r"\d+", text):
        return f"{BASE}/hdporn/{text}.html"

    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host == "hqporner.com" or host.endswith(".hqporner.com"):
        match = VIDEO_PATH_RE.search(parsed.path)
        if match:
            return urllib.parse.urlunsplit(
                ("https", "hqporner.com", parsed.path, "", "")
            )
    raise ScraperError(f"Could not find an HQPorner video id in {value!r}")


def canonical_url(markup: str, fallback: Optional[str] = None) -> Optional[str]:
    for match in re.finditer(r"<link\b[^>]*>", markup, re.I):
        tag = match.group(0)
        if not re.search(r'rel=["\']canonical["\']', tag, re.I):
            continue
        href = re.search(r'href=["\']([^"\']+)', tag, re.I)
        if href:
            return html.unescape(href.group(1))
    return fallback


def find_embed_url(markup: str) -> Optional[str]:
    """Return the partner-player iframe URL, skipping ad iframes."""
    for match in _IFRAME_RE.finditer(markup):
        src = html.unescape(match.group("src")).strip()
        if not src or any(host in src for host in _IGNORED_IFRAME_HOSTS):
            continue
        if "mydaddy.cc/video/" in src or re.search(r"/video/[^/?#]+/?", src):
            return _absolute_url(src)
    return None


def parse_player_poster(markup: str) -> Optional[str]:
    """Extract the player poster from a partner page.

    The partner builds its ``<video>`` tag inside a JavaScript string, so quotes
    arrive backslash-escaped.
    """
    unescaped = re.sub(r"\\([\"'/])", r"\1", markup)
    match = re.search(
        r'<video\b[^>]*\bposter=["\']([^"\']+)["\']', unescaped, re.I
    )
    if not match:
        match = re.search(r'\bposter=["\']([^"\']+)["\']', unescaped, re.I)
    return _absolute_url(match.group(1)) if match else None


def parse_scene(
    markup: str, url: str, player_markup: Optional[str] = None
) -> Dict[str, Any]:
    """Convert an HQPorner video page into a Stash scene fragment."""
    title = _match(
        markup, r'<h1[^>]*class="[^"]*\bmain-h1\b[^"]*"[^>]*>(.*?)</h1>'
    )
    title = _clean_text(title)
    if not title:
        page_title = _match(markup, r"<title>(.*?)</title>")
        title = _clean_text(page_title)
        title = re.sub(
            r"(?i)\s*-\s*HQporner\.com\s*$", "", title
        ).strip()
    if not title:
        raise ScraperError("Video has no title")

    meta_block = _match(
        markup,
        r'<h1[^>]*class="[^"]*\bmain-h1\b[^"]*"[^>]*>.*?'
        r'<ul[^>]*class="[^"]*\bmeta\b[^"]*"[^>]*>(.*?)</ul>',
    ) or ""

    duration = _parse_duration(_match(
        meta_block, r'<li[^>]*class="[^"]*\bfa-clock-o\b[^"]*"[^>]*>(.*?)</li>'
    ))
    if duration is None:
        duration = _parse_duration(_match(
            markup, r"(?i)Video duration is\s+([0-9hm\s]+sec)"
        ))

    performers = [
        entry["text"]
        for entry in _anchors(meta_block, r"/actress/")
        if entry["text"]
    ]

    tags_block = _match(
        markup,
        r"<h3>\s*This video belongs to the following categories\s*</h3>\s*"
        r"<p>(.*?)</p>",
    ) or ""
    tags = [
        entry["text"]
        for entry in _anchors(tags_block, r"/category/")
        if entry["text"]
    ]

    image = None
    if player_markup:
        image = parse_player_poster(player_markup)
    if not image:
        image = parse_player_poster(markup)

    fragment: Dict[str, Any] = {
        "title": title,
        "url": canonical_url(markup, url),
        "date": None,
        "image": image,
        "duration": duration,
        "studio": {"name": "HQPorner", "url": f"{BASE}/"},
        "performers": _dedupe_names(performers),
        "tags": _dedupe_names(tags),
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a video id or URL."""
    url = scene_url_from(value)
    markup = http_text(url)
    embed_url = find_embed_url(markup)
    player_markup = None
    if embed_url:
        try:
            player_markup = http_text(embed_url)
        except ScraperError:
            player_markup = None
    return parse_scene(markup, url, player_markup)


def parse_scene_list(markup: str) -> List[Dict[str, Any]]:
    """Parse scene result items from a search or actress listing."""
    scenes = []
    for item in re.findall(
            r'<section class="box feature">(.*?)</section>', markup, re.S):
        title_match = re.search(
            r'<h3[^>]*class="[^"]*\bmeta-data-title\b[^"]*"[^>]*>\s*'
            r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            item,
            re.S,
        )
        if not title_match:
            continue
        href = html.unescape(title_match.group(1))
        if not VIDEO_PATH_RE.search(href):
            continue
        title = _clean_text(title_match.group(2))
        if not title:
            continue

        image = _match(item, r'<img\b[^>]*\bsrc="([^"]+)"[^>]*>')
        image = _absolute_url(image) if image else None

        duration = _parse_duration(_match(
            item, r'<span[^>]*class="[^"]*\bfa-clock-o\b[^"]*"[^>]*>\s*([^<]+)'
        ))

        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url(href),
            "image": image,
            "duration": duration,
        }))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    url = f"{BASE}/?q={urllib.parse.quote_plus(title)}"
    scenes = parse_scene_list(http_text(url))
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    """Strip site branding and downloader suffix noise from a title."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    candidates = [scene for scene in scenes if isinstance(scene, dict)]
    if not candidates:
        return None

    wanted = normalize_title(title)
    if not wanted:
        return candidates[0]

    for scene in candidates:
        if normalize_title(str(scene.get("title") or "")) == wanted:
            return scene

    for scene in candidates:
        candidate = normalize_title(str(scene.get("title") or ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return scene

    return candidates[0]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    """Search by title and return the full best-matching scene."""
    cleaned = clean_title(title)
    if not cleaned:
        return None

    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
    if not best:
        return None

    if best.get("url"):
        try:
            return fetch_scene(best["url"])
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def performer_url_from(value: Any) -> str:
    text = str(value).strip()
    match = ACTRESS_PATH_RE.search(text)
    if match:
        if text.startswith("http"):
            host = (urllib.parse.urlsplit(text).hostname or "").casefold()
            if host == "hqporner.com" or host.endswith(".hqporner.com"):
                return urllib.parse.urlunsplit(
                    ("https", "hqporner.com", urllib.parse.urlsplit(text).path,
                     "", "")
                )
            raise ScraperError(f"Not an HQPorner performer URL: {value!r}")
        return f"{BASE}/actress/{match.group(1)}"

    slug = text.strip("/")
    if slug:
        return f"{BASE}/actress/{slug}"
    raise ScraperError(f"Could not find an HQPorner performer in {value!r}")


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    """Convert an HQPorner /actress/ listing into a performer fragment."""
    name = _match(
        markup,
        r'<h1[^>]*class="[^"]*\bmain-h1\b[^"]*"[^>]*>.*?'
        r'<span[^>]*class="[^"]*\bpink\b[^"]*"[^>]*>(.*?)</span>',
    )
    name = _clean_text(name)
    if not name:
        page_title = _match(markup, r"<title>(.*?)</title>")
        page_title = _clean_text(page_title)
        name = re.sub(
            r"(?i)\s+Porn HD Videos for Free\s*-\s*HQporner\.com\s*$",
            "",
            page_title,
        ).strip()
    if not name:
        slug = ACTRESS_PATH_RE.search(url)
        name = (slug.group(1).replace("-", " ").title() if slug else "")
    if not name:
        raise ScraperError("Performer has no name")

    return _without_empty({
        "name": name,
        "url": canonical_url(markup, url),
    })


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def performer_index() -> List[Dict[str, str]]:
    """Return the /girls A-Z index as name/url pairs."""
    markup = http_text(f"{BASE}/girls")
    entries = []
    seen = set()
    for entry in _anchors(markup, r"/actress/"):
        name = entry["text"]
        url = _absolute_url(entry["href"])
        if not name or not url or url in seen:
            continue
        seen.add(url)
        entries.append({"name": name, "url": url})
    return entries


def normalize_name(value: str) -> str:
    return " ".join(TITLE_NOISE_RE.sub(" ", (value or "").casefold()).split())


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    wanted = normalize_name(name)
    if not wanted:
        return []

    matches = []
    for entry in performer_index():
        normalized = normalize_name(entry["name"])
        if wanted == normalized:
            rank = 0
        elif normalized.startswith(wanted):
            rank = 1
        elif wanted in normalized:
            rank = 2
        elif normalized in wanted:
            rank = 3
        else:
            continue
        matches.append((rank, entry["name"].casefold(), entry))

    matches.sort(key=lambda item: (item[0], item[1]))
    if matches:
        return [entry for _, _, entry in matches[:limit]]

    # /girls is only a curated subset.  For a full name, try the canonical
    # /actress/<slug> page directly and keep it only if it resolves.
    slug = re.sub(r"[^a-z0-9]+", "-", wanted).strip("-")
    if not slug:
        return []
    try:
        performer = fetch_performer(slug)
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    normalized = normalize_name(str(performer.get("name") or ""))
    if normalized and (normalized == wanted or wanted in normalized):
        return [{
            "name": str(performer["name"]),
            "url": str(performer.get("url") or f"{BASE}/actress/{slug}"),
        }]
    return []


def pick_best_performer(
        performers: Iterable[Dict[str, Any]], name: str
) -> Optional[Dict[str, Any]]:
    candidates = [item for item in performers if isinstance(item, dict)]
    if not candidates:
        return None

    wanted = normalize_name(name)
    for performer in candidates:
        if normalize_name(str(performer.get("name") or "")) == wanted:
            return performer
    return candidates[0]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = (name or "").strip()
    if not cleaned:
        return None

    entries = search_performers(cleaned)
    for entry in entries[:5]:
        try:
            performer = fetch_performer(entry["url"])
        except ScraperError as exc:
            if exc.status == 404:
                continue
            raise
        if normalize_name(performer.get("name", "")) == normalize_name(cleaned):
            return performer

    if entries:
        try:
            return fetch_performer(entries[0]["url"])
        except ScraperError as exc:
            if exc.status != 404:
                raise

    slug = re.sub(r"[^a-z0-9]+", "-", cleaned.casefold()).strip("-")
    if not slug:
        return None
    try:
        return fetch_performer(slug)
    except ScraperError as exc:
        if exc.status == 404:
            return None
        raise


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and VIDEO_PATH_RE.search(str(url)):
        return fetch_scene(url)

    title = payload.get("title") or ""
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))

    fragment = scene_for_title(str(title))
    return fragment or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        name = clean_title(name) or name
        return search_scenes(name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        name = str(payload.get("name") or "")
        return search_performers(name, limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if url and ACTRESS_PATH_RE.search(str(url)):
            return fetch_performer(url)

        name = str(payload.get("name") or "")
        performer = performer_for_name(name)
        return performer or {}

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
    rows = [
        {
            "title": scene.get("title"),
            "url": scene.get("url"),
            "image": scene.get("image"),
            "duration": scene.get("duration"),
            "best_match": scene is best,
        }
        for scene in results
    ]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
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

    out = sys.stdout if args.out in (None, "-") else open(args.out, "w", encoding="utf-8")
    ok = 0
    failed = 0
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
        description="Scrape hqporner.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: HQPORNER_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
        ),
    )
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
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout",
    )
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL or id")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)

    batch = sub.add_parser("batch", help="Scrape many scene URLs/ids into JSONL")
    batch.add_argument("input", help="Text file with one URL/id per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603 - simple module-level option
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
                # Empty results are a normal miss for the orchestrator; one
                # ERROR line per lookup only inflates its error counts.
                result = [] if search_action else {}
            except Exception as exc:  # keep Stash batches alive on scraper failures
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
    except BrokenPipeError:  # e.g. piped into head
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

#!/usr/bin/env python3
"""Scrape scene and performer metadata from pornzog.com.

PornZog is a server-rendered aggregator: video pages carry OpenGraph metadata
and a model/tag list, and the same ``/search/?s=`` listing is used for search
and tag/category pages.  This script parses that HTML directly.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``PORNZOG_PROXY`` (or ``--proxy``) overrides, then
the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or
lower case).  SOCKS proxies are supported through ``curl``.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import difflib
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
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
# Disabled packages live under disabled/, so also check scrapers/ in the repo.
_PACKAGE_DIR = os.path.dirname(os.path.realpath(__file__))
for _XSCRAPE_SHARED in (
        os.path.join(os.path.dirname(_PACKAGE_DIR), "_xscrape_shared"),
        os.path.join(os.path.dirname(os.path.dirname(_PACKAGE_DIR)),
                     "scrapers", "_xscrape_shared")):
    if os.path.isdir(_XSCRAPE_SHARED) and _XSCRAPE_SHARED not in sys.path:
        sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://pornzog.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
# Checked in order; the first non-empty value wins.
PROXY_ENV_VARS = (
    "PORNZOG_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
MAX_SEARCH_HYDRATE = 8
MAX_SEARCH_WORKERS = 4

VIDEO_PATH_RE = re.compile(r"/(?:video|embed\.php\?.*?\bid=)/?(\d+)")
VIDEO_ID_RE = re.compile(r"^\d+$")
PORNSTAR_PATH_RE = re.compile(r"/pornstar/([^/?#]+)")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

# Site branding and suffix noise that downloaders append to file names.
# Removed before searching so "Scene - PornZog.com - XXX Videos" matches
# "Scene".
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:pornzog\b\s*(?:[.\-]?\s*(?:com|free\s+porn\s+clips))?"
    r"|xxx\s+videos?\b|free\s+porn\s+clips\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")

COUNTRY_MAP = {
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "united kingdom": "GB",
    "england": "GB",
    "scotland": "GB",
    "wales": "GB",
    "northern ireland": "GB",
    "canada": "CA",
    "australia": "AU",
    "new zealand": "NZ",
    "france": "FR",
    "germany": "DE",
    "italy": "IT",
    "spain": "ES",
    "brazil": "BR",
    "japan": "JP",
    "south korea": "KR",
    "china": "CN",
    "russia": "RU",
    "ukraine": "UA",
    "czech republic": "CZ",
    "czechia": "CZ",
    "hungary": "HU",
    "poland": "PL",
    "romania": "RO",
    "mexico": "MX",
    "colombia": "CO",
    "argentina": "AR",
    "venezuela": "VE",
    "netherlands": "NL",
    "belgium": "BE",
    "sweden": "SE",
    "norway": "NO",
    "denmark": "DK",
    "finland": "FI",
    "switzerland": "CH",
    "austria": "AT",
    "ireland": "IE",
    "portugal": "PT",
    "greece": "GR",
    "turkey": "TR",
    "india": "IN",
    "philippines": "PH",
    "thailand": "TH",
    "vietnam": "VN",
    "south africa": "ZA",
    "nigeria": "NG",
    "kenya": "KE",
}

ETHNICITY_MAP = {
    "caucasian": "Caucasian",
    "white": "Caucasian",
    "asian": "Asian",
    "ebony": "Black",
    "black": "Black",
    "latina": "Hispanic",
    "latin": "Hispanic",
    "hispanic": "Hispanic",
    "indian": "Indian",
    "arab": "Middle Eastern",
    "middle eastern": "Middle Eastern",
    "mixed": "Mixed",
}

HAIR_MAP = {
    "blond": "Blonde",
    "blonde": "Blonde",
    "brunette": "Brunette",
    "brown": "Brunette",
    "black": "Black",
    "red": "Red",
    "auburn": "Auburn",
    "grey": "Grey",
    "gray": "Grey",
    "white": "White",
    "bald": "Bald",
    "various": "Various",
    "other": "Other",
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class TransportError(ScraperError):
    """The request never reached the site (proxy or TLS/connection failure)."""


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
    cmd = [
        "curl",
        "-sSL",
        "--max-time",
        str(TIMEOUT),
        "--proxy",
        proxy,
        "-A",
        USER_AGENT,
        "-H",
        "Accept: text/html,application/xhtml+xml",
        "-H",
        f"Referer: {BASE}/",
        "-w",
        "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "PORNZOG_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise TransportError(f"Request failed for {url}: {detail}")

    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    status = int(status_text or 0)
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Referer": f"{BASE}/",
        },
    )

    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    else:
        # An empty ProxyHandler prevents urlopen from re-reading the proxy
        # environment: this path is the explicit direct request.
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({})
        )
    open_request = opener.open

    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise TransportError(
            f"Request failed for {url}: {exc.reason}. "
            "Set PORNZOG_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is blocked "
            "in your region."
        ) from exc

    return body.decode(charset, "replace")


def _bypass_proxy(url: str) -> bool:
    """Return True when NO_PROXY/no_proxy matches the URL's host."""
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _fetch(url: str, proxy: Optional[str]) -> str:
    if proxy:
        # curl handles HTTP(S) and SOCKS proxies, including credentials.
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables"
            )
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return the decoded body, using the configured proxy."""
    # An explicit --proxy/proxy argument wins over NO_PROXY, like curl --proxy.
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if not proxy:
        return _fetch(url, None)

    try:
        return _fetch(url, proxy)
    except TransportError as exc:
        # The shared proxy is the flaky leg for this site (CONNECT 503 and
        # similar).  When the caller did not ask for a proxy explicitly, one
        # direct attempt is better than an error per lookup.  An explicit
        # proxy or a site HTTP response is never bypassed.
        if explicit:
            raise
        return _fetch(url, None)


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


def _og(html_text: str, prop: str) -> Optional[str]:
    patterns = (
        rf'<meta[^>]+property=["\']{re.escape(prop)}["\'][^>]+'
        rf'content=["\']([^"\']*)["\']',
        rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+'
        rf'property=["\']{re.escape(prop)}["\']',
    )
    for pattern in patterns:
        value = _match(html_text, pattern, re.I | re.S)
        if value is not None:
            return html.unescape(value).strip()
    return None


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.upper() == "N/A":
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
    text = _clean_text(value)
    if not text:
        return None
    if text.isdigit():
        return int(text)
    parts = text.split(":")
    try:
        numbers = [int(part) for part in parts]
    except ValueError:
        return None
    if len(numbers) == 2:
        return numbers[0] * 60 + numbers[1]
    if len(numbers) == 3:
        return numbers[0] * 3600 + numbers[1] * 60 + numbers[2]
    return None


def _list_names(html_text: str, class_name: str) -> List[str]:
    block = _match(
        html_text,
        rf'<ul[^>]+class="[^"]*\b{re.escape(class_name)}\b[^"]*"[^>]*>(.*?)</ul>')
    if not block:
        return []

    names = []
    for match in re.finditer(r"<a[^>]*>(.*?)</a>", block, re.S):
        name = _clean_text(match.group(1))
        if name and name not in names:
            names.append(name)
    return names


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> Optional[int]:
    """Accept a video id (int/str) or a pornzog.com video/embed URL."""
    text = str(value).strip()
    if VIDEO_ID_RE.match(text):
        return int(text)

    match = VIDEO_PATH_RE.search(text)
    if match:
        return int(match.group(1))

    return None


def video_url_from(value: Any) -> str:
    """Normalise a video id/URL to its canonical short video URL."""
    text = str(value).strip()
    if VIDEO_ID_RE.match(text):
        return f"{BASE}/video/{text}/"
    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host == "pornzog.com" or host.endswith(".pornzog.com"):
        video_id = video_id_from(text)
        if video_id is not None:
            return f"{BASE}/video/{video_id}/"
    raise ScraperError(f"Could not find a pornzog video id in {value!r}")


def thumbnail_url(video_id: int) -> str:
    """Return the tn1 thumbnail URL for a video id.

    The thumbnail path is the id padded to nine digits and split into groups
    of three (``27793390`` -> ``027/793/390``).  Pages occasionally omit
    ``og:image``; the deterministic path keeps the scene image non-empty.
    """
    padded = f"{int(video_id):09d}"
    return (
        "https://tn1.pornzog.com/media/videos/tmb/"
        f"{padded[0:3]}/{padded[3:6]}/{padded[6:9]}/1.jpg"
    )


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a pornzog video page into a Stash scene fragment."""
    title = _og(html_text, "og:title") or _match(
        html_text,
        r'<h2[^>]*class="[^"]*video-title[^"]*"[^>]*>(.*?)</h2>')
    title = _clean_text(title)
    if not title:
        raise ScraperError("Video has no title")

    image = _og(html_text, "og:image")
    if image:
        # The og:image host returns 404; the same path is served by tn1.
        image = re.sub(
            r"^https?://(?:www\.)?pornzog\.com/media/videos/tmb/",
            "https://tn1.pornzog.com/media/videos/tmb/",
            image,
        )
    else:
        video_id = video_id_from(url)
        image = thumbnail_url(video_id) if video_id else None
    canonical = _og(html_text, "og:url") or url
    release_date = _parse_date(_og(html_text, "og:video:release_date"))
    duration = _parse_duration(_og(html_text, "og:video:duration"))

    details = _clean_text(_match(
        html_text,
        r'<p[^>]*class="[^"]*\bdescription\b[^"]*"[^>]*>(.*?)</p>'))
    source_match = re.search(
        r'<p class="date-added">.*?from\s*<a[^>]+href="'
        r'(?:https?://(?:www\.)?pornzog\.com)?/search/\?site=([^"]+)"'
        r'[^>]*>(.*?)</a>',
        html_text,
        re.S,
    )
    studio = None
    if source_match:
        source_id = html.unescape(source_match.group(1)).strip()
        source_name = _clean_text(source_match.group(2))
        if source_name:
            studio = {
                "name": source_name,
                "url": f"{BASE}/search/?site={urllib.parse.quote(source_id)}",
            }

    performers = [{"name": name} for name in _list_names(html_text, "models-list")]
    tags = [{"name": name} for name in _list_names(html_text, "tags-list")]

    fragment = {
        "title": title,
        "url": canonical,
        "date": release_date,
        "image": image,
        "duration": duration,
        "studio": studio,
        "details": details,
        "performers": performers,
        "tags": tags,
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a video id or URL."""
    url = video_url_from(value)
    return parse_scene(http_text(url), url)


def parse_scene_list(html_text: str) -> List[Dict[str, Any]]:
    """Parse video result items from a search/tag/model listing."""
    block = _match(
        html_text,
        r'<ul class="thumbs-list[^"]*">(.*?)</ul>')
    if not block:
        return []

    scenes = []
    # Current markup emits bare <li> tags without a closing </li>.
    for item in re.split(r"<li>", block)[1:]:
        href = _match(
            item, r'<a class="thumb-video-link[^"]*"\s+href="([^"]+)"', re.S)
        if not href or not VIDEO_PATH_RE.search(href):
            continue

        title = _match(
            item, r'<a class="title"[^>]*>\s*<span>(.*?)</span>', re.S)
        title = _clean_text(title)
        if not title:
            title = _clean_text(_match(
                item, r'<img class="thumb"[^>]+alt="([^"]*)"', re.S))
        if not title:
            continue

        image = _match(
            item, r'<img class="thumb"[^>]*data-original="([^"]+)"', re.S)
        if not image:
            image = _match(item, r'<img class="thumb"[^>]+src="([^"]+)"', re.S)
        if not image or image.startswith("data:"):
            # Lazy-loaded cards may only carry a data: placeholder.
            video_id = video_id_from(href)
            image = thumbnail_url(video_id) if video_id else None

        date = _parse_date(_match(
            item, r'<p class="date-added">\s*<span>([^<]+)</span>', re.S))
        duration = _parse_duration(_match(
            item, r'<div class="duration">([^<]+)</div>', re.S))
        source = _clean_text(_match(
            item, r'<p class="source">\s*<a[^>]*>([^<]+)</a>', re.S))
        tags_block = _match(item, r'<p class="tags">(.*?)</p>', re.S) or ""
        tags = [
            _clean_text(match.group(1))
            for match in re.finditer(r"<a[^>]*>(.*?)</a>", tags_block, re.S)
        ]

        fragment = {
            "title": title,
            "url": urllib.parse.urljoin(BASE + "/", href),
            "date": date,
            "image": image,
            "duration": duration,
            "studio": {"name": source} if source else None,
            "tags": [{"name": tag} for tag in tags],
        }
        scenes.append(_without_empty(fragment))

    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search pornzog.com by title and return matching scene fragments."""
    if not title or not title.strip():
        return []
    # A bare numeric token makes the site redirect /search/ to /404/, so drop
    # numbers such as the "2" in "Amanda Blow 2 Blonde Girls".
    query = " ".join(
        token for token in title.split() if not token.isdigit())
    if not query:
        return []
    url = f"{BASE}/search/?s={urllib.parse.quote_plus(query)}"
    try:
        scenes = parse_scene_list(http_text(url))
    except ScraperError as exc:
        # No-result searches redirect to /404/; that is not a scraper failure.
        if exc.status in (404, 429, 503):
            return []
        raise
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    """Strip site branding and downloader suffix noise from a title."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)\b)+\s*$",
        "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    text = EDGE_SEPARATORS_RE.sub("", text)
    return text.strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def title_query_variants(title: str) -> List[str]:
    """Progressively shorter, punctuation-free search queries for long titles."""
    base = clean_title(title)
    words = re.sub(r"[^\w\s]+", " ", base, flags=re.UNICODE).split()
    candidates = [base, " ".join(words)]
    for marker in (" with ", " - ", " | ", " starring "):
        parts = re.split(marker, " " + base.lower() + " ", maxsplit=1)
        if len(parts) == 2:
            candidates.append(" ".join(re.sub(
                r"[^\w\s]+", " ", parts[0], flags=re.UNICODE).split()))
    for size in (12, 10, 8, 6, 4):
        if len(words) > size:
            candidates.append(" ".join(words[:size]))
    seen, result = set(), []
    for query in candidates:
        key = query.casefold()
        if query and key not in seen:
            seen.add(key)
            result.append(query)
    return result


def title_matches(candidate: str, query: str) -> bool:
    left = normalize_title(candidate)
    right = normalize_title(query)
    if not left or not right:
        return False
    if left == right or left.startswith(right) or right.startswith(left):
        return True
    return difflib.SequenceMatcher(None, left, right).ratio() >= 0.75


def search_matching(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    for query in title_query_variants(title):
        matches = [
            scene for scene in search_scenes(query, limit=limit)
            if title_matches(str(scene.get("title") or ""), query)
        ]
        if matches:
            return matches
    return []


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    """Pick the closest title match, or ``None`` below the confidence floor."""
    return _pick_best_title(
        scenes, title, normalise=normalize_title, keys=("title",))


def hydrate_scenes(
        scenes: Iterable[Dict[str, Any]],
        max_hydrate: int = MAX_SEARCH_HYDRATE) -> List[Dict[str, Any]]:
    """Fetch the leading search results so listings carry page metadata."""
    cards = list(scenes)
    if not cards:
        return []

    def hydrate(card: Dict[str, Any]) -> Dict[str, Any]:
        url = str(card.get("url") or "")
        if not url:
            return card
        try:
            scene = fetch_scene(url)
        except ScraperError:
            return card
        for key in ("title", "url", "date", "image", "duration"):
            if not scene.get(key) and card.get(key):
                scene[key] = card[key]
        return scene

    count = min(len(cards), max(1, max_hydrate))
    head = cards[:count]
    if count > 1 and MAX_SEARCH_WORKERS > 1:
        with ThreadPoolExecutor(
                max_workers=min(MAX_SEARCH_WORKERS, count)) as pool:
            hydrated = list(pool.map(hydrate, head))
    else:
        hydrated = [hydrate(card) for card in head]
    return hydrated + cards[count:]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    """Search by title (with shorter fallbacks) and return the best scene."""
    results = search_matching(title, limit=limit)
    if not results:
        return None

    best = pick_best_scene(results, clean_title(title))
    if not best:
        return None

    # The listing has no performers; fetch the chosen page for the full record.
    url = best.get("url")
    if url:
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def _performer_info(html_text: str) -> Dict[str, str]:
    """Return the label/value pairs from a pornstar page's info list."""
    block = _match(html_text, r'<div class="model-info-list cf">(.*?)</div>\s*</div>')
    if not block:
        return {}

    info = {}
    for item in re.findall(r"<li>(.*?)</li>", block, re.S):
        match = re.search(
            r'<div class="infobox-gray">\s*([^:<]+):\s*<span[^>]*>(.*?)</span>',
            item,
            re.S,
        )
        if not match:
            continue
        label = _clean_text(match.group(1)).rstrip(":").strip()
        value = _clean_text(match.group(2))
        if label and value:
            info[label.casefold()] = value
    return info


def _country_code(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    text = _clean_text(value)
    mapped = COUNTRY_MAP.get(text.casefold())
    if mapped:
        return mapped
    if len(text) == 2 and text.isalpha():
        return text.upper()
    return None


def _yes_no_detail(value: Optional[str]) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.casefold() == "no":
        return None
    text = re.sub(r"(?i)^yes\s*[—–-]\s*", "", text).strip()
    return text or "Yes"


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a pornzog pornstar page into a Stash performer fragment."""
    name = _match(
        html_text,
        r'<div class="[^"]*\bmodel-block\b[^"]*">.*?'
        r'<h2 class="title">(.*?)</h2>',
    )
    name = _clean_text(name)
    if not name:
        raise ScraperError("Performer has no name")

    image = _match(
        html_text,
        r'<div class="model-photo cf">.*?<img[^>]+data-original="([^"]+)"',
    )
    if not image:
        image = _match(
            html_text,
            r'<div class="model-photo cf">.*?<img[^>]+src="([^"]+)"',
        )
    if image and image.startswith("data:"):
        image = None

    info = _performer_info(html_text)
    aliases = info.get("aliases")
    birthdate = _parse_date(info.get("birth date"))
    country = _country_code(info.get("birth location") or info.get("nationality"))
    ethnicity = info.get("ethnicity")
    ethnicity = ETHNICITY_MAP.get(ethnicity.casefold(), ethnicity) if ethnicity else None
    hair_color = info.get("hair color")
    hair_color = HAIR_MAP.get(hair_color.casefold(), hair_color) if hair_color else None
    eye_color = info.get("eye color")

    if eye_color:
        eye_color = eye_color.title()

    details = ""
    info_pos = html_text.find('model-info-list')
    if info_pos != -1:
        paragraphs = re.findall(
            r'<div class="infobox-gray">\s*<p>(.*?)</p>',
            html_text[info_pos:],
            re.S,
        )
        details = "\n\n".join(
            cleaned for cleaned in (_clean_text(p) for p in paragraphs) if cleaned)

    fragment = {
        "name": name,
        "url": url,
        "image": image,
        "aliases": aliases,
        "birthdate": birthdate,
        "country": country,
        "ethnicity": ethnicity,
        "hair_color": hair_color,
        "eye_color": eye_color,
        "height": info.get("height"),
        "weight": info.get("weight"),
        "measurements": info.get("measurements"),
        "tattoos": _yes_no_detail(info.get("tattoos")),
        "piercings": _yes_no_detail(info.get("piercing")),
        "details": details,
    }
    return _without_empty(fragment)


def performer_url_from(value: Any) -> str:
    text = str(value).strip()
    if PORNSTAR_PATH_RE.search(text):
        if not text.startswith("http"):
            return f"https://{text.lstrip('/')}"
        host = (urllib.parse.urlsplit(text).hostname or "").casefold()
        if host == "pornzog.com" or host.endswith(".pornzog.com"):
            return text
        raise ScraperError(f"Not a pornzog performer URL: {value!r}")
    slug = text.strip("/")
    if not slug:
        raise ScraperError(f"Could not find a pornzog performer in {value!r}")
    return f"{BASE}/pornstar/{slug}/"


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer from a pornstar URL or slug."""
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def performer_index() -> List[Dict[str, str]]:
    """Return the site's A-Z pornstar index as name/url pairs."""
    html_text = http_text(f"{BASE}/pornstars/")
    block = _match(
        html_text,
        r'<div class="border-block categories-alphabet cf">(.*?)</div>\s*</div>',
    )
    if not block:
        return []

    entries = []
    for href, name in re.findall(
            r'<a class="link" href="(/pornstar/[^"]+)">([^<]+)</a>', block):
        cleaned = _clean_text(name)
        if cleaned:
            entries.append({
                "name": cleaned,
                "url": urllib.parse.urljoin(BASE + "/", html.unescape(href)),
            })
    return entries


def normalize_name(value: str) -> str:
    return " ".join(TITLE_NOISE_RE.sub(" ", (value or "").casefold()).split())


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    """Return A-Z index entries matching *name*, best matches first."""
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
    return [entry for _, _, entry in matches[:limit]]


def pick_best_performer(
        performers: Iterable[Dict[str, Any]], name: str) -> Optional[Dict[str, Any]]:
    candidates = [performer for performer in performers if isinstance(performer, dict)]
    if not candidates:
        return None

    wanted = normalize_name(name)
    for performer in candidates:
        if normalize_name(str(performer.get("name") or "")) == wanted:
            return performer
    return candidates[0]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    """Search the A-Z index and fetch the best matching performer."""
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

    # Last resort: the name's slug, for models absent from the A-Z index.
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
    if url and re.search(r"pornzog\.com/(?:video/|embed\.php)", str(url)):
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
        return hydrate_scenes(search_matching(name, limit=20))

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        name = str(payload.get("name") or "")
        return search_performers(name, limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if (url and "pornzog.com" in str(url)
                and PORNSTAR_PATH_RE.search(str(url))):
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
            "date": scene.get("date"),
            "image": scene.get("image"),
            "studio": (scene.get("studio") or {}).get("name"),
            "tags": [tag["name"] for tag in scene.get("tags", [])],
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
        description="Scrape pornzog.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: PORNZOG_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

    search = sub.add_parser("search", help="Search scenes by (full) title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser("performer", help="Print a performer fragment for a URL or slug")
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

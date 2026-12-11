#!/usr/bin/env python3
"""Scrape scene and celebrity metadata from aznude.com.

Aznude is a scene site with a celebrity catalogue.  Scene pages expose Open
Graph metadata, the cast and movie name in the ``h1``, a relative upload time
and a ``#data-keywords`` attribute.  Celebrity pages live at
``/view/celeb/<letter>/<slug>.html`` and are indexed at ``/browse/celebs/``.
Site search is a JavaScript app backed by a public JSON endpoint; this module
mints the short-lived search token and calls that endpoint for scene and
performer name searches.  The JSON ``celebs`` payload also supplies birthday,
country and alias data that the celebrity page itself does not show.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``), which reads one JSON
  fragment from stdin and writes one JSON fragment (or array of fragments) to
  stdout.

Only the Python standard library is required.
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

BASE = "https://www.aznude.com"
CDN_BASE = "https://cdn2.aznude.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "AZNUDE_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

# Search runs on a token-gated JSON API. The first base is the primary Turso
# backend; the Neon host is a fallback used by the site itself.
SEARCH_BASES = (
    "https://main-aq7es5tiuq-uc.a.run.app/app",
    "https://mainneon-aq7es5tiuq-uc.a.run.app/app",
)
SCENE_PATH_RE = re.compile(
    r"/azncdn/(?P<path>[^/?#]+)/(?P<id>[0-9a-f]{32})-(?:lo|hi|hd)\.html",
    re.IGNORECASE)
EMBED_PATH_RE = re.compile(
    r"/embed/(?P<id>[0-9a-f]{32})-(?:lo|hi|hd)\.html", re.IGNORECASE)
SCENE_ID_RE = re.compile(r"^[0-9a-f]{32}$", re.IGNORECASE)
PERFORMER_PATH_RE = re.compile(
    r"/view/celeb/[a-z0-9]/[^/?#]+\.html", re.IGNORECASE)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:aznude\b\s*(?:[.\-]?\s*(?:com|dot\s+com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:/]+|[\s\-–—_|:/]+$")

GENERIC_TAGS = {
    "aznude",
    "nude",
    "naked",
    "celebs",
    "celebrity",
    "celeb",
    "images",
    "image",
    "videos",
    "video",
    "sex",
    "sexy",
    "scene",
    "scenes",
    "clips",
    "clip",
    "movies",
    "movie",
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None
_token_cache: Dict[str, Dict[str, str]] = {}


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


def _curl_text(url: str, proxy: str, headers: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Fetch through curl so SOCKS proxies work without extra Python deps."""
    if not shutil.which("curl"):
        return None
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
    ]
    for key, value in (headers or {}).items():
        cmd.extend(["-H", f"{key}: {value}"])
    cmd.append(url)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: {result.stderr.strip()}"
        )
    return result.stdout


def _request(url: str, headers: Optional[Dict[str, str]] = None) -> str:
    proxy = _proxy()
    request_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }
    request_headers.update(headers or {})
    request = urllib.request.Request(url, headers=request_headers)

    if proxy:
        curl_body = _curl_text(url, proxy, request_headers)
        if curl_body is not None:
            return curl_body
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
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set AZNUDE_PROXY or HTTPS_PROXY if the site is blocked."
        ) from exc

    return body.decode(charset, "replace")


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return the decoded body."""
    return _request(url)


def _token(base: str) -> Dict[str, str]:
    if base in _token_cache:
        return _token_cache[base]
    body = _request(f"{base}/search-token", {"Accept": "application/json"})
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise ScraperError(f"Invalid search token response from {base}") from exc
    token = str(data.get("token") or "")
    if not token:
        raise ScraperError(f"Search token response from {base} has no token")
    _token_cache[base] = {
        "token": token,
        "sid": str(data.get("sid") or ""),
    }
    return _token_cache[base]


def search_json(query: str) -> Dict[str, Any]:
    """Run the site's video search and return the decoded JSON payload."""
    quoted = urllib.parse.quote_plus(query)
    last_error: Optional[Exception] = None
    for base in SEARCH_BASES:
        try:
            token = _token(base)
            headers = {
                "Accept": "application/json",
                "x-st": token["token"],
            }
            if token["sid"]:
                headers["x-sid"] = token["sid"]
            body = _request(
                f"{base}/search/f/all?q={quoted}&dateRange=anytime",
                headers,
            )
            data = json.loads(body)
            if isinstance(data, dict):
                return data
        except (ScraperError, ValueError) as exc:
            last_error = exc
            continue
    raise ScraperError(f"Search failed for {query!r}: {last_error}")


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
        rf'content="([^"]*)"',
        rf'<meta[^>]+property=["\']{re.escape(prop)}["\'][^>]+'
        rf"content='([^']*)'",
        rf'<meta[^>]+content="([^"]*)"[^>]+'
        rf'property=["\']{re.escape(prop)}["\']',
        rf"<meta[^>]+content='([^']*)'[^>]+"
        rf'property=["\']{re.escape(prop)}["\']',
        rf'<meta[^>]+name=["\']{re.escape(prop)}["\'][^>]+'
        rf'content="([^"]*)"',
    )
    for pattern in patterns:
        value = _match(html_text, pattern, re.I | re.S)
        if value is not None:
            return html.unescape(value).strip()
    return None


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _cdn_image(value: Any, base: str = BASE + "/") -> Optional[str]:
    """Resolve a celebrity thumbnail, which is served from the CDN host."""
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("/"):
        return CDN_BASE + text
    return _absolute_url(text, base)


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso and not iso.group(1).startswith("0000"):
        return iso.group(1)
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _relative_date(value: Any, now: Optional[_dt.date] = None) -> Optional[str]:
    """Convert "5 days ago", "Today", "Yesterday" and absolute dates."""
    text = _clean_text(value)
    if not text:
        return None
    today = now or _dt.datetime.now(_dt.timezone.utc).date()
    lowered = text.casefold()

    if lowered in ("today", "just now"):
        return today.isoformat()
    if lowered == "yesterday":
        return (today - _dt.timedelta(days=1)).isoformat()

    match = re.search(
        r"(\d+)\s*(minute|hour|day|week|month|year)s?\s+ago", lowered)
    if match:
        amount = int(match.group(1))
        unit = match.group(2)
        days = {
            "minute": 0,
            "hour": 0,
            "day": 1,
            "week": 7,
            "month": 30,
            "year": 365,
        }[unit] * amount
        return (today - _dt.timedelta(days=days)).isoformat()

    return _parse_date(text)


def _duration_from_description(value: Any) -> Optional[int]:
    """Parse "(1 minute and 9 seconds)" style durations."""
    text = str(value or "")
    match = re.search(r"\(([^)]*(?:hour|minute|second)[^)]*)\)", text, re.I)
    if not match:
        return None
    total = 0
    for amount, unit in re.findall(
            r"(\d+)\s*(hour|minute|second)s?", match.group(1), re.I):
        total += int(amount) * {"hour": 3600, "minute": 60, "second": 1}[
            unit.lower()]
    return total or None


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if SCENE_ID_RE.match(text):
        return text.lower()
    for pattern in (SCENE_PATH_RE, EMBED_PATH_RE):
        match = pattern.search(text)
        if match:
            return match.group("id").lower()
    return None


def scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    video_id = video_id_from(text)
    if not video_id:
        raise ScraperError(f"Could not find an aznude scene id in {value!r}")
    if text.startswith("http"):
        return text
    return f"{BASE}/embed/{video_id}-hd.html"


def _scene_cast(html_text: str) -> List[Dict[str, Any]]:
    performers = []
    seen = set()
    title_block = _match(
        html_text,
        r'<h1[^>]+class=["\'][^"\']*single-video-title[^"\']*["\'][^>]*>'
        r'(.*?)</h1>', re.S | re.I)
    if not title_block:
        title_block = _match(
            html_text,
            r'<div[^>]+class=["\'][^"\']*single-video-title-wrapper[^"\']*'
            r'["\'][^>]*>(.*?)</div>', re.S | re.I)
    if not title_block:
        return performers
    for match in re.finditer(
            r'<a[^>]+href=["\'](/view/celeb/[^"\']+)["\'][^>]*>'
            r'(.*?)</a>', title_block, re.S | re.I):
        name = _clean_text(match.group(2))
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        performers.append({
            "name": name,
            "url": _absolute_url(match.group(1)),
        })
    return performers


def _movie_title(html_text: str) -> Optional[str]:
    match = re.search(
        r'<a[^>]+href=["\'](/view/movie/[^"\']+)["\'][^>]*>(.*?)</a>',
        html_text, re.S | re.I)
    return _clean_text(match.group(2)) if match else None


def _scene_tags(html_text: str, performers: List[Dict[str, Any]],
                movie: Optional[str]) -> List[Dict[str, str]]:
    source = _match(
        html_text,
        r'<div[^>]+id=["\']data-keywords["\'][^>]+data=["\']([^"\']*)["\']',
        re.I)
    if not source:
        source = _og(html_text, "keywords")
    if not source:
        return []

    blocked = {tag.casefold() for tag in GENERIC_TAGS}
    blocked.update(p["name"].casefold() for p in performers)
    if movie:
        blocked.add(movie.casefold())

    tags = []
    seen = set()
    for item in re.split(r"[,;]", html.unescape(source)):
        name = " ".join(item.split()).strip(" .")
        key = name.casefold()
        if not name or key in blocked or key in seen:
            continue
        seen.add(key)
        tags.append({"name": name})
    return tags


def parse_scene(
        html_text: str, url: str,
        now: Optional[_dt.date] = None) -> Dict[str, Any]:
    """Convert an Aznude scene page into a Stash scene fragment."""
    title = _clean_text(_og(html_text, "og:title"))
    title = re.sub(r"\s*[-\u2013|]\s*AZNude(?:\.com)?\s*$", "", title,
                   flags=re.I).strip()
    if not title:
        title = _clean_text(_match(html_text, r"<title>(.*?)</title>"))
        title = re.sub(r"\s*[-\u2013|]\s*AZNude(?:\.com)?\s*$", "", title,
                       flags=re.I).strip()
    if not title:
        raise ScraperError("Video has no title")

    details = _clean_text(_og(html_text, "og:description"))
    image = _absolute_url(_og(html_text, "og:image"), url)
    canonical = _match(
        html_text,
        r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
        re.I)
    canonical = _absolute_url(canonical, url) or url

    duration = _duration_from_description(details)

    date = None
    upload_block = _match(
        html_text,
        r'<div[^>]+class=["\'][^"\']*single-video-views-upload[^"\']*["\']'
        r'[^>]*>(.*?)</div>', re.S | re.I)
    if upload_block:
        spans = re.findall(r"<span[^>]*>(.*?)</span>", upload_block, re.S | re.I)
        labels = [_clean_text(span) for span in spans]
        labels = [label for label in labels if label]
        if labels:
            date = _relative_date(labels[-1], now=now)

    performers = _scene_cast(html_text)
    movie = _movie_title(html_text)
    tags = _scene_tags(html_text, performers, movie)

    fragment = {
        "title": title,
        "details": details,
        "url": canonical,
        "date": date,
        "image": image,
        "duration": duration,
        "performers": performers,
        "tags": tags,
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    page = http_text(url)
    if "/embed/" in url:
        canonical = _absolute_url(_match(
            page,
            r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
            re.I))
        if canonical and canonical != url:
            page = http_text(canonical)
            url = canonical
    return parse_scene(page, url)


def _json_list(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def parse_search_results(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Convert the site's JSON search payload into scene fragments."""
    videos = data.get("data", {}).get("videos", []) if isinstance(data, dict) else []
    scenes = []
    for video in videos:
        if not isinstance(video, dict):
            continue
        title = _clean_text(video.get("text"))
        href = video.get("url")
        if not title or not href:
            continue
        url = _absolute_url(href)

        image = None
        player = video.get("player_json")
        if player:
            try:
                image = json.loads(player).get("i")
            except (TypeError, ValueError):
                image = None
        if not image:
            image = _absolute_url(video.get("thumb"))

        duration = None
        try:
            duration = int(float(video.get("duration")))
        except (TypeError, ValueError):
            duration = None

        performers = [
            {"name": name}
            for name in _json_list(video.get("celeb_names"))
            if name and str(name).casefold() != "unknown"
        ]
        tags = [
            {"name": str(name)}
            for name in _json_list(video.get("specific_tags"))
            if name
        ]

        fragment = {
            "title": title,
            "url": url,
            "image": image,
            "date": _parse_date(video.get("date_added")),
            "duration": duration,
            "performers": performers,
            "tags": tags,
        }
        scenes.append(_without_empty(fragment))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    scenes = parse_search_results(search_json(title))
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    text = html.unescape((value or "").strip())
    text = EXTENSION_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    text = EDGE_SEPARATORS_RE.sub("", text)
    return text.strip()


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
    cleaned = clean_title(title) or title
    if not cleaned:
        return None
    results = search_scenes(cleaned, limit=limit)
    best = pick_best_scene(results, cleaned)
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
# Performers / celebrities
# ---------------------------------------------------------------------------


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    path = urllib.parse.urlsplit(text).path or text
    if not PERFORMER_PATH_RE.search(path):
        raise ScraperError(f"Not an aznude celebrity URL: {value!r}")
    if text.startswith("http"):
        return text
    return urllib.parse.urljoin(BASE + "/", text)


def _split_aliases(value: Any) -> List[str]:
    if isinstance(value, list):
        items = [str(item) for item in value]
    else:
        text = _clean_text(value)
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, list):
            items = [str(item) for item in parsed]
        else:
            items = re.split(r"[,;|]", text)
    aliases = []
    seen = set()
    for item in items:
        alias = _clean_text(item).strip(" .")
        key = alias.casefold()
        if alias and key not in seen:
            seen.add(key)
            aliases.append(alias)
    return aliases


def _trim_suffix(value: Any, suffix: str) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.match(rf"^(.*?)\s+{re.escape(suffix)}$", text, re.I)
    text = match.group(1) if match else text
    return text or None


def parse_performer_entry(celeb: Dict[str, Any]) -> Dict[str, Any]:
    """Convert one JSON search ``celebs`` item into a Stash performer."""
    if not isinstance(celeb, dict):
        return {}
    name = _clean_text(celeb.get("text"))
    if not name:
        return {}

    country = _clean_text(celeb.get("birthplace")).upper()
    if country in ("", "ZZ") or len(country) != 2:
        country = None

    fragment = {
        "name": name,
        "url": _absolute_url(celeb.get("url")),
        "image": _cdn_image(celeb.get("thumb")),
        "birthdate": _parse_date(celeb.get("birthdate")),
        "country": country,
        "ethnicity": _clean_text(celeb.get("ethnicity_text")) or None,
        "hair_color": _trim_suffix(celeb.get("hair_text"), "hair"),
        "aliases": _split_aliases(celeb.get("aka") or celeb.get("realname")),
    }
    return _without_empty(fragment)


def parse_performer_results(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    celebs = data.get("data", {}).get("celebs", []) if isinstance(data, dict) else []
    performers = []
    for celeb in celebs:
        entry = parse_performer_entry(celeb)
        if entry:
            performers.append(entry)
    return performers


def parse_performer_page(html_text: str, url: str) -> Dict[str, Any]:
    """Convert an Aznude celebrity page into a Stash performer fragment."""
    name = _clean_text(_match(
        html_text,
        r'<h1[^>]+class=["\'][^"\']*single-page-banner__title[^"\']*["\']'
        r'[^>]*>(.*?)</h1>'))
    if not name:
        name = _clean_text(_og(html_text, "og:title"))
        name = re.sub(r"\s*(?:Nude)?\s*[-\u2013|]\s*AZNude(?:\.com)?\s*$",
                      "", name, flags=re.I).strip()
        name = re.sub(r"\s+Nude$", "", name, flags=re.I).strip()
    if not name:
        raise ScraperError("Celebrity page has no name")

    image = _match(
        html_text,
        r'<div[^>]+class=["\'][^"\']*single-page-banner__container[^"\']*'
        r'["\'][^>]+background-image:\s*url\(\s*["\']?([^"\')]+)', re.I)
    if not image:
        image = _match(
            html_text,
            r'<img[^>]+class=["\'][^"\']*single-page-banner__image[^"\']*'
            r'["\'][^>]+src=["\']([^"\']+)', re.I)
    if not image:
        image = _og(html_text, "og:image")

    canonical = _match(
        html_text,
        r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
        re.I)
    canonical = _absolute_url(canonical, url) or url

    return _without_empty({
        "name": name,
        "url": canonical,
        "image": _cdn_image(image, url),
    })


def normalize_name(value: str) -> str:
    return " ".join(TITLE_NOISE_RE.sub(" ", (value or "").casefold()).split())


def search_performers(name: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search Aznude's celebrity index by name."""
    query = _clean_text(name)
    if not query:
        return []
    wanted = normalize_name(query)
    if not wanted:
        return []

    ranked = []
    for entry in parse_performer_results(search_json(query)):
        normalized = normalize_name(entry.get("name", ""))
        if normalized == wanted:
            rank = 0
        elif normalized.startswith(wanted):
            rank = 1
        elif wanted in normalized:
            rank = 2
        else:
            continue
        ranked.append((rank, normalized, entry))
    ranked.sort(key=lambda item: (item[0], item[1]))
    performers = [entry for _, _, entry in ranked]
    return performers[:limit] if limit else performers


def pick_best_performer(
        performers: Iterable[Dict[str, Any]], name: str) -> Optional[Dict[str, Any]]:
    candidates = [item for item in performers if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = normalize_name(name)
    for performer in candidates:
        if normalize_name(str(performer.get("name") or "")) == wanted:
            return performer
    return candidates[0]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    return pick_best_performer(search_performers(name), name)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    fragment = parse_performer_page(http_text(url), url)

    # Celebrity pages omit birthday/country/aliases; the search payload has
    # them, so enrich by name when the JSON endpoint is reachable.
    try:
        entry = pick_best_performer(
            search_performers(fragment["name"]), fragment["name"])
    except ScraperError:
        entry = None
    if entry:
        enriched = dict(entry)
        enriched.update(fragment)
        return _without_empty(enriched)
    return fragment


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and "aznude.com" in str(url) and video_id_from(url):
        return fetch_scene(url)

    title = payload.get("title") or ""
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))

    title = clean_title(str(title)) or str(title)
    fragment = scene_for_title(title)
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
        return search_performers(str(payload.get("name") or ""), limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if url and PERFORMER_PATH_RE.search(
                urllib.parse.urlsplit(str(url)).path or str(url)):
            return fetch_performer(url)
        return performer_for_name(str(payload.get("name") or "")) or {}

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
            "duration": scene.get("duration"),
            "image": scene.get("image"),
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
        description="Scrape aznude.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (default: AZNUDE_PROXY, HTTPS_PROXY, HTTP_PROXY, "
             "ALL_PROXY)")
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

    performer = sub.add_parser(
        "performer", help="Print a performer fragment for a URL")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser(
        "performers", help="Search performers by name")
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

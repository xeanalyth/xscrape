#!/usr/bin/env python3
"""Scrape scene metadata from eporner.com.

Eporner's watch pages are behind an age-verification gate for plain HTTP
clients, so this scraper uses the public Eporner API v2 instead:

* ``/api/v2/video/search/`` searches by title.
* ``/api/v2/video/id/`` returns metadata for one video id.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``EPORNER_PROXY`` (or ``--proxy``) overrides, then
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
import time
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
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://www.eporner.com"
API_SEARCH = f"{BASE}/api/v2/video/search/"
API_VIDEO = f"{BASE}/api/v2/video/id/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "EPORNER_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
RETRY_STATUSES = (429, 503)
RETRY_BACKOFF_SECONDS = 2.0

VIDEO_PATH_RE = re.compile(
    r"/(?:video-|embed/|porno-video/|hd-porn/)(?P<id>[A-Za-z0-9]+)",
    re.I)
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9]{5,}$")
FILENAME_ID_RE = re.compile(
    r"(?:video-|embed/|\[)([A-Za-z0-9]{5,})(?:\]|[/_.\s-]|$)", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:eporner\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


def _normalize_proxy(value: Any) -> str:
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


def _headers(accept: str = "application/json") -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }


def _curl_json(url: str, proxy: str) -> Any:
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: application/json",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "EPORNER_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int((status_text or "").strip())
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}") from exc


def _urllib_json(url: str, proxy: Optional[str]) -> Any:
    request = urllib.request.Request(url, headers=_headers())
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
            "Set EPORNER_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
        ) from exc

    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ScraperError(f"Invalid JSON from {url}") from exc


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _with_rate_limit_retry(url: str, request):
    """Retry a 429/503 once, then surface a clear rate-limit error."""
    for attempt in range(2):
        try:
            return request()
        except ScraperError as exc:
            if exc.status not in RETRY_STATUSES:
                raise
            if attempt == 0:
                time.sleep(RETRY_BACKOFF_SECONDS)
                continue
            raise ScraperError(
                f"Eporner rate limited (HTTP {exc.status}) for {url}; "
                "try again later",
                status=exc.status,
            ) from exc
    raise ScraperError(f"Request failed for {url}")


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    """GET *url* and decode JSON, using the configured proxy when present."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    def request_once():
        if proxy:
            if shutil.which("curl"):
                return _curl_json(url, proxy)
            if proxy.lower().startswith("socks"):
                raise ScraperError(
                    "curl is required for SOCKS proxies; install curl or unset "
                    "the proxy environment variables"
                )
            return _urllib_json(url, proxy)
        return _urllib_json(url, None)

    return _with_rate_limit_retry(url, request_once)


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "EPORNER_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = proc.stdout.rpartition(b"\n__HTTP_STATUS__")
    try:
        status = int((status_text or b"").strip())
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(
        url, headers=_headers("text/html,application/xhtml+xml"))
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
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set EPORNER_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
        ) from exc
    return body.decode(charset, "replace")


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* as text, using the configured proxy when present."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    def request_once():
        if proxy:
            if shutil.which("curl"):
                return _curl_text(url, proxy)
            if proxy.lower().startswith("socks"):
                raise ScraperError(
                    "curl is required for SOCKS proxies; install curl or unset "
                    "the proxy environment variables"
                )
            return _urllib_text(url, proxy)
        return _urllib_text(url, None)

    return _with_rate_limit_retry(url, request_once)


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> str:
    """Accept a video id or an eporner.com video/embed URL."""
    text = html.unescape(str(value or "")).strip()
    if not text:
        raise ScraperError("Video id or URL is empty")
    if VIDEO_ID_RE.fullmatch(text):
        return text

    match = VIDEO_PATH_RE.search(text)
    if match:
        return match.group("id")

    match = FILENAME_ID_RE.search(text)
    if match:
        return match.group(1)

    raise ScraperError(f"Could not find an Eporner video id in {value!r}")


_LI_LINK_RE = re.compile(
    r'<li\b[^>]*class=["\']([^"\']*)["\'][^>]*>\s*'
    r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
    re.S | re.I,
)
_JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    return " ".join(text.split())


def _absolute(value: Any, base: str) -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    return urllib.parse.urljoin(base, text)


def _json_ld_video(markup: str) -> Dict[str, Any]:
    for match in _JSON_LD_RE.finditer(markup):
        try:
            data = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        candidates = data if isinstance(data, list) else [data]
        for item in candidates:
            if (
                isinstance(item, dict)
                and str(item.get("@type") or "").casefold() == "videoobject"
            ):
                return item
    return {}


def parse_page_metadata(markup: str, page_url: str) -> Dict[str, Any]:
    """Read the extra fields the API omits from a normal watch page."""
    if not markup or "Age verification" in markup or "agegate-page" in markup:
        return {}

    page: Dict[str, Any] = {}
    ld = _json_ld_video(markup)
    description = _clean_text(ld.get("description"))
    if description:
        page["details"] = description
    if ld.get("image"):
        page["image"] = _absolute(ld.get("image"), page_url)
    added = str(ld.get("uploadDate") or "")
    if added:
        match = re.match(r"(\d{4}-\d{2}-\d{2})", added)
        if match:
            page["date"] = match.group(1)

    studio = None
    performers = []
    tags = []
    for match in _LI_LINK_RE.finditer(markup):
        classes = {item.casefold() for item in match.group(1).split()}
        href = _absolute(match.group(2), page_url)
        name = _clean_text(match.group(3))
        if not name:
            continue
        if "vit-channel" in classes:
            studio = {"name": name}
            if href:
                studio["url"] = href
        elif "vit-pornstar" in classes:
            performers.append({"name": name})
        elif "vit-category" in classes or "vit-tag" in classes:
            tags.append(name)

    if studio:
        page["studio"] = studio
    if performers:
        page["performers"] = performers
    if tags:
        page["tags"] = tags
    return _without_empty(page)


PERFORMER_PATH_RE = re.compile(r"/pornstar/([^/?#]+)", re.I)
COUNTRY_MAP = {
    "united states": "US",
    "usa": "US",
    "united kingdom": "GB",
    "england": "GB",
    "canada": "CA",
    "australia": "AU",
    "germany": "DE",
    "france": "FR",
    "spain": "ES",
    "italy": "IT",
    "netherlands": "NL",
    "ireland": "IE",
    "czech republic": "CZ",
    "czechia": "CZ",
}


def _country_code(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    key = text.casefold()
    return COUNTRY_MAP.get(key, text.upper() if len(key) == 2 else text)


def parse_performer_page(markup: str, url: str) -> Dict[str, Any]:
    name = ""
    match = re.search(r"<h1\b[^>]*>(.*?)</h1>", markup or "", re.S | re.I)
    if match:
        name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(1)))
    if not name:
        title = re.search(r"<title\b[^>]*>(.*?)</title>", markup or "",
                          re.S | re.I)
        name = _clean_text(title.group(1)) if title else ""
        name = re.sub(r"(?i)\s*(?:Porn Star Videos|Porn Videos).*$", "",
                      name).strip()
    if not name:
        raise ScraperError(f"Could not find performer name for {url}")

    image = ""
    match = re.search(
        r'<div\b[^>]*class="[^"]*psImgOuter[^"]*"[^>]*>.*?'
        r'<img\b[^>]*src="([^"]+)"', markup or "", re.S | re.I)
    if match:
        image = _absolute(html.unescape(match.group(1)), BASE)

    fields: Dict[str, str] = {}
    for label, value in re.findall(
            r"<li><span>([^<:]+):</span>\s*<div\b[^>]*class=\"cllnumber\"[^>]*>"
            r"(.*?)</div></li>", markup or "", re.S | re.I):
        fields[_clean_text(label).casefold()] = _clean_text(
            re.sub(r"<[^>]+>", " ", value))

    bio = ""
    match = re.search(
        r"<h3>\s*Biography:\s*</h3>\s*<div\b[^>]*>\s*<p>(.*?)</p>",
        markup or "", re.S | re.I)
    if match:
        bio = _clean_text(re.sub(r"<[^>]+>", " ", match.group(1)))

    performer: Dict[str, Any] = {
        "name": name,
        "urls": [url],
        "image": image or None,
        "details": bio or None,
        "gender": fields.get("gender"),
        "country": _country_code(fields.get("country")),
        "ethnicity": fields.get("ethnicity"),
        "eye_color": fields.get("eye"),
        "hair_color": fields.get("hair"),
        "height": fields.get("height"),
        "weight": fields.get("weight"),
        "measurements": fields.get("measurements"),
    }
    return _without_empty(performer)


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if PERFORMER_PATH_RE.search(urllib.parse.urlsplit(text).path or text):
        url = (text if text.startswith("http")
               else urllib.parse.urljoin(BASE, text))
    else:
        slug = text.rstrip("/").rsplit("/", 1)[-1]
        if not slug:
            raise ScraperError(f"Not an Eporner performer URL: {value!r}")
        url = f"{BASE}/pornstar/{slug}/"
    return parse_performer_page(http_text(url), url)


def _clean_performer_label(label: str) -> str:
    text = _clean_text(re.sub(r"<[^>]+>", " ", label))
    match = re.search(r"Best match\s+(.*?)\s+Videos:", text, re.I)
    if match:
        return match.group(1).strip()
    text = re.sub(r"(?i)^pornstar\s*[·:]\s*", "", text)
    text = re.split(r"(?i)\s+(?:Videos|Photos|Rank|View profile)\b", text)[0]
    return text.strip(" ·›")


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean_text(name)
    if not query:
        return []
    markup = http_text(f"{BASE}/search/{urllib.parse.quote(query, safe='')}/")
    results = []
    seen = set()
    tokens = [token.casefold() for token in re.findall(r"[A-Za-z0-9]+", query)]
    for href, label in re.findall(
            r'href="(/pornstar/[^"]+)"[^>]*>(.*?)</a>', markup, re.S | re.I):
        url = urllib.parse.urljoin(BASE, href)
        if url in seen:
            continue
        performer_name = _clean_performer_label(label)
        if not performer_name:
            continue
        key = performer_name.casefold()
        if tokens and not all(token in key for token in tokens):
            continue
        seen.add(url)
        results.append({"name": performer_name, "urls": [url]})
    results.sort(key=lambda item: (
        item["name"].casefold() != query.casefold(),
        len(item["name"]),
    ))
    return results[:limit]


def _page_metadata(video: Dict[str, Any]) -> Dict[str, Any]:
    url = str(video.get("url") or "").strip()
    if not url:
        return {}
    try:
        return parse_page_metadata(http_text(url), url)
    except ScraperError:
        return {}


def fetch_video(value: Any, enrich: bool = True) -> Dict[str, Any]:
    """Fetch the API record for a video id or URL."""
    video_id = video_id_from(value)
    query = urllib.parse.urlencode({"id": video_id, "format": "json"})
    data = http_json(f"{API_VIDEO}?{query}")
    video: Any = None
    if isinstance(data, dict):
        video = data.get("video", data)
    elif isinstance(data, list) and data:
        video = data[0]
    if not isinstance(video, dict) or not video.get("id"):
        raise ScraperError(f"No video found for id {video_id!r}")

    if enrich:
        page = _page_metadata(video)
        if page:
            video = dict(video)
            video["_page"] = page
    return video


def search_videos(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search Eporner's API by title."""
    if not title or not title.strip():
        return []
    params = {
        "query": title.strip(),
        "per_page": max(1, int(limit)),
        "page": 1,
        "thumbsize": "big",
        "order": "latest",
        "gay": 0,
        "lq": 1,
        "format": "json",
    }
    data = http_json(f"{API_SEARCH}?{urllib.parse.urlencode(params)}")
    videos = data.get("videos") if isinstance(data, dict) else None
    return [v for v in videos if isinstance(v, dict)] if isinstance(videos, list) else []


# ---------------------------------------------------------------------------
# Fragment conversion (Stash script-scraper shape)
# ---------------------------------------------------------------------------


def _date(value: Any) -> Optional[str]:
    if not value or not isinstance(value, str):
        return None
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", value.strip())
    return match.group(1) if match else None


def _duration(video: Dict[str, Any]) -> Optional[int]:
    try:
        seconds = int(video.get("length_sec"))
    except (TypeError, ValueError):
        seconds = 0
    if seconds > 0:
        return seconds
    text = str(video.get("length_min") or "").strip()
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    return None


def _image(video: Dict[str, Any]) -> Optional[str]:
    thumb = video.get("default_thumb")
    if isinstance(thumb, dict) and thumb.get("src"):
        return str(thumb["src"])
    thumbs = video.get("thumbs")
    if isinstance(thumbs, list):
        for item in thumbs:
            if isinstance(item, dict) and item.get("src"):
                return str(item["src"])
    return None


def _tags(video: Dict[str, Any]) -> List[Dict[str, str]]:
    title_key = normalize_title(str(video.get("title") or ""))
    names = [part.strip() for part in str(video.get("keywords") or "").split(",")]
    page = video.get("_page")
    if isinstance(page, dict):
        names.extend(str(name) for name in page.get("tags") or [])

    seen = set()
    result = []
    for name in names:
        key = normalize_title(name)
        if not name or key == title_key or key in seen:
            continue
        seen.add(key)
        result.append({"name": name})
    return result


def scene_fragment(video: Dict[str, Any]) -> Dict[str, Any]:
    """Convert an Eporner API video object into a Stash scene fragment."""
    title = str(video.get("title") or "").strip()
    if not title:
        raise ScraperError("Video has no title")
    video_id = str(video.get("id") or "").strip()
    page = video.get("_page") if isinstance(video.get("_page"), dict) else {}
    fragment: Dict[str, Any] = {
        "title": title,
        "code": video_id or None,
        "url": str(video.get("url") or "").strip() or (
            f"{BASE}/video-{video_id}/" if video_id else None),
        "date": _date(video.get("added")) or page.get("date"),
        "image": _image(video) or page.get("image"),
        "details": page.get("details"),
        "duration": _duration(video),
        "studio": page.get("studio"),
        "performers": page.get("performers") or [],
        "tags": _tags(video),
    }
    return _without_empty(fragment)


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# Title matching
# ---------------------------------------------------------------------------


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", value or "")
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)\b)+\s*$",
        "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = " ".join(text.split())
    text = EDGE_SEPARATORS_RE.sub("", text)
    return text.strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best(videos: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    """Pick the closest title match, or ``None`` below the confidence floor."""
    return _pick_best_title(
        videos, title, normalise=normalize_title, keys=("title",))


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    """Search by title (or an embedded video id) and return the best fragment."""
    raw = (title or "").strip()
    if not raw:
        return None

    id_match = FILENAME_ID_RE.search(raw)
    if id_match:
        try:
            return scene_fragment(fetch_video(id_match.group(1)))
        except ScraperError:
            pass

    cleaned = clean_title(EXTENSION_RE.sub("", raw))
    if not cleaned:
        return None
    best = pick_best(search_videos(cleaned, limit=limit), cleaned)
    if not best:
        return None
    try:
        best = fetch_video(str(best.get("id") or ""))
    except ScraperError:
        pass
    return scene_fragment(best)


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return scene_fragment(fetch_video(payload.get("url", "")))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        name = clean_title(name) or name
        return [scene_fragment(video) for video in search_videos(name, limit=20)]

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        if url:
            try:
                return scene_fragment(fetch_video(url))
            except ScraperError:
                pass

        code = str(payload.get("code") or "").strip()
        if code:
            try:
                return scene_fragment(fetch_video(code))
            except ScraperError:
                pass

        title = payload.get("title") or payload.get("name") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = os.path.basename(str(files[0].get("path") or ""))
        fragment = scene_for_title(str(title))
        return fragment or {}

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""))

    if action == "performerByFragment":
        url = str(payload.get("url") or "").strip()
        if url and PERFORMER_PATH_RE.search(url):
            return fetch_performer(url)
        name = str(payload.get("name") or "").strip()
        if name:
            results = search_performers(name, limit=1)
            if results:
                return fetch_performer(results[0]["urls"][0])
        return {}

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(scene_fragment(fetch_video(args.target)), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_videos(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best(results, query)
    rows = []
    for video in results:
        rows.append({
            "id": video.get("id"),
            "title": video.get("title"),
            "url": video.get("url"),
            "date": _date(video.get("added")),
            "duration": _duration(video),
            "best_match": video is best,
        })
    print(json.dumps(rows, indent=2, ensure_ascii=False))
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
                fragment = scene_fragment(fetch_video(target))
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
        description="Scrape eporner.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: EPORNER_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

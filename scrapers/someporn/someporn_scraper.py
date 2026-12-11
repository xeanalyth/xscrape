#!/usr/bin/env python3
"""Scrape scene and performer metadata from some.porn.

Some.Porn is server-rendered and exposes a schema.org ``VideoObject`` JSON-LD
block on every watch page: title, description, thumbnail, upload date,
duration, creator and the embed URL.  The cast and categories are regular
links in the page.  Model pages have a ``Person`` JSON-LD block and a single
avatar image.  Site search is plain HTML and the search box has a JSON
autocomplete endpoint that returns matching models.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``), which reads one JSON
  fragment from stdin and writes one JSON fragment (or array of fragments) to
  stdout.

Only the Python standard library is required.  Proxy handling mirrors the
other scrapers in this repository: ``SOME_PORN_PROXY`` first, then the usual
``HTTPS_PROXY`` / ``HTTP_PROXY`` / ``ALL_PROXY`` variables (upper or lower
case).  SOCKS proxies use ``curl`` when it is available.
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

BASE = "https://some.porn"
THUMBS_BASE = "https://thumbs.some.porn/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "SOME_PORN_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(
    r"/(?:(?:gay|shemale)/)?(?:video|embed)/(\d+)(?:/([^/?#]+))?",
    re.IGNORECASE,
)
PERFORMER_PATH_RE = re.compile(
    r"/(?:(?:gay|shemale)/)?pornmodels/([^/?#]+)",
    re.IGNORECASE,
)
VIDEO_ID_RE = re.compile(r"^\d+$")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"^\s*(?:some\s*[.\-]?\s*porn(?:\.com)?)\s*[-\u2013|]\s*"
    r"|\s*[-\u2013|]\s*(?:some\s*[.\-]?\s*porn(?:\.com)?)\s*$",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:/]+|[\s\-–—_|:/]+$")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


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


def _headers(url: str) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": url if url.startswith(BASE) else f"{BASE}/",
    }


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl",
        "-fsSL",
        "--compressed",
        "--max-time",
        str(TIMEOUT),
        "--proxy",
        proxy,
        "-A",
        USER_AGENT,
        "-H",
        "Accept: text/html,application/xhtml+xml,application/json;q=0.9",
        "-H",
        "Accept-Language: en-US,en;q=0.9",
        "-H",
        f"Referer: {BASE}/",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset SOME_PORN_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set SOME_PORN_PROXY or HTTPS_PROXY if the site is blocked."
        ) from exc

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
    """GET *url* and return the decoded body, using the configured proxy."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables"
            )
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(html.unescape(text).split())


def _clean_block(value: Any) -> str:
    text = re.sub(
        r"(?i)<br\s*/?>|</(?:p|li|h[1-6]|div)\s*>", "\n", str(value or "")
    )
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line)


def _match(markup: str, pattern: str, flags: int = re.S) -> Optional[str]:
    match = re.search(pattern, markup, flags)
    return match.group(1) if match else None


def _tag_attr(tag: str, name: str) -> Optional[str]:
    """Read one HTML attribute, respecting the attribute's own quote style."""
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.I | re.S
    )
    return html.unescape(match.group(2)).strip() if match else None


def _meta(markup: str, prop: str) -> Optional[str]:
    for match in re.finditer(r"<meta\b[^>]*>", markup, re.I):
        tag = match.group(0)
        if prop not in (_tag_attr(tag, "property"), _tag_attr(tag, "name")):
            continue
        content = _tag_attr(tag, "content")
        if content:
            return content
    return None


def _canonical(markup: str) -> Optional[str]:
    for match in re.finditer(r"<link\b[^>]*>", markup, re.I):
        tag = match.group(0)
        if re.search(r'rel=["\']canonical["\']', tag, re.I):
            href = _tag_attr(tag, "href")
            if href:
                return href
    return None


def _json_ld_items(markup: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for match in re.finditer(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>'
        r"(.*?)</script>",
        markup,
        re.S | re.I,
    ):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        candidates = data if isinstance(data, list) else [data]
        items.extend(item for item in candidates if isinstance(item, dict))
    return items


def _typed_items(markup: str, wanted: str) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    for item in _json_ld_items(markup):
        if item.get("@type") == wanted:
            found.append(item)
        main = item.get("mainEntity")
        if isinstance(main, dict) and main.get("@type") == wanted:
            found.append(main)
    return found


def _absolute_url(
        value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _srcset_url(value: Any) -> Optional[str]:
    """Return the largest candidate URL from a ``srcset`` attribute."""
    best_url = None
    best_score = -1.0
    for candidate in str(value or "").split(","):
        parts = candidate.strip().split()
        if not parts:
            continue
        url = parts[0]
        if url.startswith("data:"):
            continue
        score = 1.0
        for descriptor in parts[1:]:
            if descriptor.endswith("w") and descriptor[:-1].isdigit():
                score = float(descriptor[:-1])
            elif descriptor.endswith("x"):
                try:
                    score = float(descriptor[:-1]) * 1000
                except ValueError:
                    continue
        if score > best_score:
            best_url, best_score = url, score
    return best_url


def _img_url(tag: str, base: str = BASE + "/") -> Optional[str]:
    """Read an image URL from an ``<img>`` tag, including lazy/source attrs."""
    for attr in ("src", "data-src", "data-original", "data-lazy-src"):
        value = _tag_attr(tag, attr)
        if value and not value.startswith("data:"):
            return _absolute_url(value, base)
    return _absolute_url(_srcset_url(_tag_attr(tag, "srcset")), base)


def _first_image(markup: str, base: str = BASE + "/") -> Optional[str]:
    for match in re.finditer(r"<img\b[^>]*>", markup, re.I):
        image = _img_url(match.group(0), base)
        if image:
            return image
    return None


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.upper() == "N/A":
        return None
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso:
        return iso.group(1)
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d %b %Y", "%d %B %Y",
                "%b %d, %Y", "%B %d, %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_iso_duration(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    match = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    if not any((days, hours, minutes, seconds)):
        return None
    return int(
        int(days or 0) * 86400
        + int(hours or 0) * 3600
        + int(minutes or 0) * 60
        + float(seconds or 0)
    )


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    match = re.fullmatch(r"(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?", text)
    if match and any(match.groups()):
        hours, minutes, seconds = (int(part or 0) for part in match.groups())
        return hours * 3600 + minutes * 60 + seconds
    return None


def _anchors(markup: str, href_pattern: str) -> List[Dict[str, str]]:
    entries: List[Dict[str, str]] = []
    for match in re.finditer(r"<a\b[^>]*>.*?</a>", markup, re.S | re.I):
        tag = match.group(0)
        href = _tag_attr(tag, "href")
        if not href or not re.search(href_pattern, href, re.I):
            continue
        entries.append({
            "href": href,
            "text": _clean_text(tag),
            "tag": tag,
        })
    return entries


def _unique_entries(
        entries: Iterable[Dict[str, Any]], key: str = "name"
) -> List[Dict[str, Any]]:
    seen = set()
    unique: List[Dict[str, Any]] = []
    for entry in entries:
        value = str(entry.get(key) or "").casefold()
        if not value or value in seen:
            continue
        seen.add(value)
        unique.append(entry)
    return unique


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


def canonical_url(markup: str, fallback: Optional[str] = None) -> Optional[str]:
    return _absolute_url(
        _meta(markup, "og:url") or _canonical(markup) or fallback,
        fallback or BASE + "/",
    )


def clean_title(value: str) -> str:
    """Strip site/downloader noise from a title."""
    text = html.unescape((value or "").strip())
    text = EXTENSION_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if VIDEO_ID_RE.match(text):
        return text
    match = VIDEO_PATH_RE.search(text)
    return match.group(1) if match else None


def video_url_from(value: Any) -> str:
    """Return the canonical watch URL for a scene id or URL."""
    text = str(value or "").strip()
    if VIDEO_ID_RE.match(text):
        return f"{BASE}/video/{text}"

    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host and not (host == "some.porn" or host.endswith(".some.porn")):
        raise ScraperError(f"Not a some.porn URL: {value!r}")
    match = VIDEO_PATH_RE.search(parsed.path)
    if not match:
        raise ScraperError(f"Could not find a Some.Porn video in {value!r}")
    slug = match.group(2)
    return f"{BASE}/video/{match.group(1)}" + (f"/{slug}" if slug else "")


def _creator(video: Dict[str, Any], markup: str, url: str) -> Optional[Dict[str, str]]:
    creator = video.get("creator")
    if isinstance(creator, list):
        creator = creator[0] if creator else None
    if isinstance(creator, dict):
        name = _clean_text(creator.get("name"))
        if name:
            return {
                "name": name,
                "url": _absolute_url(creator.get("url"), url),
            }

    for entry in _anchors(markup, r"/(?:(?:gay|shemale)/)?channels/"):
        name = entry["text"]
        if name:
            return {
                "name": name,
                "url": _absolute_url(entry["href"], url),
            }
    return None


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    """Convert a Some.Porn watch page into a Stash scene fragment."""
    video = next(iter(_typed_items(markup, "VideoObject")), {})

    title = clean_title(_clean_text(video.get("name") or ""))
    if not title:
        title = clean_title(_meta(markup, "og:title") or "")
    if not title:
        title = clean_title(_match(markup, r"<title>(.*?)</title>") or "")
    if not title:
        title = clean_title(_match(markup, r"<h1\b[^>]*>(.*?)</h1>") or "")
    if not title:
        raise ScraperError("Video has no title")

    description = video.get("description") or _meta(markup, "og:description")
    details = _clean_block(description)

    thumbnails = video.get("thumbnailUrl") or []
    if isinstance(thumbnails, str):
        thumbnails = [thumbnails]
    image = next(
        (_absolute_url(item, url) for item in thumbnails if item), None)
    if not image:
        image = _absolute_url(_meta(markup, "og:image"), url)
    if not image:
        image = _absolute_url(
            _match(markup, r'<img\b[^>]+id=["\']video-blocker-poster["\']'
                          r'[^>]*\bsrc=["\']([^"\']+)["\']'),
            url,
        )
    if not image:
        image = _first_image(markup, url)

    date = _parse_date(video.get("uploadDate"))
    if not date:
        date = _parse_date(_meta(markup, "ya:ovs:upload_date"))

    duration = _parse_iso_duration(video.get("duration"))
    if duration is None:
        duration = _parse_duration(_meta(markup, "video:duration"))
    if duration is None:
        duration = _parse_duration(_match(
            markup,
            r'id=["\']video-page-player-blocker["\'][^>]*'
            r'data-video-length=["\'](\d+)["\']',
        ))

    performers = _unique_entries([
        {
            "name": entry["text"],
            "url": _absolute_url(entry["href"], url),
        }
        for entry in _anchors(
            markup, r"/(?:(?:gay|shemale)/)?pornmodels/")
        if entry["text"]
    ])

    tags = _unique_entries([
        {
            "name": entry["text"],
            "url": _absolute_url(entry["href"], url),
        }
        for entry in _anchors(
            markup, r"/(?:(?:gay|shemale)/)?c/\d+/")
        if entry["text"]
    ])

    fragment = {
        "title": title,
        "details": details,
        "url": canonical_url(markup, url) or url,
        "date": date,
        "image": image,
        "duration": duration,
        "studio": _creator(video, markup, url),
        "performers": performers,
        "tags": tags,
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = video_url_from(value)
    return parse_scene(http_text(url), url)


def parse_scene_list(markup: str) -> List[Dict[str, Any]]:
    """Parse video cards from a search or browse page."""
    scenes: List[Dict[str, Any]] = []
    for match in re.finditer(
            r"<article\b[^>]*\bdata-video-id=[\"']\d+[\"'][^>]*>(.*?)</article>",
            markup,
            re.S | re.I):
        block = match.group(1)
        href = _match(
            block,
            r'<a\b[^>]+href=["\']((?:https?://(?:www\.)?some\.porn)?'
            r'/(?:(?:gay|shemale)/)?video/\d+(?:/[^"\']*)?)["\']',
        )
        if not href:
            continue

        title = _clean_text(_match(
            block, r'<a\b[^>]+\btitle=["\']([^"\']+)["\']'))
        if not title:
            title = _clean_text(_match(
                block, r'<img\b[^>]+\balt=["\']([^"\']+)["\']'))
        title = clean_title(title)
        if not title:
            continue

        image = _first_image(block)
        duration = _parse_duration(_match(
            block, r"<span[^>]*>\s*(\d{1,2}(?::\d{2}){1,2})\s*</span>"
        ))

        scenes.append(_without_empty({
            "title": title,
            "url": video_url_from(href),
            "image": image,
            "duration": duration,
        }))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search Some.Porn by title and return matching scene fragments."""
    if not title or not title.strip():
        return []
    url = f"{BASE}/?search={urllib.parse.quote_plus(title)}"
    scenes = parse_scene_list(http_text(url))
    return scenes[:limit] if limit else scenes


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    """Pick the exact title match, then a prefix match, else the first result."""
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
    """Search by title and fetch the best match's full page."""
    cleaned = clean_title(title) or title
    if not cleaned:
        return None
    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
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
# Performers
# ---------------------------------------------------------------------------


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("/"):
        text = BASE + text

    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host and not (host == "some.porn" or host.endswith(".some.porn")):
        raise ScraperError(f"Not a some.porn URL: {value!r}")
    match = PERFORMER_PATH_RE.search(parsed.path)
    if match:
        path = parsed.path
        if not path.startswith("/"):
            path = "/" + path
        return f"{BASE}{path.rstrip('/')}"

    slug = text.strip("/")
    if slug:
        return f"{BASE}/pornmodels/{slug}"
    raise ScraperError(f"Could not find a Some.Porn performer in {value!r}")


def _performer_image(markup: str, name: str, url: str) -> Optional[str]:
    preferred = None
    fallback = None
    for match in re.finditer(r"<img\b[^>]*>", markup, re.I):
        tag = match.group(0)
        image = _img_url(tag, url)
        if not image:
            continue
        alt = _clean_text(_tag_attr(tag, "alt") or "")
        if "static.some.porn" in image:
            continue
        if "/users/avatars/" in image:
            if alt.casefold() == name.casefold():
                preferred = image
                break
            if fallback is None:
                fallback = image
        elif alt.casefold() == name.casefold() and preferred is None:
            preferred = image
    return preferred or fallback


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    """Convert a Some.Porn model page into a Stash performer fragment."""
    person = next(iter(_typed_items(markup, "Person")), {})
    name = _clean_text(person.get("name"))
    if not name:
        heading = _clean_text(_match(markup, r"<h1\b[^>]*>(.*?)</h1>"))
        heading = re.sub(
            r"(?i)^\s*new\s+|\s+videos\s*$", "", heading).strip()
        name = heading
    if not name:
        name = _clean_text(_meta(markup, "og:title"))
    if not name:
        raise ScraperError("Performer has no name")

    image = _performer_image(markup, name, url)
    fragment = {
        "name": name,
        "url": canonical_url(markup, url) or url,
        "image": image,
    }
    return _without_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    try:
        return parse_performer(http_text(url), url)
    except ScraperError as exc:
        if getattr(exc, "status", None) != 404 and "404" not in str(exc):
            raise

    slug = urllib.parse.urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    name = re.sub(r"[-_]+", " ", slug).strip()
    words = name.split()
    for count in range(len(words), 0, -1):
        candidate = " ".join(words[:count])
        entries = search_performers(candidate)
        best = pick_best_performer(entries, candidate)
        if (best and best.get("url") and best["url"] != url
                and normalize_name(str(best.get("name") or ""))
                == normalize_name(candidate)):
            try:
                return parse_performer(http_text(best["url"]), best["url"])
            except ScraperError:
                continue
    raise ScraperError(f"Performer page not found: {url}", status=404)


def parse_suggestion(payload: str) -> List[Dict[str, Any]]:
    """Parse the model results from /suggestion?term=... JSON."""
    try:
        data = json.loads(payload)
    except (TypeError, ValueError):
        return []
    if not isinstance(data, dict):
        return []

    entries = []
    for item in data.get("models") or []:
        if not isinstance(item, dict):
            continue
        name = _clean_text(item.get("title"))
        url = _absolute_url(item.get("link"))
        if not name or not url:
            continue
        image = _absolute_url(item.get("image"), THUMBS_BASE)
        entries.append(_without_empty({
            "name": name,
            "url": url,
            "image": image,
        }))
    return entries


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search Some.Porn's model autocomplete endpoint."""
    wanted = normalize_title(name)
    if not wanted:
        return []
    url = f"{BASE}/suggestion?term={urllib.parse.quote_plus(name.strip())}"
    entries = parse_suggestion(http_text(url))

    matches = []
    for entry in entries:
        normalized = normalize_title(entry["name"])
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


def normalize_name(value: str) -> str:
    return " ".join(TITLE_NOISE_RE.sub(" ", (value or "").casefold()).split())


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
    best = pick_best_performer(entries, cleaned)
    if best and best.get("url"):
        try:
            return fetch_performer(best["url"])
        except ScraperError as exc:
            if exc.status != 404:
                raise

    slug = re.sub(r"[^a-z0-9]+", "-", cleaned.casefold()).strip("-")
    if slug:
        for prefix in ("/pornmodels/", "/shemale/pornmodels/",
                       "/gay/pornmodels/"):
            try:
                return fetch_performer(f"{BASE}{prefix}{slug}")
            except ScraperError as exc:
                if exc.status != 404:
                    raise
    return None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and video_id_from(url):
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
        return search_performers(str(payload.get("name") or ""), limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if url and PERFORMER_PATH_RE.search(str(url)):
            return fetch_performer(url)
        performer = performer_for_name(str(payload.get("name") or ""))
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

    out = sys.stdout if args.out in (None, "-") else open(
        args.out, "w", encoding="utf-8")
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
        description="Scrape some.porn metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: SOME_PORN_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

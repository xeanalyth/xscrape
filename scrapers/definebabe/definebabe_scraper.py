#!/usr/bin/env python3
"""Scrape scene and performer metadata from definebabe.com.

DefineBabe is server-rendered.  Scene pages expose Open Graph metadata, a
Playerjs block, and an "About" list containing the paysite, models and tags.
Performer pages expose a short profile (avatar, aliases, birth data, height,
weight, measurements and bio).  The site search returns normal HTML cards.

``definebabe.yml`` is the Stash script scraper.  This script supports
``performerByFragment`` and scene duration, and provides offline-testable
parsing.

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

BASE = "https://www.definebabe.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "DEFINEBABE_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(r"/video/([a-z0-9]+)/([^/?#]+)/?", re.IGNORECASE)
MODEL_PATH_RE = re.compile(r"/models/([^/?#]+)/([^/?#]+)/?", re.IGNORECASE)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:definebabe\b\s*(?:[.\-]?\s*(?:com|dot\s+com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:/]+|[\s\-–—_|:/]+$")

COUNTRY_MAP = {
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "united kingdom": "GB",
    "england": "GB",
    "canada": "CA",
    "australia": "AU",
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
}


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


def _curl_text(url: str, proxy: str, headers: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Fetch through curl so SOCKS proxies work without extra Python deps."""
    if not shutil.which("curl"):
        return None
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
    ]
    for key, value in (headers or {}).items():
        cmd.extend(["-H", f"{key}: {value}"])
    cmd.extend(["-w", "\n__HTTP_STATUS__%{http_code}", url])
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: {result.stderr.strip()}"
        )
    body, _, status_text = result.stdout.rpartition("\n__HTTP_STATUS__")
    status = int(status_text or 0)
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return the decoded body."""
    proxy = proxy or _proxy()
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": f"{BASE}/",
        },
    )
    if proxy:
        curl_body = _curl_text(url, proxy, request.headers)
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
            "Set DEFINEBABE_PROXY or HTTPS_PROXY if the site is blocked."
        ) from exc

    return body.decode(charset, "replace")


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    return " ".join(text.split())


def _clean_block(value: Any) -> str:
    text = re.sub(r"(?i)<br\s*/?>|</(?:p|li|h[1-6])\s*>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line)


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


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.upper() == "N/A":
        return None
    iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if iso and not iso.group(1).startswith("0000"):
        return iso.group(1)
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %b %Y", "%d %B %Y"):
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
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    match = re.split(r"[,;]", text)
    if len(match) > 1:
        try:
            return int(float(text.replace(",", ".")))
        except ValueError:
            pass
    return None


def _split_names(value: Any) -> List[str]:
    names = []
    for item in re.split(r"[,\n]", str(value or "")):
        name = " ".join(html.unescape(item).split())
        if name and name not in names:
            names.append(name)
    return names


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if re.fullmatch(r"[a-z0-9]{3,10}", text, re.I):
        return text
    match = VIDEO_PATH_RE.search(text)
    return match.group(1) if match else None


def video_url_from(value: Any) -> str:
    text = str(value or "").strip()
    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host == "definebabe.com" or host.endswith(".definebabe.com"):
        if VIDEO_PATH_RE.search(parsed.path):
            return f"https://www.definebabe.com{parsed.path.rstrip('/')}/"
    elif parsed.scheme or host:
        raise ScraperError(
            f"Not a definebabe video URL: {value!r}")
    video_id = video_id_from(text)
    if not video_id:
        raise ScraperError(f"Could not find a definebabe video id in {value!r}")
    return f"{BASE}/video/{video_id}/x/"


def _about_links(html_text: str, label: str, href_part: str) -> List[Dict[str, Any]]:
    """Return anchors in the About list under a <b>label:</b> row."""
    row = _match(
        html_text,
        rf'<li[^>]*>\s*(?:<svg.*?</svg>\s*)?<b[^>]*>\s*'
        rf'{re.escape(label)}\s*:?\s*</b>(.*?)</li>', re.S | re.I)
    if not row:
        return []
    entries = []
    for match in re.finditer(
            r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', row, re.S | re.I):
        href = html.unescape(match.group(1))
        if href_part and href_part not in href:
            continue
        name = _clean_text(match.group(2))
        if name:
            entries.append({"name": name, "url": _absolute_url(href)})
    return entries


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a DefineBabe video page into a Stash scene fragment."""
    title = _clean_text(_og(html_text, "og:title"))
    if not title:
        title = _clean_text(_match(html_text, r"<title>(.*?)</title>"))
        title = re.sub(r"(?i)\s*/\s*DefineBabe\.com\s*$", "", title).strip()
    if not title:
        raise ScraperError("Video has no title")

    details = _clean_block(_og(html_text, "og:description"))

    image = _absolute_url(_og(html_text, "og:image"), url)
    canonical = _og(html_text, "og:url")
    if not canonical:
        canonical = _match(
            html_text,
            r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
            re.I)
    canonical = _absolute_url(canonical, url) or url

    release_text = _og(html_text, "og:video:release_date") or ""
    release_date = None
    if release_text and not release_text.startswith("0000"):
        release_date = _parse_date(release_text)

    duration = _parse_duration(_og(html_text, "og:video:duration"))

    studio_links = _about_links(html_text, "Paysite", "/reviews/")
    studio = studio_links[0] if studio_links else None

    performers = []
    seen = set()
    for entry in _about_links(html_text, "Pornstars", "/models/"):
        key = entry["name"].casefold()
        if key not in seen:
            seen.add(key)
            performers.append(entry)

    tags = []
    for entry in _about_links(html_text, "Tags", "/view/"):
        tags.append({"name": entry["name"]})
    for name in _split_names(_og(html_text, "og:video:tag")):
        tags.append({"name": name})
    unique_tags = []
    seen_tags = set()
    for tag in tags:
        key = tag["name"].casefold()
        if key and key not in seen_tags:
            seen_tags.add(key)
            unique_tags.append(tag)

    fragment = {
        "title": title,
        "details": details,
        "url": canonical,
        "date": release_date,
        "image": image,
        "duration": duration,
        "studio": studio,
        "performers": performers,
        "tags": unique_tags,
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a video id or URL."""
    url = video_url_from(value)
    return parse_scene(http_text(url), url)


def _model_links(block: str) -> List[Dict[str, Any]]:
    entries = []
    for match in re.finditer(
            r'<a[^>]+href=["\'](/models/[^"\']+)["\'][^>]*>(.*?)</a>',
            block, re.S | re.I):
        name = _clean_text(_match(match.group(2), r"<u[^>]*>(.*?)</u>", re.S))
        if not name:
            name = _clean_text(match.group(2))
        if name:
            entries.append({
                "name": name,
                "url": _absolute_url(match.group(1)),
            })
    return entries


def parse_scene_list(html_text: str) -> List[Dict[str, Any]]:
    """Parse video cards from a DefineBabe search page."""
    scenes = []
    blocks = re.split(r'<div[^>]+class=["\'][^"\']*models-videos__col[^"\']*["\']',
                      html_text, flags=re.I)[1:]
    for block in blocks:
        anchor = re.search(
            r'<a[^>]+href=["\'](/video/[^"\']+)["\'][^>]*'
            r'class=["\'][^"\']*js-video-load[^"\']*["\'][^>]*>',
            block, re.I)
        if not anchor:
            anchor = re.search(
                r'<a[^>]+href=["\'](/video/[^"\']+)["\'][^>]*>', block, re.I)
        if not anchor:
            continue

        href = urllib.parse.urldefrag(anchor.group(1))[0]
        title = _clean_text(_match(block, r'title=["\']([^"\']+)["\']'))
        if not title:
            title = _clean_text(_match(
                block, r'<p[^>]+class=["\']mb-1["\'][^>]*>(.*?)</p>'))
        if not title:
            continue

        image = _match(block, r'<img[^>]+class=["\'][^"\']*thumb[^"\']*["\']'
                              r'[^>]+src=["\']([^"\']+)["\']')
        if not image:
            image = _match(block, r'<img[^>]+src=["\']([^"\']+)["\'][^>]*'
                                  r'class=["\'][^"\']*thumb')
        duration = _parse_duration(_match(
            block, r'<span[^>]+class=["\'][^"\']*\bvideo\b[^"\']*["\'][^>]*>'
                   r'(.*?)</span>'))

        fragment = {
            "title": title,
            "url": _absolute_url(href),
            "image": _absolute_url(image),
            "duration": duration,
            "performers": _model_links(block),
        }
        scenes.append(_without_empty(fragment))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search DefineBabe by title and return matching scene fragments."""
    if not title or not title.strip():
        return []
    url = f"{BASE}/search/?q={urllib.parse.quote_plus(title)}"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    scenes = parse_scene_list(markup)
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    """Strip site branding and downloader suffix noise from a title."""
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
# Performers
# ---------------------------------------------------------------------------


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a DefineBabe model page into a Stash performer fragment."""
    name = _clean_text(_match(
        html_text, r'<h1[^>]+class=["\'][^"\']*\bpost-h\b[^"\']*["\'][^>]*>'
                   r'(.*?)</h1>'))
    if not name:
        raise ScraperError("Performer has no name")

    image = _match(
        html_text,
        r'<div[^>]+class=["\'][^"\']*model-avatar[^"\']*["\'][^>]*>.*?'
        r'<img[^>]+src=["\']([^"\']+)["\']', re.S | re.I)
    image = _absolute_url(image, url)

    info: Dict[str, str] = {}
    for match in re.finditer(
            r"<li[^>]*>\s*<b[^>]*>\s*([^:<]+)\s*:?\s*</b>\s*"
            r"<span[^>]*>(.*?)</span>", html_text, re.S | re.I):
        label = _clean_text(match.group(1)).casefold()
        value = _clean_text(match.group(2))
        if label:
            info[label] = value

    aliases = info.get("aliases")
    if aliases and aliases.casefold() == "unknown":
        aliases = None

    birthdate = None
    born = info.get("born")
    if born:
        born = re.sub(r"\s*\([^)]*\)\s*$", "", born).strip()
        birthdate = _parse_date(born)
        if birthdate == "1960-01-01":
            birthdate = None

    country = None
    birthplace = info.get("birthplace")
    if birthplace and birthplace.casefold() != "unknown":
        parts = [part.strip() for part in birthplace.split(",") if part.strip()]
        for candidate in reversed(parts):
            mapped = COUNTRY_MAP.get(candidate.casefold())
            if mapped:
                country = mapped
                break
            if len(candidate) == 2 and candidate.isalpha():
                country = candidate.upper()
                break

    height = None
    height_text = info.get("height")
    if height_text and height_text.casefold() != "unknown":
        feet = re.search(r"(\d+)\s*(?:ft|feet|foot|')", height_text, re.I)
        inches = re.search(r"(\d+)\s*(?:in|inch|inches|\")", height_text, re.I)
        cm = re.search(r"(\d{2,3})\s*cm", height_text, re.I)
        if cm:
            height = cm.group(1)
        elif feet:
            total = int(feet.group(1)) * 30.48
            total += int(inches.group(1)) * 2.54 if inches else 0
            height = str(int(round(total)))

    weight = None
    weight_text = info.get("weight")
    if weight_text and weight_text.casefold() != "unknown":
        kg = re.search(r"(\d{2,3})\s*kg", weight_text, re.I)
        lbs = re.search(r"(\d{2,4})\s*(?:lb|lbs|pounds?)", weight_text, re.I)
        if kg:
            weight = kg.group(1)
        elif lbs:
            weight = str(int(round(int(lbs.group(1)) * 0.45359237)))

    details = ""
    bio_block = _match(
        html_text,
        r'<div[^>]+class=["\'][^"\']*model-text[^"\']*["\'][^>]*>(.*?)</div>',
        re.S | re.I)
    if bio_block:
        paragraphs = re.findall(
            r"<p[^>]*>(.*?)</p>", bio_block, re.S | re.I)
        if not paragraphs:
            paragraphs = [bio_block]
        cleaned = [
            _clean_text(paragraph) for paragraph in paragraphs
            if _clean_text(paragraph).casefold() != "bio coming soon..."
        ]
        details = "\n\n".join(cleaned)

    fragment = {
        "name": name,
        "url": url,
        "image": image,
        "aliases": aliases,
        "birthdate": birthdate,
        "country": country,
        "height": height,
        "weight": weight,
        "measurements": info.get("measurements"),
        "details": details,
    }
    if fragment["measurements"] and fragment["measurements"].casefold() == "unknown":
        fragment["measurements"] = None
    return _without_empty(fragment)


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("/"):
        text = BASE + text
    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if (host == "definebabe.com" or host.endswith(".definebabe.com")) and \
            MODEL_PATH_RE.search(parsed.path):
        return f"https://www.definebabe.com{parsed.path.rstrip('/')}/"
    slug = text.strip("/")
    if slug:
        return f"{BASE}/models/x/{slug}/"
    raise ScraperError(f"Could not find a definebabe performer in {value!r}")


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def parse_performer_list(html_text: str) -> List[Dict[str, Any]]:
    """Parse model links from a search results page."""
    entries = []
    seen = set()
    for match in re.finditer(
            r'<a[^>]+href=["\'](/models/[^"\']+)["\'][^>]*>(.*?)</a>',
            html_text, re.S | re.I):
        href = match.group(1)
        name = _clean_text(_match(match.group(2), r"<u[^>]*>(.*?)</u>", re.S))
        if not name:
            name = _clean_text(match.group(2))
        key = href.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        image = _match(
            match.group(2), r'<img[^>]+src=["\']([^"\']+)["\']', re.S)
        entries.append({
            "name": name,
            "url": _absolute_url(href),
            "image": _absolute_url(image),
        })
    return entries


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search DefineBabe's scene results for matching model links."""
    wanted = normalize_title(name)
    if not wanted:
        return []
    url = f"{BASE}/search/?q={urllib.parse.quote_plus(name)}"
    matches = []
    for entry in parse_performer_list(http_text(url)):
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
        performers: Iterable[Dict[str, Any]], name: str) -> Optional[Dict[str, Any]]:
    candidates = [p for p in performers if isinstance(p, dict) and p.get("name")]
    if not candidates:
        return None
    wanted = normalize_name(name)
    for performer in candidates:
        if normalize_name(str(performer.get("name") or "")) == wanted:
            return performer
    return candidates[0]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    entries = search_performers(name, limit=10)
    if not entries:
        # Last resort: guess the model directory slug. DefineBabe needs a
        # directory id, so this only works for a full /models/<dir>/<name>/ URL.
        return None
    best = pick_best_performer(entries, name)
    if not best:
        return None
    try:
        return fetch_performer(best["url"])
    except ScraperError as exc:
        if exc.status == 404:
            return None
        raise


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and "definebabe.com" in str(url) and VIDEO_PATH_RE.search(str(url)):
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
        if url and "definebabe.com" in str(url):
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
        description="Scrape definebabe.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (default: DEFINEBABE_PROXY, HTTPS_PROXY, HTTP_PROXY, "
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

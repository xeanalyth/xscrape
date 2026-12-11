#!/usr/bin/env python3
"""Scrape scene and performer metadata from pornone.com.

PornOne is server-rendered.  Scene pages carry a schema.org ``VideoObject``
JSON-LD block plus links for categories, tags, performers and the uploader.
Performer pages carry a schema.org ``Person`` block and a label/value info
table.  The site search returns normal HTML cards.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``), which reads one JSON
  fragment from stdin and writes one JSON fragment (or array of fragments) to
  stdout.

Only the Python standard library is required.  Proxy handling mirrors the other
scrapers in this repository: ``PORNONE_PROXY`` first, then the usual
``HTTPS_PROXY`` / ``HTTP_PROXY`` / ``ALL_PROXY`` variables (upper or lower
case).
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

BASE = "https://pornone.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PORNONE_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

# PornOne scene URLs end in the numeric video id.  Besides the old
# /myvideo/<slug>/<id>/ and /embed/<id>/ forms, the canonical modern form is
# /<category>/<slug>/<id>/ (for example /ass-licking/p-fuck-me/279343657/).
VIDEO_PATH_RE = re.compile(r"/(\d+)/?(?:[?#]|$)")
VIDEO_ID_RE = re.compile(r"^\d+$")
PERFORMER_PATH_RE = re.compile(r"^/([^/?#]+-porn-videos-\d+)/?$", re.IGNORECASE)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:pornone\b\s*(?:[.\-]?\s*(?:com|ex\s+vporn))?"
    r"|ex\s+vporn\b|xxx\s+videos?\b)"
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

ETHNICITY_MAP = {
    "white": "Caucasian",
    "caucasian": "Caucasian",
    "asian": "Asian",
    "black": "Black",
    "ebony": "Black",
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
            "Set PORNONE_PROXY or HTTPS_PROXY if the site is blocked."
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
    text = re.sub(
        r"(?i)<br\s*/?>|</(?:p|li|h[1-6])\s*>", "\n", str(value or ""))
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


def _json_ld_items(html_text: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for match in re.finditer(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>'
            r'(.*?)</script>', html_text, re.S | re.I):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        candidates = data if isinstance(data, list) else [data]
        items.extend(item for item in candidates if isinstance(item, dict))
    return items


def _typed_items(html_text: str, wanted: str) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    for item in _json_ld_items(html_text):
        if item.get("@type") == wanted:
            found.append(item)
        main = item.get("mainEntity")
        if isinstance(main, dict) and main.get("@type") == wanted:
            found.append(main)
    return found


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
    if iso:
        return iso.group(1)
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _parse_iso_duration(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    match = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        text, re.IGNORECASE)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    if not any((days, hours, minutes, seconds)):
        return None
    return int(
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + float(seconds or 0))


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
    return None


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> Optional[int]:
    """Accept a pornone video id or a scene/embed URL."""
    text = str(value or "").strip()
    if VIDEO_ID_RE.match(text):
        return int(text)
    match = VIDEO_PATH_RE.search(text)
    if match:
        return int(match.group(1))
    return None


def video_url_from(value: Any) -> str:
    """Return a canonicalisable scene URL for an id or URL.

    ``/myvideo/x/<id>/`` is used when only the id is known; PornOne redirects
    it to the real slug URL.
    """
    text = str(value or "").strip()
    if VIDEO_ID_RE.match(text):
        return f"{BASE}/myvideo/x/{text}/"
    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host == "pornone.com" or host.endswith(".pornone.com"):
        video_id = video_id_from(text)
        if video_id is not None:
            return text if "/myvideo/" in text else f"{BASE}/myvideo/x/{video_id}/"
    raise ScraperError(f"Could not find a pornone video id in {value!r}")


def _anchors_by_id(html_text: str, prefix: str) -> List[Dict[str, Any]]:
    """Return anchors whose id starts with *prefix* (cat1, tag2, star3)."""
    pattern = re.compile(
        rf'<a\b(?=[^>]*\bid=["\']{re.escape(prefix)}\d+["\'])'
        rf'(?=[^>]*\bhref=["\']([^"\']+)["\'])[^>]*>(.*?)</a>',
        re.IGNORECASE | re.S)
    entries = []
    for match in pattern.finditer(html_text):
        name = _clean_text(match.group(2)).rstrip(",").strip()
        if not name:
            continue
        entries.append({
            "name": name,
            "url": _absolute_url(match.group(1)),
        })
    return entries


def _unique_named(entries: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    unique = []
    for entry in entries:
        key = entry.get("name", "").casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(entry)
    return unique


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a PornOne watch page into a Stash scene fragment."""
    video = next(iter(_typed_items(html_text, "VideoObject")), {})

    title = _clean_text(video.get("name") or _og(html_text, "og:title"))
    title = re.sub(
        r"(?i)\s*(?:[—–-]\s*)?(?:PornOne(?:\s+ex\s+vPorn)?|ex\s+vPorn)\s*$",
        "", title).strip()
    if not title:
        raise ScraperError("Video has no title")

    description = video.get("description") or _og(html_text, "og:description")
    details = _clean_block(description)

    thumbnails = video.get("thumbnailUrl") or []
    if isinstance(thumbnails, str):
        thumbnails = [thumbnails]
    image = next((_absolute_url(item, url) for item in thumbnails if item), None)
    if not image:
        image = _absolute_url(_og(html_text, "og:image"), url)

    canonical = _og(html_text, "og:url")
    if not canonical:
        canonical = _match(
            html_text,
            r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
            re.I)
    canonical = _absolute_url(canonical, url) or url

    release_date = _parse_date(video.get("uploadDate")) or _parse_date(
        _og(html_text, "og:video:release_date"))
    duration = _parse_iso_duration(video.get("duration"))
    if duration is None:
        duration = _parse_duration(_og(html_text, "og:video:duration"))

    studio = None
    for match in re.finditer(
            r'<a[^>]+href=["\'](/submitted/[^"\']+)["\'][^>]*>'
            r'(.*?)</a>', html_text, re.S | re.I):
        name = _clean_text(match.group(2))
        if name:
            studio = {
                "name": name,
                "url": _absolute_url(match.group(1), url),
            }
            break

    performers = _unique_named(_anchors_by_id(html_text, "star"))
    tags = _unique_named(
        _anchors_by_id(html_text, "cat") + _anchors_by_id(html_text, "tag"))

    fragment = {
        "title": title,
        "details": details,
        "url": canonical,
        "date": release_date,
        "image": image,
        "duration": duration,
        "studio": studio,
        "performers": performers,
        "tags": tags,
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a video id or URL."""
    url = video_url_from(value)
    return parse_scene(http_text(url), url)


def parse_scene_list(html_text: str) -> List[Dict[str, Any]]:
    """Parse video cards from a search page."""
    scenes = []
    pattern = re.compile(
        r'<a\s+href=["\'](https?://pornone\.com/[^"\']+)["\']'
        r'[^>]*class=["\'][^"\']*videocard[^"\']*["\'][^>]*>'
        r'(.*?)</a>', re.S | re.I)
    for match in pattern.finditer(html_text):
        href = urllib.parse.urldefrag(match.group(1))[0]
        block = match.group(2)

        title = _clean_text(_match(
            block, r'<div[^>]+class=["\'][^"\']*videotitle[^"\']*["\'][^>]*>'
                   r'(.*?)</div>'))
        if not title:
            title = _clean_text(_match(block, r'<img[^>]+alt=["\']([^"\']*)["\']'))
        if not title:
            continue

        image = _match(block, r'<img[^>]+class=["\'][^"\']*thumbimg[^"\']*["\']'
                              r'[^>]+src=["\']([^"\']+)["\']')
        if not image:
            image = _match(block, r'<img[^>]+src=["\']([^"\']+)["\'][^>]*'
                                  r'class=["\'][^"\']*thumbimg')
        duration = _parse_duration(_match(
            block, r'<span[^>]+class=["\'][^"\']*durlabel[^"\']*["\'][^>]*>'
                   r'(.*?)</span>'))
        uploader = _clean_text(_match(
            block, r'<span[^>]+class=["\'][^"\']*capitalize[^"\']*["\'][^>]*>'
                   r'(.*?)</span>'))

        fragment = {
            "title": title,
            "url": href,
            "image": _absolute_url(image, BASE + "/"),
            "duration": duration,
            "studio": {"name": uploader} if uploader else None,
        }
        scenes.append(_without_empty(fragment))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search pornone.com by title and return matching scene fragments."""
    if not title or not title.strip():
        return []
    url = f"{BASE}/search?q={urllib.parse.quote_plus(title)}"
    scenes = parse_scene_list(http_text(url))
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


def _info_rows(html_text: str) -> Dict[str, str]:
    rows: Dict[str, str] = {}
    for match in re.finditer(r"<tr[^>]*>(.*?)</tr>", html_text, re.S | re.I):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", match.group(1), re.S | re.I)
        if len(cells) < 2:
            continue
        label = _clean_text(cells[0]).rstrip(":").strip()
        value = _clean_text(cells[1])
        if label and value:
            rows[label.casefold()] = value
    return rows


def _country_code(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    parts = [part.strip() for part in _clean_text(value).split(",") if part.strip()]
    for candidate in reversed(parts):
        mapped = COUNTRY_MAP.get(candidate.casefold())
        if mapped:
            return mapped
        if len(candidate) == 2 and candidate.isalpha():
            return candidate.upper()
    return None


def _measurements(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    text = _clean_text(value)
    match = re.search(
        r"(?i)bra\s*size\s*:\s*([^,]+),\s*waist\s*:\s*([^,]+),"
        r"\s*hips\s*:\s*([^,]+)", text)
    if match:
        return "-".join(part.strip() for part in match.groups())
    return text


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a PornOne performer page into a Stash performer fragment."""
    person = next(iter(_typed_items(html_text, "Person")), {})
    name = _clean_text(person.get("name")) or _clean_text(_match(
        html_text, r'<h1[^>]*>(.*?)</h1>'))
    if not name:
        raise ScraperError("Performer has no name")

    image = _absolute_url(
        person.get("image") or _og(html_text, "og:image"), url)

    rows = _info_rows(html_text)
    aliases = rows.get("performer aka") or rows.get("aliases")
    birthdate = _parse_date(rows.get("birthday") or rows.get("birth date"))
    country = _country_code(rows.get("birthplace"))
    ethnicity = rows.get("ethnicity")
    ethnicity = ETHNICITY_MAP.get(ethnicity.casefold(), ethnicity) if ethnicity else None
    hair = rows.get("hair color")
    hair = HAIR_MAP.get(hair.casefold(), hair) if hair else None
    eyes = rows.get("eyes color") or rows.get("eye color")
    if eyes:
        eyes = eyes.title()

    height = None
    if rows.get("height"):
        match = re.search(r"(\d{2,3})\s*cm", rows["height"], re.I)
        if match:
            height = match.group(1)
    weight = None
    if rows.get("weight"):
        match = re.search(r"(\d{2,3})\s*kg", rows["weight"], re.I)
        if match:
            weight = match.group(1)

    details = ""
    bio = _match(
        html_text,
        r'<div[^>]+id=["\']info-bio["\'][^>]*>(.*?)</div>\s*</div>', re.S)
    if not bio:
        bio = _match(
            html_text,
            r'<div[^>]+id=["\']info-bio["\'][^>]*>(.*?)</div>', re.S)
    if bio:
        details = _clean_block(bio)
        details = re.sub(r"^\s*[^\n]*Biography\s*", "", details,
                         flags=re.IGNORECASE).strip()

    fragment = {
        "name": name,
        "url": url,
        "image": image,
        "aliases": aliases,
        "birthdate": birthdate,
        "country": country,
        "ethnicity": ethnicity,
        "hair_color": hair,
        "eye_color": eyes,
        "height": height,
        "weight": weight,
        "measurements": _measurements(rows.get("measurements")),
        "tattoos": rows.get("tattoos"),
        "piercings": rows.get("piercings"),
        "fake_tits": rows.get("fake boobs?"),
        "details": details,
    }
    return _without_empty(fragment)


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("/"):
        text = BASE + text
    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if (host == "pornone.com" or host.endswith(".pornone.com")) and \
            PERFORMER_PATH_RE.match(parsed.path):
        return f"https://pornone.com{parsed.path.rstrip('/')}/"
    slug = text.strip("/")
    if slug:
        return f"{BASE}/{slug}/"
    raise ScraperError(f"Could not find a pornone performer in {value!r}")


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse a performer page from a URL or path."""
    url = performer_url_from(value)
    try:
        return parse_performer(http_text(url), url)
    except ScraperError as exc:
        if getattr(exc, "status", None) != 404 and "404" not in str(exc):
            raise

    # Stored performer URLs can point at a removed or renamed page. Fall back
    # to a name search derived from the slug, trying shorter prefixes because
    # scene-style slugs often append a suffix (``-solo``, ``-porn-videos-N``).
    slug = urllib.parse.urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    name = re.sub(r"-porn-videos-\d+$", "", slug, flags=re.I)
    name = re.sub(r"[-_]+", " ", name).strip()
    words = name.split()
    for count in range(len(words), 1, -1):
        candidate = " ".join(words[:count])
        entries = search_performers_by_scenes(candidate, limit=10)
        best = pick_best_performer(entries, candidate)
        if (best and best.get("url")
                and normalize_name(str(best.get("name") or ""))
                == normalize_name(candidate)):
            try:
                return parse_performer(http_text(best["url"]), best["url"])
            except ScraperError:
                continue
    raise ScraperError(f"Performer page not found: {url}", status=404)


def parse_performer_list(html_text: str) -> List[Dict[str, str]]:
    """Parse performer cards from the alphabetical index."""
    entries = []
    pattern = re.compile(
        r'<a\s+href=["\'](/?[^"\']+-porn-videos-\d+/?)["\'][^>]*>'
        r'(.*?)</a>', re.S | re.I)
    for match in pattern.finditer(html_text):
        block = match.group(2)
        name = _clean_text(_match(
            block, r'<div[^>]+class=["\'][^"\']*font-semibold[^"\']*["\'][^>]*>'
                   r'(.*?)</div>'))
        if not name:
            continue
        href = match.group(1)
        if not href.startswith("/"):
            href = "/" + href
        entries.append({
            "name": name,
            "url": f"{BASE}{href}",
        })
    return entries


def _next_index_page(html_text: str) -> Optional[str]:
    match = re.search(
        r'<a\s+href=["\']([^"\']+)["\'][^>]*title=["\']Next Page["\']',
        html_text, re.I)
    if not match:
        match = re.search(
            r'<a\s+href=["\']([^"\']+)["\'][^>]*>\s*<span[^>]*>\s*Next\s*</span>',
            html_text, re.I | re.S)
    return html.unescape(match.group(1)) if match else None


def search_performers_by_index(
        name: str, limit: int = 20, max_pages: int = 30) -> List[Dict[str, str]]:
    """Walk the alphabetical index for the query's first letter."""
    wanted = normalize_title(name)
    if not wanted:
        return []
    letter = re.sub(r"[^a-z0-9]", "", wanted[:1]) or "a"
    url = f"{BASE}/pornstars/alphabetic/{letter}/"
    matches: List[Dict[str, str]] = []
    seen_urls = set()

    for _ in range(max_pages):
        if not url or url in seen_urls:
            break
        seen_urls.add(url)
        page = http_text(url)
        for entry in parse_performer_list(page):
            normalized = normalize_title(entry["name"])
            if wanted == normalized:
                rank = 0
            elif normalized.startswith(wanted):
                rank = 1
            elif wanted in normalized:
                rank = 2
            else:
                continue
            matches.append((rank, entry["name"].casefold(), entry))
        if any(rank == 0 for rank, _, _ in matches):
            break
        url = _next_index_page(page)

    matches.sort(key=lambda item: (item[0], item[1]))
    return [entry for _, _, entry in matches[:limit]]


def search_performers_by_scenes(name: str, limit: int = 20) -> List[Dict[str, str]]:
    """Find performers by looking at the cast of matching scenes.

    PornOne's search only returns scenes, so this is faster than walking many
    index pages for a name.  It also works for performers missing from the
    alphabetical index.
    """
    wanted = normalize_title(name)
    if not wanted:
        return []
    seen = set()
    results: List[Dict[str, str]] = []
    for scene in search_scenes(name, limit=8)[:5]:
        url = scene.get("url")
        if not url:
            continue
        try:
            page = http_text(url)
        except ScraperError:
            continue
        for entry in _unique_named(_anchors_by_id(page, "star")):
            normalized = normalize_title(entry["name"])
            if wanted == normalized:
                rank = 0
            elif normalized.startswith(wanted):
                rank = 1
            elif wanted in normalized:
                rank = 2
            else:
                continue
            key = entry["url"].casefold()
            if key in seen:
                continue
            seen.add(key)
            results.append((rank, entry["name"].casefold(), {
                "name": entry["name"],
                "url": entry["url"],
            }))
    results.sort(key=lambda item: (item[0], item[1]))
    return [entry for _, _, entry in results[:limit]]


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    """Search performers by name, using scene casts then the A-Z index."""
    cleaned = (name or "").strip()
    if not cleaned:
        return []
    results = search_performers_by_scenes(cleaned, limit=limit)
    if results:
        return results
    return search_performers_by_index(cleaned, limit=limit)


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
    if url and video_id_from(url) is not None and "pornone.com" in str(url):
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
        if url and "pornone.com" in str(url):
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
            "studio": (scene.get("studio") or {}).get("name"),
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
        description="Scrape pornone.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (default: PORNONE_PROXY, HTTPS_PROXY, HTTP_PROXY, "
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

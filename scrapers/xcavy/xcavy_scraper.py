#!/usr/bin/env python3
"""Scrape scene and performer metadata from xcavy.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

xcavy.com runs a KVS backend but uses a newer template than most KVS sites:
the player is a plain ``<video>`` element and scene metadata is published in
Open Graph tags and a schema.org ``VideoObject`` JSON-LD block.  Everything is
in the HTML, so no browser or third-party Python package is required.

Proxy support follows the environment Stash runs in: ``XCAVY_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  SOCKS proxies are supported
through ``curl``.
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

BASE = "https://xcavy.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "XCAVY_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(r"/(?:videos|embed)/(?P<id>\d+)")
MODEL_PATH_RE = re.compile(r"/models/(?P<slug>[^/?#]+)")
SLUG_RE = re.compile(r"[^a-z0-9]+")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:xcavy\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")
GENERIC_DESCRIPTION_RE = re.compile(
    r"(?i)(?:^\s*view\s.+?\s+(?:as completely free|video)\b|"
    r"as completely free\.\s*hard porn\b)"
)

COUNTRY_MAP = {
    "usa": "US",
    "united states": "US",
    "united states of america": "US",
    "uk": "GB",
    "united kingdom": "GB",
    "england": "GB",
    "canada": "CA",
    "australia": "AU",
    "germany": "DE",
    "france": "FR",
    "spain": "ES",
    "italy": "IT",
    "brazil": "BR",
    "russia": "RU",
    "ukraine": "UA",
    "czech republic": "CZ",
    "czechia": "CZ",
    "japan": "JP",
    "south korea": "KR",
    "korea": "KR",
    "china": "CN",
    "india": "IN",
    "mexico": "MX",
    "colombia": "CO",
    "argentina": "AR",
    "romania": "RO",
    "hungary": "HU",
    "poland": "PL",
    "sweden": "SE",
    "netherlands": "NL",
    "lebanon": "LB",
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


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
        "curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "XCAVY_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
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
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set XCAVY_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked in your region."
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


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return text, using the configured proxy when present."""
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
                "proxy environment variables")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _strip_tags(value: str) -> str:
    return _clean_text(re.sub(r"<[^>]+>", " ", value or ""))


def _match(pattern: str, text: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _meta(html_text: str, prop: str) -> Optional[str]:
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I):
        name = _attr(tag, "property") or _attr(tag, "name")
        if name and name.casefold() == prop.casefold():
            return _attr(tag, "content")
    return None


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    return fallback


def _parse_duration(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if text.startswith("P"):
        match = re.fullmatch(
            r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
            text, re.I)
        if match:
            days, hours, minutes, seconds = match.groups()
            total = (int(days or 0) * 86400 + int(hours or 0) * 3600
                     + int(minutes or 0) * 60 + float(seconds or 0))
            return int(total) or None
    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    return None


def _date(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _height_cm(value: Any) -> Optional[int]:
    text = str(value or "")
    match = re.search(r"(\d+(?:\.\d+)?)\s*cm\b", text, re.I)
    if match:
        return round(float(match.group(1)))
    match = re.search(
        r"(\d+)\s*ft\s*(\d+(?:\.\d+)?)\s*in", text, re.I)
    if match:
        feet, inches = float(match.group(1)), float(match.group(2))
        return round((feet * 12 + inches) * 2.54)
    match = re.search(r"(\d+(?:\.\d+)?)\s*['′]\s*(\d+(?:\.\d+)?)", text)
    if match:
        feet, inches = float(match.group(1)), float(match.group(2))
        return round((feet * 12 + inches) * 2.54)
    number = re.search(r"\d+", text)
    return int(number.group(0)) if number else None


def _weight_kg(value: Any) -> Optional[int]:
    text = str(value or "")
    match = re.search(r"(\d+(?:\.\d+)?)\s*kg\b", text, re.I)
    if match:
        return round(float(match.group(1)))
    match = re.search(r"(\d+(?:\.\d+)?)\s*lbs?\b", text, re.I)
    if match:
        return round(float(match.group(1)) * 0.45359237)
    number = re.search(r"\d+", text)
    return int(number.group(0)) if number else None


def _country(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.casefold() in {"n/a", "na", "unknown", "-"}:
        return None
    mapped = COUNTRY_MAP.get(text.casefold())
    if mapped:
        return mapped
    if len(text) == 2 and text.isalpha():
        return text.upper()
    return None


def _slugify(value: str) -> str:
    return SLUG_RE.sub("-", _clean_text(value).casefold()).strip("-")


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def _dedupe(values: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for value in values:
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def _ld_objects(html_text: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
            html_text or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        if isinstance(data, list):
            objects.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            graph = data.get("@graph")
            if isinstance(graph, list):
                objects.extend(item for item in graph if isinstance(item, dict))
            objects.append(data)
    return objects


def _ld_video(html_text: str) -> Dict[str, Any]:
    for item in _ld_objects(html_text):
        if str(item.get("@type", "")).casefold() == "videoobject":
            return item
    return {}


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def clean_title(value: str) -> str:
    """Strip downloader noise and xcavy branding from a file name/title."""
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)",
                  "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _section_names(html_text: str, label: str) -> List[str]:
    match = re.search(
        rf"<div\s+class=\"item\">\s*{label}:\s*(.*?)</div>",
        html_text or "", re.S | re.I)
    if not match:
        return []
    return _dedupe(
        _strip_tags(inner)
        for inner in re.findall(r"<a\b[^>]*>(.*?)</a>", match.group(1),
                                re.S | re.I)
    )


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert an xcavy video page into a Stash scene fragment."""
    video = _ld_video(html_text)
    canonical = _canonical(html_text, url)

    title = _clean_text(video.get("name"))
    if not title:
        title = _clean_text(_meta(html_text, "og:title"))
    if not title:
        title = _clean_text(_match(r"<h1\b[^>]*>(.*?)</h1>", html_text))
    title = re.sub(r"\s*-\s*xcavy(?:\.com)?\s*$", "", title, flags=re.I)
    if not title:
        raise ScraperError("Video has no title")

    image = None
    thumbs = video.get("thumbnailUrl")
    if isinstance(thumbs, list) and thumbs:
        image = _clean_text(thumbs[0])
    if not image:
        image = _meta(html_text, "og:image")
    if image:
        image = urllib.parse.urljoin(canonical, image)

    duration = _parse_duration(video.get("duration"))
    if not duration:
        duration = _parse_duration(_meta(html_text, "video:duration"))

    date = _date(video.get("uploadDate"))
    if not date:
        date = _date(_meta(html_text, "ya:ovs:upload_date"))

    description = _clean_text(video.get("description"))
    if description and GENERIC_DESCRIPTION_RE.search(description):
        description = ""

    categories = _section_names(html_text, "Categories")
    tags = _section_names(html_text, "Tags")
    if not tags:
        tags = [
            part.strip()
            for part in (_meta(html_text, "video:tag") or "").split(",")
            if part.strip()
        ]
    all_tags = _dedupe(categories + tags)

    fragment = {
        "title": title,
        "url": canonical,
        "date": date,
        "image": image,
        "duration": duration,
        "details": description or None,
        "tags": [{"name": name} for name in all_tags],
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse video cards from a search or model listing."""
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div class="item\s*")', html_text or "")
    for chunk in chunks:
        if 'class="item' not in chunk:
            continue
        href = _match(
            r'<a\s+href="(https?://(?:www\.)?xcavy\.com/videos/\d+/[^"]*)"',
            chunk,
        )
        if not href:
            continue
        title = _match(r'<strong class="title">(.*?)</strong>', chunk)
        if not title:
            title = _attr(chunk[chunk.find("<a "):chunk.find(">", chunk.find("<a ")) + 1]
                          if "<a " in chunk else "", "title")
        title = _clean_text(title)
        if not title:
            continue
        image = _match(r'data-original="([^"]+)"', chunk)
        if not image:
            image = _match(r'<img\b[^>]*\bsrc="([^"]+)"', chunk)
        duration = _parse_duration(_match(
            r'<div class="duration">\s*([^<]+?)\s*</div>', chunk))
        scenes.append({
            key: value for key, value in {
                "title": title,
                "url": urllib.parse.urljoin(BASE, href),
                "image": urllib.parse.urljoin(BASE, image) if image else None,
                "duration": duration,
            }.items() if value not in (None, "", [], {})
        })
        if limit and len(scenes) >= limit:
            break
    return scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a URL or numeric id."""
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if text.isdigit():
        text = f"{BASE}/videos/{text}/"
    if not SCENE_PATH_RE.search(text):
        raise ScraperError(f"Not an xcavy scene URL: {value!r}")
    return parse_scene(http_text(text), text)


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/search/{urllib.parse.quote(query, safe='')}/"
    return parse_scene_list(http_text(url), limit=limit)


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
# Performer parsing
# ---------------------------------------------------------------------------


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert an xcavy model page into a Stash performer fragment."""
    name = _clean_text(_match(
        r'<div class="headline">\s*<h2>(.*?)</h2>', html_text))
    if not name:
        name = _clean_text(_match(r"<h1\b[^>]*>(.*?)</h1>", html_text))
    name = re.sub(r"'s\s+New Videos\s*$", "", name, flags=re.I)
    if not name:
        raise ScraperError("Performer has no name")

    start = html_text.find('<div class="block-model">')
    block = html_text[start:start + 30000] if start >= 0 else html_text[:30000]

    image = _match(r'<div class="img">.*?<img\b[^>]*src="([^"]+)"', block)
    if image:
        image = urllib.parse.urljoin(url, image)

    details = _match(r'<div class="desc"[^>]*>(.*?)</div>', block)
    details = _strip_tags(details) if details else None

    info: Dict[str, str] = {}
    for label, value in re.findall(
            r"<li>\s*([^:<]+):\s*<span>(.*?)</span>\s*</li>", block,
            re.S | re.I):
        info[_clean_text(label).casefold()] = _strip_tags(value)

    country = _country(info.get("country"))
    height = _height_cm(info.get("height"))
    weight = _weight_kg(info.get("weight"))

    fragment = {
        "name": name,
        "url": _canonical(html_text, url),
        "image": image,
        "country": country,
        "height": str(height) if height else None,
        "weight": str(weight) if weight else None,
        "details": details,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _model_index_entries(html_text: str) -> List[Dict[str, str]]:
    entries: List[Dict[str, str]] = []
    for match in re.finditer(
            r'<a class="item"\s+href="([^"]+/models/[^"]+)"[^>]*>',
            html_text or "", re.S | re.I):
        url = urllib.parse.urljoin(BASE, _html.unescape(match.group(1)))
        title = _attr(match.group(0), "title")
        name = _clean_text(title)
        if not name:
            tail = html_text[match.end():match.end() + 2000]
            name = _clean_text(_match(r'<strong class="title">(.*?)</strong>', tail))
        if name and url:
            entries.append({"name": name, "url": url})
    return entries


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if not MODEL_PATH_RE.search(text):
        slug = _slugify(text)
        if not slug:
            raise ScraperError(f"Could not find an xcavy performer in {value!r}")
        text = f"{BASE}/models/{slug}/"
    return parse_performer(http_text(text), text)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    wanted = _normalise_title(name)
    if not wanted:
        return []
    results: List[Dict[str, str]] = []
    seen = set()

    # The direct slug covers most performers and avoids downloading the index.
    slug = _slugify(name)
    if slug:
        url = f"{BASE}/models/{slug}/"
        try:
            performer = parse_performer(http_text(url), url)
        except ScraperError as exc:
            if exc.args and "404" not in str(exc):
                # Network/other failures should not hide index results, but a
                # 404 simply means the direct slug does not exist.
                pass
        else:
            if _normalise_title(performer.get("name", "")) == wanted:
                return [{"name": performer["name"], "url": performer["url"]}]

    for page in (1, 2, 3):
        index_url = f"{BASE}/models/" if page == 1 else f"{BASE}/models/?page={page}"
        try:
            entries = _model_index_entries(http_text(index_url))
        except ScraperError:
            break
        for entry in entries:
            normalised = _normalise_title(entry["name"])
            if normalised == wanted or wanted in normalised \
                    or normalised in wanted:
                key = entry["url"].casefold()
                if key not in seen:
                    seen.add(key)
                    results.append(entry)
        if len(results) >= limit:
            break
    return results[:limit]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    for entry in search_performers(cleaned):
        try:
            performer = fetch_performer(entry["url"])
        except ScraperError:
            continue
        if _normalise_title(performer.get("name", "")) == _normalise_title(cleaned):
            return performer
    for entry in search_performers(cleaned):
        try:
            return fetch_performer(entry["url"])
        except ScraperError:
            continue
    try:
        return fetch_performer(cleaned)
    except ScraperError:
        return None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and SCENE_PATH_RE.search(url):
        return fetch_scene(url)

    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and MODEL_PATH_RE.search(url):
        return fetch_performer(url)
    name = str(payload.get("name") or "")
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or ""), limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""), limit=20)
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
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


def _cmd_model(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_models(args: argparse.Namespace) -> int:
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
        description="Scrape xcavy.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: XCAVY_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL or id")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    model = sub.add_parser("model", help="Print a performer fragment for a URL or slug")
    model.add_argument("target")
    model.set_defaults(func=_cmd_model)

    models = sub.add_parser("models", help="Search performers by name")
    models.add_argument("name")
    models.add_argument("--limit", type=int, default=20)
    models.set_defaults(func=_cmd_models)

    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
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
            except Exception as exc:  # keep Stash batches alive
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

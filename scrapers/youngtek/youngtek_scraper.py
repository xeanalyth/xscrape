#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scrape scene and performer metadata from the Youngtek tube sites.

The Youngtek aggregator covers empflix.com and tnaflix.com.  Both sites share
the same scene template: schema.org ``VideoObject`` JSON-LD, a
``video-detail-badges`` category block, a hidden ``#video-data`` tag list, a
plain ``<video><source>`` player with signed MP4 qualities and performer
profiles under ``/profile/<slug>``.  EMPFlix accepts an optional locale prefix,
short ``/video/<id>`` links and legacy ``/videos/<slug>-<id>.html`` links;
TNAFlix marks tagged cast with ``badge-kiss`` profile badges.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array of fragments)
  to stdout.

Proxy support follows the environment Stash runs in: ``YOUNGTEK_PROXY``,
site-specific ``EMPFLIX_PROXY``/``TNAFLIX_PROXY`` (or ``--proxy``) override,
then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables
(upper or lower case).  ``NO_PROXY`` is honoured.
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
from typing import Any, Dict, Iterable, List, Optional, Sequence

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

SITES: Dict[str, Dict[str, Any]] = {
    "empflix": {
        "base": "https://www.empflix.com",
        "display": "EMPFlix",
        "domain": "empflix.com",
        "proxy_env": "EMPFLIX_PROXY",
    },
    "tnaflix": {
        "base": "https://www.tnaflix.com",
        "display": "TNAFlix",
        "domain": "tnaflix.com",
        "proxy_env": "TNAFLIX_PROXY",
    },
}
SITE_ORDER = ("empflix", "tnaflix")
# Performer slug variants are cheapest to probe on TNAFlix first.
PERFORMER_SEARCH_ORDER = ("tnaflix", "empflix")
DEFAULT_SITE = "empflix"
BASE = SITES[DEFAULT_SITE]["base"]
INDEX_URLS = {
    name: f"{config['base']}/" for name, config in SITES.items()
}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "YOUNGTEK_PROXY",
    "EMPFLIX_PROXY",
    "TNAFLIX_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30

EMPFLIX_SCENE_PATH_RE = re.compile(
    r"(?:/video(?P<id>\d+)"
    r"|/video/(?P<short_id>\d+)"
    r"|/videos/[^/]+-(?P<legacy_id>\d+)\.html)",
    re.I)
TNAFLIX_SCENE_PATH_RE = re.compile(
    r"(?:/video(?P<id>\d+)|/video/(?P<short_id>\d+))", re.I)
SCENE_PATH_RE = EMPFLIX_SCENE_PATH_RE
SCENE_PATH_RES = {
    "empflix": EMPFLIX_SCENE_PATH_RE,
    "tnaflix": TNAFLIX_SCENE_PATH_RE,
}
PROFILE_PATH_RE = re.compile(
    r"(?:/[a-z]{2})?/profile/(?P<slug>[^/?#]+)", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:empflix(?:\s*[.\-]?\s*com)?(?:\s+porn\s+videos)?"
    r"|tnaflix\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|youngtek(?:\s+solutions)?(?:\s*[.\-]?\s*com)?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*", re.I)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
EMPTY_DESCRIPTION_RE = re.compile(
    r"(?i)^\s*(?:no\s+description(?:\s+(?:provided|available))?|n/?a|none|"
    r"-)\s*\.?\s*$")
DESCRIPTION_LABEL_RE = re.compile(
    r"(?i)^\s*(?:description|beschreibung|descripci[oó]n|"
    r"descri[cç][aã]o|descrizione|описание)\s*:?\s*")
PLACEHOLDER_AVATAR_RE = re.compile(
    r"(?i)/assets/img/avatar_[a-z]+\.png(?:$|\?)")
BRAND_HINTS = {
    "empflix": re.compile(r"(?i)\bemp\s*flix\b"),
    "tnaflix": re.compile(r"(?i)\btna\s*flix\b"),
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# Site and HTTP helpers
# ---------------------------------------------------------------------------


def _url_host(url: Any) -> str:
    text = str(url or "").strip()
    if not text:
        return ""
    if "://" not in text and not text.startswith("//") and re.match(
            r"^[\w.-]+\.[a-z]{2,}(?:[/?#]|$)", text, re.I):
        text = "https://" + text
    return (urllib.parse.urlsplit(text).hostname or "").casefold().rstrip(".")


def _host_matches_site(host: str, site: str) -> bool:
    host = (host or "").casefold().rstrip(".")
    if not host or site not in SITES:
        return False
    domain = str(SITES[site]["domain"]).casefold()
    return host == domain or host.endswith("." + domain)


def _site_from_host(host: str) -> Optional[str]:
    for name in SITE_ORDER:
        if _host_matches_site(host, name):
            return name
    return None


def _detect_site(value: Any) -> Optional[str]:
    return _site_from_host(_url_host(value))


def _is_site_host(url: str, site: Optional[str] = None) -> bool:
    host = _url_host(url)
    if not host:
        return False
    if site:
        return _host_matches_site(host, site)
    return _site_from_host(host) is not None


def _detect_site_from_markup(markup: str) -> Optional[str]:
    text = markup or ""
    for tag in re.findall(r"<link\b[^>]*>", text, re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                site = _detect_site(href)
                if site:
                    return site
    for tag in re.findall(r"<meta\b[^>]*>", text, re.I):
        key = (_attr(tag, "property") or _attr(tag, "name") or "")
        if key.casefold() in {"og:url", "twitter:url"}:
            site = _detect_site(_attr(tag, "content") or "")
            if site:
                return site
    lowered = text.casefold()
    tna = lowered.find("tnaflix.")
    emp = lowered.find("empflix.")
    if tna >= 0 and (emp < 0 or tna < emp):
        return "tnaflix"
    if emp >= 0:
        return "empflix"
    return None


def _site_hint_from_text(value: Any) -> Optional[str]:
    text = str(value or "")
    for site in SITE_ORDER:
        if BRAND_HINTS[site].search(text):
            return site
    return None


def _proxy(url: Optional[str] = None) -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    site = _detect_site(url) if url else None
    if site:
        names = (SITES[site]["proxy_env"], "YOUNGTEK_PROXY")
    else:
        names = ("YOUNGTEK_PROXY", "EMPFLIX_PROXY", "TNAFLIX_PROXY")
    for name in names + (
            "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
            "ALL_PROXY", "all_proxy"):
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _curl_text(url: str, proxy: str) -> str:
    cmd = ["curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
           "--proxy", proxy,
           "-A", USER_AGENT, "-H", "Accept: text/html,application/xhtml+xml",
           "-H", "Accept-Language: en-US,en;q=0.9",
           "-w", "\n__HTTP_STATUS__%{http_code}", url]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset YOUNGTEK_PROXY/EMPFLIX_PROXY/TNAFLIX_PROXY/HTTPS_PROXY/"
            "HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise ScraperError(
            f"Request failed for {url}: {detail or proc.returncode}")
    body, _, status_text = proc.stdout.rpartition(b"\n__HTTP_STATUS__")
    try:
        status = int((status_text or b"0").strip())
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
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
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set YOUNGTEK_PROXY, "
            "EMPFLIX_PROXY, TNAFLIX_PROXY, HTTPS_PROXY or HTTP_PROXY if the "
            "site is blocked.") from exc
    return body.decode("utf-8", "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    return bool(host) and urllib.request.proxy_bypass(host)


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy(url)
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# HTML and metadata helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _match(pattern: str, text: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    if not match:
        return None
    return match.group(1) if match.groups() else match.group(0)


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "",
        re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _meta_content(html_text: str, *keys: str) -> Optional[str]:
    wanted = {key.casefold() for key in keys}
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I):
        key = (_attr(tag, "property") or _attr(tag, "name")
               or _attr(tag, "itemprop") or "")
        if key.casefold() not in wanted:
            continue
        content = _attr(tag, "content")
        if content:
            return content
    return None


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    return fallback


def _canonical_scene_url(
        html_text: str, fallback: str, site: Optional[str] = None) -> str:
    """Return the canonical watch-page URL.

    Player pages carry a ``player.<site>`` canonical link; point it at the
    main site so Stash records the normal watch URL.
    """
    canonical = _canonical(html_text, fallback)
    parsed = urllib.parse.urlsplit(canonical)
    host = (parsed.hostname or "").casefold()
    target_site = site or _detect_site(canonical) or _detect_site(fallback)
    if target_site and host.startswith("player."):
        domain = str(SITES[target_site]["domain"])
        if host == f"player.{domain}":
            return urllib.parse.urlunsplit((
                parsed.scheme or "https", f"www.{domain}",
                parsed.path, "", ""))
    return canonical


def _parse_duration(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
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
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _dedupe(values: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for value in values:
        # Combined site categories such as "Gay / Bi-Male Sex" become separate
        # tags so each side survives Stash/Orchestrator tag filters.
        for part in re.split(r"\s+/\s+", _clean_text(value)):
            name = _clean_text(part)
            if name and name.casefold() not in seen:
                seen.add(name.casefold())
                out.append(name)
    return out


def _anchors(markup: str) -> Iterable[Any]:
    for match in re.finditer(
            r"<a\b([^>]*)>(.*?)</a>", markup or "", re.S | re.I):
        yield match.group(1), match.group(2), match.group(0)


def _video_data_tags(html_text: str) -> List[str]:
    """Return tags from the ``#video-data`` JSON block.

    The badge markup is the primary source, but some scenes render only the
    hidden ``video-data`` block. It holds a comma-separated ``tags`` value that
    mixes categories and search tags.
    """
    match = re.search(
        r'<div\b[^>]*\bid="video-data"[^>]*>(.*?)</div>',
        html_text or "", re.S | re.I)
    if not match:
        return []
    try:
        data = json.loads(_html.unescape(match.group(1)).strip())
    except (ValueError, TypeError):
        return []
    raw = data.get("tags") if isinstance(data, dict) else None
    if isinstance(raw, list):
        return [_clean_text(value) for value in raw if _clean_text(value)]
    if isinstance(raw, str):
        return [_clean_text(value) for value in raw.split(",")
                if _clean_text(value)]
    return []


def _scene_badges(html_text: str) -> str:
    """Return the ``video-detail-badges`` block, tolerating layout changes."""
    start = html_text.find("video-detail-badges")
    if start < 0:
        return ""
    end = html_text.find("video-detail-description", start)
    if end < 0:
        close = re.search(r"</div>", html_text[start:], re.I)
        end = start + close.end() if close else start + 8000
    return html_text[start:end]


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-\u2013\u2014_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _ld_video(html_text: str) -> Dict[str, Any]:
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", html_text or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip(), strict=False)
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        for item in items:
            if isinstance(item, dict) and \
                    str(item.get("@type", "")).casefold() == "videoobject":
                return item
    return {}


def _scene_description(html_text: str, video: Dict[str, Any]) -> Optional[str]:
    """Return the scene description, rejecting placeholder text.

    Schema.org JSON-LD carries the description on most pages, but a few omit
    it entirely while the page still renders its ``video-detail-description``
    paragraph.
    """
    candidates = [_clean_text(video.get("description"))]
    candidates.extend(
        _clean_text(re.sub(r"<[^>]+>", " ", block))
        for block in re.findall(
            r'<p\b[^>]*class="[^"]*video-detail-description[^"]*"[^>]*>'
            r"(.*?)</p>", html_text or "", re.S | re.I))
    for candidate in candidates:
        text = DESCRIPTION_LABEL_RE.sub("", candidate or "").strip()
        if text and not EMPTY_DESCRIPTION_RE.match(text):
            return text
    return None


def _scene_performers(
        html_text: str, canonical: str,
        site: Optional[str] = None) -> List[Dict[str, str]]:
    """Collect tagged performers from scene detail badges.

    TNAFlix marks performers with ``badge-kiss`` profile links; EMPFlix only
    links uploader accounts on most scenes. The uploader badge
    (``badge-video-info``) is a channel or user account and is skipped.
    """
    performers: List[Dict[str, str]] = []
    seen = set()
    source = (html_text or "") if site == "tnaflix" else _scene_badges(html_text)
    for attrs, body, _ in _anchors(source):
        classes = (_attr(attrs, "class") or "").split()
        if "badge-kiss" not in classes:
            continue
        href = _attr(attrs, "href") or ""
        if "/profile/" not in href:
            continue
        name = _clean_text(re.sub(r"<[^>]+>", " ", body))
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        url = urllib.parse.urljoin(canonical, _html.unescape(href))
        performers.append({"name": name, "url": url})
    return performers


def parse_scene(
        html_text: str, url: str, site: Optional[str] = None) -> Dict[str, Any]:
    detected = site or _detect_site(url) or _detect_site_from_markup(html_text)
    detected = detected if detected in SITES else DEFAULT_SITE
    video = _ld_video(html_text)
    canonical = _canonical_scene_url(html_text, url, site=detected)

    title = _clean_text(video.get("name"))
    if not title:
        title = _clean_text(_meta_content(
            html_text, "og:title", "twitter:title"))
    if not title:
        title = _clean_text(_match(
            r"<h1\b[^>]*>(.*?)</h1>", html_text or ""))
        title = _clean_text(re.sub(r"<[^>]+>", " ", title))
    if not title:
        raise ScraperError("Video has no title")

    # Older scenes keep a legacy JSON-LD thumbnailUrl whose resized variant
    # can return 404, while og:image still points at a working copy.
    image = _clean_text(_meta_content(
        html_text, "og:image", "twitter:image"))
    if not image:
        thumbs = video.get("thumbnailUrl")
        image = _clean_text(thumbs[0] if isinstance(thumbs, list) and thumbs
                            else thumbs)
    if not image:
        image = _clean_text(_meta_content(html_text, "image"))
    if not image:
        image = _attr(_match(r"(<video\b[^>]*>)", html_text) or "", "poster")
    if image:
        image = urllib.parse.urljoin(canonical, image)

    categories: List[str] = []
    tags: List[str] = []
    badge_block = _scene_badges(html_text)
    for attrs, body, _ in _anchors(badge_block):
        classes = (_attr(attrs, "class") or "").split()
        if "badge-video" not in classes:
            continue
        href = _attr(attrs, "href") or ""
        name = _clean_text(re.sub(r"<[^>]+>", " ", body))
        if not name:
            continue
        if "/profile/" in href or "badge-video-info" in classes:
            continue
        if "/search?" in href:
            tags.append(name)
        else:
            categories.append(name)

    duration = _parse_duration(video.get("duration"))
    if duration is None:
        duration = _parse_duration(_attr(
            _match(r"(<video\b[^>]*>)", html_text) or "", "data-duration"))

    fragment = {
        "title": title,
        "url": canonical,
        "date": _date(video.get("uploadDate")),
        "image": image,
        "duration": duration,
        "details": _scene_description(html_text, video),
        "performers": _scene_performers(
            html_text, canonical, site=detected),
        "tags": [{"name": name} for name in _dedupe(
            categories + tags + _video_data_tags(html_text))],
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(
        html_text: str, limit: int = 20, site: Optional[str] = None,
        base: Optional[str] = None) -> List[Dict[str, Any]]:
    if not base:
        detected = site or _detect_site_from_markup(html_text) or DEFAULT_SITE
        base = SITES[detected]["base"]
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div data-vid="\d+")', html_text or "")
    for chunk in chunks:
        if 'data-vid="' not in chunk:
            continue
        href = None
        thumb_href = None
        title = None
        for attrs, body, _ in _anchors(chunk):
            classes = (_attr(attrs, "class") or "").split()
            anchor_href = _attr(attrs, "href")
            if not anchor_href:
                continue
            if "video-title" in classes and title is None:
                title = _clean_text(re.sub(r"<[^>]+>", " ", body))
                href = anchor_href
            elif "video-thumb" in classes and thumb_href is None:
                thumb_href = anchor_href
        href = href or thumb_href
        if not href or not title:
            continue
        image = _match(r'\bdata-src="([^"]+)"', chunk)
        if not image:
            image = _match(r'<img\b[^>]*\bsrc="([^"]+)"', chunk)
        if image and "video_cover_placeholder" in image:
            image = None
        duration = _parse_duration(_match(
            r'<div class="[^"]*video-duration[^"]*">\s*([^<]+?)\s*</div>',
            chunk))
        scenes.append({key: value for key, value in {
            "title": title,
            "url": urllib.parse.urljoin(base, _html.unescape(href)),
            "image": urllib.parse.urljoin(base, image) if image else None,
            "duration": duration,
        }.items() if value not in (None, "", [], {})})
        if limit and len(scenes) >= limit:
            break
    return scenes


def is_scene_url(value: Any) -> bool:
    text = str(value or "").strip()
    site = _detect_site(text)
    if not site:
        return False
    path = urllib.parse.urlsplit(text).path or ""
    return bool(SCENE_PATH_RES[site].search(path))


def is_performer_url(value: Any) -> bool:
    text = str(value or "").strip()
    if not _detect_site(text):
        return False
    path = urllib.parse.urlsplit(text).path or ""
    return bool(PROFILE_PATH_RE.search(path))


def fetch_scene(value: Any, site: Optional[str] = None) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(text):
        raise ScraperError(f"Not a Youngtek scene URL: {value!r}")
    detected = _detect_site(text) or site or DEFAULT_SITE
    return parse_scene(http_text(text), text, site=detected)


def _interleave(groups: Iterable[List[Dict[str, Any]]],
                limit: int = 20) -> List[Dict[str, Any]]:
    group_list = list(groups)
    if not group_list:
        return []
    result: List[Dict[str, Any]] = []
    seen = set()
    length = max((len(group) for group in group_list), default=0)
    for index in range(length):
        for group in group_list:
            if index >= len(group):
                continue
            item = group[index]
            key = str(
                item.get("url") or item.get("name") or item.get("title") or ""
            ).casefold()
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            result.append(item)
            if limit and len(result) >= limit:
                return result
    return result


def _search_scenes_site(
        site: str, title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    base = SITES[site]["base"]
    url = f"{base}/search?what={urllib.parse.quote_plus(query)}"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    return parse_scene_list(markup, limit=limit, site=site, base=base)


def search_scenes(
        title: str, limit: int = 20, site: Optional[str] = None
        ) -> List[Dict[str, Any]]:
    if site in SITES:
        return _search_scenes_site(site, title, limit=limit)
    groups = [_search_scenes_site(name, title, limit=limit)
              for name in SITE_ORDER]
    return _interleave(groups, limit)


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


def scene_for_title(
        title: str, limit: int = 20,
        site: Optional[str] = None) -> Optional[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return None
    target_site = site if site in SITES else _site_hint_from_text(title)
    if target_site:
        results = search_scenes(query, limit=limit, site=target_site)
    else:
        results = search_scenes(query, limit=limit)
    best = pick_best(results, query)
    if not best:
        return None
    url = best.get("url")
    if url:
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    return best


def _hydrate_search_results(
        results: List[Dict[str, Any]], title: str,
        limit: int = 2) -> List[Dict[str, Any]]:
    """Attach scene-page metadata to the search results Stash will show.

    Search result rows only carry title, URL, thumbnail and duration, so a
    title lookup would otherwise lose the description, tags and performers.
    The first row and the best title match are fetched; the rest stay light so
    a search stays inside Stash's scraper timeout.
    """
    if not results:
        return results
    wanted: List[Dict[str, Any]] = []
    best = pick_best(results, title)
    if best is not None and isinstance(best, dict):
        wanted.append(best)
    if results[0] not in wanted:
        wanted.append(results[0])
    for item in wanted[:limit]:
        url = str(item.get("url") or "")
        if not url:
            continue
        try:
            detail = fetch_scene(url)
        except ScraperError:
            continue
        item.update(detail)
    return results


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    canonical = _canonical(html_text, url)
    name = _clean_text(_match(
        r'<div\b[^>]*class="[^"]*\bph-title\b[^"]*"[^>]*>\s*'
        r'<h1\b[^>]*>(.*?)</h1>', html_text))
    if not name:
        name = _clean_text(_match(r"<title\b[^>]*>(.*?)</title>", html_text))
        name = re.sub(
            r"^(?:Watch|Browse).*?\bwith\s+(.+?),.*$", r"\1", name, flags=re.I)
    if not name:
        raise ScraperError("Performer has no name")

    image = _attr(_match(
        r'(<img\b[^>]*class="[^"]*ph-avatar[^"]*"[^>]*>)', html_text) or "",
        "src")
    if not image:
        block = _match(r'<div class="ph-avatar">(.*?)</div>', html_text)
        image = _attr(_match(r"(<img\b[^>]*>)", block or "") or "", "src")
    if image:
        image = urllib.parse.urljoin(canonical, image)
        if PLACEHOLDER_AVATAR_RE.search(image):
            image = None

    fragment = {"name": name, "url": canonical, "image": image}
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _profile_entries(
        html_text: str, base: Optional[str] = None) -> List[Dict[str, str]]:
    base = base or BASE
    entries = []
    seen = set()
    for attrs, body, full in _anchors(html_text):
        href = _attr(attrs, "href") or ""
        if "/profile/" not in href:
            continue
        url = urllib.parse.urljoin(base, _html.unescape(href))
        if url.casefold() in seen:
            continue
        name = _clean_text(_attr(full, "title"))
        if not name:
            name = _clean_text(re.sub(r"<[^>]+>", " ", body))
        if name:
            seen.add(url.casefold())
            entries.append({"name": name, "url": url})
    return entries


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _clean_text(name).casefold()).strip("-")


def _performer_slugs(name: str, site: str = "empflix") -> List[str]:
    cleaned = _clean_text(name)
    base = _slugify(cleaned)
    if site != "empflix":
        return [base] if base else []
    candidates: List[str] = []

    def add(value: str) -> None:
        value = value.strip("-_")
        if value and value not in candidates:
            candidates.append(value)

    add(base)
    add(base.replace("-", "_"))
    words = [word for word in re.split(r"[\s._-]+", cleaned) if word]
    if len(words) > 1:
        add("_".join(word[:1].upper() + word[1:] for word in words))
        add("".join(word[:1].upper() + word[1:] for word in words))
    return candidates


def fetch_performer(value: Any, site: Optional[str] = None) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if is_performer_url(text):
        url = text
    elif "://" in text or text.startswith("//") or "/profile/" in text:
        raise ScraperError(f"Not a Youngtek performer URL: {value!r}")
    else:
        target = site if site in SITES else (
            _site_hint_from_text(text) or DEFAULT_SITE)
        slug = _slugify(text)
        if not slug:
            raise ScraperError(
                f"Could not find a Youngtek performer in {value!r}")
        url = (f"{SITES[target]['base']}/profile/"
               f"{urllib.parse.quote(slug, safe='-_')}")
    return parse_performer(http_text(url), url)


def _search_performers_site(
        site: str, name: str, limit: int = 20) -> List[Dict[str, str]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return []
    wanted = _normalise_title(cleaned)
    base = SITES[site]["base"]
    result: List[Dict[str, str]] = []
    seen = set()
    for slug in _performer_slugs(cleaned, site=site):
        url = (f"{base}/profile/"
               f"{urllib.parse.quote(slug, safe='-_')}")
        try:
            performer = parse_performer(http_text(url), url)
        except ScraperError:
            continue
        if _normalise_title(performer.get("name", "")) != wanted:
            continue
        canonical = performer.get("url") or url
        if canonical.casefold() in seen:
            continue
        seen.add(canonical.casefold())
        result.append({"name": performer["name"], "url": canonical})
        break

    if not result:
        try:
            entries = _profile_entries(
                http_text(
                    f"{base}/search?what={urllib.parse.quote_plus(cleaned)}"),
                base=base)
        except ScraperError:
            entries = []
        for entry in entries:
            if _normalise_title(entry["name"]) != wanted:
                continue
            if entry["url"].casefold() in seen:
                continue
            seen.add(entry["url"].casefold())
            result.append(entry)
            if len(result) >= limit:
                break
    return result[:limit]


def search_performers(
        name: str, limit: int = 20, site: Optional[str] = None
        ) -> List[Dict[str, str]]:
    if site in SITES:
        return _search_performers_site(site, name, limit=limit)
    groups = [_search_performers_site(current, name, limit=limit)
              for current in PERFORMER_SEARCH_ORDER]
    return _interleave(groups, limit)


def performer_for_name(
        name: str, site: Optional[str] = None) -> Optional[Dict[str, Any]]:
    if site in SITES:
        entries = search_performers(name, site=site)
    else:
        entries = search_performers(name)
    for entry in entries:
        try:
            return fetch_performer(entry["url"])
        except ScraperError:
            continue
    return None


def _scene_url(payload: Dict[str, Any]) -> str:
    """Return the first usable scene URL from a Stash fragment payload."""
    candidate = str(payload.get("url") or "").strip()
    if candidate:
        return candidate
    urls = payload.get("urls")
    if isinstance(urls, str):
        urls = [urls]
    if isinstance(urls, list):
        for value in urls:
            value = str(value or "").strip()
            if value:
                return value
    return ""


def _scene_from_fragment(
        payload: Dict[str, Any], site: Optional[str] = None) -> Dict[str, Any]:
    url = _scene_url(payload)
    if url and is_scene_url(url):
        return fetch_scene(url)
    title = str(payload.get("title") or payload.get("name") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    if site in SITES:
        return scene_for_title(title, site=site) or {}
    return scene_for_title(title) or {}


def _performer_from_fragment(
        payload: Dict[str, Any], site: Optional[str] = None) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and is_performer_url(url):
        return fetch_performer(url)
    name = str(payload.get("name") or "")
    if not name:
        return {}
    if site in SITES:
        return performer_for_name(name, site=site) or {}
    return performer_for_name(name) or {}


def stash_action(
        action: str, payload: Dict[str, Any],
        site: Optional[str] = None) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        title = str(payload.get("name") or payload.get("title") or "")
        if site in SITES:
            results = search_scenes(title, limit=20, site=site)
        else:
            results = search_scenes(title, limit=20)
        return _hydrate_search_results(
            results, clean_title(title) or title)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload, site=site)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        name = str(payload.get("name") or "")
        if site in SITES:
            return search_performers(name, limit=20, site=site)
        return search_performers(name, limit=20)
    if action == "performerByFragment":
        return _performer_from_fragment(payload, site=site)
    raise ScraperError(f"Unsupported Stash action: {action}")


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    results = search_scenes(args.title, limit=args.limit, site=args.site)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best(results, clean_title(args.title))
    for row in results:
        row["best_match"] = row is best
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_model(args: argparse.Namespace) -> int:
    if is_performer_url(args.target):
        result = fetch_performer(args.target)
    else:
        result = performer_for_name(args.target, site=args.site)
        if not result:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def _cmd_models(args: argparse.Namespace) -> int:
    results = search_performers(
        args.name, limit=args.limit, site=args.site)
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
        description="Scrape Youngtek metadata (EMPFlix/TNAFlix, "
                    "Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: YOUNGTEK_PROXY, EMPFLIX_PROXY, "
              "TNAFLIX_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--site", choices=sorted(SITES),
        help="Limit name lookups or index discovery to one site")
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL", "performerByName",
                 "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    model = sub.add_parser("model", help="Print a performer fragment")
    model.add_argument("target")
    model.set_defaults(func=_cmd_model)
    models = sub.add_parser("models", help="Search performers by name")
    models.add_argument("name")
    models.add_argument("--limit", type=int, default=20)
    models.set_defaults(func=_cmd_models)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def _site_option(arguments: Sequence[str]) -> Optional[str]:
    for index, argument in enumerate(arguments):
        if argument == "--site" and index + 1 < len(arguments):
            return arguments[index + 1]
        if argument.startswith("--site="):
            return argument.split("=", 1)[1]
    return None


def _index_arguments(arguments: List[str]) -> List[str]:
    """Insert a site listing URL for ``--site <key> --index`` when omitted."""
    site = _site_option(arguments)
    if site not in INDEX_URLS:
        return arguments
    if not any(argument == "--index" or argument.startswith("--index=")
               for argument in arguments):
        return arguments
    for index, argument in enumerate(arguments):
        if argument.startswith("--index="):
            return arguments
        if argument == "--index":
            if (index + 1 < len(arguments)
                    and arguments[index + 1]
                    and not arguments[index + 1].startswith("-")):
                return arguments
            return (arguments[:index + 1] + [INDEX_URLS[site]]
                    + arguments[index + 1:])
    return arguments


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    _index_result = run_index_cli(_index_arguments(arguments), __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603
    parser = build_parser()
    args = parser.parse_args(arguments)
    _proxy_override = args.proxy
    try:
        if args.stash:
            payload = json.load(sys.stdin)
            if not isinstance(payload, dict):
                raise ScraperError("Stash input must be a JSON object")
            search_action = args.stash.endswith("ByName")
            try:
                result = stash_action(args.stash, payload, site=args.site)
            except Exception as exc:  # noqa: BLE001 - report, never traceback
                print(f"error: {exc}", file=sys.stderr)
                result = [] if search_action else {}
            print(json.dumps(_stash_result(
                result if result is not None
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
    """Recursively rename deprecated keys and normalise tag lists."""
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

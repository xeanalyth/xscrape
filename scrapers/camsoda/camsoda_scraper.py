#!/usr/bin/env python3
"""Scrape scene and performer metadata from camsoda.com.

CamSoda is a React single-page application.  Every page embeds a
``__PRELOADED_STATE__`` JSON document and schema.org JSON-LD, which carry
enough metadata without a headless browser:

* ``/<model>/media/<slug>/<id>`` - recorded model clips.  The clip state has
  the title, description, date, duration, thumbnail, model and items.
* ``/porn/video/<slug>`` - free exclusive videos.  The state carries the
  title, date, duration, thumbnail, models and tag map.
* ``/<model>`` - live model profile (name, image, bio facts and tags).
* ``/porn/pornstar/<slug>`` - free-video pornstar profile.
* ``/search/video/<term>`` - recorded clip search results.
* ``/porn/search/<term>`` - free exclusive-video search results.
* ``/search/<term>`` - model search results.

Paid or token-priced clips expose only a preview trailer; their metadata is
still returned, but downloaders are expected to use only the free scenes.

Proxy support follows the environment Stash runs in: ``CAMSODA_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  SOCKS proxies go through
``curl``.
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
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://www.camsoda.com"
HOSTS = ("camsoda.com", "www.camsoda.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "CAMSODA_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

MEDIA_PATH_RE = re.compile(
    r"^(?:/(?:de|es|fr|it|pt|nl|en|ja))?/"
    r"(?P<username>[A-Za-z0-9_.-]+)/media/(?P<slug>[^/?#]+)/(?P<id>\d+)/?$",
    re.I,
)
PORN_VIDEO_PATH_RE = re.compile(
    r"^(?:/(?:de|es|fr|it|pt|nl|en|ja))?/porn/video/(?P<slug>[^/?#]+)/?$",
    re.I,
)
PORNSTAR_PATH_RE = re.compile(
    r"^(?:/(?:de|es|fr|it|pt|nl|en|ja))?/porn/pornstar/(?P<slug>[^/?#]+)/?$",
    re.I,
)
PROFILE_PATH_RE = re.compile(
    r"^(?:/(?:de|es|fr|it|pt|nl|en|ja))?/(?P<username>[A-Za-z0-9_.-]+)/?$",
    re.I,
)
RESERVED_SEGMENTS = {
    "about", "account", "affiliate-program", "api", "blog", "contests",
    "dmca", "exclusive-videos", "faq", "games", "girls", "help", "login",
    "logout", "media", "models", "porn", "privacy", "redir", "register",
    "reviews", "search", "signup", "static", "terms",
}
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
ISO_DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
    re.I,
)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP helpers (proxy aware)
# ---------------------------------------------------------------------------


def _normalise_proxy(value: Any) -> str:
    text = str(value or "").strip()
    folded = text.casefold()
    if folded.startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if folded.startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _normalise_proxy(_proxy_override)
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalise_proxy(value.strip())
    return None


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml,application/json",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - host specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset CAMSODA_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: "
            f"{proc.stderr.strip() or f'exit code {proc.returncode}'}")
    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int((status_text or "").strip())
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    })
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
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set CAMSODA_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    return body.decode(charset, "replace")


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return text, using the configured proxy when present."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.casefold().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset "
                "CAMSODA_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY")
    return _urllib_text(url, proxy)


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = _html.unescape(text)
    return " ".join(text.split())


def _clean_block(value: Any) -> str:
    text = re.sub(
        r"(?i)<br\s*/?>|</(?:p|li|h[1-6])\s*>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = _html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line)


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'(?<![\w-]){re.escape(name)}\s*=\s*(["\'])(.*?)\1',
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = _html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _og(html_text: str, prop: str) -> Optional[str]:
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I | re.S):
        name = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if name == prop.casefold():
            return _attr(tag, "content")
    return None


def _typed_items(html_text: str, wanted: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for match in re.finditer(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>'
            r"(.*?)</script>", html_text or "", re.S | re.I):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        candidates = data if isinstance(data, list) else [data]
        for item in candidates:
            if not isinstance(item, dict):
                continue
            if item.get("@type") == wanted:
                items.append(item)
            graph = item.get("@graph")
            if isinstance(graph, list):
                items.extend(
                    node for node in graph
                    if isinstance(node, dict) and node.get("@type") == wanted)
    return items


def _preloaded_state(html_text: str) -> Dict[str, Any]:
    for pattern in (
            r'<script[^>]*id=["\']__PRELOADED_STATE__["\'][^>]*>(.*?)</script>',
            r'<script[^>]*type=["\']application/json["\'][^>]*'
            r'id=["\']__PRELOADED_STATE__["\'][^>]*>(.*?)</script>'):
        match = re.search(pattern, html_text or "", re.S | re.I)
        if not match:
            continue
        try:
            data = json.loads(match.group(1))
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in (data or {}).items()
            if value not in (None, "", [], {})}


def _parse_duration(value: Any) -> Optional[int]:
    if isinstance(value, (int, float)):
        number = int(value)
        return number if number > 0 else None
    text = _clean_text(value)
    if not text:
        return None
    if text.isdigit():
        number = int(text)
        return number if number > 0 else None
    match = ISO_DURATION_RE.fullmatch(text)
    if match:
        days, hours, minutes, seconds = match.groups()
        if not any((days, hours, minutes, seconds)):
            return None
        total = (
            int(days or 0) * 86400 + int(hours or 0) * 3600
            + int(minutes or 0) * 60 + float(seconds or 0))
        return int(total) if total > 0 else None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    return None


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return "-".join(match.groups())
    return None


def _first_label(value: Any) -> Optional[str]:
    if isinstance(value, list):
        for item in value:
            label = _first_label(item)
            if label:
                return label
        return None
    if isinstance(value, dict):
        for key in ("name", "label", "title"):
            if value.get(key):
                return _clean_text(value[key])
        return None
    text = _clean_text(value)
    return text or None


def _strip_label_suffix(value: Optional[str], suffixes: Iterable[str]) -> Optional[str]:
    if not value:
        return None
    for suffix in suffixes:
        if value.casefold().endswith(suffix.casefold()):
            trimmed = value[: -len(suffix)].strip()
            if trimmed:
                return trimmed
    return value


def _tag_dicts(value: Any) -> List[Dict[str, str]]:
    names: List[str] = []

    def add(item: Any) -> None:
        if isinstance(item, dict):
            for key in ("name", "label", "title", "tag"):
                if item.get(key):
                    names.append(_clean_text(item[key]))
                    return
        elif isinstance(item, (list, tuple)):
            for entry in item:
                add(entry)
        else:
            text = _clean_text(item)
            if text:
                names.append(text)

    if isinstance(value, dict):
        # tagList maps slug -> display label.
        for key, item in value.items():
            if isinstance(item, str) and item.strip():
                names.append(_clean_text(item))
            else:
                add(item)
    elif isinstance(value, list):
        for item in value:
            add(item)
    elif isinstance(value, str):
        add(value)
    seen = set()
    result: List[Dict[str, str]] = []
    for name in names:
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            result.append({"name": name})
    return result


def _performer_url(username: Any) -> Optional[str]:
    text = str(username or "").strip().strip("/")
    if not text:
        return None
    return f"{BASE}/{urllib.parse.quote(text)}"


def _performers_from_models(models: Any) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    seen = set()
    for model in models if isinstance(models, list) else []:
        if not isinstance(model, dict):
            continue
        username = str(model.get("username") or "").strip()
        seo = str(model.get("usernameSeo") or "").strip()
        name = _clean_text(
            model.get("displayName") or model.get("user_display_name")
            or model.get("name") or username or seo)
        if not name:
            continue
        if username:
            url = _performer_url(username)
        elif seo:
            url = f"{BASE}/porn/pornstar/{urllib.parse.quote(seo)}"
        else:
            url = None
        key = (name.casefold(), (url or "").casefold())
        if key in seen:
            continue
        seen.add(key)
        entry: Dict[str, Any] = {"name": name}
        if url:
            entry["url"] = url
        performers.append(entry)
    return performers


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def _parsed(url: Any) -> urllib.parse.SplitResult:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return urllib.parse.urlsplit(text)


def _is_site_url(url: Any) -> bool:
    host = (_parsed(url).hostname or "").casefold()
    return host in HOSTS or host.endswith(".camsoda.com")


def scene_url_from(value: Any) -> Optional[str]:
    """Return the canonical scene URL for a CamSoda clip or free video."""
    text = str(value or "").strip()
    if not text:
        return None
    if _is_site_url(text):
        path = _parsed(text).path
    else:
        path = text if text.startswith("/") else "/" + text
    media = MEDIA_PATH_RE.match(path)
    if media:
        return (
            f"{BASE}/{media.group('username')}/media/"
            f"{media.group('slug')}/{media.group('id')}")
    porn = PORN_VIDEO_PATH_RE.match(path)
    if porn:
        return f"{BASE}/porn/video/{porn.group('slug')}"
    return None


def is_scene_url(value: Any) -> bool:
    return scene_url_from(value) is not None


def is_performer_url(value: Any) -> bool:
    text = str(value or "").strip()
    if not text or not _is_site_url(text):
        return False
    path = _parsed(text).path
    if PORNSTAR_PATH_RE.match(path):
        return True
    if scene_url_from(text):
        return False
    match = PROFILE_PATH_RE.match(path)
    if not match:
        return False
    return match.group("username").casefold() not in RESERVED_SEGMENTS


def performer_url_from(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    if not text.startswith(("http://", "https://", "/")) and "/" not in text:
        slug = text.strip().strip("/")
        if re.fullmatch(r"[A-Za-z0-9_.-]+", slug):
            return f"{BASE}/{urllib.parse.quote(slug)}"
    if not text.startswith(("http://", "https://")):
        text = BASE + ("" if text.startswith("/") else "/") + text
    if not _is_site_url(text):
        return None
    path = _parsed(text).path
    pornstar = PORNSTAR_PATH_RE.match(path)
    if pornstar:
        return f"{BASE}/porn/pornstar/{pornstar.group('slug')}"
    match = PROFILE_PATH_RE.match(path)
    if not match:
        return None
    username = match.group("username")
    if username.casefold() in RESERVED_SEGMENTS:
        return None
    return f"{BASE}/{urllib.parse.quote(username)}"


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _main_jsonld_video(html_text: str, url: str) -> Dict[str, Any]:
    videos = _typed_items(html_text, "VideoObject")
    canonical = scene_url_from(url) or url
    for video in videos:
        candidates = [
            video.get("embedUrl"),
            (video.get("potentialAction") or {}).get("target")
            if isinstance(video.get("potentialAction"), dict) else None,
            video.get("@id"),
        ]
        for candidate in candidates:
            if not candidate:
                continue
            if scene_url_from(candidate) == canonical:
                return video
    return videos[0] if videos else {}


def _parse_media_scene(html_text: str, state: Dict[str, Any], url: str,
                       video: Dict[str, Any]) -> Dict[str, Any]:
    media = ((state.get("mediaItemPage") or {}).get("media")
             if isinstance(state.get("mediaItemPage"), dict) else {})
    if not isinstance(media, dict):
        media = {}
    title = _clean_text(
        media.get("name") or video.get("name") or _og(html_text, "og:title"))
    if title and title.casefold().endswith("| camsoda"):
        title = re.sub(r"(?i)\s*\|.*$", "", title).strip()
    if not title:
        raise ScraperError("CamSoda clip has no title")

    canonical = scene_url_from(
        _og(html_text, "og:url") or url) or scene_url_from(url) or url
    details = _clean_block(media.get("description"))
    if not details:
        # Avoid the generic JSON-LD "presents ..." sentence.
        details = None

    username = str(media.get("username") or "").strip()
    display_name = _clean_text(
        media.get("user_display_name") or media.get("username"))
    if not display_name:
        creator = video.get("creator")
        if isinstance(creator, dict):
            display_name = _clean_text(creator.get("name"))
            if username:
                display_name = re.sub(
                    rf"\s*\({re.escape(username)}\)\s*$", "",
                    display_name, flags=re.I).strip()
    performers = []
    if display_name:
        entry: Dict[str, Any] = {"name": display_name}
        profile = _performer_url(username)
        if profile:
            entry["url"] = profile
        performers.append(entry)

    tags = _tag_dicts(
        media.get("tagged") or media.get("tags") or video.get("keywords"))
    fragment = {
        "title": title,
        "url": canonical,
        "details": details,
        "date": _parse_date(
            media.get("created_at") or media.get("created_at_iso8601")
            or video.get("uploadDate")),
        "duration": _parse_duration(
            media.get("duration") or video.get("duration")),
        "image": _absolute_url(
            media.get("thumbnail_url") or video.get("thumbnailUrl")
            or _og(html_text, "og:image"), url),
        "performers": performers,
        "tags": tags,
    }
    return _without_empty(fragment)


def _parse_porn_scene(html_text: str, state: Dict[str, Any], url: str,
                      video: Dict[str, Any]) -> Dict[str, Any]:
    free_porn = state.get("freePorn") if isinstance(state.get("freePorn"), dict) else {}
    container = free_porn.get("video") if isinstance(free_porn.get("video"), dict) else {}
    item = container.get("video") if isinstance(container.get("video"), dict) else {}

    title = _clean_text(
        item.get("title") or video.get("name") or _og(html_text, "og:title"))
    if title and title.casefold().endswith("- camsoda"):
        title = re.sub(r"(?i)\s*-\s*camsoda\s*$", "", title).strip()
    if not title:
        raise ScraperError("CamSoda video has no title")

    canonical = scene_url_from(
        _og(html_text, "og:url") or url) or scene_url_from(url) or url
    details = item.get("description")
    if details:
        details = _clean_block(details)
    else:
        details = None
    performers = _performers_from_models(item.get("modelList"))
    tags = _tag_dicts(item.get("tagList"))

    fragment = {
        "title": title,
        "url": canonical,
        "details": details,
        "date": _parse_date(item.get("created_at") or video.get("uploadDate")),
        "duration": _parse_duration(
            item.get("duration_in_second") or video.get("duration")),
        "image": _absolute_url(
            item.get("thumb_url") or video.get("thumbnailUrl")
            or _og(html_text, "og:image"), url),
        "performers": performers,
        "tags": tags,
    }
    return _without_empty(fragment)


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a CamSoda clip or free-video page into a Stash scene fragment."""
    canonical = scene_url_from(url)
    if not canonical:
        raise ScraperError(f"Not a CamSoda scene URL: {url}")
    state = _preloaded_state(html_text)
    video = _main_jsonld_video(html_text, canonical)
    if MEDIA_PATH_RE.match(_parsed(canonical).path):
        return _parse_media_scene(html_text, state, canonical, video)
    return _parse_porn_scene(html_text, state, canonical, video)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    if not url:
        raise ScraperError(f"Not a CamSoda scene URL: {value!r}")
    return parse_scene(http_text(url), url)


def _search_slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(text or "").casefold()).strip("-")
    return slug or urllib.parse.quote(str(text or "").strip(), safe="")


def _search_card(item: Dict[str, Any], kind: str) -> Optional[Dict[str, Any]]:
    if not isinstance(item, dict):
        return None
    if kind == "exclusive":
        title = _clean_text(item.get("title"))
        slug = str(item.get("slug") or "").strip()
        if not title or not slug:
            return None
        card: Dict[str, Any] = {
            "title": title,
            "url": f"{BASE}/porn/video/{slug}",
            "date": _parse_date(item.get("created_at")),
            "duration": _parse_duration(item.get("duration_in_second")),
            "image": _absolute_url(item.get("thumb_url")),
            "performers": _performers_from_models(item.get("modelList")),
            "tags": _tag_dicts(item.get("tagList")),
        }
        return _without_empty(card)

    title = _clean_text(item.get("name"))
    username = str(item.get("username") or item.get("user_slug") or "").strip()
    slug = str(item.get("slug") or "").strip()
    media_id = item.get("id")
    if not title or not username or not slug or media_id is None:
        return None
    display_name = _clean_text(
        item.get("user_display_name") or username)
    performer: Dict[str, Any] = {"name": display_name}
    profile = _performer_url(username)
    if profile:
        performer["url"] = profile
    card = {
        "title": title,
        "url": f"{BASE}/{username}/media/{slug}/{media_id}",
        "date": _parse_date(item.get("created_at")),
        "duration": _parse_duration(item.get("duration")),
        "image": _absolute_url(item.get("thumbnail_url")),
        "performers": [performer] if display_name else [],
    }
    return _without_empty(card)


def parse_search_video(html_text: str) -> List[Dict[str, Any]]:
    """Parse the clip and exclusive-video lists from a search results page."""
    state = _preloaded_state(html_text)
    data = ((state.get("searchPage") or {}).get("data")
            if isinstance(state.get("searchPage"), dict) else {})
    if not isinstance(data, dict):
        return []
    cards: List[Dict[str, Any]] = []
    seen = set()
    for key, kind in (("mediaList", "media"), ("exclusiveList", "exclusive")):
        for item in data.get(key) or []:
            card = _search_card(item, kind)
            if not card:
                continue
            url_key = str(card.get("url") or "").casefold()
            if url_key in seen:
                continue
            seen.add(url_key)
            cards.append(card)
    return cards


def parse_search_porn(html_text: str) -> List[Dict[str, Any]]:
    """Parse free exclusive-video results from a ``/porn/search`` page."""
    state = _preloaded_state(html_text)
    free_porn = state.get("freePorn") if isinstance(state.get("freePorn"), dict) else {}
    listing = free_porn.get("list") if isinstance(free_porn.get("list"), dict) else {}
    cards: List[Dict[str, Any]] = []
    seen = set()
    for item in listing.get("videoList") or []:
        card = _search_card(item, "exclusive")
        if not card:
            continue
        url_key = str(card.get("url") or "").casefold()
        if url_key in seen:
            continue
        seen.add(url_key)
        cards.append(card)
    return cards


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Search CamSoda clips and free videos by title."""
    query = clean_title(title) or str(title or "").strip()
    if not query:
        return []
    cards: List[Dict[str, Any]] = []
    seen = set()
    # Clip search uses a hyphenated path; the free-video search expects the
    # term with encoded spaces and ignores hyphenated slugs.
    for url, parser in (
        (f"{BASE}/search/video/{_search_slug(query)}", parse_search_video),
        (f"{BASE}/porn/search/{urllib.parse.quote(query, safe='')}",
         parse_search_porn),
    ):
        try:
            page = http_text(url)
        except ScraperError as exc:
            if exc.status == 404:
                continue
            raise
        for card in parser(page):
            url_key = str(card.get("url") or "").casefold()
            if url_key in seen:
                continue
            seen.add(url_key)
            cards.append(card)
    # The clip and free-video searches are separate result sets; rank by title
    # match so an exact free-video match is not pushed past a page of clips.
    from xscrape_common.titles import title_match_score
    cards.sort(
        key=lambda card: title_match_score(card.get("title"), query),
        reverse=True)
    return cards[:limit] if limit else cards


def clean_title(value: str) -> str:
    text = _html.unescape((value or "").strip())
    text = EXTENSION_RE.sub("", text)
    text = re.sub(r"(?i)\s*[-|]\s*Camsoda(?:\.com)?\s*$", "", text)
    text = re.sub(r"[._]+", " ", text)
    return " ".join(text.split()).strip()


def normalise_title(value: Any) -> str:
    cleaned = str(value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best_scene(scenes: Iterable[Dict[str, Any]],
                    title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(
        [scene for scene in scenes if isinstance(scene, dict)],
        clean_title(title) or title,
        normalise=normalise_title)


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title) or str(title or "").strip()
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
# Performer parsing
# ---------------------------------------------------------------------------


def _person_aliases(html_text: str, name: str) -> List[str]:
    aliases: List[str] = []
    for person in _typed_items(html_text, "Person"):
        raw = person.get("alternateName")
        values = raw if isinstance(raw, list) else [raw]
        for value in values:
            text = _clean_text(value)
            if text and text.casefold() != name.casefold():
                aliases.append(text)
    seen = set()
    result = []
    for alias in aliases:
        key = alias.casefold()
        if key not in seen:
            seen.add(key)
            result.append(alias)
    return result


def _parse_live_performer(html_text: str, state: Dict[str, Any],
                          url: str) -> Dict[str, Any]:
    username = (_parsed(url).path.rstrip("/").split("/")[-1]).strip()
    rooms = ((state.get("chatRoom") or {}).get("roomByUsername")
             if isinstance(state.get("chatRoom"), dict) else {})
    room = rooms.get(username) if isinstance(rooms, dict) else None
    if not isinstance(room, dict) and isinstance(rooms, dict):
        room = next(
            (value for value in rooms.values() if isinstance(value, dict)),
            None)
    room = room if isinstance(room, dict) else {}
    user = room.get("user") if isinstance(room.get("user"), dict) else {}
    bio = room.get("userBio") if isinstance(room.get("userBio"), dict) else {}

    name = _clean_text(
        user.get("displayName") or user.get("username")
        or _og(html_text, "og:title") or username)
    if name and name.casefold().endswith("| camsoda"):
        name = re.sub(r"(?i)\s*\|.*$", "", name).strip()
    if not name:
        raise ScraperError("CamSoda performer has no name")

    about = _clean_block(bio.get("aboutMe"))
    seo = room.get("seo") if isinstance(room.get("seo"), dict) else {}
    details = about or _clean_block(seo.get("description")) or None

    image = user.get("profilePictureUrl") or user.get("offlinePictureUrl")
    if not image:
        image = _og(html_text, "og:image")

    country = str(bio.get("countryCode") or "").strip().upper()
    if len(country) != 2:
        country = None
    eye_color = _strip_label_suffix(
        _first_label(bio.get("eyeColor")), (" eyes",))
    hair_color = _strip_label_suffix(
        _first_label(bio.get("hairColor")), (" hair",))

    tag_names: List[Any] = []
    for entry in user.get("tagListNew") or []:
        if isinstance(entry, dict) and entry.get("name"):
            tag_names.append(entry["name"])
    if not tag_names:
        legacy_tags = user.get("tagList")
        if isinstance(legacy_tags, list):
            tag_names.extend(
                tag for tag in legacy_tags if isinstance(tag, str) and tag)
    for key in ("bodyType", "breastSize", "bodyDecorations",
                "publicShows", "privateShows", "eyeColor", "hairColor"):
        value = bio.get(key)
        if isinstance(value, list):
            for entry in value:
                if isinstance(entry, dict) and entry.get("name"):
                    tag_names.append(entry["name"])
    tags = _tag_dicts(tag_names)

    canonical = performer_url_from(url) or url
    fragment = {
        "name": name,
        "url": canonical,
        "details": details,
        "image": _absolute_url(image, url),
        "country": country,
        "eye_color": eye_color,
        "hair_color": hair_color,
        "aliases": _person_aliases(html_text, name),
        "tags": tags,
    }
    return _without_empty(fragment)


def _parse_pornstar_performer(html_text: str, state: Dict[str, Any],
                              url: str) -> Dict[str, Any]:
    free_porn = state.get("freePorn") if isinstance(state.get("freePorn"), dict) else {}
    model = free_porn.get("model") if isinstance(free_porn.get("model"), dict) else {}
    name = _clean_text(model.get("displayName"))
    if not name:
        person = next(iter(_typed_items(html_text, "Person")), {})
        name = _clean_text(person.get("name"))
    if not name:
        name = _clean_text(_og(html_text, "og:title"))
        name = re.sub(r"(?i)\s*-\s*\d+\s+nude porn videos.*$", "", name).strip()
    if not name:
        raise ScraperError("CamSoda pornstar has no name")

    bio = model.get("bio") if isinstance(model.get("bio"), dict) else {}
    details = _clean_block(bio.get("bioHtml")) or None
    tags = []
    for key in ("topCategory", "secondaryCategory"):
        if model.get(key):
            tags.append({"name": _clean_text(model[key])})
    canonical = performer_url_from(url) or url
    fragment = {
        "name": name,
        "url": canonical,
        "details": details,
        "image": _absolute_url(
            model.get("offlinePictureUrl") or _og(html_text, "og:image"),
            url),
        "aliases": _person_aliases(html_text, name),
        "tags": tags,
    }
    return _without_empty(fragment)


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a live model or free-video pornstar page into a fragment."""
    canonical = performer_url_from(url)
    if not canonical:
        raise ScraperError(f"Not a CamSoda performer URL: {url}")
    state = _preloaded_state(html_text)
    if PORNSTAR_PATH_RE.match(_parsed(canonical).path):
        return _parse_pornstar_performer(html_text, state, canonical)
    return _parse_live_performer(html_text, state, canonical)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    if not url:
        raise ScraperError(f"Not a CamSoda performer URL: {value!r}")
    return parse_performer(http_text(url), url)


def parse_search_performers(html_text: str) -> List[Dict[str, Any]]:
    state = _preloaded_state(html_text)
    data = ((state.get("searchPage") or {}).get("data")
            if isinstance(state.get("searchPage"), dict) else {})
    if not isinstance(data, dict):
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for item in data.get("userList") or []:
        if not isinstance(item, dict):
            continue
        username = str(item.get("username") or "").strip()
        name = _clean_text(
            item.get("displayName") or item.get("username") or username)
        if not name:
            continue
        url = _performer_url(username)
        key = (name.casefold(), (url or "").casefold())
        if key in seen:
            continue
        seen.add(key)
        entry: Dict[str, Any] = {"name": name}
        if url:
            entry["url"] = url
        image = _absolute_url(
            item.get("thumbUrl") or item.get("offlinePictureUrl"))
        if image:
            entry["image"] = image
        results.append(entry)
    return results


def search_performers(name: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    query = str(name or "").strip()
    if not query:
        return []
    url = f"{BASE}/search/{_search_slug(query)}"
    try:
        page = http_text(url)
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    results = parse_search_performers(page)
    return results[:limit] if limit else results


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    results = search_performers(name)
    best = _pick_best_title(
        results, name, normalise=normalise_title, keys=("name",))
    if not best:
        return None
    url = best.get("url")
    if url:
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Stash script scraper entry points
# ---------------------------------------------------------------------------


def _payload_urls(payload: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, list):
            urls.extend(str(item) for item in value if item)
        elif value:
            urls.append(str(value))
    return urls


def _title_from_payload(payload: Dict[str, Any]) -> str:
    title = payload.get("title") or payload.get("name") or ""
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    return clean_title(str(title)) or str(title)


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for candidate in _payload_urls(payload):
        if scene_url_from(candidate):
            return fetch_scene(candidate)
    title = _title_from_payload(payload)
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for candidate in _payload_urls(payload):
        if is_performer_url(candidate):
            return fetch_performer(candidate)
    name = str(payload.get("name") or payload.get("title") or "").strip()
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(
            str(payload.get("name") or payload.get("title") or ""), limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(
            str(payload.get("name") or payload.get("title") or ""), limit=20)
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
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    if is_performer_url(args.target) or "/" in str(args.target):
        print(json.dumps(fetch_performer(args.target), indent=2,
                         ensure_ascii=False))
        return 0
    results = search_performers(args.target, limit=args.limit)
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
        description="Scrape CamSoda metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (default: CAMSODA_PROXY, HTTPS_PROXY, HTTP_PROXY, "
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

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser(
        "performer", help="Print a performer fragment for a profile URL or name")
    performer.add_argument("target")
    performer.add_argument("--limit", type=int, default=20)
    performer.set_defaults(func=_cmd_performer)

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
            except Exception as exc:  # keep Stash batches alive on failures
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

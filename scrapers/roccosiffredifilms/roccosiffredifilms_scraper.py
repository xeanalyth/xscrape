#!/usr/bin/env python3
"""Scrape scene and performer metadata from roccosiffredifilms.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

The site is a Next.js front end. Scene pages embed a schema.org ``VideoObject``
JSON-LD graph and a React Server Components (RSC) payload with the complete
clip object: duration, release date, series, cast, categories and the trailer
URL. Actor pages embed a schema.org ``Person``. Site search is a Next.js server
action; this scraper calls that action directly.

Proxy support follows the environment Stash runs in:
``ROCCOSIFFREDIFILMS_PROXY`` (or ``--proxy``) overrides, then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or lower case).
SOCKS proxies are supported through ``curl``.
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
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.roccosiffredifilms.com"
SITE_NAME = "Rocco Siffredi"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "ROCCOSIFFREDIFILMS_PROXY",
    "ROCCO_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(r"/(?:[a-z]{2}/)?watch/(?P<id>\d+)", re.I)
ACTOR_PATH_RE = re.compile(r"/(?:[a-z]{2}/)?actor/(?P<slug>[^/?#]+)", re.I)
SEARCH_QUERY_RE = re.compile(r"(?:\?|&)(?:q|query|search)=([^&#]+)", re.I)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:roccosiffredifilms\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|roccosiffredi\b\s*(?:[.\-]?\s*(?:fr|dot\s*fr))?"
    r"|rocco\s+siffredi\s+films?\b"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)

# Current Next.js server-action id for the site search. It is refreshed
# automatically if the site redeploys and the action id changes.
SEARCH_ACTION_ID = "40853458de13751ec6f6f54b3859cab908849902e2"
SEARCH_CHUNK_ID = "4587"


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


_proxy_override: Optional[str] = None
_search_action_cache: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP helpers (proxy aware)
# ---------------------------------------------------------------------------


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
            "ROCCOSIFFREDIFILMS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set "
            "ROCCOSIFFREDIFILMS_PROXY, HTTPS_PROXY or HTTP_PROXY if the site "
            "is blocked."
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


def _curl_post(url: str, body: str, headers: Dict[str, str],
               proxy: str) -> str:
    cmd = [
        "curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", USER_AGENT, "-X", "POST", "--data-binary", body,
    ]
    for name, value in headers.items():
        cmd.extend(["-H", f"{name}: {value}"])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "ROCCOSIFFREDIFILMS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout


def _urllib_post(url: str, body: str, headers: Dict[str, str],
                 proxy: Optional[str]) -> str:
    request = urllib.request.Request(
        url, data=body.encode("utf-8"), headers=headers, method="POST")
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            data = response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set "
            "ROCCOSIFFREDIFILMS_PROXY, HTTPS_PROXY or HTTP_PROXY if the site "
            "is blocked."
        ) from exc
    return data.decode("utf-8", "replace")


def http_post_text(url: str, body: str, headers: Dict[str, str],
                   proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_post(url, body, headers, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables")
        return _urllib_post(url, body, headers, proxy)
    return _urllib_post(url, body, headers, None)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _match(pattern: str, text: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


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


def _dedupe(values: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for value in values:
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def clean_title(value: str) -> str:
    """Strip downloader noise and site branding from a title."""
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


# ---------------------------------------------------------------------------
# JSON-LD and RSC helpers
# ---------------------------------------------------------------------------


def _ld_graph(html_text: str) -> List[Dict[str, Any]]:
    objects: List[Dict[str, Any]] = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", html_text or "", re.S | re.I):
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


def _typed(graph: Iterable[Dict[str, Any]],
           type_name: str) -> List[Dict[str, Any]]:
    wanted = type_name.casefold()
    return [
        item for item in graph
        if str(item.get("@type", "")).casefold() == wanted
    ]


def _rsc_text(html_text: str) -> str:
    """Join the React Server Components payload pushed by Next.js."""
    chunks: List[str] = []
    for match in re.finditer(
            r"self\.__next_f\.push\((\[.*?\])\)</script>",
            html_text or "", re.S):
        try:
            value = json.loads(match.group(1))
        except (ValueError, TypeError):
            continue
        if len(value) >= 2 and isinstance(value[1], str):
            chunks.append(value[1])
    return "".join(chunks)


def _rsc_object(html_text: str, key: str) -> Optional[Dict[str, Any]]:
    """Return the JSON object stored under ``"key":`` in the RSC payload."""
    text = _rsc_text(html_text)
    marker = f'"{key}":'
    start = text.find(marker)
    if start < 0:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(text, start + len(marker))
    except (ValueError, TypeError):
        return None
    return value if isinstance(value, dict) else None


def _rsc_list(html_text: str, key: str) -> List[Dict[str, Any]]:
    text = _rsc_text(html_text)
    marker = f'"{key}":'
    start = text.find(marker)
    if start < 0:
        return []
    try:
        value, _ = json.JSONDecoder().raw_decode(text, start + len(marker))
    except (ValueError, TypeError):
        return []
    return [item for item in value if isinstance(item, dict)] \
        if isinstance(value, list) else []


def _video_object(html_text: str) -> Dict[str, Any]:
    videos = _typed(_ld_graph(html_text), "VideoObject")
    return videos[0] if videos else {}


def _person_object(html_text: str) -> Dict[str, Any]:
    people = _typed(_ld_graph(html_text), "Person")
    return people[0] if people else {}


def _image_url(value: Any, base: str) -> Optional[str]:
    if isinstance(value, list) and value:
        value = value[0]
    if isinstance(value, dict):
        value = value.get("url")
    text = _clean_text(value)
    return urllib.parse.urljoin(base, text) if text else None


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a Rocco Siffredi scene page into a Stash scene fragment."""
    clip = (_rsc_object(html_text, "clip")
            or _rsc_object(html_text, "scene") or {})
    video = _video_object(html_text)
    if not clip and not video:
        raise ScraperError("Scene page has no clip metadata")

    canonical = _canonical(html_text, url)
    title = _clean_text(clip.get("title") or video.get("name"))
    if not title:
        title = _clean_text(_match(r"<h1\b[^>]*>(.*?)</h1>", html_text))
    if not title:
        raise ScraperError("Scene has no title")

    image = _image_url(
        clip.get("pictureUrl") or video.get("thumbnailUrl"), canonical)

    performers: List[Dict[str, Any]] = []
    seen = set()
    for actor in clip.get("actors") or []:
        if not isinstance(actor, dict):
            continue
        name = _clean_text(actor.get("name"))
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        entry: Dict[str, Any] = {"name": name}
        slug = _clean_text(actor.get("url_name"))
        if slug:
            entry["url"] = f"{BASE}/actor/{slug}"
        if actor.get("male") in (0, 1):
            entry["gender"] = "Male" if actor["male"] == 1 else "Female"
        performers.append(entry)
    if not performers:
        for actor in video.get("actor") or []:
            if isinstance(actor, dict):
                name = _clean_text(actor.get("name"))
                actor_url = _clean_text(actor.get("url"))
            else:
                name = _clean_text(actor)
                actor_url = ""
            if not name or name.casefold() in seen:
                continue
            seen.add(name.casefold())
            entry = {"name": name}
            if actor_url:
                entry["url"] = actor_url
            performers.append(entry)

    tag_names = [
        _clean_text(item.get("name"))
        for item in clip.get("categories") or []
        if isinstance(item, dict)
    ]
    if not tag_names:
        tag_names = [
            part.strip()
            for part in str(video.get("genre") or "").split(",")
            if part.strip()
        ]
    performer_keys = {item["name"].casefold() for item in performers}
    tags = [
        {"name": name}
        for name in _dedupe(tag_names)
        if name.casefold() not in performer_keys
    ]

    directors = [
        _clean_text(item.get("name"))
        for item in clip.get("directors") or []
        if isinstance(item, dict)
    ]

    details = _clean_text(clip.get("description") or video.get("description"))
    if details:
        details = re.sub(
            r"^\s*Watch .*? on Rocco Siffredi Films\.\s*", "",
            details, flags=re.I).strip() or None

    fragment: Dict[str, Any] = {
        "title": title,
        "url": canonical,
        "date": _date(clip.get("release_date") or video.get("uploadDate")),
        "image": image,
        "duration": _parse_duration(
            clip.get("length") or clip.get("duration")
            or video.get("duration")),
        "details": details,
        "code": str(clip.get("clip_id") or "") or None,
        "director": ", ".join(_dedupe(directors)) or None,
        "studio": {"name": SITE_NAME, "url": BASE + "/"},
        "performers": performers,
        "tags": tags,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    match = SCENE_PATH_RE.search(text)
    if match:
        return f"{BASE}/watch/{match.group('id')}"
    if text.isdigit():
        return f"{BASE}/watch/{text}"
    raise ScraperError(f"Not a Rocco Siffredi scene URL: {value!r}")


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = _scene_url_from(value)
    return parse_scene(http_text(url), url)


def parse_scene_list(items: Iterable[Dict[str, Any]],
                     limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        clip_id = str(item.get("clip_id") or "").strip()
        title = _clean_text(item.get("title") or item.get("serie_name"))
        if not clip_id or not title or clip_id in seen:
            continue
        seen.add(clip_id)
        entry: Dict[str, Any] = {
            "title": title,
            "url": f"{BASE}/watch/{clip_id}",
        }
        image = _image_url(item.get("pictureUrl"), BASE)
        if image:
            entry["image"] = image
        performers = [
            _clean_text(actor.get("name"))
            for actor in item.get("actors") or []
            if isinstance(actor, dict)
        ]
        performers = [name for name in _dedupe(performers) if name]
        if performers:
            entry["performers"] = [{"name": name} for name in performers]
        date = _date(item.get("release_date"))
        if date:
            entry["date"] = date
        duration = _parse_duration(item.get("length") or item.get("duration"))
        if duration:
            entry["duration"] = duration
        scenes.append(entry)
        if limit and len(scenes) >= limit:
            break
    return scenes


# ---------------------------------------------------------------------------
# Site search (Next.js server action)
# ---------------------------------------------------------------------------


def _parse_action_response(text: str) -> Dict[str, Any]:
    for line in (text or "").splitlines():
        _, _, payload = line.partition(":")
        payload = payload.strip()
        if not payload or payload[0] not in "[{":
            continue
        try:
            data = json.loads(payload)
        except (ValueError, TypeError):
            continue
        if isinstance(data, dict) and (
                "scenes" in data or "actors" in data):
            return data
    return {}


def _discover_search_action() -> Optional[str]:
    global _search_action_cache  # noqa: PLW0603
    if _search_action_cache:
        return _search_action_cache
    page = http_text(f"{BASE}/")
    runtime_url = _match(
        r'src="([^"]*webpack-[^"]+\.js)"', page)
    if runtime_url:
        runtime = http_text(urllib.parse.urljoin(BASE, runtime_url))
        chunk_hash = _match(
            rf'{SEARCH_CHUNK_ID}:"([0-9a-f]+)"', runtime)
        if chunk_hash:
            chunk_url = (f"{BASE}/_next/static/chunks/"
                         f"{SEARCH_CHUNK_ID}.{chunk_hash}.js")
            chunk = http_text(chunk_url)
            action = _match(
                r'createServerReference\("([0-9a-f]{20,})"', chunk)
            if action:
                _search_action_cache = action
                return action
    return None


def _call_search_action(action: str, query: str) -> Dict[str, Any]:
    body = json.dumps([query], ensure_ascii=False)
    headers = {
        "Content-Type": "text/plain;charset=UTF-8",
        "Accept": "text/x-component",
        "Next-Action": action,
    }
    text = http_post_text(f"{BASE}/videos/search", body, headers)
    return _parse_action_response(text)


def site_search(query: str) -> Dict[str, Any]:
    query = _clean_text(query)
    if not query:
        return {}
    action = SEARCH_ACTION_ID
    try:
        result = _call_search_action(action, query)
    except ScraperError:
        result = {}
    if result:
        return result
    discovered = _discover_search_action()
    if discovered and discovered != action:
        try:
            return _call_search_action(discovered, query)
        except ScraperError:
            return {}
    return {}


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    return parse_scene_list(
        site_search(query).get("scenes") or [], limit=limit)


def pick_best(
        items: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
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
    """Convert a Rocco Siffredi actor page into a Stash performer fragment."""
    actor = _rsc_object(html_text, "actor") or {}
    person = _person_object(html_text)
    canonical = _canonical(html_text, url)

    name = _clean_text(person.get("name") or actor.get("name"))
    if not name:
        name = _clean_text(_match(
            r"<h1\b[^>]*>\s*(?:<[^>]+>\s*)*(.*?)</h1>", html_text))
    if not name:
        raise ScraperError("Performer has no name")

    image = _image_url(
        person.get("image") or actor.get("image"), canonical)

    details = _clean_text(person.get("description"))
    if not details:
        details = _clean_text(_match(
            r'<meta\s+name="description"\s+content="([^"]*)"', html_text))

    fragment: Dict[str, Any] = {
        "name": name,
        "url": canonical,
        "image": image,
        "details": details,
    }
    if actor.get("male") in (0, 1):
        fragment["gender"] = "Male" if actor["male"] == 1 else "Female"
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip().rstrip("\\")
    if not text:
        raise ScraperError("Performer URL is empty")
    match = ACTOR_PATH_RE.search(text)
    if match:
        url = f"{BASE}/actor/{match.group('slug')}"
    else:
        slug = re.sub(r"[^A-Za-z0-9]+", "-", _clean_text(text)).strip("-")
        if not slug:
            raise ScraperError(
                f"Could not find a Rocco Siffredi performer in {value!r}")
        url = f"{BASE}/actor/{slug}"
    return parse_performer(http_text(url), url)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean_text(name)
    if not query:
        return []
    wanted = _normalise_title(query)
    entries: List[Dict[str, Any]] = []
    seen = set()
    for actor in site_search(query).get("actors") or []:
        if not isinstance(actor, dict):
            continue
        actor_name = _clean_text(actor.get("name"))
        slug = _clean_text(actor.get("url_name"))
        if not actor_name or not slug:
            continue
        key = slug.casefold()
        if key in seen:
            continue
        seen.add(key)
        entry: Dict[str, Any] = {
            "name": actor_name,
            "url": f"{BASE}/actor/{slug}",
        }
        image = _image_url(actor.get("image"), BASE)
        if image:
            entry["image"] = image
        entries.append(entry)
    matches = []
    for entry in entries:
        normalised = _normalise_title(entry["name"])
        if normalised == wanted:
            rank = 0
        elif normalised.startswith(wanted):
            rank = 1
        elif wanted in normalised:
            rank = 2
        elif normalised in wanted:
            rank = 3
        else:
            continue
        matches.append((rank, entry["name"].casefold(), entry))
    matches.sort(key=lambda item: (item[0], item[1]))
    return [entry for _, _, entry in matches[:limit]]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    entries = search_performers(cleaned)
    for entry in entries:
        try:
            performer = fetch_performer(entry["url"])
        except ScraperError:
            continue
        if _normalise_title(performer.get("name", "")) == _normalise_title(cleaned):
            return performer
    if entries:
        try:
            return fetch_performer(entries[0]["url"])
        except ScraperError:
            pass
    return None


# ---------------------------------------------------------------------------
# Legacy roccosiffredi.com (Gamma/Algolia) support
# ---------------------------------------------------------------------------

OLD_BASE = "https://www.roccosiffredi.com"
OLD_IMAGE_CDN = "https://images03-fame.gammacdn.com"
OLD_TRANSFORM_CDN = "https://transform.gammacdn.com"
OLD_ENV_RE = re.compile(r"window\.env\s*=\s*(\{.*?\});", re.S)
OLD_SCENE_RE = re.compile(
    r"/(?:[a-z]{2}/)?video/(?:[^/?#]+/)*?(?P<id>\d+)(?:[/?#]|$)", re.I)
OLD_GALLERY_RE = re.compile(
    r"/(?:[a-z]{2}/)?photo/(?:[^/?#]+/)*?(?P<id>\d+)(?:[/?#]|$)", re.I)
OLD_PERFORMER_RE = re.compile(
    r"/(?:[a-z]{2}/)?pornstar/(?:view/)?(?:[^/?#]+/)*(?P<id>\d+)(?:[/?#]|$)",
    re.I)
OLD_GROUP_RE = re.compile(
    r"/(?:[a-z]{2}/)?(?:dvd|movie)/(?:[^/?#]+/)*?(?P<id>\d+)(?:[/?#]|$)", re.I)
_old_auth_cache: Optional[Dict[str, str]] = None


def _is_old_site(value: Any) -> bool:
    text = str(value or "")
    return "roccosiffredi.com" in text or "/en/video/" in text or "/en/dvd/" in text


def _old_auth() -> Dict[str, str]:
    global _old_auth_cache  # noqa: PLW0603
    if _old_auth_cache is None:
        markup = http_text(f"{OLD_BASE}/en/videos/")
        match = OLD_ENV_RE.search(markup)
        if match:
            try:
                env = json.loads(match.group(1))
            except ValueError:
                env = {}
            algolia = ((env.get("api") or {}).get("algolia") or {})
            if algolia.get("applicationID") and algolia.get("apiKey"):
                _old_auth_cache = {
                    "app_id": str(algolia["applicationID"]),
                    "api_key": str(algolia["apiKey"]),
                }
        if _old_auth_cache is None:
            raise ScraperError("Could not find Algolia credentials on old Rocco Siffredi site")
    return _old_auth_cache


def _old_search(index: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    auth = _old_auth()
    url = (
        f"https://{auth['app_id']}-dsn.algolia.net/1/indexes/"
        f"{urllib.parse.quote(index, safe='')}/query"
    )
    headers = {
        "Content-Type": "application/json",
        "X-Algolia-Application-Id": auth["app_id"],
        "X-Algolia-API-Key": auth["api_key"],
        "Referer": f"{OLD_BASE}/",
        "Origin": OLD_BASE,
        "User-Agent": USER_AGENT,
    }
    body = json.dumps(payload)
    raw = http_post_text(url, body, headers)
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ScraperError(f"Invalid Algolia JSON: {exc}") from exc
    return data if isinstance(data, dict) else {}


def _old_scene_url(hit: Dict[str, Any]) -> str:
    sitename = hit.get("sitename") or "roccosiffredi"
    title = hit.get("url_title") or ""
    clip_id = hit.get("clip_id") or hit.get("objectID") or ""
    if title:
        return f"{OLD_BASE}/en/video/{sitename}/{title}/{clip_id}"
    return f"{OLD_BASE}/en/video/{sitename}/{clip_id}"


def _old_performer_url(hit: Dict[str, Any]) -> str:
    return (
        f"{OLD_BASE}/en/pornstar/view/{hit.get('url_name') or ''}/"
        f"{hit.get('actor_id') or ''}"
    )


def _old_scene_image(hit: Dict[str, Any]) -> Optional[str]:
    pictures = hit.get("pictures")
    if not isinstance(pictures, dict):
        return None
    best = None
    for group in ("nsfw", "sfw"):
        top = ((pictures.get(group) or {}).get("top") or {})
        if isinstance(top, dict):
            for value in top.values():
                if value:
                    best = str(value)
    if not best:
        for key in ("1920x1080", "1280x720", "960x544", "485x270", "307x224"):
            if pictures.get(key):
                best = str(pictures[key])
                break
    if not best:
        return None
    return f"{OLD_IMAGE_CDN}/movies{best}" if best.startswith("/") else best


def _old_performer_image(hit: Dict[str, Any]) -> Optional[str]:
    pictures = hit.get("pictures")
    if not isinstance(pictures, dict) or not pictures:
        return None
    value = list(pictures.values())[-1]
    if not value:
        return None
    return f"{OLD_IMAGE_CDN}/actors{value}" if str(value).startswith("/") else str(value)


def _old_height_to_cm(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    match = re.match(r"(\d+)\s*['\u2032]\s*(\d+)", text)
    if match:
        return round((int(match.group(1)) * 12 + int(match.group(2))) * 2.54)
    match = re.match(r"(\d+)\s*cm", text, re.I)
    return int(match.group(1)) if match else None


def _old_weight_to_kg(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    match = re.match(r"(\d+(?:\.\d+)?)\s*lbs?", text, re.I)
    if match:
        return round(float(match.group(1)) * 0.45359237)
    match = re.match(r"(\d+(?:\.\d+)?)\s*kg", text, re.I)
    return round(float(match.group(1))) if match else None


def _old_studio(hit: Dict[str, Any]) -> Optional[Dict[str, str]]:
    name = _clean_text(
        hit.get("studio_name") or (hit.get("mainChannel") or {}).get("name")
        or hit.get("sitename_pretty"))
    return {"name": name} if name else None


def _old_parse_scene(hit: Dict[str, Any], source_url: Optional[str] = None) -> Dict[str, Any]:
    clip_id = str(hit.get("clip_id") or "").strip()
    title = _clean_text(hit.get("title"))
    if not clip_id or not title:
        raise ScraperError("Old Rocco Siffredi scene has no id or title")
    details = _clean_text(hit.get("description")) or None
    performers = []
    for actor in hit.get("actors") or []:
        if isinstance(actor, dict) and _clean_text(actor.get("name")):
            ref = {"name": _clean_text(actor.get("name"))}
            if actor.get("url_name") and actor.get("actor_id"):
                ref["url"] = _old_performer_url(actor)
            performers.append(ref)
    tags = []
    for item in hit.get("categories") or []:
        if isinstance(item, dict):
            tags.append(item.get("name") or "")
        elif item:
            tags.append(str(item))
    tags.extend(str(value) for value in hit.get("content_tags") or [])
    tag_names = _dedupe(tags)
    duration = hit.get("length")
    if not isinstance(duration, int):
        duration = _parse_duration(hit.get("clip_length"))
    return {
        key: value for key, value in {
            "title": title,
            "code": clip_id,
            "url": source_url or _old_scene_url(hit),
            "date": hit.get("release_date"),
            "image": _old_scene_image(hit),
            "details": details,
            "duration": duration if duration and duration >= 10 else None,
            "studio": _old_studio(hit),
            "performers": performers,
            "tags": _normalise_tag_list([{"name": n} for n in tag_names]),
        }.items() if value not in (None, "", [], {})
    }


def _old_parse_performer(hit: Dict[str, Any], source_url: Optional[str] = None) -> Dict[str, Any]:
    name = _clean_text(hit.get("name"))
    if not name:
        raise ScraperError("Old Rocco Siffredi performer has no name")
    attrs = hit.get("attributes") or {}
    height = _old_height_to_cm(attrs.get("height"))
    weight = _old_weight_to_kg(attrs.get("weight"))
    return {
        key: value for key, value in {
            "name": name,
            "url": source_url or (
                _old_performer_url(hit)
                if hit.get("url_name") and hit.get("actor_id") else None),
            "image": _old_performer_image(hit),
            "details": _clean_text(hit.get("description")) or None,
            "gender": str(hit.get("gender") or "").upper() or None,
            "aliases": _clean_text(attrs.get("alternate_names")) or None,
            "eye_color": _clean_text(attrs.get("eye_color")) or None,
            "hair_color": _clean_text(attrs.get("hair_color")) or None,
            "ethnicity": _clean_text(attrs.get("ethnicity")) or None,
            "height": str(height) if height else None,
            "weight": str(weight) if weight else None,
            "country": _clean_text(attrs.get("home")) or None,
        }.items() if value not in (None, "", [], {})
    }


def _old_parse_gallery(hit: Dict[str, Any], source_url: Optional[str] = None) -> Dict[str, Any]:
    title = _clean_text(hit.get("photoset_name") or hit.get("title"))
    if not title:
        raise ScraperError("Old Rocco Siffredi gallery has no title")
    set_id = hit.get("set_id") or hit.get("photoset_id")
    url = source_url or (
        f"{OLD_BASE}/en/photo/{hit.get('url_title') or ''}/{set_id or ''}")
    picture = hit.get("picture")
    image = None
    if picture:
        image = (str(picture) if str(picture).startswith("http")
                 else f"{OLD_TRANSFORM_CDN}/photo_set{picture}")
    gallery: Dict[str, Any] = {
        "title": title,
        "url": url,
        "date": hit.get("date_online") or hit.get("release_date"),
        "image": image,
    }
    if set_id:
        gallery["code"] = str(set_id)
    if details := _clean_text(hit.get("description")):
        gallery["details"] = details
    if studio := _old_studio(hit):
        gallery["studio"] = studio
    performers = []
    for actor in hit.get("actors") or []:
        if isinstance(actor, dict) and _clean_text(actor.get("name")):
            ref = {"name": _clean_text(actor.get("name"))}
            if actor.get("url_name") and actor.get("actor_id"):
                ref["url"] = _old_performer_url(actor)
            performers.append(ref)
    if performers:
        gallery["performers"] = performers
    tags = []
    for item in hit.get("categories") or []:
        if isinstance(item, dict):
            tags.append(item.get("name") or "")
        elif item:
            tags.append(str(item))
    if tag_names := _dedupe(tags):
        gallery["tags"] = _normalise_tag_list(
            [{"name": name} for name in tag_names])
    directors = [item.get("name") for item in hit.get("directors") or []
                 if isinstance(item, dict) and item.get("name")]
    if directors:
        gallery["photographer"] = ", ".join(directors)
    return {k: v for k, v in gallery.items() if v not in (None, "", [], {})}


def _old_parse_group(hit: Dict[str, Any], source_url: Optional[str] = None) -> Dict[str, Any]:
    title = _clean_text(hit.get("title"))
    if not title:
        raise ScraperError("Old Rocco Siffredi group has no title")
    movie_id = str(hit.get("movie_id") or "")
    dates = []
    try:
        scenes = _old_search("all_scenes", {
            "query": "", "filters": f"movie_id:{movie_id}", "hitsPerPage": 100,
            "attributesToHighlight": [], "attributesToRetrieve": ["release_date"],
        })
        dates = [str(h.get("release_date")) for h in scenes.get("hits") or []
                 if isinstance(h, dict) and h.get("release_date")]
    except ScraperError:
        pass
    group: Dict[str, Any] = {
        "name": title,
        "url": source_url or (
            f"{OLD_BASE}/en/dvd/{hit.get('url_title') or ''}/{movie_id}"),
        "date": max(dates) if dates else hit.get("date_created"),
    }
    if details := _clean_text(hit.get("description")):
        group["synopsis"] = details
    if studio := _old_studio(hit):
        group["studio"] = studio
    if isinstance(hit.get("length"), int) and hit["length"] > 0:
        group["duration"] = str(hit["length"])
    directors = [item.get("name") for item in hit.get("directors") or []
                 if isinstance(item, dict) and item.get("name")]
    if directors:
        group["director"] = ", ".join(directors)
    if cover := hit.get("cover_path"):
        group["front_image"] = (
            f"{OLD_TRANSFORM_CDN}/movies{cover}_front_400x625.jpg"
            "?width=450&height=636")
        group["back_image"] = (
            f"{OLD_TRANSFORM_CDN}/movies{cover}_back_400x625.jpg"
            "?width=450&height=636")
    return {k: v for k, v in group.items() if v not in (None, "", [], {})}


def _old_id(value: Any, pattern: re.Pattern) -> str:
    text = str(value or "").strip()
    if re.fullmatch(r"\d+", text):
        return text
    match = pattern.search(text)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find an old Rocco Siffredi id in {value!r}")


def fetch_old_scene(value: Any) -> Dict[str, Any]:
    clip_id = _old_id(value, OLD_SCENE_RE)
    data = _old_search("all_scenes", {
        "query": "", "filters": f"clip_id:{clip_id}", "hitsPerPage": 1,
        "attributesToHighlight": [],
    })
    hits = [h for h in data.get("hits") or [] if isinstance(h, dict)]
    if not hits:
        raise ScraperError(f"Old Rocco Siffredi scene {clip_id} was not found")
    source = str(value).strip() if str(value or "").startswith("http") else None
    return _old_parse_scene(hits[0], source)


def search_old_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return []
    data = _old_search("all_scenes", {
        "query": cleaned, "hitsPerPage": max(1, min(limit * 3, 100)),
        "attributesToHighlight": [],
    })
    results = []
    for hit in data.get("hits") or []:
        if not isinstance(hit, dict):
            continue
        if "roccosiffredi" not in (hit.get("availableOnSite") or [hit.get("sitename")]):
            continue
        results.append(_old_parse_scene(hit))
        if len(results) >= limit:
            break
    return results


def fetch_old_gallery(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if "/video/" in text:
        clip_id = _old_id(text, OLD_SCENE_RE)
        data = _old_search("all_scenes", {
            "query": "", "filters": f"clip_id:{clip_id}", "hitsPerPage": 1,
            "attributesToHighlight": [],
        })
        hits = data.get("hits") or []
        if not hits:
            raise ScraperError(f"Old Rocco Siffredi scene {clip_id} was not found")
        scene = hits[0]
        set_id = scene.get("photoset_id")
        if set_id:
            hit = _old_gallery_by_set(str(set_id))
            if hit:
                return _old_parse_gallery(hit, text if text.startswith("http") else None)
        return _old_parse_gallery(scene, text if text.startswith("http") else None)
    set_id = _old_id(text, OLD_GALLERY_RE)
    hit = _old_gallery_by_set(set_id)
    if not hit:
        raise ScraperError(f"Old Rocco Siffredi gallery {set_id} was not found")
    return _old_parse_gallery(hit, text if text.startswith("http") else None)


def _old_gallery_by_set(set_id: str) -> Optional[Dict[str, Any]]:
    data = _old_search("all_photosets", {
        "query": "", "filters": f"set_id:{set_id}", "hitsPerPage": 1,
        "attributesToHighlight": [],
    })
    hits = [h for h in data.get("hits") or [] if isinstance(h, dict)]
    return hits[0] if hits else None


def fetch_old_group(value: Any) -> Dict[str, Any]:
    movie_id = _old_id(value, OLD_GROUP_RE)
    data = _old_search("all_movies", {
        "query": "", "filters": f"movie_id:{movie_id}", "hitsPerPage": 1,
        "attributesToHighlight": [],
    })
    hits = [h for h in data.get("hits") or [] if isinstance(h, dict)]
    if not hits:
        raise ScraperError(f"Old Rocco Siffredi group {movie_id} was not found")
    source = str(value).strip() if str(value or "").startswith("http") else None
    return _old_parse_group(hits[0], source)


def fetch_old_performer(value: Any) -> Dict[str, Any]:
    actor_id = _old_id(value, OLD_PERFORMER_RE)
    data = _old_search("all_actors_latest_desc", {
        "query": "", "filters": f"actor_id:{actor_id}", "hitsPerPage": 1,
        "attributesToHighlight": [],
    })
    hits = [h for h in data.get("hits") or [] if isinstance(h, dict)]
    if not hits:
        raise ScraperError(f"Old Rocco Siffredi performer {actor_id} was not found")
    source = str(value).strip() if str(value or "").startswith("http") else None
    return _old_parse_performer(hits[0], source)


def search_old_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return []
    data = _old_search("all_actors_latest_desc", {
        "query": cleaned, "hitsPerPage": max(1, min(limit * 3, 100)),
        "attributesToHighlight": [],
    })
    results = []
    for hit in data.get("hits") or []:
        if not isinstance(hit, dict):
            continue
        results.append(_old_parse_performer(hit))
        if len(results) >= limit:
            break
    return results


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and _is_old_site(url):
        if OLD_SCENE_RE.search(url):
            return fetch_old_scene(url)
    if url and SCENE_PATH_RE.search(url):
        return fetch_scene(url)

    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    result = scene_for_title(title) or {}
    if result:
        return result
    try:
        old = search_old_scenes(title, limit=5)
    except ScraperError:
        old = []
    if old:
        best = pick_best(old, clean_title(title))
        return fetch_old_scene(str(best.get("url") or old[0].get("url") or ""))
    return {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and _is_old_site(url):
        if OLD_PERFORMER_RE.search(url):
            return fetch_old_performer(url)
    if url and ACTOR_PATH_RE.search(url):
        return fetch_performer(url)
    name = str(payload.get("name") or "")
    if not name:
        return {}
    result = performer_for_name(name)
    if result:
        return result
    try:
        old = search_old_performers(name, limit=1)
    except ScraperError:
        old = []
    if old:
        return fetch_old_performer(str(old[0].get("url") or old[0].get("name") or ""))
    return {}


def _old_gallery_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and (OLD_GALLERY_RE.search(url) or OLD_SCENE_RE.search(url)):
        return fetch_old_gallery(url)
    title = str(payload.get("title") or "")
    if title:
        results = search_old_scenes(title, limit=5)
        if results:
            return fetch_old_gallery(str(results[0].get("url") or ""))
    return {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    url = str(payload.get("url") or "")
    if action == "sceneByURL":
        return fetch_old_scene(url) if _is_old_site(url) else fetch_scene(url)
    if action == "sceneByName":
        name = str(payload.get("name") or "")
        results = search_scenes(name, limit=20)
        if not results:
            try:
                results = search_old_scenes(name, limit=20)
            except ScraperError:
                results = []
        return results
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return (
            fetch_old_performer(url) if _is_old_site(url)
            else fetch_performer(url)
        )
    if action == "performerByName":
        name = str(payload.get("name") or "")
        results = search_performers(name, limit=20)
        if not results:
            try:
                results = search_old_performers(name, limit=20)
            except ScraperError:
                results = []
        return results
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    if action == "galleryByURL":
        if _is_old_site(url):
            return fetch_old_gallery(url)
        raise ScraperError("Gallery scraping is only available for roccosiffredi.com")
    if action == "galleryByFragment":
        return _old_gallery_from_fragment(payload)
    if action == "groupByURL":
        if _is_old_site(url):
            return fetch_old_group(url)
        raise ScraperError("Group scraping is only available for roccosiffredi.com")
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
    if ACTOR_PATH_RE.search(str(args.target)):
        result = fetch_performer(args.target)
    else:
        result = performer_for_name(args.target)
        if not result:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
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
        description=(
            "Scrape roccosiffredifilms.com metadata "
            "(Stash-compatible fragments)."))
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: ROCCOSIFFREDIFILMS_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment", "galleryByURL", "galleryByFragment",
            "groupByURL",
        ],
        help=("Run as a Stash script scraper: read JSON on stdin, write JSON "
              "on stdout"))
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


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603
    parser = build_parser()
    args = parser.parse_args(argv)
    _proxy_override = args.proxy
    try:
        if args.stash:
            raw = sys.stdin.read()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                # Stash can send a performer URL that ends in a literal
                # backslash, which produces an unterminated JSON string.
                match = re.search(r'"url"\s*:\s*"(.*?)"\s*\}', raw, re.S)
                if not match:
                    raise
                payload = {"url": match.group(1).replace("\\\\", "\\")}
            if not isinstance(payload, dict):
                raise ScraperError("Stash input must be a JSON object")
            search_action = args.stash.endswith("ByName")
            try:
                result = stash_action(args.stash, payload)
            except Exception as exc:
                print(f"error: {exc}", file=sys.stderr)
                result = [] if search_action else {}
            print(json.dumps(_stash_result(result if result is not None
                             else ([] if search_action else {})), ensure_ascii=False))
            return 0
        if not getattr(args, "func", None):
            parser.print_help()
            return 2
        return args.func(args)
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except (BrokenPipeError, KeyboardInterrupt):
        return 130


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
    raise SystemExit(main())

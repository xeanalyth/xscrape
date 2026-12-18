#!/usr/bin/env python3
"""Scrape scene and performer metadata from bigfuck.tv.

BigFuck is an Astro-rendered tube site.  Scene pages live at
``/video/<id>/<slug>/`` (embed pages at ``/embed/<id>/<slug>``) and expose a
schema.org ``VideoObject`` plus the player island props with the signed MP4
and HLS media URLs.  Performer pages live at ``/stars/<slug>/`` and carry a
``ProfilePage`` JSON-LD ``Person``.  Search results live at ``/s/<query>/``.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``), which reads one
  JSON fragment from stdin and writes one JSON fragment (or array of fragments)
  to stdout.

Proxy support follows the environment Stash runs in: ``BIGFUCK_PROXY`` (or
``--proxy``) overrides, then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or lower case).
``NO_PROXY`` is honoured for environment proxies.
"""

from __future__ import annotations

import argparse
import datetime as _dt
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
from xscrape_common.tags import (
    normalise_tag_list as _normalise_tag_list,
    normalise_tag_name as _normalise_tag_name,
)
from xscrape_common.index import run_index_cli
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://bigfuck.tv"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "BIGFUCK_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 40

SCENE_PATH_RE = re.compile(
    r"^/(?:video|embed)/(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?/?", re.I)
PERFORMER_PATH_RE = re.compile(r"^/stars/(?P<slug>[^/?#]+)/?", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"\s*(?:[|—–-]\s*(?:Free Porn Video\s*\|?\s*)?)?\b"
    r"(?:www\s*[.\-]?\s*)?big\s*fuck(?:\s*[.\-]?\s*(?:tv|com))?\b"
    r"\s*[\)\]\}]*\s*",
    re.I,
)
GENERIC_DESCRIPTION_RE = re.compile(
    r"(?i)^watch\s.+?\s+on\s+bigfuck\.tv\s+and\s+check\s+out\s+more\s+"
    r"related\s+free\s+sex\s+videos")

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
    "lebanon": "LB",
    "israel": "IL",
    "egypt": "EG",
    "morocco": "MA",
    "iran": "IR",
    "iraq": "IQ",
    "syria": "SY",
    "jordan": "JO",
    "saudi arabia": "SA",
    "united arab emirates": "AE",
    "pakistan": "PK",
    "bangladesh": "BD",
    "sri lanka": "LK",
    "nepal": "NP",
    "indonesia": "ID",
    "malaysia": "MY",
    "singapore": "SG",
    "hong kong": "HK",
    "taiwan": "TW",
    "croatia": "HR",
    "serbia": "RS",
    "slovakia": "SK",
    "slovenia": "SI",
    "bulgaria": "BG",
    "estonia": "EE",
    "latvia": "LV",
    "lithuania": "LT",
    "belarus": "BY",
    "kazakhstan": "KZ",
    "chile": "CL",
    "peru": "PE",
    "ecuador": "EC",
    "uruguay": "UY",
    "paraguay": "PY",
    "cuba": "CU",
    "dominican republic": "DO",
    "puerto rico": "PR",
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP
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
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset BIGFUCK_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")

    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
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
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set BIGFUCK_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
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
                "proxy variables")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _clean_details(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line).strip() or None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _meta(markup: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", markup or "", re.I):
        key = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if key == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = _html.unescape(str(value or "")).strip()
    if not text or text.startswith("data:"):
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _canonical_url(markup: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", markup or "", re.I):
        rel = (_attr(tag, "rel") or "").casefold()
        if "canonical" in rel.split():
            href = _attr(tag, "href")
            if href:
                return _absolute_url(href, fallback) or fallback
    return _absolute_url(_meta(markup, "og:url") or "", fallback) or fallback


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    if re.fullmatch(r"\d+", text):
        return int(text) or None
    iso = re.fullmatch(
        r"P(?:(\d+(?:\.\d+)?)D)?"
        r"(?:T(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?"
        r"(?:(\d+(?:\.\d+)?)S)?)?",
        text, re.I)
    if iso and any(iso.groups()):
        days, hours, minutes, seconds = (
            float(part or 0) for part in iso.groups())
        return int(days * 86400 + hours * 3600 + minutes * 60 + seconds) or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    units = {
        "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
        "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
        "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    }
    parts = re.findall(
        r"(\d+(?:\.\d+)?)\s*"
        r"(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
        text, re.I)
    if parts:
        total = sum(float(amount) * units[unit.lower()] for amount, unit in parts)
        return int(total) or None
    return None


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        year, month, day = (int(part) for part in match.groups())
        try:
            return _dt.date(year, month, day).isoformat()
        except ValueError:
            pass
    return None


def _parse_relative_date(
        value: Any, today: Optional[_dt.date] = None) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    lowered = text.casefold()
    if lowered in {"today", "just now"}:
        return today.isoformat()
    if lowered == "yesterday":
        return (today - _dt.timedelta(days=1)).isoformat()
    match = re.search(
        r"\b(\d+|an?|one)\s+"
        r"(second|minute|hour|day|week|month|year)s?\s+ago\b",
        lowered)
    if not match:
        return None
    amount_text, unit = match.groups()
    amount = 1 if amount_text in {"a", "an", "one"} else int(amount_text)
    moments = {
        "second": _dt.timedelta(seconds=amount),
        "minute": _dt.timedelta(minutes=amount),
        "hour": _dt.timedelta(hours=amount),
        "day": _dt.timedelta(days=amount),
        "week": _dt.timedelta(weeks=amount),
        "month": _dt.timedelta(days=30 * amount),
        "year": _dt.timedelta(days=365 * amount),
    }
    return (today - moments[unit]).isoformat()


def _split_list(value: Any) -> List[str]:
    if isinstance(value, str):
        raw = re.split(r",", value)
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raw = []
    result = []
    seen = set()
    for item in raw:
        name = _clean_text(item)
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(name)
    return result


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


def _clean_title(value: Any) -> str:
    text = EXTENSION_RE.sub("", str(value or "").strip())
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    return " ".join(text.split()).strip(" -|:")


def _normalize_title(value: Any) -> str:
    cleaned = str(value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def _country_code(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    key = text.casefold()
    if key in COUNTRY_MAP:
        return COUNTRY_MAP[key]
    if re.fullmatch(r"[A-Za-z]{2}", text):
        return text.upper()
    return None


# ---------------------------------------------------------------------------
# JSON-LD and Astro player helpers
# ---------------------------------------------------------------------------


def _json_ld_nodes(markup: str) -> List[Dict[str, Any]]:
    nodes: List[Dict[str, Any]] = []
    for match in re.finditer(
        r'<script\b[^>]*\btype\s*=\s*'
        r'(?:["\']application/ld\+json["\']|application/ld\+json)[^>]*>'
        r"(.*?)</script>",
        markup or "",
        re.S | re.I,
    ):
        try:
            data = json.loads(_html.unescape(match.group(1)).strip())
        except (TypeError, ValueError):
            continue
        stack = [data]
        while stack:
            node = stack.pop(0)
            if isinstance(node, list):
                stack.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            nodes.append(node)
            stack.extend(node.values())
    return nodes


def _type_values(node: Dict[str, Any]) -> List[str]:
    value = node.get("@type")
    if isinstance(value, list):
        return [str(item).casefold() for item in value]
    return [str(value or "").casefold()]


def _find_node(markup: str, type_name: str) -> Dict[str, Any]:
    wanted = type_name.casefold()
    for node in _json_ld_nodes(markup):
        if wanted in _type_values(node):
            return node
    return {}


def _person_lookup(markup: str) -> Dict[str, Dict[str, Any]]:
    people: Dict[str, Dict[str, Any]] = {}
    for node in _json_ld_nodes(markup):
        if "person" not in _type_values(node):
            continue
        name = _clean_text(node.get("name"))
        if not name:
            continue
        identifier = _clean_text(node.get("@id"))
        if identifier:
            people[identifier] = node
    return people


def _unwrap_astro(value: Any) -> Any:
    """Flatten Astro's ``[0, value]`` / ``[1, [items]]`` island encoding."""
    if isinstance(value, list):
        if len(value) == 2 and value[0] in (0, 1):
            return _unwrap_astro(value[1])
        return [_unwrap_astro(item) for item in value]
    if isinstance(value, dict):
        return {key: _unwrap_astro(item) for key, item in value.items()}
    return value


def _astro_gallery(markup: str) -> Dict[str, Any]:
    """Read the GalleryPlayer island props from a scene or embed page."""
    for match in re.finditer(r"<astro-island\b([^>]*)>", markup or "",
                             re.S | re.I):
        attrs = match.group(1)
        component = _attr(attrs, "component-url") or ""
        raw_props = _attr(attrs, "props")
        if not raw_props:
            continue
        if "galleryplayer" not in component.casefold() and \
                '"gallery"' not in raw_props[:200]:
            continue
        try:
            data = json.loads(raw_props)
        except (TypeError, ValueError):
            continue
        data = _unwrap_astro(data)
        if not isinstance(data, dict):
            continue
        gallery = data.get("gallery")
        if isinstance(gallery, dict):
            return gallery
    return {}


def _container_data(markup: str, attr_value: str) -> str:
    match = re.search(
        rf'<div\b[^>]*\bdata-attr\s*=\s*["\']{re.escape(attr_value)}["\'][^>]*>'
        r"(.*?)(?:<template\b|</section>)",
        markup or "", re.S | re.I)
    return match.group(1) if match else ""


def _anchors(markup: str, href_part: str, base: str) -> List[Dict[str, str]]:
    results = []
    seen = set()
    for match in re.finditer(
            r"<a\b([^>]*)>(.*?)</a>", markup or "", re.S | re.I):
        href = _attr(match.group(0), "href")
        if not href or href_part not in href:
            continue
        name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
        if not name:
            name = _clean_text(_attr(match.group(0), "title"))
        url = _absolute_url(href, base)
        if not name or not url:
            continue
        key = url.casefold()
        if key in seen:
            continue
        seen.add(key)
        results.append({"name": name, "url": url})
    return results


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def _is_host(value: Any) -> bool:
    host = (urllib.parse.urlsplit(str(value or "")).hostname or "").casefold()
    return host == "bigfuck.tv" or host.endswith(".bigfuck.tv")


def scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if "://" not in text and not text.startswith("/"):
        text = "https://" + text
    absolute = _absolute_url(text, BASE + "/") or text
    if not _is_host(absolute):
        raise ScraperError(f"Not a bigfuck.tv URL: {value!r}")
    match = SCENE_PATH_RE.match(urllib.parse.urlsplit(absolute).path or "")
    if not match:
        raise ScraperError(f"Not a BigFuck scene URL: {value!r}")
    if (urllib.parse.urlsplit(absolute).path or "").startswith("/embed/"):
        return absolute
    video_id = match.group("id")
    slug = match.group("slug")
    if slug:
        return f"{BASE}/video/{video_id}/{slug}/"
    return f"{BASE}/video/{video_id}/"


def _slugify(value: Any) -> str:
    text = str(value or "").replace("&", " and ")
    text = re.sub(r"['\u2019]", "", text)
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if "://" in text or text.startswith("/"):
        absolute = _absolute_url(text, BASE + "/") or text
        if not _is_host(absolute):
            raise ScraperError(f"Not a bigfuck.tv URL: {value!r}")
        path = urllib.parse.urlsplit(absolute).path or ""
        match = PERFORMER_PATH_RE.match(path)
        if not match:
            raise ScraperError(f"Not a BigFuck performer URL: {value!r}")
        return f"{BASE}/stars/{match.group('slug')}/"
    slug = text.strip("/")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", slug):
        slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a BigFuck performer in {value!r}")
    return f"{BASE}/stars/{slug}/"


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def _scene_duration(markup: str, video: Dict[str, Any],
                    gallery: Dict[str, Any]) -> Optional[int]:
    for candidate in (video.get("duration"), gallery.get("duration"),
                      _meta(markup, "video:duration")):
        duration = _parse_duration(candidate)
        if duration:
            return duration
    return None


def _scene_tags(markup: str, video: Dict[str, Any]) -> List[Dict[str, str]]:
    names: List[str] = []
    genre = video.get("genre")
    if isinstance(genre, str):
        names.extend(_split_list(genre))
    elif isinstance(genre, list):
        names.extend(_split_list(genre))
    names.extend(_split_list(video.get("keywords")))
    if not names:
        related = _container_data(markup, "related-tags")
        for anchor in _anchors(related, "/tags/", BASE + "/"):
            names.append(anchor["name"])
    return _normalise_tag_list(names)


def _scene_performers(markup: str, video: Dict[str, Any],
                      base: str) -> List[Dict[str, str]]:
    people = _person_lookup(markup)
    actors = video.get("actor") or []
    if isinstance(actors, dict):
        actors = [actors]
    performers: List[Dict[str, str]] = []
    seen = set()
    for actor in actors:
        if not isinstance(actor, dict):
            continue
        identifier = _clean_text(actor.get("@id"))
        node = people.get(identifier) if identifier else None
        if node:
            actor = {**node, **{k: v for k, v in actor.items() if v}}
        name = _clean_text(actor.get("name"))
        if not name:
            continue
        raw_url = actor.get("url") or identifier
        if raw_url and "#" in raw_url:
            raw_url = raw_url.split("#", 1)[0]
        url = _absolute_url(raw_url, base)
        key = (name.casefold(), (url or "").casefold())
        if key in seen:
            continue
        seen.add(key)
        item = {"name": name}
        if url:
            item["url"] = url
        performers.append(item)
    if not performers:
        related = _container_data(markup, "related-tags")
        for anchor in _anchors(related, "/stars/", base):
            model = {"name": anchor["name"], "url": anchor["url"]}
            if model["name"].casefold() in {
                    item["name"].casefold() for item in performers}:
                continue
            performers.append(model)
    return performers


def _scene_studio(video: Dict[str, Any], base: str) -> Optional[Dict[str, str]]:
    author = video.get("author")
    if isinstance(author, list):
        author = author[0] if author else None
    if not isinstance(author, dict):
        return None
    name = _clean_text(author.get("name"))
    if not name or name.casefold() in {"bigfuck.tv", "bigfuck"}:
        return None
    studio = {"name": name}
    url = _absolute_url(author.get("url"), base)
    if url:
        studio["url"] = url
    return studio


def parse_scene(markup: str, url: str,
                today: Optional[_dt.date] = None) -> Dict[str, Any]:
    """Convert a BigFuck scene or embed page into a Stash scene fragment."""
    canonical = _canonical_url(markup, url)
    video = _find_node(markup, "VideoObject")
    gallery = _astro_gallery(markup)

    title = _clean_title(video.get("name")) or _clean_title(gallery.get("title"))
    if not title:
        title = _clean_title(_meta(markup, "og:title"))
    if not title:
        title = _clean_title(_meta(markup, "twitter:title"))
    if not title:
        h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", markup or "", re.S | re.I)
        title = _clean_title(re.sub(r"<[^>]+>", " ", h1.group(1))) if h1 else ""
    if not title:
        raise ScraperError("Scene has no title")

    image = (
        _absolute_url(video.get("thumbnailUrl"), canonical)
        or _absolute_url(gallery.get("posterUrl"), canonical)
        or _absolute_url(_meta(markup, "og:image"), canonical)
    )
    duration = _scene_duration(markup, video, gallery)
    date = _parse_date(video.get("uploadDate")) or _parse_relative_date(
        _meta(markup, "video:release_date") or "", today)

    details = _clean_details(video.get("description"))
    if details and GENERIC_DESCRIPTION_RE.match(details):
        details = None

    path_match = SCENE_PATH_RE.match(
        urllib.parse.urlsplit(canonical).path or "")
    url_id = path_match.group("id") if path_match else ""
    slug = path_match.group("slug") if path_match else None

    fragment = {
        "title": title,
        "url": canonical,
        "date": date,
        "image": image,
        "duration": duration,
        "details": details,
        "studio": _scene_studio(video, canonical),
        "performers": _scene_performers(markup, video, canonical),
        "tags": _scene_tags(markup, video),
    }
    if url_id.isdigit():
        fragment["code"] = url_id
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    return parse_scene(http_text(url), url)


def parse_scene_list(markup: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Parse scene cards from a BigFuck search or listing page."""
    scenes: List[Dict[str, Any]] = []
    seen = set()
    card_re = re.compile(
        r'<article\b[^>]*class="[^"]*\bu-card\b[^"]*"[^>]*>.*?</article>',
        re.S | re.I)
    for match in card_re.finditer(markup or ""):
        card = match.group(0)
        link = re.search(
            r'<a\b[^>]*href="(/video/\d+/[^"#?]+/?)"[^>]*>', card, re.I)
        if not link:
            continue
        href = _absolute_url(link.group(1), BASE + "/")
        if not href or href in seen:
            continue
        title = _clean_text(_attr(link.group(0), "title"))
        if not title:
            title = _clean_text(re.search(
                r'class="u-card-title"[^>]*>(.*?)</div>', card, re.S | re.I)
                .group(1) if re.search(
                    r'class="u-card-title"[^>]*>(.*?)</div>',
                    card, re.S | re.I) else "")
        if not title:
            data_title = _attr(card.split(">", 1)[0], "data-url-title") or ""
            title = re.sub(r"^\d+-", "", data_title).replace("-", " ").strip()
        if not title:
            continue
        seen.add(href)
        image = None
        img = re.search(r"<img\b[^>]*>", card, re.I | re.S)
        if img:
            image = _absolute_url(
                _attr(img.group(0), "src")
                or _attr(img.group(0), "data-src"), BASE + "/")
        duration = _parse_duration(_attr(card.split(">", 1)[0], "data-duration"))
        if not duration:
            chip = re.search(
                r'data-place="media-top-end"[^>]*>\s*([^<]+)', card, re.I)
            if chip:
                duration = _parse_duration(chip.group(1))
        time_match = re.search(
            r'<time\b[^>]*datetime="([^"]+)"', card, re.I)
        date = _parse_date(time_match.group(1)) if time_match else None
        scenes.append(_without_empty({
            "title": title,
            "url": href,
            "image": image,
            "duration": duration,
            "date": date,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: Optional[int] = 20) -> List[Dict[str, Any]]:
    cleaned = _clean_title(title)
    if not cleaned:
        return []
    url = f"{BASE}/s/{urllib.parse.quote(cleaned, safe='')}/"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    return parse_scene_list(markup, limit=limit)


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(
        list(scenes), title, normalise=_normalize_title, keys=("title",))


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = _clean_title(title)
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


def _person_from_markup(markup: str, url: str) -> Dict[str, Any]:
    canonical = _canonical_url(markup, url)
    person = {}
    for node in _json_ld_nodes(markup):
        types = _type_values(node)
        if "profilepage" in types:
            entity = node.get("mainEntity")
            if isinstance(entity, dict) and "person" in _type_values(entity):
                person = entity
                break
    if not person:
        for node in _json_ld_nodes(markup):
            if "person" in _type_values(node) and _clean_text(node.get("name")):
                person = node
                break
    name = _clean_text(person.get("name"))
    if not name:
        raise ScraperError("Performer has no name")

    aliases = person.get("alternateName")
    if isinstance(aliases, list):
        aliases = ", ".join(_clean_text(item) for item in aliases if item)
    aliases = _clean_text(aliases) or None

    details = _clean_details(person.get("description"))
    if details:
        details = re.sub(r"(?i)^bio\s+", "", details).strip() or None

    gender = _clean_text(person.get("gender"))
    if "/" in gender:
        gender = gender.rsplit("/", 1)[-1]
    if gender:
        gender = gender.capitalize()

    birthdate = _parse_date(person.get("birthDate"))
    birthplace = person.get("birthPlace")
    country = None
    if isinstance(birthplace, dict):
        country = _country_code(birthplace.get("name"))
    nationality = person.get("nationality")
    if not country and isinstance(nationality, dict):
        country = _country_code(nationality.get("name"))

    height = None
    height_data = person.get("height")
    if isinstance(height_data, dict):
        value = height_data.get("value")
        unit = _clean_text(height_data.get("unitCode")).upper()
        if value not in (None, ""):
            try:
                number = float(value)
                if unit in {"INH", "IN", "INCH"}:
                    height = str(round(number * 2.54))
                elif unit in {"FOT", "FT", "FOOT"}:
                    height = str(round(number * 30.48))
                else:
                    height = str(round(number))
            except (TypeError, ValueError):
                pass

    weight = None
    weight_data = person.get("weight")
    if isinstance(weight_data, dict):
        value = weight_data.get("value")
        unit = _clean_text(weight_data.get("unitCode")).upper()
        if value not in (None, ""):
            try:
                number = float(value)
                if unit in {"LBR", "LB", "LBS"}:
                    weight = str(round(number * 0.45359237))
                else:
                    weight = str(round(number))
            except (TypeError, ValueError):
                pass

    image = person.get("image")
    if isinstance(image, list):
        image = image[0] if image else None
    if isinstance(image, dict):
        image = image.get("url")

    person_url = _absolute_url(person.get("url") or canonical, canonical)
    fragment = {
        "name": name,
        "url": person_url or canonical,
        "image": _absolute_url(image, canonical),
        "aliases": aliases,
        "gender": gender,
        "birthdate": birthdate,
        "country": country,
        "height": height,
        "weight": weight,
        "details": details,
    }
    return _without_empty(fragment)


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    return _person_from_markup(markup, url)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return []
    direct = performer_url_from(cleaned)
    try:
        fragment = parse_performer(http_text(direct), direct)
        if _normalize_title(fragment.get("name", "")) == _normalize_title(cleaned):
            return [fragment][:limit]
    except ScraperError as exc:
        if exc.status not in (404, 410):
            raise
    try:
        markup = http_text(f"{BASE}/s/{urllib.parse.quote(cleaned, safe='')}/")
        fragment = parse_performer(markup, f"{BASE}/")
        if _normalize_title(fragment.get("name", "")) == _normalize_title(cleaned):
            return [fragment][:limit]
    except ScraperError as exc:
        if exc.status not in (404, 410):
            raise
    return []


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    results = search_performers(name)
    return results[0] if results else None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url:
        try:
            parsed_url = _absolute_url(str(url), BASE + "/") or ""
            if _is_host(parsed_url) and SCENE_PATH_RE.match(
                    urllib.parse.urlsplit(parsed_url).path or ""):
                return fetch_scene(parsed_url)
        except ScraperError:
            pass
    title = payload.get("title") or ""
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    fragment = scene_for_title(str(title))
    return fragment or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and "/stars/" in str(url):
        return fetch_performer(url)
    return performer_for_name(str(payload.get("name") or "")) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        name = _clean_title(name) or name
        return search_scenes(name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        name = str(payload.get("name") or "")
        return [
            {key: item[key] for key in ("name", "url", "image") if key in item}
            for item in search_performers(name, limit=20)
        ]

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
    results = search_scenes(_clean_title(args.title) or args.title,
                            limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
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
    print(f"scraped {ok}, skipped {failed}", file=sys.stderr)
    return 0 if ok or not failed else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape BigFuck scene and performer metadata.")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (default: BIGFUCK_PROXY, HTTPS_PROXY, HTTP_PROXY "
             "or ALL_PROXY)")
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment")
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

    batch = sub.add_parser("batch", help="Scrape scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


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


def _index_entries(index_url, _timeout, limit, kind):
    if kind not in {"scene", "auto", "all"}:
        return []
    entries = parse_scene_list(http_text(index_url), limit=limit)
    return [{"url": item["url"], "title": item["title"]} for item in entries]


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(
        argv, __file__, entries_provider=_index_entries)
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


if __name__ == "__main__":
    sys.exit(main())

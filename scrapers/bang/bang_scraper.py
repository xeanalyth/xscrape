#!/usr/bin/env python3
"""Scrape scene, performer, group and gallery metadata from bang.com.

The site runs a server-rendered catalogue shared by ``bang.com``,
``bangpremium.com`` and ``yngr.com``.  Scene and gallery pages expose
OpenGraph tags and a schema.org JSON-LD block; performer pages expose a
``ProfilePage`` JSON-LD ``Person``; DVD pages expose a schema.org ``Movie``.
Titles are searched at ``/search?term=<query>`` (the old ``/videos?term=``
endpoint now answers with a Cloudflare 403).  Search cards only carry the
title, date, thumbnail and URL, so scene name searches hydrate the result pages
to return tags, description, performers and the other scene fields.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``group``, ``gallery``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array) to stdout.

Proxy support follows the environment Stash runs in: ``BANG_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).

The full videos are members-only; scene pages expose only a preview clip, so
this is a Stash metadata scraper with no yt-dlp extractor.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import string
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli
from xscrape_common.titles import pick_best as _pick_best_title

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

BASE = "https://www.bang.com"
SITE_HOSTS = ("bang.com", "bangpremium.com", "yngr.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "BANG_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 40
MAX_SEARCH_HYDRATE = 12
MAX_SEARCH_WORKERS = 4

SCENE_PATH_RE = re.compile(r"/video/(?P<id>[A-Za-z0-9_-]+)(?:/|$|\?)")
GALLERY_PATH_RE = re.compile(r"/photos/(?P<id>[A-Za-z0-9_-]+)(?:/|$|\?)")
PERFORMER_PATH_RE = re.compile(r"/pornstar/(?P<id>[A-Za-z0-9_-]+)(?:/|$|\?)")
GROUP_PATH_RE = re.compile(r"/dvd/(?P<id>[A-Za-z0-9_-]+)(?:/|$|\?)")
ISO_DURATION_RE = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")
PLAYTIME_RE = re.compile(r"Playtime:\s*(\d{1,2}:\d{2}(?::\d{2})?)")
TEXT_DATE_RE = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
    r"\s+(\d{1,2}),\s+(\d{4})\b")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
FACT_LABELS = re.compile(
    r"(Country|Ethnicity|Hair\s*Color|Eye\s*Color)\s*:\s*", re.I)
FACT_KEYS = {
    "country": "country",
    "ethnicity": "ethnicity",
    "haircolor": "hair_color",
    "hair color": "hair_color",
    "eyecolor": "eye_color",
    "eye color": "eye_color",
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP helpers (proxy aware)
# ---------------------------------------------------------------------------


def _proxy() -> Optional[str]:
    if _proxy_override is not None:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _curl_text(url: str, proxy: Optional[str]) -> str:
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-w", "\n__HTTP_STATUS__%{http_code}",
    ]
    if proxy:
        command += ["--proxy", proxy]
    command.append(url)
    try:
        process = subprocess.run(command, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError("curl is required when a proxy is configured") from exc
    stderr = process.stderr.decode("utf-8", "replace").strip()
    stdout = process.stdout.decode("utf-8", "replace")
    if process.returncode != 0:
        detail = stderr or f"exit code {process.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = stdout.rpartition("\n__HTTP_STATUS__")
    status = int(status_text or 0)
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set BANG_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """Fetch a page, preferring curl so SOCKS proxies work too."""
    active_proxy = _proxy() if proxy is None else proxy
    if shutil.which("curl"):
        return _curl_text(url, active_proxy)
    return _urllib_text(url, active_proxy)


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _display_name(value: Any) -> str:
    """Restore the capitalisation the page applies with CSS."""
    text = _clean(value)
    if not text:
        return ""
    if text == text.casefold() and text != "yngr.com":
        text = string.capwords(text)
    if text.casefold() == "yngr.com":
        return "YNGR"
    return text


def _document(markup: str):
    try:
        return lxml_html.fromstring(markup)
    except (ValueError, TypeError) as exc:
        raise ScraperError(f"Could not parse page HTML: {exc}") from exc


def _meta(doc, key: str) -> str:
    values = doc.xpath(
        '//meta[@property=$key or @name=$key]/@content', key=key)
    for value in values:
        cleaned = _clean(value)
        if cleaned:
            return cleaned
    return ""


def _meta_all(doc, key: str) -> List[str]:
    return [
        cleaned for cleaned in (
            _clean(value)
            for value in doc.xpath(
                '//meta[@property=$key or @name=$key]/@content', key=key))
        if cleaned
    ]


def _ld_nodes(doc) -> List[Dict[str, Any]]:
    nodes: List[Dict[str, Any]] = []
    for script in doc.xpath('//script[@type="application/ld+json"]'):
        try:
            data = json.loads(script.text or "")
        except (TypeError, ValueError):
            continue
        items = data.get("@graph") if isinstance(data, dict) else data
        if isinstance(items, dict):
            items = [items]
        for node in items or []:
            if isinstance(node, dict):
                nodes.append(node)
    return nodes


def _ld_of_type(doc, wanted: str) -> Dict[str, Any]:
    for node in _ld_nodes(doc):
        node_type = node.get("@type")
        if node_type == wanted or (
                isinstance(node_type, list) and wanted in node_type):
            return node
    return {}


def _canonical(doc, fallback: str) -> str:
    og_url = _meta(doc, "og:url")
    if og_url.startswith("http"):
        return og_url
    for href in doc.xpath('//link[@rel="canonical"]/@href'):
        href = _clean(href)
        if href.startswith("http"):
            return href
    return _clean(fallback)


def _absolute(value: Any, base: str) -> str:
    text = _clean(value)
    if not text:
        return ""
    return urllib.parse.urljoin(base, text)


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    return any(host == site or host.endswith("." + site) for site in SITE_HOSTS)


def is_scene_url(url: str) -> bool:
    return bool(_host_ok(url) and SCENE_PATH_RE.search(url or ""))


def is_performer_url(url: str) -> bool:
    return bool(_host_ok(url) and PERFORMER_PATH_RE.search(url or ""))


def is_group_url(url: str) -> bool:
    return bool(_host_ok(url) and GROUP_PATH_RE.search(url or ""))


def is_gallery_url(url: str) -> bool:
    return bool(_host_ok(url) and GALLERY_PATH_RE.search(url or ""))


def _iso_duration(value: Any) -> Optional[int]:
    text = _clean(value)
    match = ISO_DURATION_RE.fullmatch(text)
    if not match:
        return None
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    total = hours * 3600 + minutes * 60 + seconds
    return total or None


def _clock_duration(value: Any) -> Optional[int]:
    text = _clean(value).strip("()")
    if not re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", text):
        return None
    parts = [int(part) for part in text.split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def _text_date(markup_or_text: str) -> str:
    match = TEXT_DATE_RE.search(markup_or_text or "")
    if not match:
        return ""
    month = MONTHS[match.group(1).lower()]
    return f"{int(match.group(3)):04d}-{month:02d}-{int(match.group(2)):02d}"


def _iso_date(value: Any) -> str:
    text = _clean(value)
    match = re.match(r"(\d{4}-\d{2}-\d{2})", text)
    return match.group(1) if match else ""


def _strip_url_query(url: str) -> str:
    if not url:
        return ""
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit(parts._replace(query="", fragment=""))


def _scene_image(url: str) -> str:
    """Use the uncensored screenshot rather than the c_ copy."""
    if not url:
        return ""
    parts = urllib.parse.urlsplit(url)
    path = re.sub(r"/c_([^/]+)$", r"/\1", parts.path)
    return urllib.parse.urlunsplit(parts._replace(path=path))


def _paragraphs_starting(doc, prefix: str):
    wanted = prefix.casefold()
    for paragraph in doc.xpath("//p"):
        text = _clean(paragraph.text_content())
        if text.casefold().startswith(wanted):
            yield paragraph


def _performers(doc, base: str,
                ld_actor: Any = None) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()
    for paragraph in _paragraphs_starting(doc, "with:"):
        for link in paragraph.xpath(
                './/a[contains(@href, "/pornstar/")]'):
            href = _absolute(link.get("href"), base)
            name = _clean(link.text_content())
            if not name or not href:
                continue
            key = href.casefold()
            if key in seen:
                continue
            seen.add(key)
            performers.append({"name": name, "url": href})
    if not performers and isinstance(ld_actor, list):
        for actor in ld_actor:
            if not isinstance(actor, dict):
                continue
            name = _clean(actor.get("name"))
            href = _absolute(actor.get("url"), base)
            key = (href or name).casefold()
            if not name or key in seen:
                continue
            seen.add(key)
            entry = {"name": name}
            if href:
                entry["url"] = href
            performers.append(entry)
    elif not performers and isinstance(ld_actor, dict):
        name = _clean(ld_actor.get("name"))
        href = _absolute(ld_actor.get("url"), base)
        if name:
            entry = {"name": name}
            if href:
                entry["url"] = href
            performers.append(entry)
    return performers


def _studio(doc, base: str,
            ld_company: Any = None) -> Optional[Dict[str, Any]]:
    series_original = None
    studio_link = None
    for paragraph in _paragraphs_starting(doc, "in the series:"):
        for link in paragraph.xpath('.//a[contains(@href, "/originals/")]'):
            series_original = link
            break
        if series_original is not None:
            break
    if series_original is not None:
        name = _display_name(series_original.text_content())
        if name:
            return {"name": name}
    for paragraph in _paragraphs_starting(doc, "studio:"):
        for link in paragraph.xpath('.//a[contains(@href, "/studio/")]'):
            studio_link = link
            break
        if studio_link is not None:
            break
    if studio_link is not None:
        name = _display_name(studio_link.text_content())
        href = _absolute(studio_link.get("href"), base)
        if name:
            studio: Dict[str, Any] = {"name": name}
            if href:
                studio["url"] = href
            return studio
    if isinstance(ld_company, dict):
        name = _display_name(ld_company.get("name"))
        if name:
            return {"name": name}
    return None


def _groups(doc, base: str) -> List[Dict[str, str]]:
    groups: List[Dict[str, str]] = []
    seen = set()
    for paragraph in _paragraphs_starting(doc, "movie:"):
        for link in paragraph.xpath('.//a[contains(@href, "/dvd/")]'):
            href = _absolute(link.get("href"), base)
            name = _display_name(link.text_content())
            if not name or not href or href.casefold() in seen:
                continue
            seen.add(href.casefold())
            groups.append({"name": name, "url": href})
    return groups


def _page_tags(doc) -> List[Dict[str, str]]:
    tags = [{"name": name} for name in _meta_all(doc, "video:tag")]
    if not tags:
        tags = [
            {"name": _clean(link.text_content())}
            for link in doc.xpath(
                '//a[contains(@class, "genres")][not(contains(@href, '
                '"related-video="))]')
        ]
    return _normalise_tag_list(tags)


def _drop_empty(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in fragment.items()
        if value not in (None, "", [], {})
    }


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    doc = _document(html_text)
    video_ld = _ld_of_type(doc, "VideoObject")
    canonical = _canonical(doc, url)

    title = _meta(doc, "og:title")
    if not title:
        headings = doc.xpath("//h1")
        if headings:
            title = _clean(headings[0].text_content())
    if not title:
        title = _clean(video_ld.get("name"))
    if not title:
        raise ScraperError("Scene has no title")

    details = (
        _meta(doc, "description")
        or _meta(doc, "twitter:description")
        or _clean(video_ld.get("description"))
    )
    date = (
        _meta(doc, "video:release_date")
        or _iso_date(video_ld.get("datePublished"))
        or _iso_date(video_ld.get("uploadDate"))
    )
    duration = _iso_duration(video_ld.get("duration"))
    if not duration:
        match = PLAYTIME_RE.search(_clean(doc.text_content()))
        if match:
            duration = _clock_duration(match.group(1))
    if not duration:
        for span in doc.xpath('//p[contains(., "Playtime:")]//span'):
            duration = _clock_duration(span.text_content())
            if duration:
                break

    fragment = {
        "title": title,
        "details": details,
        "url": canonical,
        "image": _scene_image(_meta(doc, "og:image")),
        "date": date,
        "duration": duration,
        "tags": _page_tags(doc),
        "performers": _performers(doc, canonical, video_ld.get("actor")),
        "studio": _studio(
            doc, canonical, video_ld.get("productionCompany")),
        "groups": _groups(doc, canonical),
    }
    return _drop_empty(fragment)


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    doc = _document(html_text)
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for card in doc.xpath('//div[contains(@class, "video_container")]'):
        links = card.xpath('.//a[contains(@href, "/video/")]')
        if not links:
            continue
        link = links[0]
        url = _absolute(link.get("href"), BASE + "/")
        if not url or url.casefold() in seen:
            continue
        seen.add(url.casefold())
        title_nodes = (
            link.xpath('.//*[@data-video-title]/text()')
            or link.xpath('.//span[contains(@class, "font-semibold")]/text()')
        )
        title = _clean(" ".join(title_nodes))
        if not title:
            images = card.xpath(".//img/@alt")
            if images:
                title = re.sub(
                    r"^Screenshot (?:from|of) the porn video\s+", "",
                    _clean(images[0]), flags=re.I)
        images = card.xpath(".//img/@src")
        image = _scene_image(_clean(images[0])) if images else ""
        date = _text_date(_clean(card.text_content()))
        duration = None
        raw_duration = link.get("data-videopreview-duration-value")
        if raw_duration and str(raw_duration).isdigit():
            duration = int(raw_duration) or None
        if not duration:
            for node in card.xpath(
                    './/*[contains(@class, "video_duration")]/@data-content'):
                duration = _clock_duration(node)
                if duration:
                    break
        scenes.append(_drop_empty({
            "title": title,
            "url": url,
            "date": date,
            "image": image,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = _clean(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(text):
        raise ScraperError(f"Not a Bang scene URL: {value!r}")
    return parse_scene(http_text(text), text)


def _search_url(title: str) -> str:
    return f"{BASE}/search?" + urllib.parse.urlencode({"term": title})


def _search_query(title: Any) -> str:
    text = _clean(title)
    if EXTENSION_RE.search(text):
        text = EXTENSION_RE.sub("", text)
        text = re.sub(r"[._]+", " ", text)
        text = _clean(text)
    return text


def search_scenes(
        title: str, limit: int = 20,
        max_hydrate: int = MAX_SEARCH_HYDRATE) -> List[Dict[str, Any]]:
    """Search by title and hydrate the leading cards from their scene pages.

    Search cards omit details, tags, performers and studio.  Fetching the
    result pages (concurrently, keeping the search order) gives ``sceneByName``
    the same metadata a URL scrape returns.
    """
    query = _search_query(title)
    if not query:
        return []
    cards = parse_scene_list(http_text(_search_url(query)), limit=limit)
    if not cards:
        return []

    def hydrate(card: Dict[str, Any]) -> Dict[str, Any]:
        url = str(card.get("url") or "")
        if not url:
            return card
        try:
            scene = parse_scene(http_text(url), url)
        except ScraperError:
            return card
        for key in ("title", "url", "date", "image", "duration"):
            if not scene.get(key) and card.get(key):
                scene[key] = card[key]
        return scene

    count = min(len(cards), max(1, max_hydrate))
    head = cards[:count]
    if count > 1 and MAX_SEARCH_WORKERS > 1:
        with ThreadPoolExecutor(
                max_workers=min(MAX_SEARCH_WORKERS, count)) as pool:
            hydrated = list(pool.map(hydrate, head))
    else:
        hydrated = [hydrate(card) for card in head]
    return hydrated + cards[count:]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = _search_query(title)
    if not query:
        return None
    results = search_scenes(query, limit=limit)
    best = _pick_best_title(results, query, keys=("title",))
    return best or None


def _fragment_urls(payload: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    raw = payload.get("urls")
    if isinstance(raw, str):
        urls.append(raw)
    elif isinstance(raw, list):
        urls.extend(str(item) for item in raw if item)
    url = payload.get("url")
    if isinstance(url, str) and url:
        urls.append(url)
    cleaned: List[str] = []
    for item in urls:
        text = _clean(item)
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _filename_title(payload: Dict[str, Any]) -> str:
    files = payload.get("files")
    if isinstance(files, list) and files and isinstance(files[0], dict):
        path = str(files[0].get("path") or "")
        if path:
            name = os.path.basename(path)
            name = EXTENSION_RE.sub("", name)
            return _search_query(name)
    return ""


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_scene_url(url):
            return fetch_scene(url)
    title = _clean(payload.get("title")) or _filename_title(payload)
    if not title:
        return {}
    return scene_for_title(title) or {}


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def _performer_name(doc, person: Dict[str, Any]) -> str:
    name = _clean(person.get("name"))
    if name:
        return name
    for heading in doc.xpath("//h2"):
        text = _clean(heading.text_content())
        if text and text.casefold() != "cookie settings":
            return text
    title = _clean(doc.xpath("string(//title)"))
    return _clean(title.split(" - ", 1)[0])


def _performer_facts(doc) -> Dict[str, str]:
    candidates: List[str] = []
    for div in doc.xpath("//div"):
        text = _clean(div.text_content())
        if not text or len(text) > 240:
            continue
        if not FACT_LABELS.search(text):
            continue
        candidates.append(text)
    if not candidates:
        return {}
    text = min(candidates, key=len)
    matches = list(FACT_LABELS.finditer(text))
    facts: Dict[str, str] = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        value = _clean(text[match.end():end]).strip(" •|,;")
        if not value:
            continue
        key = FACT_KEYS.get(_clean(match.group(1)).casefold())
        if not key:
            continue
        if key == "country" and "," in value:
            value = value.rsplit(",", 1)[-1].strip()
        if value:
            facts[key] = value
    return facts


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    doc = _document(html_text)
    person: Dict[str, Any] = {}
    for node in _ld_nodes(doc):
        if node.get("@type") == "ProfilePage":
            entity = node.get("mainEntity")
            if isinstance(entity, dict) and entity.get("@type") == "Person":
                person = entity
                break
    canonical = _canonical(doc, url)
    name = _performer_name(doc, person)
    if not name:
        raise ScraperError("Performer has no name")
    raw_image = person.get("image") or _meta(doc, "og:image")
    if isinstance(raw_image, dict):
        raw_image = raw_image.get("url") or raw_image.get("contentUrl")
    image = _strip_url_query(_clean(raw_image))
    fragment: Dict[str, Any] = {
        "name": name,
        "url": canonical,
        "image": image,
    }
    fragment.update(_performer_facts(doc))
    return _drop_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = _clean(value)
    if not text:
        raise ScraperError("Performer URL is empty")
    if not is_performer_url(text):
        raise ScraperError(f"Not a Bang performer URL: {value!r}")
    return parse_performer(http_text(text), text)


def parse_performer_list(
        html_text: str, limit: int = 20,
        base: str = BASE + "/") -> List[Dict[str, Any]]:
    doc = _document(html_text)
    performers: List[Dict[str, Any]] = []
    seen = set()
    for link in doc.xpath(
            '//a[@data-turbo-frame="_top"]'
            '[contains(@href, "/pornstar/")]'):
        url = _absolute(link.get("href"), base)
        if not url or not is_performer_url(url):
            continue
        if url.casefold() in seen:
            continue
        spans = link.xpath(
            './/span[contains(@class, "font-semibold")]/text()')
        name = _clean(" ".join(spans))
        if not name:
            images = link.xpath(".//img/@alt")
            name = _clean(images[0]) if images else ""
        if not name:
            continue
        seen.add(url.casefold())
        performers.append({"name": name, "url": url})
        if limit and len(performers) >= limit:
            break
    return performers


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean(name)
    if not query:
        return []
    url = f"{BASE}/pornstars?" + urllib.parse.urlencode({"term": query})
    return parse_performer_list(http_text(url), limit=limit)


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean(name)
    if not cleaned:
        return None
    entries = search_performers(cleaned)
    best = _pick_best_title(entries, cleaned, keys=("name", "title"))
    if not best:
        return None
    try:
        return fetch_performer(best.get("url"))
    except ScraperError:
        return best


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_performer_url(url):
            return fetch_performer(url)
    name = _clean(payload.get("name")) or _clean(payload.get("title"))
    if not name:
        return {}
    return performer_for_name(name) or {}


# ---------------------------------------------------------------------------
# Group (movie) parsing
# ---------------------------------------------------------------------------


def parse_group(html_text: str, url: str) -> Dict[str, Any]:
    doc = _document(html_text)
    movie_ld = _ld_of_type(doc, "Movie")
    canonical = _canonical(doc, url)

    name = _clean(movie_ld.get("name"))
    if not name:
        headings = doc.xpath("//h1")
        if headings:
            name = _display_name(headings[0].text_content())
    if not name:
        raise ScraperError("Group has no name")

    synopsis = ""
    for paragraph in doc.xpath('//p[contains(@class, "clear-both")]'):
        candidate = _clean(paragraph.text_content())
        if candidate:
            synopsis = candidate
            break
    if not synopsis:
        synopsis = _meta(doc, "description")

    date = (
        _iso_date(movie_ld.get("datePublished"))
        or _iso_date(movie_ld.get("dateCreated"))
        or _text_date(_clean(doc.text_content()))
    )
    duration = _iso_duration(movie_ld.get("duration"))
    if not duration:
        match = PLAYTIME_RE.search(_clean(doc.text_content()))
        if match:
            duration = _clock_duration(match.group(1))

    front_image = _strip_url_query(_clean(movie_ld.get("image")))
    if not front_image:
        front_image = re.sub(
            r"/c_front(?=\.)", "/front",
            _strip_url_query(_meta(doc, "og:image")))
    back_image = ""
    if front_image:
        back_image = re.sub(r"/front\.jpg$", "/back.jpg", front_image)
        if back_image == front_image:
            back_image = re.sub(r"/c_front(?=\.)", "/c_back", front_image)

    tags = []
    for link in doc.xpath('//a[contains(@class, "genres")]'):
        href = link.get("href") or ""
        if "related-video=" in href:
            continue
        name_value = _clean(link.text_content())
        if name_value:
            tags.append({"name": name_value})
    tags = _normalise_tag_list(tags) or _page_tags(doc)

    fragment = {
        "name": name,
        "synopsis": synopsis,
        "url": canonical,
        "date": date,
        "duration": str(duration) if duration is not None else None,
        "tags": tags,
        "studio": _studio(
            doc, canonical, movie_ld.get("productionCompany")),
        "front_image": front_image,
        "back_image": back_image,
    }
    return _drop_empty(fragment)


def fetch_group(value: Any) -> Dict[str, Any]:
    text = _clean(value)
    if not text:
        raise ScraperError("Group URL is empty")
    if not is_group_url(text):
        raise ScraperError(f"Not a Bang group URL: {value!r}")
    return parse_group(http_text(text), text)


# ---------------------------------------------------------------------------
# Gallery parsing
# ---------------------------------------------------------------------------


def parse_gallery(html_text: str, url: str) -> Dict[str, Any]:
    doc = _document(html_text)
    canonical = _canonical(doc, url)

    title = ""
    headings = doc.xpath("//h1")
    if headings:
        title = _clean(headings[0].text_content())
    if not title:
        title = re.sub(
            r"\s+-\s+(?:[^-]+\s+-\s+)?Photos$", "", _meta(doc, "og:title"))
    if not title:
        raise ScraperError("Gallery has no title")

    details = ""
    for paragraph in doc.xpath(
            '//p[contains(@class, "text-card-foreground/75")]'):
        candidate = _clean(paragraph.text_content())
        if candidate:
            details = candidate
            break
    if not details:
        details = _meta(doc, "description") or _meta(
            doc, "twitter:description")

    fragment = {
        "title": title,
        "details": details,
        "url": canonical,
        "tags": _page_tags(doc),
        "performers": _performers(doc, canonical),
        "studio": _studio(doc, canonical),
    }
    return _drop_empty(fragment)


def fetch_gallery(value: Any) -> Dict[str, Any]:
    text = _clean(value)
    if not text:
        raise ScraperError("Gallery URL is empty")
    if not is_gallery_url(text):
        raise ScraperError(f"Not a Bang gallery URL: {value!r}")
    return parse_gallery(http_text(text), text)


def parse_gallery_list(
        html_text: str, limit: int = 20,
        base: str = BASE + "/") -> List[Dict[str, Any]]:
    doc = _document(html_text)
    galleries: List[Dict[str, Any]] = []
    seen = set()
    for link in doc.xpath('//a[contains(@href, "/photos/")]'):
        url = _absolute(link.get("href"), base)
        if not url or not is_gallery_url(url):
            continue
        if url.casefold() in seen:
            continue
        titles = link.xpath(
            './/div[contains(@class, "font-semibold")]/text()')
        title = _clean(" ".join(titles))
        if not title:
            images = link.xpath(".//img/@alt")
            if images:
                title = re.sub(
                    r"\s*-\s*Photos$", "", _clean(images[0]), flags=re.I)
        if not title:
            continue
        seen.add(url.casefold())
        galleries.append({"title": title, "url": url})
        if limit and len(galleries) >= limit:
            break
    return galleries


def search_galleries(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean(title)
    if not query:
        return []
    url = f"{BASE}/photos?" + urllib.parse.urlencode({"term": query})
    return parse_gallery_list(http_text(url), limit=limit)


def gallery_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = _clean(title)
    if not query:
        return None
    results = search_galleries(query, limit=limit)
    best = _pick_best_title(results, query, keys=("title",))
    if not best:
        return None
    try:
        return fetch_gallery(best.get("url"))
    except ScraperError:
        return best


def _gallery_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_gallery_url(url):
            return fetch_gallery(url)
    title = _clean(payload.get("title")) or _clean(payload.get("name"))
    if not title:
        return {}
    return gallery_for_title(title) or {}


# ---------------------------------------------------------------------------
# Stash wiring
# ---------------------------------------------------------------------------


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
        return search_performers(str(payload.get("name") or ""), limit=20)
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    if action == "groupByURL":
        return fetch_group(payload.get("url", ""))
    if action == "galleryByURL":
        return fetch_gallery(payload.get("url", ""))
    if action == "galleryByFragment":
        return _gallery_from_fragment(payload)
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
    if is_performer_url(args.target):
        result = fetch_performer(args.target)
    else:
        result = performer_for_name(args.target)
        if not result:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    results = search_performers(args.name, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_group(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_group(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_gallery(args: argparse.Namespace) -> int:
    if is_gallery_url(args.target):
        result = fetch_gallery(args.target)
    else:
        result = gallery_for_title(args.target)
        if not result:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape Bang metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: BANG_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment", "groupByURL", "galleryByURL",
            "galleryByFragment",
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
    group = sub.add_parser("group", help="Print a group (DVD) fragment")
    group.add_argument("target")
    group.set_defaults(func=_cmd_group)
    gallery = sub.add_parser("gallery", help="Print a gallery fragment")
    gallery.add_argument("target")
    gallery.set_defaults(func=_cmd_gallery)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override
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
            except Exception as exc:
                print(f"error: {exc}", file=sys.stderr)
                result = [] if search_action else {}
            print(json.dumps(
                _stash_result(result if result is not None
                              else ([] if search_action else {})),
                ensure_ascii=False))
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
    raise SystemExit(main())

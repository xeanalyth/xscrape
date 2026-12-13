#!/usr/bin/env python3
"""Scrape scene and performer metadata from the RealityLovers network.

Supported sites: ``playgirlstories.com``, ``realitylovers.com``,
``tsvirtuallovers.com`` and ``wearecrazy.com``. The sites share a JSON API at
``https://engine.<host>/content/``. Scene pages use ``/vd/<id>/...`` and
performer pages use ``/girl/<id>/...``.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array of fragments)
  to stdout.

Both ``sceneByFragment`` and ``sceneByQueryFragment`` are declared. Stash's
``scrapeSingleScene`` only consults ``sceneByQueryFragment`` even though
``listScrapers`` reports either one as ``FRAGMENT``.

A miss returns ``{}`` (not ``null``). Stash 0.32 panics in
``scrapeSingleScene`` when a script fragment scraper prints JSON null, so the
empty object is deliberate.

Proxy support follows the environment Stash runs in: ``REALITYLOVERS_PROXY``
(or ``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).
"""

from __future__ import annotations

import argparse
import html as html_lib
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
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

DOMAINS = {
    "playgirlstories.com": "Play Girl Stories",
    "realitylovers.com": "Reality Lovers",
    "tsvirtuallovers.com": "TS Virtual Lovers",
    "wearecrazy.com": "We Are Crazy",
}
SCENE_PATH_RE = re.compile(
    r"^https?://(?:www\.)?(?P<host>[^/]+)/vd/(?P<id>\d+)(?:[/?#]|$)", re.I)
PERFORMER_PATH_RE = re.compile(
    r"^https?://(?:www\.)?(?P<host>[^/]+)/girl/(?P<id>\d+)(?:[/?#]|$)", re.I)
TITLE_SUFFIX_RE = re.compile(r"\s+VR(?:\s+Porn(?:\s+Video)?)?\s*$", re.I)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
RESOLUTION_RE = re.compile(r"(?i)\b(?:2160p?|1080p?|720p?|480p?|360p?|4k|uhd)\b")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_.|:]+|[\s\-–—_.|:]+$")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "REALITYLOVERS_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
# Keep every action comfortably inside Stash's 60 s script timeout and the
# Scrape Orchestrator's 45 s preview deadline.  Search fans out to four
# domains, so it gets a shorter per-attempt budget; a slow domain must not hold
# the whole script past the caller's timeout (which Stash reports as an empty
# stdout / "could not unmarshal json from script output: EOF").
TIMEOUT = 20
SEARCH_TIMEOUT = 8
SEARCH_ATTEMPTS = 2

_proxy_override: Optional[str] = None


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _headers(accept: str, referer: Optional[str] = None) -> Dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
    }
    if referer:
        headers["Referer"] = referer
    return headers


def _curl_text(url: str, proxy: str, headers: Dict[str, str],
               timeout: float = TIMEOUT) -> str:
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(timeout),
        "--proxy", proxy,
        "-A", USER_AGENT,
    ]
    for key, value in headers.items():
        cmd.extend(["-H", f"{key}: {value}"])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset REALITYLOVERS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str], headers: Dict[str, str],
                 timeout: float = TIMEOUT) -> str:
    request = urllib.request.Request(url, headers=headers)
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen

    try:
        with open_request(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set REALITYLOVERS_PROXY, "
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


def _transient_error(exc: ScraperError) -> bool:
    text = str(exc).casefold()
    return any(marker in text for marker in (
        "http 429", "http 500", "http 502", "http 503", "http 504",
        "returned error: 503", "timed out", "timeout",
        "temporary failure", "connection reset", "tls connect error",
    ))


def http_text(url: str, proxy: Optional[str] = None,
              accept: str = "application/json",
              referer: Optional[str] = None,
              timeout: float = TIMEOUT,
              attempts: int = 2) -> str:
    """GET *url* as text, using the configured proxy when present."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    headers = _headers(accept, referer)

    def fetch_once() -> str:
        if proxy:
            if shutil.which("curl"):
                return _curl_text(url, proxy, headers, timeout)
            if proxy.lower().startswith("socks"):
                raise ScraperError(
                    "curl is required for SOCKS proxies; install curl or "
                    "unset the proxy environment variables")
            return _urllib_text(url, proxy, headers, timeout)
        return _urllib_text(url, None, headers, timeout)

    last: Optional[ScraperError] = None
    for attempt in range(max(1, attempts)):
        try:
            return fetch_once()
        except ScraperError as exc:
            last = exc
            if attempt >= attempts - 1 or not _transient_error(exc):
                raise
            time.sleep(1.5 * (attempt + 1))
    raise last  # pragma: no cover - loop always returns or raises


def api_get(domain: str, endpoint: str, timeout: float = TIMEOUT,
            attempts: int = 2, **params: Any) -> Any:
    if domain not in DOMAINS:
        raise ScraperError(f"Unsupported RealityLovers host: {domain}")
    query = urllib.parse.urlencode(params)
    url = f"https://engine.{domain}/content/{endpoint}"
    if query:
        url = f"{url}?{query}"
    body = http_text(url, accept="application/json",
                     referer=f"https://{domain}/",
                     timeout=timeout, attempts=attempts)
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}") from exc


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def host(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")


def scene_id_from(url: str) -> Optional[str]:
    match = SCENE_PATH_RE.search(str(url or "").strip())
    return match.group("id") if match else None


def performer_id_from(url: str) -> Optional[str]:
    match = PERFORMER_PATH_RE.search(str(url or "").strip())
    return match.group("id") if match else None


def clean_text(value: str) -> str:
    text = re.sub(r"(?i)<br\s*/?>|</p\s*>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", "", text)
    text = html_lib.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def srcset_urls(value: str) -> List[str]:
    """Return the URLs from an ``img srcset`` string, widest first."""
    entries: List[Tuple[int, str]] = []
    for part in str(value or "").split(","):
        fields = part.strip().split()
        if not fields:
            continue
        url = fields[0]
        width = 0
        if len(fields) > 1:
            match = re.fullmatch(r"(\d+)[wx]", fields[1])
            if match:
                width = int(match.group(1))
        if url.startswith(("http://", "https://")):
            entries.append((width, url))
    entries.sort(key=lambda item: item[0], reverse=True)
    return [url for _, url in entries]


def best_srcset(value: str) -> Optional[str]:
    urls = srcset_urls(value)
    return urls[0] if urls else None


def _iso_date(value: Any) -> Optional[str]:
    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", str(value or "").strip())
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _int(value: Any) -> Optional[int]:
    if value is None:
        return None
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    return None


def _tags(names: Iterable[Any]) -> List[Dict[str, str]]:
    return _normalise_tag_list([str(name) for name in names if str(name).strip()])


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def scene_from_data(domain: str, data: Dict[str, Any],
                    request_url: str) -> Dict[str, Any]:
    title = TITLE_SUFFIX_RE.sub("", str(data.get("title") or "")).strip()
    if not title:
        raise ScraperError("Scene API result has no title")

    studio = DOMAINS[domain]
    urls = [request_url]
    if "play girl stories" in title.casefold():
        studio = "Play Girl Stories"
        urls = [
            urllib.parse.urlsplit(request_url)._replace(
                netloc="playgirlstories.com").geturl(),
            urllib.parse.urlsplit(request_url)._replace(
                netloc="realitylovers.com").geturl(),
        ]

    tag_names: List[str] = [
        category.get("name", "")
        for category in data.get("categories") or []
        if isinstance(category, dict)
    ]
    tag_names.append("Virtual Reality")

    images = data.get("mainImages") or []
    image = None
    if images and isinstance(images[0], dict):
        image = best_srcset(images[0].get("imgSrcSet") or "")
        if str(images[0].get("perspective") or "").upper() == "VOYEUR":
            tag_names.extend(["Non-POV", "Voyeur"])

    scene: Dict[str, Any] = {
        "title": title,
        "code": str(data.get("contentId") or ""),
        "urls": urls,
        "studio": {"name": studio},
        "tags": _tags(tag_names),
        "performers": [
            {
                "name": actor.get("name", ""),
                "urls": [f"https://{domain}/{actor.get('uri', '')}"],
            }
            for actor in data.get("starring") or []
            if isinstance(actor, dict) and actor.get("name") and actor.get("uri")
        ],
    }
    if date := _iso_date(data.get("releaseDate")):
        scene["date"] = date
    if details := clean_text(data.get("description") or ""):
        scene["details"] = details
    if image:
        scene["image"] = image
    if not scene["code"]:
        scene.pop("code")
    return scene


def scene_by_url(url: str) -> Dict[str, Any]:
    domain, scene_id = host(url), scene_id_from(url)
    if domain not in DOMAINS or not scene_id:
        raise ScraperError(f"Not a RealityLovers scene URL: {url}")
    data = api_get(domain, "videoDetail", contentId=scene_id)
    if not isinstance(data, dict) or not data:
        raise ScraperError(f"No scene detail for {url}")
    return scene_from_data(domain, data, url)


def search_domain(domain: str, query: str, limit: int = 50) -> List[Dict[str, Any]]:
    data = api_get(
        domain, "search", max=limit, page=0, pornstar=0, category=0,
        perspective="", sort="", s=query,
        timeout=SEARCH_TIMEOUT, attempts=SEARCH_ATTEMPTS,
    )
    contents = data.get("contents") if isinstance(data, dict) else None
    return [item for item in contents or [] if isinstance(item, dict)]


def clean_query(value: str) -> str:
    """Strip file extensions, resolution tokens and trailing VR branding."""
    text = EXTENSION_RE.sub("", str(value or ""))
    text = text.replace("_", " ").replace(".", " ")
    text = RESOLUTION_RE.sub(" ", text)
    text = TITLE_SUFFIX_RE.sub("", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def scene_search(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_query(query)
    if not query:
        return []
    with ThreadPoolExecutor(max_workers=len(DOMAINS)) as executor:
        futures = {
            domain: executor.submit(search_domain, domain, query, limit=limit)
            for domain in DOMAINS
        }
        per_domain = []
        for domain in DOMAINS:
            try:
                per_domain.append(futures[domain].result())
            except Exception:
                # One unreachable network is not a reason to drop the matches
                # the other domains returned; a title search should degrade to
                # partial results instead of failing the whole action.
                per_domain.append([])
    results: List[Dict[str, Any]] = []
    seen = set()
    for domain, items in zip(DOMAINS, per_domain):
        for item in items:
            url = f"https://{domain}/{item.get('videoUri') or ''}"
            if url in seen or not item.get("videoUri"):
                continue
            seen.add(url)
            scene: Dict[str, Any] = {
                "title": TITLE_SUFFIX_RE.sub(
                    "", str(item.get("title") or "")).strip(),
                "urls": [url],
                "studio": {"name": DOMAINS[domain]},
            }
            if date := _iso_date(item.get("releasedIso")):
                scene["date"] = date
            elif released := item.get("released"):
                scene["date"] = _parse_display_date(str(released))
            if image := best_srcset(item.get("mainImageSrcset") or ""):
                scene["image"] = image
            if details := clean_text(item.get("description") or ""):
                scene["details"] = details
            performers = [
                {
                    "name": actor.get("name", ""),
                    "urls": [f"https://{domain}/{actor.get('uri', '')}"],
                }
                for actor in item.get("actors") or []
                if isinstance(actor, dict) and actor.get("name") and actor.get("uri")
            ]
            if performers:
                scene["performers"] = performers
            results.append(scene)
    return results[:max(limit, 1)]


def _parse_display_date(value: str) -> Optional[str]:
    match = re.fullmatch(r"([A-Za-z]{3})[a-z]* (\d{1,2})(?:st|nd|rd|th)? (\d{4})",
                         value.strip())
    if not match:
        return None
    months = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }
    month = months.get(match.group(1).casefold())
    if not month:
        return None
    return f"{match.group(3)}-{month:02d}-{int(match.group(2)):02d}"


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    cleaned = clean_query(title)
    if not cleaned:
        return None
    matches = scene_search(cleaned)
    if not matches:
        # A title the site does not list is an ordinary miss; Stash logs every
        # stderr line from a script scraper at ERROR.
        return None
    wanted = cleaned.casefold()
    best = next(
        (item for item in matches if str(item.get("title") or "").casefold() == wanted),
        matches[0],
    )
    try:
        return scene_by_url(str(best["urls"][0]))
    except ScraperError:
        return best


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def performer_from_data(domain: str, data: Dict[str, Any],
                        request_url: str) -> Dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not name:
        raise ScraperError("Performer API result has no name")

    performer: Dict[str, Any] = {
        "name": name,
        "urls": [request_url],
        "gender": (
            "Transgender Female"
            if domain == "tsvirtuallovers.com" else "Female"
        ),
    }
    if birthdate := _iso_date(data.get("birthDay")):
        performer["birthdate"] = birthdate
    if country := str(data.get("country") or "").strip():
        performer["country"] = country
    if measurements := str(data.get("cupSize") or "").strip():
        performer["measurements"] = measurements
    if (height := _int(data.get("height"))) is not None:
        performer["height"] = str(height)
    if (weight := _int(data.get("weight"))) is not None:
        performer["weight"] = str(weight)
    if details := clean_text(data.get("biography") or ""):
        performer["details"] = details
    if tags := _tags(
            category.get("name", "")
            for category in data.get("categories") or []
            if isinstance(category, dict)):
        performer["tags"] = tags
    if urls := [
        str(link) for key in ("twitterLink", "instagramLink", "facebookLink")
        if (link := data.get(key))
    ]:
        performer["urls"].extend(url for url in urls if url not in performer["urls"])
    screenshots = data.get("screenshots") or []
    if screenshots and isinstance(screenshots[0], dict):
        if image := best_srcset(screenshots[0].get("galleryImgSrcSet") or ""):
            performer["images"] = [image]
    return performer


def performer_by_url(url: str) -> Dict[str, Any]:
    domain, actor_id = host(url), performer_id_from(url)
    if domain not in DOMAINS or not actor_id:
        raise ScraperError(f"Not a RealityLovers performer URL: {url}")
    data = api_get(domain, "actor", actorId=actor_id)
    if not isinstance(data, dict) or not data:
        raise ScraperError(f"No performer detail for {url}")
    return performer_from_data(domain, data, url)


_actor_catalogues: Dict[str, List[Dict[str, Any]]] = {}


def actor_catalogue(domain: str) -> List[Dict[str, Any]]:
    """Fetch and cache a site's full actor catalogue (~40-330 entries)."""
    if domain not in _actor_catalogues:
        data = api_get(domain, "actors", max=1000, page=0)
        items = data.get("itemList") if isinstance(data, dict) else None
        _actor_catalogues[domain] = [
            item for item in items or [] if isinstance(item, dict)
        ]
    return _actor_catalogues[domain]


def search_actors(domain: str, query: str, limit: int = 50) -> List[Dict[str, Any]]:
    """Filter a site's actor catalogue locally; the API ignores search params."""
    wanted = query.casefold()
    scored = []
    for item in actor_catalogue(domain):
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        score = SequenceMatcher(None, wanted, name.casefold()).ratio()
        if wanted in name.casefold():
            score = max(score, 0.9)
        if score >= 0.55:
            scored.append((score, item))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored[:limit]]


def performer_search(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = " ".join(str(query or "").split())
    if not query:
        return []
    with ThreadPoolExecutor(max_workers=len(DOMAINS)) as executor:
        per_domain = list(executor.map(
            lambda domain: search_actors(domain, query, limit=limit),
            DOMAINS,
        ))
    results: List[Dict[str, Any]] = []
    seen = set()
    for domain, items in zip(DOMAINS, per_domain):
        for item in items:
            name = str(item.get("name") or "").strip()
            uri = str(item.get("actorDetailUri") or "").strip()
            key = (name.casefold(), domain)
            if not name or not uri or key in seen:
                continue
            seen.add(key)
            performer: Dict[str, Any] = {
                "name": name,
                "urls": [f"https://{domain}/{uri}"],
                "gender": (
                    "Transgender Female"
                    if domain == "tsvirtuallovers.com" else "Female"
                ),
            }
            if image := best_srcset(item.get("imgSrcSet") or ""):
                performer["image"] = image
            results.append(performer)
    return results[:max(limit, 1)]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = " ".join(str(name or "").split())
    if not cleaned:
        return None
    candidates = performer_search(cleaned, limit=50)
    if not candidates:
        print(f"No performer results for '{cleaned}'", file=sys.stderr)
        return None
    wanted = cleaned.casefold()
    exact = [
        item for item in candidates
        if str(item.get("name") or "").strip().casefold() == wanted
    ]
    best = exact[0] if exact else max(
        candidates,
        key=lambda item: SequenceMatcher(
            None, wanted, str(item.get("name") or "").casefold()).ratio(),
    )
    try:
        return performer_by_url(str(best["urls"][0]))
    except ScraperError:
        return best


# ---------------------------------------------------------------------------
# Fragment handling
# ---------------------------------------------------------------------------


def scene_from_fragment(fragment: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    candidates: List[str] = []
    if isinstance(fragment.get("url"), str):
        candidates.append(fragment["url"])
    urls = fragment.get("urls")
    if isinstance(urls, list):
        candidates.extend(url for url in urls if isinstance(url, str))
    for candidate in candidates:
        if host(candidate) in DOMAINS and scene_id_from(candidate):
            try:
                return scene_by_url(candidate)
            except ScraperError:
                continue

    title = fragment.get("title") or ""
    if not title:
        files = fragment.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    return scene_for_title(str(title or ""))


def performer_from_fragment(fragment: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    candidates: List[str] = []
    if isinstance(fragment.get("url"), str):
        candidates.append(fragment["url"])
    urls = fragment.get("urls")
    if isinstance(urls, list):
        candidates.extend(url for url in urls if isinstance(url, str))
    for candidate in candidates:
        if host(candidate) in DOMAINS and performer_id_from(candidate):
            try:
                return performer_by_url(candidate)
            except ScraperError:
                continue
    return performer_for_name(str(fragment.get("name") or ""))


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return scene_by_url(str(payload.get("url") or ""))

    if action == "sceneByName":
        return scene_search(str(payload.get("name") or payload.get("title") or ""))

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return scene_from_fragment(payload) or {}

    if action == "performerByURL":
        return performer_by_url(str(payload.get("url") or ""))

    if action == "performerByName":
        return performer_search(str(payload.get("name") or ""))

    if action == "performerByFragment":
        return performer_from_fragment(payload) or {}

    raise ScraperError(f"Unsupported Stash action: {action}")


def _stash_result(value: Any) -> Any:
    """Recursively normalise tag names in the fragment sent to Stash."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url" and "urls" not in value:
                if item not in (None, "", []):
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


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(scene_by_url(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    matches = scene_search(args.title, limit=args.limit)
    if not matches:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(matches, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(performer_by_url(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    matches = performer_search(args.name, limit=args.limit)
    if not matches:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(matches, indent=2, ensure_ascii=False))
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
                fragment = scene_by_url(target)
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
        description="Scrape RealityLovers network metadata "
                    "(Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: REALITYLOVERS_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser("performer", help="Print a performer fragment for a URL")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)

    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


def _index_entries(_index_url, _timeout, limit, kind):
    """Return current scenes from the network's search API."""
    if kind not in {"scene", "auto", "all"}:
        return []
    entries = []
    for scene in scene_search("sex", limit=limit or 20):
        urls = scene.get("urls") or []
        if urls:
            entries.append({"url": urls[0], "title": scene["title"]})
    return entries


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
    except BrokenPipeError:  # e.g. piped into head
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

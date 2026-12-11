#!/usr/bin/env python3
"""Scrape scene metadata from hotguysfuck.com.

HotGuysFuck is a Next.js site backed by a public JSON API.  The site's own
search page calls ``api.hotguysfuck.com`` with a ``SITE`` header; the value
``2`` selects the Hot Guys Fuck catalogue.  This module uses the same API:

* ``/api/video?slug=<slug>`` returns the full scene record.
* ``/api/search-all?searchType=videos&s=<query>`` returns search results.

Search results only contain a month/day release date ("Dec 04") and no
description, so filename/search scrapes fetch the full video record after
choosing a result.  This also avoids the empty/partial dates that used to
make Stash's ``parseDate`` fail during a search.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``).
* Stash script scraper mode (``--stash <action>``), which reads one JSON
  fragment from stdin and writes one JSON fragment (or array of fragments) to
  stdout.

Only the Python standard library is required.  Proxy handling mirrors the
other scrapers in this repository: ``HOTGUYSFUCK_PROXY`` first, then the
usual ``HTTPS_PROXY`` / ``HTTP_PROXY`` / ``ALL_PROXY`` variables (upper or
lower case).  SOCKS proxies use ``curl`` when it is available.  Stash already
exports its HTTP(S) proxy to scraper processes, so no proxy URL is hard-coded
here.
"""

from __future__ import annotations

import argparse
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

BASE = "https://www.hotguysfuck.com"
API = "https://api.hotguysfuck.com"
SITE_ID = "2"
MODEL_PATH_RE = re.compile(r"/model/([^/?#]+)", re.I)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
JSON_ACCEPT = "application/json, text/javascript, */*; q=0.01"
PROXY_ENV_VARS = (
    "HOTGUYSFUCK_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(
    r"/(?:video|embed)/([^/?#]+)", re.IGNORECASE)
ISO_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:hot\s*guys\s*fuck(?:\s*[.\-]?\s*(?:com|xxx))?"
    r"|hotguysfuck(?:\s*[.\-]?\s*(?:com|xxx))?)"
    r"\s*[\)\]\}]*\s*")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:/]+|[\s\-\u2013\u2014_|:/]+$")


class ScraperError(RuntimeError):
    """Raised when the API cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


def _normalize_proxy(value: Any) -> Optional[str]:
    """Use remote DNS for SOCKS proxies (curl/socks5h) inside containers."""
    text = str(value or "").strip()
    if not text:
        return None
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


def _headers(accept: str = JSON_ACCEPT) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
        "SITE": SITE_ID,
    }


def _curl_text(url: str, proxy: str, accept: str = JSON_ACCEPT) -> str:
    if not shutil.which("curl"):
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset HOTGUYSFUCK_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY")
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", f"Accept: {accept}",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-H", f"SITE: {SITE_ID}",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset HOTGUYSFUCK_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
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


def _urllib_text(
        url: str, proxy: Optional[str], accept: str = JSON_ACCEPT) -> str:
    request = urllib.request.Request(url, headers=_headers(accept))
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
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set HOTGUYSFUCK_PROXY or HTTPS_PROXY if the site is blocked."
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


def http_text(
        url: str, proxy: Optional[str] = None,
        accept: str = JSON_ACCEPT) -> str:
    """GET *url* and return the decoded body, using the configured proxy."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy, accept)
        if proxy.casefold().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset "
                "the proxy environment variables")
        return _urllib_text(url, proxy, accept)
    return _urllib_text(url, None, accept)


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    body = http_text(url, proxy=proxy)
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(text.split())


def _iso_date(value: Any) -> Optional[str]:
    match = ISO_DATE_RE.match(str(value or "").strip())
    return match.group(1) if match else None


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    if text.isdigit():
        return int(text)
    match = re.search(r"(?<!\d)(\d{1,2}:\d{2}(?::\d{2})?)(?!\d)", text)
    if not match:
        return None
    parts = [int(part) for part in match.group(1).split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


def _slug_from_url(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    parsed = urllib.parse.urlsplit(text)
    if parsed.scheme and "hotguysfuck.com" not in (parsed.hostname or ""):
        return None
    match = VIDEO_PATH_RE.search(parsed.path or text)
    if not match:
        return None
    slug = match.group(1)
    if slug.casefold() == "embed":
        return None
    return slug


def scene_url_from_slug(slug: str) -> str:
    return f"{BASE}/video/{slug}"


# ---------------------------------------------------------------------------
# API models
# ---------------------------------------------------------------------------


def _performers(video: Dict[str, Any]) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()
    for model in video.get("models") or []:
        if not isinstance(model, dict):
            continue
        name = _clean_text(model.get("name"))
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer = {"name": name}
        slug = _clean_text(model.get("slug"))
        if slug:
            performer["url"] = f"{BASE}/model/{slug}"
        avatar = str(model.get("avatar") or "").strip()
        if avatar:
            performer["image"] = avatar
        performers.append(performer)
    return performers


def _tags(video: Dict[str, Any]) -> List[Dict[str, str]]:
    tags: List[Dict[str, str]] = []
    seen = set()
    for tag in video.get("tags") or []:
        name = tag.get("name") if isinstance(tag, dict) else tag
        name = _clean_text(name)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            tags.append({"name": name})
    return tags


def _scene_from_video(video: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(video, dict):
        raise ScraperError("Video record is missing")
    title = _clean_text(video.get("title"))
    if not title:
        raise ScraperError("Video has no title")
    slug = _clean_text(video.get("slug"))
    if not slug:
        raise ScraperError("Video has no slug")

    scene: Dict[str, Any] = {
        "title": title,
        "code": str(video.get("id") or "") or None,
        "details": _clean_text(video.get("description")) or None,
        "date": _iso_date(video.get("dateRelease")),
        "image": str(video.get("mainPhoto") or "").strip() or None,
        "url": scene_url_from_slug(slug),
        "duration": _parse_duration(video.get("duration")),
        "studio": {
            "name": "Hot Guys Fuck",
            "url": f"{BASE}/",
        },
        "performers": _performers(video),
        "tags": _tags(video),
    }
    return _without_empty(scene)


def parse_scene_payload(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ScraperError("Unexpected video payload")
    video = payload.get("video")
    if not isinstance(video, dict):
        raise ScraperError(str(payload.get("error") or "Video not found"))
    return _scene_from_video(video)


def parse_search_payload(payload: Any) -> List[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    videos = payload.get("videos")
    if not isinstance(videos, dict):
        return []
    results = []
    for video in videos.get("data") or []:
        if not isinstance(video, dict):
            continue
        title = _clean_text(video.get("title"))
        slug = _clean_text(video.get("slug"))
        if not title or not slug:
            continue
        scene: Dict[str, Any] = {
            "title": title,
            "code": str(video.get("id") or "") or None,
            "image": str(video.get("mainPhoto") or "").strip() or None,
            "url": scene_url_from_slug(slug),
            "duration": _parse_duration(video.get("duration")),
            "performers": _performers(video),
        }
        # Search dates omit the year ("Dec 04"), so only keep a real ISO date.
        date = _iso_date(video.get("dateRelease"))
        if date:
            scene["date"] = date
        results.append(_without_empty(scene))
    return results


# ---------------------------------------------------------------------------
# Fetching and search
# ---------------------------------------------------------------------------


def fetch_scene(value: Any) -> Dict[str, Any]:
    slug = _slug_from_url(value)
    if not slug:
        slug = str(value or "").strip().strip("/")
    if not slug:
        raise ScraperError("Could not find a HotGuysFuck video slug")
    query = urllib.parse.urlencode({"slug": slug})
    return parse_scene_payload(
        http_json(f"{API}/api/video?{query}"))


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    query = urllib.parse.urlencode({
        "searchType": "videos",
        "s": title.strip(),
    })
    scenes = parse_search_payload(
        http_json(f"{API}/api/search-all?{query}"))
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    text = str(value or "").strip()
    text = EXTENSION_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = EDGE_SEPARATORS_RE.sub("", text)
    return " ".join(text.split()).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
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
# Stash script scraper entry point
# ---------------------------------------------------------------------------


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
    "netherlands": "NL",
    "ireland": "IE",
}


def _model_slug(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    match = MODEL_PATH_RE.search(urllib.parse.urlsplit(text).path or text)
    if match:
        return match.group(1)
    slug = text.rstrip("/").rsplit("/", 1)[-1]
    if slug and " " not in slug:
        return slug
    return None


def _country(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    country = text.rsplit(",", 1)[-1].strip().casefold()
    return COUNTRY_MAP.get(country, country.upper() if len(country) == 2 else None)


def _performer_from_model(data: Dict[str, Any], url: str) -> Dict[str, Any]:
    name = _clean_text(data.get("profileName"))
    if not name:
        raise ScraperError("Model page has no name")
    physic = data.get("physic") or {}
    height = None
    height_data = physic.get("heightData") or {}
    if height_data:
        feet = int(height_data.get("feet") or 0)
        inches = int(height_data.get("inches") or 0)
        if feet or inches:
            height = round((feet * 12 + inches) * 2.54)
    weight = physic.get("weight")
    try:
        weight = round(int(weight) * 0.453592) if weight else None
    except (TypeError, ValueError):
        weight = None
    performer = {
        "name": name,
        "url": url,
        "image": (str(data.get("squareAvatar") or data.get("avatar") or "")
                  .strip() or None),
        "details": _clean_text(data.get("aboutMe")) or None,
        "gender": _clean_text(physic.get("sexString")) or None,
        "height": str(height) if height else None,
        "weight": str(weight) if weight else None,
        "country": _country(data.get("location")),
    }
    return _without_empty(performer)


def fetch_performer(value: Any) -> Dict[str, Any]:
    slug = _model_slug(value)
    if not slug:
        raise ScraperError("Not a HotGuysFuck model URL")
    url = f"{BASE}/model/{slug}"
    webpage = http_text(url, accept="text/html")
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        webpage, re.S)
    if not match:
        raise ScraperError("Model page has no Next.js data")
    try:
        payload = json.loads(match.group(1))
        queries = payload["props"]["pageProps"]["dehydratedState"]["queries"]
        data = queries[0]["state"]["data"]
    except (KeyError, TypeError, IndexError, json.JSONDecodeError) as exc:
        raise ScraperError(f"Could not parse model page: {exc}") from exc
    return _performer_from_model(data, url)


def search_performers(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean_text(query)
    if not query:
        return []
    payload = http_json(
        f"{API}/api/search-all?" + urllib.parse.urlencode({
            "searchType": "models",
            "s": query,
        }))
    results = []
    for model in ((payload.get("videos") or {}).get("data") or []):
        if not isinstance(model, dict):
            continue
        name = _clean_text(model.get("name"))
        slug = _clean_text(model.get("slug"))
        if not name or not slug:
            continue
        performer = {
            "name": name,
            "url": f"{BASE}/model/{slug}",
            "image": str(model.get("avatar") or "").strip() or None,
        }
        results.append(_without_empty(performer))
        if len(results) >= limit:
            break
    return results


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and MODEL_PATH_RE.search(urllib.parse.urlsplit(url).path or url):
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    name = str(payload.get("name") or "").strip()
    if name:
        results = search_performers(name, limit=1)
        if results:
            return fetch_performer(results[0]["url"])
    return {}


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and "hotguysfuck.com" in str(url):
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    title = payload.get("title") or payload.get("name") or ""
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    return scene_for_title(str(title)) or {}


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
        return search_performers(str(payload.get("name") or ""))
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
            "performers": [p.get("name") for p in scene.get("performers", [])],
            "best_match": scene is best,
        }
        for scene in results
    ]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape hotguysfuck.com metadata.")
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL",
                 "performerByName", "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Fetch one scene")
    scene.add_argument("target", help="Video URL or slug")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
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

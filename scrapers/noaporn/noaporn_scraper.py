#!/usr/bin/env python3
"""Scrape scene and performer metadata from noaporn.com.

Noa Porn is an index of videos hosted by other tube sites.  The site is an
Angular single-page app served with a public JSON API:

* ``/api/video/<embedId>`` — scene details, cast, tags and categories.
* ``/api/search?q=<query>`` — title search results.
* ``/api/suggest?q=<name>`` — performer/tag/category suggestions.
* ``/api/pornstar/<slug>`` — performer profile and their videos.

Two ways to use the module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array of fragments)
  to stdout.

Proxy support follows the environment Stash runs in: ``NOAPORN_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).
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
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://noaporn.com"
SITE_HOSTS = ("noaporn.com", "www.noaporn.com")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "NOAPORN_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 40

VIDEO_PATH_RE = re.compile(
    r"^/video/(?P<id>[A-Za-z0-9]+)(?:/(?P<slug>[^/?#]+))?/?$", re.I)
PERFORMER_PATH_RE = re.compile(
    r"^/pornstar/(?P<slug>[^/?#]+)/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bnoa\s*porn\b"
    r"(?:\s*[.\-]?\s*com)?\s*[\)\]\}]*\s*",
    re.I,
)
SOURCE_NAMES = {
    "pornhub": "Pornhub",
    "xvideos": "XVideos",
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
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _request_headers() -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": BASE + "/",
    }


def _curl_text(url: str, proxy: Optional[str]) -> str:
    headers = _request_headers()
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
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
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_request_headers())
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set NOAPORN_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """Fetch a URL, preferring curl so proxy and compression work."""
    active_proxy = _proxy() if proxy is None else proxy
    if active_proxy and _bypass_proxy(url):
        active_proxy = None
    if shutil.which("curl"):
        return _curl_text(url, active_proxy)
    return _urllib_text(url, active_proxy)


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    """Fetch and decode a JSON API response."""
    text = http_text(url, proxy=proxy)
    try:
        return json.loads(text)
    except ValueError as exc:
        raise ScraperError(f"Invalid JSON response for {url}: {exc}") from exc


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean(value: Any) -> str:
    return " ".join(_html.unescape(str(value or "")).split())


def _drop_empty(fragment: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in fragment.items()
        if value not in (None, "", [], {})
    }


def _host_ok(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    return host in SITE_HOSTS


def slugify_title(value: Any) -> str:
    """Mirror the site's title-to-slug helper."""
    text = _clean(value).lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"^-+|-+$", "", text)
    text = text[:70]
    text = re.sub(r"-+$", "", text)
    return text or "video"


def clean_title(value: Any) -> str:
    """Strip media extensions, resolution tags and site branding."""
    text = EXTENSION_RE.sub("", _clean(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)[\[(]?\s*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
        r"4k|uhd)\b\s*[\])]?", " ", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def _normalise_date(value: Any) -> str:
    match = re.match(r"(\d{4}-\d{2}-\d{2})", _clean(value))
    return match.group(1) if match else ""


def _parse_duration(value: Any) -> Optional[int]:
    if isinstance(value, (int, float)):
        return int(value) or None
    text = _clean(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    return None


def _studio(source: Any) -> Dict[str, str]:
    key = _clean(source).casefold()
    if not key:
        return {}
    return {"name": SOURCE_NAMES.get(key, _clean(source))}


def _performers_from_video(video: Dict[str, Any]) -> List[Dict[str, str]]:
    performers: List[Dict[str, str]] = []
    seen = set()
    raw = video.get("pornstars")
    if not isinstance(raw, list):
        return performers
    for item in raw:
        if isinstance(item, dict):
            name = _clean(item.get("name"))
            slug = _clean(item.get("slug"))
        else:
            name = _clean(item)
            slug = ""
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        entry = {"name": name}
        if slug:
            entry["url"] = f"{BASE}/pornstar/{urllib.parse.quote(slug)}"
        performers.append(entry)
    return performers


def _tags_from_video(video: Dict[str, Any]) -> List[Dict[str, str]]:
    names: List[str] = []
    for category in video.get("categories") or []:
        if isinstance(category, dict):
            name = _clean(category.get("name"))
        else:
            name = _clean(category)
        if name:
            names.append(name)
    for tag in video.get("tags") or []:
        name = _clean(tag)
        if name:
            names.append(name)
    return _normalise_tag_list(names)


def is_scene_url(url: str) -> bool:
    if not url or not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(url).path or ""
    return bool(VIDEO_PATH_RE.match(path))


def scene_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Scene URL is empty")
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    absolute = urllib.parse.urljoin(BASE + "/", text)
    if not _host_ok(absolute):
        raise ScraperError(f"Not a Noa Porn URL: {value!r}")
    path = urllib.parse.urlsplit(absolute).path or ""
    match = VIDEO_PATH_RE.match(path)
    if not match:
        raise ScraperError(f"Not a Noa Porn scene URL: {value!r}")
    return f"{BASE}/video/{match.group('id')}"


def scene_id_from_url(value: Any) -> str:
    url = scene_url_from(value)
    match = VIDEO_PATH_RE.match(urllib.parse.urlsplit(url).path or "")
    if not match:
        raise ScraperError(f"Not a Noa Porn scene URL: {value!r}")
    return match.group("id")


def _scene_url(video: Dict[str, Any]) -> str:
    embed_id = _clean(video.get("embedId"))
    return f"{BASE}/video/{embed_id}/{slugify_title(video.get('title'))}"


def scene_fragment(video: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a Noa Porn API video object into a Stash scene fragment."""
    if not isinstance(video, dict):
        raise ScraperError("Video data is not an object")
    embed_id = _clean(video.get("embedId"))
    title = _clean(video.get("title"))
    if not embed_id or not title:
        raise ScraperError("Video is missing an id or title")
    fragment = {
        "title": title,
        "code": embed_id,
        "url": _scene_url(video),
        "date": _normalise_date(video.get("publishedAt")),
        "duration": _parse_duration(video.get("duration")),
        "image": _clean(video.get("thumbWeb") or video.get("thumbMobile")),
        "studio": _studio(video.get("source")),
        "performers": _performers_from_video(video),
        "tags": _tags_from_video(video),
    }
    return _drop_empty(fragment)


def parse_scene_list(payload: Any, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    scenes: List[Dict[str, Any]] = []
    for video in payload.get("videos") or []:
        if not isinstance(video, dict):
            continue
        fragment = scene_fragment(video)
        # Listings do not carry tags or categories.
        fragment.pop("tags", None)
        scenes.append(fragment)
        if limit and len(scenes) >= limit:
            break
    return scenes


# ---------------------------------------------------------------------------
# Scene fetching and search
# ---------------------------------------------------------------------------


def parse_scene_payload(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, dict) or not isinstance(payload.get("video"), dict):
        raise ScraperError("No video in API response")
    return scene_fragment(payload["video"])


def fetch_scene(value: Any) -> Dict[str, Any]:
    embed_id = scene_id_from_url(value)
    url = f"{BASE}/api/video/{urllib.parse.quote(embed_id)}"
    payload = http_json(url)
    return parse_scene_payload(payload)


def _search_queries(cleaned: str):
    seen = set()
    yield cleaned
    seen.add(cleaned.casefold())
    words = re.findall(r"[A-Za-z0-9]+", _html.unescape(cleaned))
    for count in (6, 3):
        if len(words) <= count:
            continue
        candidate = " ".join(words[:count])
        if candidate and candidate.casefold() not in seen:
            seen.add(candidate.casefold())
            yield candidate


def _search_scenes_query(
        cleaned: str, limit: Optional[int], max_pages: int) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for page in range(1, max_pages + 1):
        query = urllib.parse.urlencode({"q": cleaned, "page": page})
        try:
            payload = http_json(f"{BASE}/api/search?{query}")
        except ScraperError as exc:
            if exc.status in (404, 429, 503):
                break
            raise
        page_scenes = parse_scene_list(payload)
        if not page_scenes:
            break
        for scene in page_scenes:
            url = scene.get("url")
            if url in seen:
                continue
            seen.add(url)
            scenes.append(scene)
            if limit and len(scenes) >= limit:
                return scenes
        if limit is None:
            break
    return scenes


def search_scenes(
        title: str, limit: Optional[int] = None, max_pages: int = 3) -> List[Dict[str, Any]]:
    cleaned = " ".join((title or "").split())
    if not cleaned:
        return []
    # The site's endpoint returns nothing for some long/ punctuation-heavy
    # full titles even though a shorter prefix matches.  Try the full query
    # first, then progressively shorter punctuation-free prefixes.
    for query_text in _search_queries(cleaned):
        scenes = _search_scenes_query(query_text, limit, max_pages)
        if scenes:
            return scenes
    return []


def pick_best_scene(
        scenes: List[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(list(scenes), title, keys=("title",))


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    results = search_scenes(cleaned, limit=limit)
    best = pick_best_scene(results, cleaned)
    if not best:
        return None
    try:
        return fetch_scene(str(best.get("url") or ""))
    except ScraperError:
        return best


# ---------------------------------------------------------------------------
# Performers
# ---------------------------------------------------------------------------


def is_performer_url(url: str) -> bool:
    if not url or not _host_ok(url):
        return False
    path = urllib.parse.urlsplit(url).path or ""
    return bool(PERFORMER_PATH_RE.match(path))


def performer_url_from(value: Any) -> str:
    text = _clean(value)
    if not text:
        raise ScraperError("Performer URL is empty")
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    absolute = urllib.parse.urljoin(BASE + "/", text)
    if not _host_ok(absolute):
        raise ScraperError(f"Not a Noa Porn performer URL: {value!r}")
    path = urllib.parse.urlsplit(absolute).path or ""
    match = PERFORMER_PATH_RE.match(path)
    if not match:
        raise ScraperError(f"Not a Noa Porn performer URL: {value!r}")
    slug = urllib.parse.unquote(match.group("slug"))
    return f"{BASE}/pornstar/{urllib.parse.quote(slug)}"


def performer_fragment(pornstar: Dict[str, Any]) -> Dict[str, Any]:
    name = _clean(pornstar.get("name"))
    slug = _clean(pornstar.get("slug"))
    if not name:
        raise ScraperError("Performer has no name")
    fragment = {
        "name": name,
        "url": f"{BASE}/pornstar/{urllib.parse.quote(slug)}" if slug else "",
    }
    return _drop_empty(fragment)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    match = PERFORMER_PATH_RE.match(urllib.parse.urlsplit(url).path or "")
    slug = urllib.parse.unquote(match.group("slug")) if match else ""
    if not slug:
        raise ScraperError(f"Not a Noa Porn performer URL: {value!r}")
    payload = http_json(f"{BASE}/api/pornstar/{urllib.parse.quote(slug)}")
    if not isinstance(payload, dict) or not isinstance(payload.get("pornstar"), dict):
        raise ScraperError("No performer in API response")
    return performer_fragment(payload["pornstar"])


def _suggestion_performer(item: Dict[str, Any]) -> Dict[str, Any]:
    return performer_fragment({
        "name": item.get("label") or item.get("name"),
        "slug": item.get("slug"),
    })


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        return []
    query = urllib.parse.urlencode({"q": cleaned})
    try:
        payload = http_json(f"{BASE}/api/suggest?{query}")
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    if not isinstance(payload, dict):
        return []
    performers: List[Dict[str, Any]] = []
    seen = set()
    for item in payload.get("suggestions") or []:
        if not isinstance(item, dict):
            continue
        if _clean(item.get("type")).casefold() != "pornstar":
            continue
        fragment = _suggestion_performer(item)
        url = fragment.get("url", "")
        if url in seen:
            continue
        seen.add(url)
        performers.append(fragment)
        if limit and len(performers) >= limit:
            break
    return performers


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        return None
    matches = search_performers(cleaned, limit=20)
    if not matches:
        return None
    best = _pick_best_title(list(matches), cleaned, keys=("name",))
    if not best:
        best = matches[0]
    url = best.get("url")
    if url:
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Stash wiring
# ---------------------------------------------------------------------------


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


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_scene_url(url):
            return fetch_scene(url)
    title = _clean(payload.get("title"))
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _fragment_urls(payload):
        if is_performer_url(url):
            return fetch_performer(url)
    name = _clean(payload.get("name") or payload.get("title"))
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        name = _clean(payload.get("name") or payload.get("title"))
        name = clean_title(name) or name
        return search_scenes(name, limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(_clean(payload.get("name") or payload.get("title")),
                                 limit=20)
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
    print(json.dumps([
        {**scene, "best_match": scene is best} for scene in results
    ], indent=2, ensure_ascii=False))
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
        description="Scrape Noa Porn metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: NOAPORN_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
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
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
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
            try:
                result = stash_action(args.stash, payload)
            except Exception as exc:
                print(f"error: {exc}", file=sys.stderr)
                result = [] if args.stash.endswith("ByName") else {}
            if result is None:
                result = [] if args.stash.endswith("ByName") else {}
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
    raise SystemExit(main())

#!/usr/bin/env python3
"""Scrape scene and performer metadata from fetishshrine.com.

FetishShrine is a KVS site.  The watch page contains a schema.org
``VideoObject`` block plus a ``flashvars`` object with the title, categories,
tags, models and direct MP4 URL.  Performer pages live under
``/pornstars/<slug>/``.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``, ``performer``, ``batch``).
* Stash script scraper mode (``--stash <action>``), which reads one JSON
  fragment from stdin and writes one JSON fragment (or array) to stdout.

Only the Python standard library is required.  ``FETISHSHRINE_PROXY`` is used
first, then the usual ``HTTPS_PROXY`` / ``HTTP_PROXY`` / ``ALL_PROXY``
variables.  SOCKS proxies are routed through ``curl``.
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

BASE = "https://www.fetishshrine.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "FETISHSHRINE_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(r"/(?:videos|embed)/(\d+)(?:/|$)", re.I)
VIDEO_ID_RE = re.compile(r"^\d+$")
PERFORMER_PATH_RE = re.compile(r"^/pornstars/([^/?#]+)/?$", re.I)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


def _normalize_proxy(value: Any) -> Optional[str]:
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


def _curl_text(url: str, proxy: str,
               headers: Optional[Dict[str, str]] = None) -> str:
    if not shutil.which("curl"):
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset FETISHSHRINE_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY")
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
    ]
    for key, value in (headers or {}).items():
        cmd.extend(["-H", f"{key}: {value}"])
    cmd.append(url)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: {result.stderr.strip()}")
    return result.stdout


def http_text(url: str, proxy: Optional[str] = None,
              headers: Optional[Dict[str, str]] = None) -> str:
    proxy = proxy or _proxy()
    if proxy and shutil.which("curl"):
        return _curl_text(url, proxy, headers)
    if proxy and proxy.casefold().startswith("socks"):
        raise ScraperError(
            "curl is required for SOCKS proxies; install curl or unset "
            "FETISHSHRINE_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY")
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": f"{BASE}/",
            **(headers or {}),
        },
    )
    try:
        if proxy:
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
            open_request = opener.open
        else:
            open_request = urllib.request.urlopen
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set FETISHSHRINE_PROXY or HTTPS_PROXY if the site is blocked."
        ) from exc
    return body.decode(charset, "replace")


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(html.unescape(text).split())


def _clean_block(value: Any) -> str:
    text = re.sub(
        r"(?i)<br\s*/?>|</(?:p|li|h[1-6])\s*>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line)


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text, flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _img_src(block: str) -> Optional[str]:
    for tag in re.findall(r"<img\b[^>]*>", block, re.I | re.S):
        for name in ("data-original", "data-src", "src"):
            value = _attr(tag, name)
            if value and not value.startswith("data:"):
                return value
    return None


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _og(html_text: str, prop: str) -> Optional[str]:
    for tag in re.findall(r"<meta\b[^>]*>", html_text, re.I | re.S):
        name = (_attr(tag, "property") or _attr(tag, "name")
                or _attr(tag, "itemprop") or "").casefold()
        if name == prop.casefold():
            return _attr(tag, "content")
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


def _typed_item(html_text: str, wanted: str) -> Dict[str, Any]:
    return next(
        (item for item in _json_ld_items(html_text)
         if item.get("@type") == wanted), {})


def _flashvars_block(html_text: str) -> str:
    start = html_text.find("var flashvars")
    if start < 0:
        start = html_text.find("flashvars =")
    if start < 0:
        return ""
    end = html_text.find("};", start)
    return html_text[start:end + 2] if end >= 0 else html_text[start:]


def _flashvar(block: str, key: str) -> Optional[str]:
    match = re.search(
        rf"\b{re.escape(key)}\s*:\s*(['\"])(.*?)\1", block, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _split_list(value: Any) -> List[str]:
    result: List[str] = []
    seen = set()
    for item in str(value or "").split(","):
        text = " ".join(item.split())
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return "-".join(match.groups())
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
# URL helpers
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    if VIDEO_ID_RE.match(text):
        return int(text)
    match = VIDEO_PATH_RE.search(text)
    return int(match.group(1)) if match else None


def video_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if VIDEO_ID_RE.match(text):
        return f"{BASE}/embed/{text}"
    video_id = video_id_from(text)
    if video_id is None:
        raise ScraperError(f"Could not find a FetishShrine video id in {value!r}")
    host = (urllib.parse.urlsplit(text).hostname or "").casefold()
    if host.endswith("fetishshrine.com"):
        parsed_path = urllib.parse.urlsplit(text).path
        if "/videos/" in parsed_path:
            return f"{BASE}{parsed_path.rstrip('/')}/"
    return f"{BASE}/videos/{video_id}/x/"


def performer_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("/"):
        text = BASE + text
    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host.endswith("fetishshrine.com"):
        match = PERFORMER_PATH_RE.match(parsed.path)
        if match:
            return f"{BASE}/pornstars/{match.group(1)}/"
    slug = text.strip("/")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", slug):
        slug = re.sub(r"[^a-z0-9]+", "-", slug.casefold()).strip("-")
    if not slug:
        raise ScraperError(f"Could not find a FetishShrine performer in {value!r}")
    return f"{BASE}/pornstars/{slug}/"


def performer_slug(value: Any) -> str:
    text = str(value or "").strip()
    match = PERFORMER_PATH_RE.search(urllib.parse.urlsplit(text).path or text)
    if match:
        return match.group(1)
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a FetishShrine watch page into a Stash scene fragment."""
    video = _typed_item(html_text, "VideoObject")
    block = _flashvars_block(html_text)

    title = _clean_text(
        video.get("name") or _flashvar(block, "video_title")
        or _og(html_text, "og:title")
        or _match(html_text, r"<h1[^>]*>(.*?)</h1>"))
    if not title:
        raise ScraperError("Video has no title")

    description = video.get("description") or _og(html_text, "og:description")
    details = _clean_block(description)

    thumbnails = video.get("thumbnailUrl") or _flashvar(block, "preview_url")
    if not thumbnails:
        thumbnails = []
    elif isinstance(thumbnails, str):
        thumbnails = [thumbnails]
    image = next(
        (_absolute_url(item, url) for item in thumbnails if item), None)
    if not image:
        image = _absolute_url(_og(html_text, "og:image"), url)

    canonical = _absolute_url(_og(html_text, "og:url"), url) or url
    canonical = canonical.split("?", 1)[0]
    release_date = _parse_date(video.get("uploadDate"))
    duration = _parse_iso_duration(video.get("duration"))

    performers = [
        {"name": name}
        for name in _split_list(_flashvar(block, "video_models"))
    ]
    categories = _split_list(_flashvar(block, "video_categories"))
    tags = _split_list(_flashvar(block, "video_tags"))

    all_tags = []
    seen = set()
    for name in [*categories, *tags]:
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        all_tags.append({"name": name})

    fragment = {
        "title": title,
        "details": details,
        "url": canonical,
        "date": release_date,
        "image": image,
        "duration": duration,
        "performers": performers,
        "tags": all_tags,
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = video_url_from(value)
    return parse_scene(http_text(url), url)


def parse_scene_list(html_text: str) -> List[Dict[str, Any]]:
    """Parse VideoObject cards from search or listing pages."""
    scenes = []
    starts = [match.start() for match in re.finditer(
        r'<div[^>]+class="[^"]*\bthumb\b[^"]*"[^>]*itemscope', html_text, re.I)]
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(html_text)
        block = html_text[start:end]
        url = _match(
            block, r'<a\b[^>]*href="([^"]*/videos/\d+/[^"]*)"')
        title = _match(block, r'itemprop="name"[^>]*content="([^"]*)"')
        if not title:
            title = _clean_text(_match(
                block, r'itemprop="name"[^>]*>(.*?)</'))
        if not url or not title:
            continue
        image = _match(block, r'itemprop="thumbnailUrl"[^>]*content="([^"]*)"')
        if not image:
            image = _img_src(block)
        date = _parse_date(_match(
            block, r'itemprop="uploadDate"[^>]*content="([^"]*)"'))
        duration = _parse_iso_duration(_match(
            block, r'itemprop="duration"[^>]*content="([^"]*)"'))
        scenes.append(_without_empty({
            "title": _clean_text(title),
            "url": _absolute_url(url),
            "image": _absolute_url(image),
            "date": date,
            "duration": duration,
        }))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    query = urllib.parse.urlencode({"q": title.strip()})
    scenes = parse_scene_list(http_text(f"{BASE}/search/?{query}"))
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    text = html.unescape((value or "").strip())
    text = EXTENSION_RE.sub("", text)
    text = re.sub(r"(?i)\s*[-–|]\s*Fetish\s*Shrine.*$", "", text)
    text = re.sub(r"[._]+", " ", text)
    return " ".join(text.split()).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best_scene(scenes: Iterable[Dict[str, Any]],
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


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a FetishShrine pornstar page into a Stash performer fragment."""
    name = _clean_text(_match(
        html_text, r"<h2[^>]*>\s*PornStar\s+(.*?)</h2>"))
    if not name:
        name = _clean_text(_match(html_text, r"<title[^>]*>(.*?)</title>"))
        name = re.sub(r"(?i)^\s*Most\s+Recent\s+", "", name)
        name = re.sub(r"(?i)\s+Porn\s+Videos?.*$", "", name)
    name = _clean_text(name)
    if not name:
        raise ScraperError("Performer has no name")

    image = None
    model_block = _match(html_text, r'(<div[^>]+class="[^"]*\bblock-model\b.*?</div>\s*</div>)')
    if model_block:
        image = _img_src(model_block)
    if not image:
        image = _og(html_text, "og:image")

    return _without_empty({
        "name": name,
        "url": _absolute_url(_og(html_text, "og:url"), url) or url,
        "image": _absolute_url(image, url),
    })


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    if not name or not name.strip():
        return None
    try:
        return fetch_performer(name)
    except ScraperError:
        return None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and "fetishshrine." in str(url) and video_id_from(url) is not None:
        return fetch_scene(url)

    title = payload.get("title") or payload.get("name") or ""
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    title = clean_title(str(title)) or str(title)
    return scene_for_title(title) or {}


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
        name = str(payload.get("name") or "")
        return performer_for_name(name) or {}

    if action == "performerByFragment":
        url = payload.get("url")
        if url and "fetishshrine." in str(url):
            return fetch_performer(url)
        name = str(payload.get("name") or "")
        return performer_for_name(name) or {}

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
            "best_match": scene is best,
        }
        for scene in results
    ]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    from concurrent.futures import ThreadPoolExecutor

    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    def run(target: str) -> Dict[str, Any]:
        try:
            return fetch_scene(target)
        except ScraperError as exc:
            return {"url": target, "error": str(exc)}

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        results = list(pool.map(run, targets))
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape fetishshrine.com metadata.")
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash", choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Fetch one scene")
    scene.add_argument("target", help="Video URL or id")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser("performer", help="Fetch one performer")
    performer.add_argument("target", help="Performer name or URL")
    performer.set_defaults(func=_cmd_performer)

    batch = sub.add_parser("batch", help="Fetch scenes from a file of URLs")
    batch.add_argument("input")
    batch.add_argument("--workers", type=int, default=4)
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

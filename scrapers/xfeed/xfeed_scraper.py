#!/usr/bin/env python3
"""Scrape scene metadata from xfeed.com.

Xfeed pages expose their metadata and media URL as JavaScript globals:
``window.VIDEO_INFO``, ``window.EMBED_*`` and ``window.VIDEOS_JSON`` on search
pages.  This module reads those globals directly.

Two ways to use it:

* Standalone CLI (``scene``, ``search``).
* Stash script scraper mode (``--stash <action>``).

Only the Python standard library is required.  ``XFEED_PROXY`` is used first,
then the usual ``HTTPS_PROXY`` / ``HTTP_PROXY`` / ``ALL_PROXY`` variables.
SOCKS proxies are routed through ``curl``.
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

BASE = "https://xfeed.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "XFEED_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(r"/video/([^/?#]+)", re.I)
VIDEO_ID_RE = re.compile(r"^\d+$")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)


class ScraperError(RuntimeError):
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


def _curl_text(url: str, proxy: str) -> str:
    if not shutil.which("curl"):
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset XFEED_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY")
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        url,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: {result.stderr.strip()}")
    return result.stdout


def http_text(url: str, proxy: Optional[str] = None) -> str:
    proxy = proxy or _proxy()
    if proxy and shutil.which("curl"):
        return _curl_text(url, proxy)
    if proxy and proxy.casefold().startswith("socks"):
        raise ScraperError(
            "curl is required for SOCKS proxies; install curl or unset "
            "XFEED_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY")
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    })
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
            "Set XFEED_PROXY or HTTPS_PROXY if the site is blocked."
        ) from exc
    return body.decode(charset, "replace")


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(html.unescape(text).split())


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text, flags)
    return match.group(1) if match else None


def _js_string(webpage: str, key: str) -> Optional[str]:
    match = re.search(
        rf"\b{re.escape(key)}\s*:\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')",
        webpage, re.S)
    if not match:
        return None
    raw = match.group(1)
    try:
        return json.loads(raw) if raw.startswith('"') else raw[1:-1]
    except (TypeError, ValueError):
        return raw[1:-1]


def _js_int(webpage: str, key: str) -> Optional[int]:
    match = re.search(
        rf"\b{re.escape(key)}\s*[:=]\s*parseInt\(\s*[\"'](\d+)", webpage)
    if match:
        return int(match.group(1))
    match = re.search(rf"\b{re.escape(key)}\s*[:=]\s*(\d+)", webpage)
    return int(match.group(1)) if match else None


def _js_json(webpage: str, key: str) -> Any:
    match = re.search(
        rf"\b{re.escape(key)}\s*[:=]\s*(\[[^\]]*\]|\{{.*?\}})", webpage, re.S)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except (TypeError, ValueError):
        return None


def _og(webpage: str, prop: str) -> Optional[str]:
    return _match(
        webpage,
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(prop)}["\'][^>]+'
        rf'content=["\']([^"\']*)',
    )


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _date_from_epoch(value: Any) -> Optional[str]:
    try:
        timestamp = int(value)
    except (TypeError, ValueError):
        return None
    return _dt.datetime.fromtimestamp(
        timestamp, _dt.timezone.utc).date().isoformat()


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def video_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("/"):
        text = BASE + text
    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").casefold()
    if host.endswith("xfeed.com"):
        match = VIDEO_PATH_RE.search(parsed.path)
        if match:
            return f"{BASE}/video/{match.group(1)}"
    if re.fullmatch(r"[A-Za-z0-9._-]+", text):
        return f"{BASE}/video/{text}"
    raise ScraperError(f"Could not find a Xfeed video URL in {value!r}")


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    titles = _js_json(html_text, "EMBED_TITLES") or []
    title = (
        next((item for item in titles if item), None)
        or _js_string(html_text, "title")
        or _og(html_text, "og:title")
        or _match(html_text, r"<title[^>]*>(.*?)</title>")
    )
    title = _clean_text(title)
    title = re.sub(r"(?i),\s*video\s+porno\s*@\s*Xfeed.*$", "", title)
    title = re.sub(r"(?i)\s*@\s*Xfeed.*$", "", title).strip()
    if not title:
        raise ScraperError("Video has no title")

    page_url = (_absolute_url(_og(html_text, "og:url"), url) or url).split(
        "?", 1)[0]
    duration = _js_int(html_text, "EMBED_DURATION")
    if duration is None:
        duration = _js_int(html_text, "duration")
    added = _js_int(html_text, "EMBED_ADDED")
    if added is None:
        added = _js_int(html_text, "add")
    tags = _js_json(html_text, "tags") or []
    if not isinstance(tags, list):
        tags = []

    fragment = {
        "title": title,
        "details": _js_string(html_text, "description"),
        "url": page_url,
        "date": _date_from_epoch(added),
        "image": _absolute_url(_og(html_text, "og:image"), url),
        "duration": duration,
        "tags": [{"name": str(tag)} for tag in tags if tag],
    }
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = video_url_from(value)
    return parse_scene(http_text(url), url)


def parse_scene_list(html_text: str) -> List[Dict[str, Any]]:
    line = next(
        (item for item in html_text.splitlines()
         if item.startswith("window.VIDEOS_JSON")), None)
    if not line:
        return []
    try:
        payload = json.loads(line.split("=", 1)[1].strip().rstrip(";"))
    except (TypeError, ValueError, IndexError):
        return []
    scenes = []
    for video in payload.get("videos") or []:
        if not isinstance(video, dict):
            continue
        title = _clean_text(video.get("t"))
        url = _absolute_url(video.get("u"))
        if not title or not url:
            continue
        scenes.append(_without_empty({
            "title": title,
            "url": url.split("?", 1)[0],
            "image": _absolute_url(video.get("upu") or video.get("upu128")),
            "date": _date_from_epoch(video.get("add")),
            "duration": video.get("d"),
        }))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    query = urllib.parse.urlencode({"q": title.strip()})
    scenes = parse_scene_list(http_text(f"{BASE}/s/?{query}"))
    return scenes[:limit] if limit else scenes


def clean_title(value: str) -> str:
    text = html.unescape((value or "").strip())
    text = EXTENSION_RE.sub("", text)
    text = re.sub(r"(?i)\s*@\s*Xfeed.*$", "", text)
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
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and "xfeed.com" in str(url):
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Scrape xfeed.com metadata.")
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Fetch one scene")
    scene.add_argument("target", help="Video URL or id")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    return parser


def _index_entries(_index_url, _timeout, limit, kind):
    """Return the latest scenes from the site's search listing."""
    if kind not in {"scene", "auto", "all"}:
        return []
    scenes = parse_scene_list(http_text(f"{BASE}/s/?q="))
    return [{"url": scene["url"], "title": scene["title"]} for scene in scenes[:limit or None]]


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(
        argv, __file__, entries_provider=_index_entries)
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

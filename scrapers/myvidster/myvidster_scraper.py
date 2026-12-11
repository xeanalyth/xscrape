#!/usr/bin/env python3
"""Scrape scene metadata from myvidster.com.

MyVidster is a video bookmarking site rather than a video host.  Bookmark
pages expose a schema.org ``VideoObject`` JSON-LD graph plus the original
source page and embed URL.  This script scrapes the bookmark metadata and the
page's tag list.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Proxy support follows the environment Stash runs in: ``MYVIDSTER_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  SOCKS proxies are supported
through ``curl``.
"""

from __future__ import annotations

import argparse
import difflib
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

BASE = "https://www.myvidster.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "MYVIDSTER_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"/(?:mobile/)?(?:video|vsearch)/(?P<id>\d+)", re.I)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:myvidster\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|video\s+bookmark\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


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
            "MYVIDSTER_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set MYVIDSTER_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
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


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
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


def _date(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        year, month, day = match.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}"
    match = re.search(r"(\d{1,2})\s+([A-Za-z]{3,9})[, ]+\s*(\d{4})", text)
    if match:
        day, month, year = match.groups()
        for fmt in ("%d %B %Y", "%d %b %Y"):
            try:
                import datetime as _dt
                return _dt.datetime.strptime(
                    f"{day} {month} {year}", fmt).date().isoformat()
            except ValueError:
                continue
    return None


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
    """Strip downloader noise and MyVidster branding from a title."""
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)",
        "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = re.sub(r"(?i)\s*[-|]\s*MyVidster.*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def title_query_variants(value: str, sizes=(None, 8, 6, 4)) -> List[str]:
    """Return progressively shorter search queries for a scene title.

    Library titles often carry a tube-site suffix ("... | Redtube Free Anal
    Porn Videos, ...") that makes the MyVidster search return nothing. Try the
    cleaned title, the part before a pipe separator, then keyword windows.
    Punctuation is dropped because the site search ignores it anyway.
    """
    def query_text(text: str) -> str:
        text = clean_title(text)
        text = re.sub(r"[^\w\s]+", " ", text, flags=re.UNICODE)
        return " ".join(text.split())

    raw = _clean_text(value)
    candidates = [query_text(raw)]
    head = raw.split("|", 1)[0]
    if head != raw:
        candidates.append(query_text(head))
    words = query_text(raw).split()
    for size in sizes:
        if size and len(words) > size:
            candidates.append(" ".join(words[:size]))
    seen, result = set(), []
    for query in candidates:
        key = query.casefold()
        if query and key not in seen:
            seen.add(key)
            result.append(query)
    return result


# ---------------------------------------------------------------------------
# JSON-LD helpers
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


def _video_objects(html_text: str) -> List[Dict[str, Any]]:
    return _typed(_ld_graph(html_text), "VideoObject")


def _image_url(value: Any, base: str) -> Optional[str]:
    if isinstance(value, list) and value:
        value = value[0]
    if isinstance(value, dict):
        value = value.get("url")
    text = _clean_text(value)
    return urllib.parse.urljoin(base, text) if text else None


def _page_title(html_text: str, video: Dict[str, Any]) -> Optional[str]:
    header = _match(
        html_text, r'<div\s+class="details_header">(.*?)</div>')
    if header:
        anchors = re.findall(
            r"<a\b[^>]*>(.*?)</a>", header, re.S | re.I)
        if anchors:
            title = _clean_text(re.sub(r"<[^>]+>", " ", anchors[-1]))
            if title:
                return title
    title = _clean_text(video.get("name"))
    title = re.sub(
        r"\s*[-|]\s*MyVidster\s*$", "", title, flags=re.I).strip()
    title = re.sub(
        r"\s+video bookmark\s*[-|]?\s*$", "", title, flags=re.I).strip()
    return title or None


def _tag_names(html_text: str) -> List[str]:
    block = _match(
        html_text,
        r'<div[^>]*id="video-tags-card"[^>]*>(.*?)</div>\s*</div>',
    )
    if not block:
        return []
    names = [
        _clean_text(re.sub(r"<[^>]+>", " ", inner))
        for inner in re.findall(
            r'<a\b[^>]*href="[^"]*/tag/[^"]*"[^>]*>(.*?)</a>',
            block, re.S | re.I)
    ]
    return [name for name in _dedupe(names) if name]


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a MyVidster bookmark page into a Stash scene fragment."""
    videos = _video_objects(html_text)
    if not videos:
        raise ScraperError("Scene page has no VideoObject metadata")
    video = videos[0]
    canonical = _canonical(html_text, url)

    title = _page_title(html_text, video)
    if not title:
        raise ScraperError("Scene has no title")

    image = _image_url(
        video.get("thumbnailUrl")
        or _match(html_text, r'property="og:image"\s+content="([^"]+)"'),
        canonical)

    bookmarker = _clean_text(_match(
        html_text, r"Bookmarked by:\s*<br\s*/?>\s*<a\b[^>]*>(.*?)</a>"))
    source_url = _clean_text(_match(
        html_text, r'rel="videolink"\s+href="([^"]+)"'))
    if not source_url:
        source_url = _clean_text(video.get("sameAs"))
    source_host = urllib.parse.urlsplit(source_url).hostname or ""

    description = ""
    desc_block = _match(
        html_text, r"<div[^>]*id='desc_less'[^>]*>(.*?)</div>")
    if desc_block:
        cleaned = _clean_text(re.sub(r"<[^>]+>", " ", desc_block))
        cleaned = re.sub(
            r"\(\s*more\s*\)", "", cleaned, flags=re.I).strip()
        if cleaned and cleaned.casefold() != "more":
            description = cleaned
    if not description:
        meta = _clean_text(_match(
            html_text, r'<meta\s+name="description"\s+content="([^"]*)"'))
        if meta and "video bookmark collected by" not in meta.casefold():
            description = meta
    if not description:
        parts = []
        if bookmarker:
            parts.append(f"Bookmarked by {bookmarker}.")
        if source_host:
            parts.append(f"Source: {source_host}.")
        description = " ".join(parts)

    fragment: Dict[str, Any] = {
        "title": title,
        "url": canonical,
        "date": _date(video.get("uploadDate")),
        "image": image,
        "details": description or None,
        "code": str(
            _match(html_text, r'name="myv_id=(\d+)"')
            or _match(canonical, r"/(?:video|vsearch)/(\d+)")
            or ""
        ) or None,
        "tags": [{"name": name} for name in _tag_names(html_text)],
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    match = SCENE_PATH_RE.search(text)
    if match:
        return f"{BASE}/video/{match.group('id')}"
    if text.isdigit():
        return f"{BASE}/video/{text}"
    raise ScraperError(f"Not a MyVidster video URL: {value!r}")


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    match = SCENE_PATH_RE.search(text)
    if not match:
        raise ScraperError(f"Not a MyVidster video URL: {value!r}")
    url = text
    return parse_scene(http_text(url), url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for chunk in re.split(r'(?=<div class="vidresult")', html_text or ""):
        if 'class="vidresult' not in chunk:
            continue
        href = _match(chunk, r'href="(/vsearch/[^"]+)"')
        if not href:
            continue
        video_href = href.replace("/vsearch/", "/video/", 1)
        match = SCENE_PATH_RE.search(video_href)
        if not match:
            continue
        video_id = match.group("id")
        if video_id in seen:
            continue
        title = _clean_text(_match(
            chunk,
            r'<span style="font-size:15px;">\s*<a\b[^>]*>(.*?)</a>',
        ))
        if not title:
            title = _clean_text(_match(chunk, r'<img\b[^>]*\balt="([^"]+)"'))
        if not title:
            continue
        seen.add(video_id)
        image = _match(chunk, r'<img\b[^>]*\bsrc="([^"]+)"')
        entry: Dict[str, Any] = {
            "title": title,
            "url": urllib.parse.urljoin(BASE, video_href),
        }
        if image:
            entry["image"] = urllib.parse.urljoin(BASE, image)
        scenes.append(entry)
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/search/?q={urllib.parse.quote_plus(query)}"
    return parse_scene_list(http_text(url), limit=limit)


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


def title_matches(candidate: str, query: str) -> bool:
    """Return True when a search hit plausibly matches the requested title.

    MyVidster's search is word-based and returns loosely related bookmarks for
    almost any query, so the first hit is not safe to use. Accept an exact or
    prefix title, or a high overall similarity.
    """
    left = _normalise_title(candidate)
    right = _normalise_title(query)
    if not left or not right:
        return False
    if left == right or left.startswith(right) or right.startswith(left):
        return True
    return difflib.SequenceMatcher(None, left, right).ratio() >= 0.7


def matching_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    return [
        item for item in search_scenes(query, limit=limit)
        if title_matches(item.get("title", ""), query)
    ]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    queries = title_query_variants(title)
    if not queries:
        return None
    for query in queries:
        for candidate in matching_scenes(query, limit=limit):
            url = candidate.get("url")
            if not url:
                continue
            try:
                return fetch_scene(url)
            except ScraperError:
                continue
    return None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and SCENE_PATH_RE.search(url):
        return fetch_scene(url)

    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return matching_scenes(str(payload.get("name") or ""), limit=20)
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
    results = search_scenes(args.title, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best(results, clean_title(args.title))
    for row in results:
        row["best_match"] = row is best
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
            "Scrape myvidster.com bookmark metadata "
            "(Stash-compatible fragments)."))
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: MYVIDSTER_PROXY, HTTPS_PROXY, HTTP_PROXY or "
              "ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment",
        ],
        help=("Run as a Stash script scraper: read JSON on stdin, write JSON "
              "on stdout"))
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search", help="Search bookmarks by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    batch = sub.add_parser("batch", help="Scrape many video URLs into JSONL")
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
            payload = json.load(sys.stdin)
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

#!/usr/bin/env python3
"""Scrape scene metadata from xxxbunker.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

XXXBunker publishes a schema.org ``VideoObject`` JSON-LD block with title,
description, duration, thumbnail and player URL.  The actual MP4 is served by
``/player/<id>``; the script exposes the metadata, and the matching yt-dlp
plugin resolves the player sources.

Proxy support follows the environment Stash runs in: ``XXXBUNKER_PROXY`` (or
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

BASE = "https://xxxbunker.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "XXXBUNKER_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(r"^/(?:\d+|[A-Za-z0-9_]+)/?$")
RESERVED_PATHS = {
    "categories", "newest", "toprated", "mostviewed", "ourfavorites",
    "pornstars", "search", "rss", "player", "embed", "login", "register",
    "upload", "dmca", "terms", "privacy", "contact", "about", "blog",
}
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:xxxbunker\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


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
        "curl", "-sSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "XXXBUNKER_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: "
            f"{proc.stderr.strip() or proc.returncode}")
    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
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
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set XXXBUNKER_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    return body.decode("utf-8", "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    return bool(host) and urllib.request.proxy_bypass(host)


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
                "curl is required for SOCKS proxies; install curl or unset "
                "the proxy environment variables")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _match(pattern: str, text: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    if not match:
        return None
    return match.group(1) if match.groups() else match.group(0)


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "",
        re.S | re.I)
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
    match = re.match(r"(\d+)\s*min", text, re.I)
    return int(match.group(1)) * 60 if match else None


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
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _ld_objects(html_text: str) -> List[Dict[str, Any]]:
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


def _ld_video(html_text: str) -> Dict[str, Any]:
    for item in _ld_objects(html_text):
        if str(item.get("@type", "")).casefold() == "videoobject":
            return item
    return {}


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    video = _ld_video(html_text)
    canonical = _canonical(html_text, url)

    title = _clean_text(video.get("name"))
    if not title:
        title = _clean_text(_match(r"<h1\b[^>]*>(.*?)</h1>", html_text))
    if not title:
        title = _clean_text(_match(r"<title\b[^>]*>(.*?)</title>", html_text))
        title = re.sub(r"\s*:\s*XXXBunker.*$", "", title, flags=re.I)
    if not title:
        raise ScraperError("Video has no title")

    thumbs = video.get("thumbnailUrl")
    image = None
    if isinstance(thumbs, list) and thumbs:
        image = _clean_text(thumbs[0])
    elif isinstance(thumbs, str):
        image = _clean_text(thumbs)
    if not image:
        image = _match(r'<meta\s+property="og:image"\s+content="([^"]+)"',
                       html_text)
    if image:
        image = urllib.parse.urljoin(canonical, image)

    tag_block = _match(
        r'<div class="keywords">(.*?)</div>', html_text) or ""
    tags = _dedupe(
        m.group(1) for m in re.finditer(
            r"<a\b[^>]*>(.*?)</a>", tag_block, re.S | re.I))

    fragment = {
        "title": title,
        "url": canonical,
        "image": image,
        "duration": _parse_duration(video.get("duration")),
        "details": _clean_text(video.get("description")) or None,
        "tags": [{"name": name} for name in tags],
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    for match in re.finditer(
            r'<a\s+href="(/(?:\d+|[A-Za-z0-9_]+))"\s+data-anim="[^"]*">'
            r'(.*?)</a>', html_text or "", re.S | re.I):
        href, inner = match.groups()
        title = _clean_text(_match(
            r'<span class="title">(.*?)</span>', inner))
        if not title:
            continue
        image = _attr(
            _match(r'(<img\b[^>]*>)', inner) or "", "data-src")
        if not image:
            image = _attr(_match(r'(<img\b[^>]*>)', inner) or "", "src")
        # Duration/views are siblings of the anchor in the result card.
        tail = html_text[match.end():match.end() + 600]
        duration = _parse_duration(_match(
            r'<span class="duration">\s*([^<]+?)\s*</span>', tail))
        scenes.append({key: value for key, value in {
            "title": title,
            "url": urllib.parse.urljoin(BASE, href),
            "image": urllib.parse.urljoin(BASE, image) if image else None,
            "duration": duration,
        }.items() if value not in (None, "", [], {})})
        if limit and len(scenes) >= limit:
            break
    return scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    path = urllib.parse.urlsplit(text).path
    if not SCENE_PATH_RE.match(path) \
            or path.strip("/").casefold() in RESERVED_PATHS:
        raise ScraperError(f"Not an XXXBunker scene URL: {value!r}")
    return parse_scene(http_text(text), text)


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/search/{urllib.parse.quote_plus(query)}"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    return parse_scene_list(markup, limit=limit)


def parse_pornstar_index(html_text: str) -> List[Dict[str, str]]:
    """Parse one page of the /pornstars A-Z name index.

    XXXBunker has no individual performer pages; the index cards link to a
    ``/search/<name>`` video listing.  Keep the name and thumbnail only.
    """
    performers: List[Dict[str, str]] = []
    for match in re.finditer(
            r'<a\s+href="/search/[^"]+"[^>]*>\s*'
            r'<span class="title">(.*?)</span>(.*?)</a>',
            html_text or "", re.S | re.I):
        name = _clean_text(match.group(1))
        if not name:
            continue
        image = _attr(
            _match(r"(<img\b[^>]*>)", match.group(2)) or "", "data-src")
        if not image:
            image = _attr(
                _match(r"(<img\b[^>]*>)", match.group(2)) or "", "src")
        performers.append({
            "name": name,
            "image": urllib.parse.urljoin(BASE, image) if image else "",
        })
    return [item for item in performers if item["name"]]


def _pornstar_page_url(page: int, letter: Optional[str] = None) -> str:
    query = f"?letter={letter}" if letter else ""
    if page <= 1:
        return f"{BASE}/pornstars{query}"
    return f"{BASE}/pornstars/page-{page}{query}"


def _pornstar_page_count(html_text: str) -> int:
    match = re.search(r"Page\s+\d+\s+of\s+(\d+)", html_text or "", re.I)
    if match:
        return int(match.group(1))
    pages = [int(value) for value in re.findall(
        r"/pornstars/page-(\d+)", html_text or "")]
    return max(pages) if pages else 1


def _pornstar_page(
        letter: Optional[str], page: int) -> tuple:
    html_text = http_text(_pornstar_page_url(page, letter))
    if "Traffic Verification" in html_text:
        raise ScraperError(
            "XXXBunker requested human verification for the pornstar index")
    return parse_pornstar_index(html_text), html_text


def _match_performer(
        entries: Iterable[Dict[str, str]], wanted: str) -> Optional[Dict[str, Any]]:
    for entry in entries:
        if _normalise_title(entry["name"]) == wanted:
            return {key: value for key, value in entry.items() if value}
    return None


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    """Look up an exact name in the A-Z index.

    Each letter is sorted and paginated, so search the first page, then binary
    search the remaining letter pages.  This keeps a lookup to a handful of
    requests and avoids the site's aggressive traffic verification.
    """
    wanted = _normalise_title(name)
    if not wanted:
        return None

    letter = wanted[0] if wanted[0].isalpha() else None
    first_entries, _ = _pornstar_page(letter, 1)
    if not first_entries:
        return None
    if wanted < _normalise_title(first_entries[0]["name"]):
        return None
    if wanted <= _normalise_title(first_entries[-1]["name"]):
        return _match_performer(first_entries, wanted)
    if letter is None:
        return None

    second_entries, second_html = _pornstar_page(letter, 2)
    if not second_entries:
        return None
    total = _pornstar_page_count(second_html) or 2
    if wanted <= _normalise_title(second_entries[-1]["name"]):
        return _match_performer(second_entries, wanted)

    low, high = 2, total
    while low <= high:
        middle = (low + high) // 2
        page_entries = (second_entries if middle == 2
                        else _pornstar_page(letter, middle)[0])
        if not page_entries:
            return None
        if wanted < _normalise_title(page_entries[0]["name"]):
            high = middle - 1
            continue
        if wanted > _normalise_title(page_entries[-1]["name"]):
            low = middle + 1
            continue
        return _match_performer(page_entries, wanted)
    return None


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    performer = performer_for_name(name)
    return [performer] if performer and limit != 0 else []


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    name = str(payload.get("name") or "")
    if not name:
        url = str(payload.get("url") or "")
        path = urllib.parse.urlsplit(url).path
        match = re.match(r"^/search/([^/?#]+)", path)
        if match:
            name = urllib.parse.unquote_plus(match.group(1))
    return performer_for_name(name) or {}


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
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


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and SCENE_PATH_RE.match(urllib.parse.urlsplit(url).path or ""):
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
        return search_scenes(str(payload.get("name") or ""), limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByName":
        return search_performers(
            str(payload.get("name") or ""), limit=20)
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    raise ScraperError(f"Unsupported Stash action: {action}")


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


def _cmd_performer(args: argparse.Namespace) -> int:
    performer = performer_for_name(args.name)
    if not performer:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(performer, indent=2, ensure_ascii=False))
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
        description="Scrape XXXBunker metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: XXXBUNKER_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByName",
                 "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    performer = sub.add_parser(
        "performer", help="Look up a name in the pornstar index")
    performer.add_argument("name")
    performer.set_defaults(func=_cmd_performer)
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

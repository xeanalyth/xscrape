#!/usr/bin/env python3
"""Scrape scene metadata from prnvids.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

PRNVIDS is a WordPress tube/catalogue. Scene pages expose schema.org
VideoObject microdata (title, description, duration, thumbnail, upload date
and an external embed URL). This script reads that metadata and the WordPress
category/tag classes.

Proxy support follows the environment Stash runs in: ``PRNVIDS_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case). SOCKS proxies are supported
through ``curl``.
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
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://prnvids.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PRNVIDS_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"^/(?P<category>[^/?#]+)/(?P<slug>[^/?#]+)/?$", re.I)
RESERVED_CATEGORIES = {
    "page", "feed", "comments", "wp-json", "wp-admin", "wp-content",
    "category", "tag", "author", "search", "adult-actors", "porn-niches",
    "porn-stars",
}
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:prnvids\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|porn\s+video\s+tube\b"
    r"|xxx\s+videos?\b)"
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
            "PRNVIDS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set PRNVIDS_PROXY, "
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
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)",
        "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


# ---------------------------------------------------------------------------
# Microdata / page helpers
# ---------------------------------------------------------------------------


def _itemprop(html_text: str, name: str) -> Optional[str]:
    found = None
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I | re.S):
        if (_attr(tag, "itemprop") or "").casefold() == name.casefold():
            value = _attr(tag, "content")
            if value:
                found = value
    return found


def _main_article(html_text: str) -> tuple[Optional[str], str]:
    match = re.search(
        r"<article\b((?=[^>]*(?:itemprop=[\"']video[\"']|"
        r"itemtype=[\"']https?://schema\.org/VideoObject[\"']))[^>]*)>"
        r"(.*?)</article>",
        html_text or "", re.S | re.I)
    if not match:
        return None, ""
    return match.group(1), match.group(2)


def _term_names(attrs: str, prefix: str) -> List[str]:
    names = []
    for value in re.findall(
            rf"(?<![\w-]){re.escape(prefix)}-([A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)",
            attrs or "", re.I):
        if value.casefold() in {"post", "format", "video", "icon"}:
            continue
        names.append(value.replace("-", " ").title())
    return _dedupe(names)


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a PRNVIDS scene page into a Stash scene fragment."""
    attrs, article = _main_article(html_text)
    if attrs is None:
        raise ScraperError("Scene page has no VideoObject microdata")
    canonical = _canonical(html_text, url)

    title = _clean_text(_itemprop(article, "name"))
    if not title:
        title = _clean_text(_match(html_text, r"<h1\b[^>]*>(.*?)</h1>"))
    if not title:
        raise ScraperError("Scene has no title")

    description = _clean_text(_itemprop(article, "description"))
    if description and _normalise_title(description) == _normalise_title(title):
        description = ""

    categories = _term_names(attrs, "category")
    tags = _term_names(attrs, "tag")
    performers = [
        {"name": name}
        for name in _term_names(attrs, "actors")
    ]

    post_id = _match(attrs, r"\bpost-(\d+)\b")

    fragment: Dict[str, Any] = {
        "title": title,
        "url": canonical,
        "date": _date(_itemprop(article, "uploadDate")),
        "image": _clean_text(_itemprop(article, "thumbnailUrl")) or None,
        "duration": _parse_duration(_itemprop(article, "duration")),
        "details": description or None,
        "code": post_id,
        "studio": {"name": "PRNVIDS", "url": BASE + "/"},
        "performers": performers,
        "tags": [{"name": name} for name in _dedupe(categories + tags)],
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    parsed = urllib.parse.urlsplit(text)
    match = SCENE_PATH_RE.match(parsed.path)
    if not match or match.group("category").casefold() in RESERVED_CATEGORIES:
        raise ScraperError(f"Not a PRNVIDS scene URL: {value!r}")
    return f"{BASE}/{match.group('category')}/{match.group('slug')}/"


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = _scene_url_from(value)
    return parse_scene(http_text(url), url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def _scene_cards(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for chunk in re.split(
            r"(?=<article\b[^>]*class=[\"'][^\"']*video-preview-item)",
            html_text or "", flags=re.I):
        if "video-preview-item" not in chunk:
            continue
        href = _match(chunk, r"<a\b[^>]*\bhref=[\"']([^\"']+)[\"']")
        if not href:
            continue
        path = urllib.parse.urlsplit(href).path
        match = SCENE_PATH_RE.match(path)
        if not match or match.group("category").casefold() in RESERVED_CATEGORIES:
            continue
        slug = match.group("slug").casefold()
        if slug in seen:
            continue
        title_tag = re.search(
            r"<a\b[^>]*\btitle=[\"'][^\"']*[\"'][^>]*>", chunk, re.I)
        title = _clean_text(_attr(
            title_tag.group(0) if title_tag else "", "title"))
        if not title:
            title = _clean_text(_match(
                chunk, r"<header\b[^>]*class=[\"']entry-header[\"'][^>]*>"
                r".*?<span>(.*?)</span>"))
        if not title:
            title = _clean_text(_match(chunk, r"<img\b[^>]*\balt=[\"']([^\"']+)"))
        if not title:
            continue
        seen.add(slug)
        image = _match(chunk, r"<img\b[^>]*class=[\"']video-main-thumb[\"'][^>]*"
                             r"\bsrc=[\"']([^\"']+)")
        if not image:
            image = _match(chunk, r"<img\b[^>]*\bsrc=[\"']([^\"']+)")
        entry: Dict[str, Any] = {
            "title": title,
            "url": urllib.parse.urljoin(BASE, href),
        }
        if image and not image.startswith("data:"):
            entry["image"] = urllib.parse.urljoin(BASE, image)
        scenes.append(entry)
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/?s={urllib.parse.quote_plus(query)}"
    return _scene_cards(http_text(url), limit=limit)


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
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and SCENE_PATH_RE.match(urllib.parse.urlsplit(url).path):
        return fetch_scene(url)
    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


ACTOR_PATH_RE = re.compile(r"/actor/([^/?#]+)", re.I)


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if ACTOR_PATH_RE.search(urllib.parse.urlsplit(text).path or text):
        url = (text if text.startswith("http")
               else urllib.parse.urljoin(BASE + "/", text))
    else:
        slug = text.rstrip("/").rsplit("/", 1)[-1]
        if not slug:
            raise ScraperError(f"Not a PRNVIDS actor URL: {value!r}")
        url = f"{BASE}/actor/{slug}/"
    markup = http_text(url)
    name = _clean_text(_match(
        markup, r'<h1\b[^>]*>.*?Video Actor:\s*<span>(.*?)</span>'))
    if not name:
        title = _clean_text(_match(markup, r"<title>(.*?)</title>"))
        name = re.sub(r"(?i)\s+Adult Actor\s*\|.*$", "", title).strip()
    if not name:
        raise ScraperError(f"Could not find an actor name for {url}")
    canonical = _canonical(markup, url)
    return {"name": name, "urls": [canonical]}


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean_text(name)
    if not query:
        return []
    url = f"{BASE}/wp-json/wp/v2/actors?" + urllib.parse.urlencode({
        "search": query,
        "per_page": max(1, min(limit, 100)),
    })
    try:
        data = json.loads(http_text(url))
    except (ScraperError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    results = []
    for item in data:
        if not isinstance(item, dict):
            continue
        actor_name = _clean_text(item.get("name"))
        link = str(item.get("link") or "").strip()
        if not actor_name or not link:
            continue
        performer = {"name": actor_name, "urls": [link]}
        description = _clean_text(item.get("description"))
        if description:
            performer["details"] = description
        results.append(performer)
    return results


def performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and ACTOR_PATH_RE.search(urllib.parse.urlsplit(url).path or url):
        try:
            return fetch_performer(url)
        except ScraperError:
            pass
    name = str(payload.get("name") or "").strip()
    if name:
        results = search_performers(name, limit=1)
        if results:
            return fetch_performer(results[0]["urls"][0])
    return {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or ""), limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""))
    if action == "performerByFragment":
        return performer_from_fragment(payload)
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
            "Scrape prnvids.com metadata (Stash-compatible fragments)."))
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: PRNVIDS_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL",
            "performerByName", "performerByFragment",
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

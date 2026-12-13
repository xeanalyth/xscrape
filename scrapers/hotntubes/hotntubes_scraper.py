#!/usr/bin/env python3
"""Scrape scene metadata from hotntubes.com.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Hotntubes is a plain server-rendered tube.  Scene pages expose a title, an
OpenGraph image, a direct MP4 and a ``Tags:`` row of ``/top/<tag>`` links.
The page does not publish performers, a studio, a description, an upload date
or a duration, so those fields are left out of the fragment.

Search is the site's ``/top/<query>`` listing, which is where its own
``/search.php`` form redirects.  There are no performer pages, so only scene
actions are provided.

Proxy support follows the environment Stash runs in: ``HOTNTUBES_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  SOCKS proxies are supported
through ``curl``.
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
from typing import Any, Dict, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://hotntubes.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "HOTNTUBES_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"^/(?:to|too)/(?P<id>\d+)(?:[-_/][^/?#]*)?$", re.I)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\[\(\{]*\s*(?:www\s*[.\-]?\s*)?hotntubes(?:\s*[.\-]?\s*com)?"
    r"\s*[\]\)\}]*\s*")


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
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "HOTNTUBES_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int((status_text or "").strip())
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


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
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set HOTNTUBES_PROXY, "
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


def _og(html_text: str, prop: str) -> Optional[str]:
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I | re.S):
        if (_attr(tag, "property") or _attr(tag, "name") or "").casefold() == prop.casefold():
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    og_url = _og(html_text, "og:url")
    return urllib.parse.urljoin(fallback, og_url) if og_url else fallback


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def clean_title(value: str) -> str:
    """Strip downloader noise and site branding from a title."""
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-\u2013\u2014|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def is_scene_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(str(url or "").strip())
    if (parts.hostname or "").casefold() not in ("hotntubes.com", "www.hotntubes.com"):
        return False
    return bool(SCENE_PATH_RE.match(parts.path or ""))


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a Hotntubes scene page into a Stash scene fragment."""
    if not is_scene_url(url):
        raise ScraperError(f"Not a hotntubes scene URL: {url!r}")

    title = _clean_text(_match(
        html_text, r'<h1\b[^>]*\bclass=["\']?h1cls["\']?[^>]*>(.*?)</h1>'))
    if not title:
        title = _clean_text(_match(html_text, r"<h1\b[^>]*>(.*?)</h1>"))
    if not title:
        title = _clean_text(_og(html_text, "og:title"))
        title = re.sub(r"(?i)\s*\|\s*hotntubes\.com\s*$", "", title).strip()
    if not title:
        title = _clean_text(_match(html_text, r"<title>(.*?)</title>"))
        title = re.sub(r"(?i)\s+-\s+hotntubes\.com\s*$", "", title).strip()

    scene: Dict[str, Any] = _without_empty({
        "title": title,
        "url": _canonical(html_text, url),
        "image": _og(html_text, "og:image"),
    })

    tags = []
    tag_block = _match(
        html_text,
        r"Tags:\s*(.*?)(?:<div\b[^>]*\bclass=[\"']?main\b|<footer\b|</body>)")
    for href, name in re.findall(
            r"<a\b[^>]*\bclass=[\"']?linkscts[\"']?[^>]*\bhref=[\"']/top/([^\"']+)[\"'][^>]*>(.*?)</a>",
            tag_block or "", re.S | re.I):
        name = _clean_text(name) or _clean_text(href)
        if name:
            tags.append({"name": name})
    if tags:
        scene["tags"] = _normalise_tag_list(tags)

    return scene


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a URL."""
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(url):
        raise ScraperError(f"Not a hotntubes scene URL: {value!r}")
    return parse_scene(http_text(url), url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def _search_url(title: str) -> str:
    slug = re.sub(r"[^0-9a-z]+", "_", clean_title(title).casefold()).strip("_")
    return f"{BASE}/top/{urllib.parse.quote(slug, safe='_')}"


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse result cards from a Hotntubes listing page."""
    start = (html_text or "").find('id="og-grid"')
    segment = html_text[start:] if start >= 0 else html_text
    end = segment.find("</ul>")
    if end >= 0:
        segment = segment[:end]

    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(r"(?=<li>)", segment):
        if "trgclad" not in chunk:
            continue
        href = _match(
            chunk, r"<a\b[^>]*\bclass=[\"']?trgclad[\"']?[^>]*\bhref=[\"']([^\"']+)")
        if not href:
            continue
        title = _clean_text(_match(chunk, r"<p\b[^>]*\bclass=[\"']?clip[\"']?[^>]*>(.*?)</p>"))
        if not title:
            title = _clean_text(_attr(
                _match(chunk, r"(<img\b[^>]*>)") or "", "alt"))
        if not title:
            continue
        image = _match(chunk, r"<img\b[^>]*\bsrc=[\"']([^\"']+)")
        if image:
            image = _html.unescape(image)
        scenes.append(_without_empty({
            "title": title,
            "url": urllib.parse.urljoin(BASE + "/", href),
            "image": urllib.parse.urljoin(BASE + "/", image) if image else None,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search Hotntubes by title and return scene fragments."""
    cleaned = clean_title(title)
    if not cleaned:
        return []
    try:
        html_text = http_text(_search_url(cleaned))
    except ScraperError as exc:
        if exc.status == 404:
            return []
        raise
    return parse_scene_list(html_text, limit=limit)[:limit]


def pick_best(results: List[Dict[str, Any]], wanted: str) -> Optional[Dict[str, Any]]:
    """Choose the result that best matches *wanted*."""
    if not results:
        return None
    wanted_key = _normalise_title(wanted)
    if not wanted_key:
        return results[0]
    for item in results:
        if _normalise_title(str(item.get("title") or "")) == wanted_key:
            return item
    for item in results:
        candidate = _normalise_title(str(item.get("title") or ""))
        if candidate.startswith(wanted_key) or wanted_key.startswith(candidate):
            return item
    return results[0]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    results = search_scenes(cleaned, limit=limit)
    best = pick_best(results, cleaned)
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
    if url and is_scene_url(url):
        return fetch_scene(url)
    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


# ---------------------------------------------------------------------------
# Stash entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or payload.get("title") or ""), limit=20)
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
            "Scrape hotntubes.com metadata (Stash-compatible fragments)."))
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: HOTNTUBES_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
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

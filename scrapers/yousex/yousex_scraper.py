#!/usr/bin/env python3
"""Scrape scene metadata from yousex.me.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

YouSexMe is a catalogue/proxy site. Scene pages are ``/id-<id>/<slug>/`` and
publish schema.org Article/WebPage data plus a visible metadata block with the
duration, upload date and category tags. The video itself is an xVideos embed
and is not hosted here.

Search uses the site's ``/find/?s=`` page.  That page loads results through a
Cloudflare-protected AJAX endpoint, so optional FlareSolverr support is used
when available to return real cards.

Proxy support follows the environment Stash runs in: ``YOUSEX_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case). FlareSolverr is always contacted
without the proxy, but the configured proxy is forwarded to its browser.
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
from xscrape_common.triggers import run_trigger_words_cli
from xscrape_common.flaresolverr import note_response as _note_response
from xscrape_common.flaresolverr import request_with_session
from xscrape_common.flaresolverr import solver_default_url as _solver_default_url
from xscrape_common.flaresolverr import (
    clearance_headers as _clearance_headers,
    persist_solution as _persist_solution,
)

BASE = "https://yousex.me"
TRIGGER_WORDS = ("YouSexMe", "YouSex")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "YOUSEX_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
FLARESOLVERR_URL = (
    os.environ.get("YOUSEX_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or _solver_default_url()
)
FLARESOLVERR_TIMEOUT = int(
    os.environ.get("YOUSEX_FLARESOLVERR_TIMEOUT_MS") or 30000)
FLARESOLVERR_SESSION = (
    os.environ.get("YOUSEX_FLARESOLVERR_SESSION") or "yousex")

SCENE_PATH_RE = re.compile(
    r"^/id-(?P<id>\d+)/(?P<slug>[^/?#]+)/?$", re.I)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:yousex(?:me)?\b\s*(?:[.\-]?\s*(?:me|dot\s*me))?"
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


def _headers(url: str, proxy: Optional[str]) -> Dict[str, str]:
    clearance = _clearance_headers(url, proxy)
    headers = {
        "User-Agent": clearance.get("User-Agent") or USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    }
    if clearance.get("Cookie"):
        headers["Cookie"] = clearance["Cookie"]
    return headers


def _curl_text(url: str, proxy: str) -> str:
    headers = _headers(url, proxy)
    cmd = [
        "curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", headers["User-Agent"],
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
    ]
    if headers.get("Cookie"):
        cmd += ["-H", f"Cookie: {headers['Cookie']}"]
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "YOUSEX_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers(url, proxy))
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
            f"Request failed for {url}: {exc.reason}. Set YOUSEX_PROXY, "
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
    try:
        if proxy:
            if shutil.which("curl"):
                body = _curl_text(url, proxy)
            elif proxy.lower().startswith("socks"):
                raise ScraperError(
                    "curl is required for SOCKS proxies; install curl or unset "
                    "the proxy environment variables")
            else:
                body = _urllib_text(url, proxy)
        else:
            body = _urllib_text(url, None)
    except ScraperError as exc:
        status = getattr(exc, "status", None)
        if status is None:
            match = re.search(r"HTTP (\d{3})", str(exc))
            status = int(match.group(1)) if match else None
        _note_response(url, status, proxy)
        raise
    _note_response(url, 200, proxy)
    return body


def _flaresolverr_text(url: str, proxy: Optional[str] = None) -> Optional[str]:
    """Fetch *url* through FlareSolverr, or return None when unavailable.

    FlareSolverr's browser ignores the proxy environment, so the scraper's
    proxy is forwarded in the payload.  The FlareSolverr API call itself never
    goes through the proxy.
    """
    if not FLARESOLVERR_URL:
        return None
    proxy = proxy or _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": FLARESOLVERR_TIMEOUT,
    }
    data = request_with_session(
        FLARESOLVERR_URL, payload, FLARESOLVERR_TIMEOUT / 1000 + 20,
        session=FLARESOLVERR_SESSION, proxy=proxy)
    if not isinstance(data, dict):
        return None
    if str(data.get("status") or "").casefold() != "ok":
        return None
    _persist_solution(url, data, proxy)
    solution = data.get("solution") or {}
    html_text = solution.get("response")
    return str(html_text) if html_text else None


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
    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    parts = re.findall(
        r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
        text, re.I)
    if parts:
        units = {
            "h": 3600, "hr": 3600, "hrs": 3600,
            "hour": 3600, "hours": 3600,
            "m": 60, "min": 60, "mins": 60,
            "minute": 60, "minutes": 60,
            "s": 1, "sec": 1, "secs": 1,
            "second": 1, "seconds": 1,
        }
        total = sum(
            float(amount) * units[unit.lower()] for amount, unit in parts)
        return int(total) or None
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
            graph = data.get("graph") or data.get("@graph")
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


def _meta(html_text: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I | re.S):
        tag_name = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if tag_name == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a YouSexMe scene page into a Stash scene fragment."""
    canonical = _canonical(html_text, url)
    match = SCENE_PATH_RE.search(urllib.parse.urlsplit(canonical).path)
    if not match:
        raise ScraperError(f"Not a YouSexMe scene URL: {url!r}")
    video_id = match.group("id")

    graph = _ld_graph(html_text)
    article = (_typed(graph, "Article") or [{}])[0]

    title = _clean_text(_match(
        html_text,
        r"id=[\"']videotitle[\"'][^>]*>.*?"
        r"<span[^>]*class=[\"']play-title__text[\"'][^>]*>(.*?)</span>",
    ))
    if not title:
        title = _clean_text(_meta(html_text, "og:title"))
    if not title:
        title = _clean_text(article.get("headline"))
    if not title:
        raise ScraperError("Scene has no title")

    duration = _parse_duration(_match(
        html_text,
        r"id=[\"']video_duration[\"'][^>]*>(.*?)</span>",
    ))

    tags = [
        part.strip()
        for part in str(_meta(html_text, "video:tags") or "").split(",")
        if part.strip()
    ]
    if not tags:
        block = _match(
            html_text,
            r"id=[\"']video-page_details[\"'][^>]*>(.*?)(?:<div[^>]*id=[\"']tag_xid|</main>)",
        )
        if block:
            names = []
            for inner in re.findall(
                    r"<a\b[^>]*href=[\"']/c/[^\"']*[\"'][^>]*>(.*?)</a>",
                    block, re.S | re.I):
                text = _clean_text(re.sub(r"<[^>]+>", " ", inner))
                if text:
                    names.append(text)
            tags = _dedupe(names)

    fragment: Dict[str, Any] = {
        "title": title,
        "url": canonical,
        "date": _date(article.get("datePublished")),
        "image": _clean_text(_meta(html_text, "og:image")) or None,
        "duration": duration,
        "code": video_id,
        "tags": [{"name": name} for name in _dedupe(tags)],
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    parsed = urllib.parse.urlsplit(text)
    match = SCENE_PATH_RE.match(parsed.path)
    if not match:
        raise ScraperError(f"Not a YouSexMe scene URL: {value!r}")
    return f"{BASE}/id-{match.group('id')}/{match.group('slug')}/"


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = _scene_url_from(value)
    return parse_scene(http_text(url), url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for chunk in re.split(
            r"(?=<span\b[^>]*class=[\"'][^\"']*\bitem\b[^\"']*xid)",
            html_text or "", flags=re.I):
        if "xid" not in chunk or 'item_a' not in chunk:
            continue
        href = _attr(
            _match(chunk, r"(<a\b[^>]*class=[\"']item_a[\"'][^>]*>)") or "",
            "href")
        if not href:
            href = _match(chunk, r"<a\b[^>]*\bhref=[\"']([^\"']+)[\"']")
        if not href:
            continue
        parsed = urllib.parse.urlsplit(href)
        match = SCENE_PATH_RE.match(parsed.path)
        if not match:
            continue
        video_id = match.group("id")
        if video_id in seen:
            continue
        title_tag = re.search(
            r"<a\b[^>]*\btitle=[\"'][^\"']*[\"'][^>]*>", chunk, re.I)
        title = _clean_text(_attr(
            title_tag.group(0) if title_tag else "", "title"))
        if not title:
            title = _clean_text(_match(
                chunk, r"<span\b[^>]*class=[\"']item_title[\"'][^>]*>(.*?)</span>"))
        if not title:
            title = _clean_text(_attr(
                _match(chunk, r"(<img\b[^>]*>)") or "", "alt"))
        if not title:
            continue
        seen.add(video_id)
        image = _match(chunk, r"<img\b[^>]*\bsrc=[\"']([^\"']+)")
        entry: Dict[str, Any] = {
            "title": title,
            "url": f"{BASE}/id-{video_id}/{match.group('slug')}/",
        }
        if image and not image.startswith("data:"):
            entry["image"] = urllib.parse.urljoin(BASE, image)
        duration = _parse_duration(_match(
            chunk, r"<span\b[^>]*class=[\"']duration[\"'][^>]*>(.*?)</span>"))
        if duration:
            entry["duration"] = duration
        scenes.append(entry)
        if limit and len(scenes) >= limit:
            break
    return scenes


def _search_once(
        query: str, limit: int = 20,
        allow_solver: bool = True) -> List[Dict[str, Any]]:
    url = f"{BASE}/find/?s={urllib.parse.quote_plus(query)}"
    try:
        scenes = parse_scene_list(http_text(url), limit=limit)
    except ScraperError:
        scenes = []
    if scenes:
        return scenes
    if not allow_solver:
        return []
    solved = _flaresolverr_text(url)
    if solved:
        return parse_scene_list(solved, limit=limit)
    return []


def search_queries(title: str) -> List[str]:
    """Return search queries to try, longest useful prefix first.

    The site returns an empty page for long queries, so cap queries at five
    words and fall back to shorter leading-word prefixes while there are enough
    words to stay specific.
    """
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    words = query.split()
    top = min(len(words), 5)
    queries: List[str] = []
    for count in range(top, 1, -1):
        candidate = " ".join(words[:count])
        if candidate not in queries:
            queries.append(candidate)
    return queries or [query]


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    for index, query in enumerate(search_queries(title)):
        # The solver solve is expensive; only attempt it on the primary query
        # so an unavailable solver cannot stack multiple timeouts past Stash's
        # scraper limit.
        scenes = _search_once(
            query, limit=limit, allow_solver=index == 0)
        if scenes:
            return scenes
    return []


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


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or ""), limit=20)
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
        description="Scrape yousex.me metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: YOUSEX_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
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


def trigger_words() -> List[str]:
    """Return default filename trigger words for Scrape Orchestrator."""
    return list(TRIGGER_WORDS)


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    trigger_result = run_trigger_words_cli(arguments, trigger_words)
    if trigger_result is not None:
        return trigger_result
    _index_result = run_index_cli(arguments, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603
    parser = build_parser()
    args = parser.parse_args(arguments)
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

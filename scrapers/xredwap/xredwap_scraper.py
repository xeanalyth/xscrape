#!/usr/bin/env python3
"""Scrape scene metadata from xredwap.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

xRedWap is a small mobile/WAP site that links to XVideos CDN files.  Scene pages
under ``/xvid/video/<id>/<slug>`` contain a plain ``<video><source ...>`` player
and the title; search pages under ``/xvid/search.php?k=`` list cards.

The site is unreachable from some networks (including this machine's current
proxy at times).  The scraper itself has no special network requirements and
will work whenever the site is reachable.

Proxy support: ``XREDWAP_PROXY`` (or ``--proxy``), then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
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
from xscrape_common.flaresolverr import apply_solver_proxy
from xscrape_common.flaresolverr import (
    clearance_headers as _clearance_headers,
    persist_solution as _persist_solution,
)

BASE = "https://xredwap.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "XREDWAP_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
FLARESOLVERR_URL = (
    os.environ.get("XREDWAP_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or "http://flaresolverr:8191/v1"
)
# Keep the direct request plus a solver attempt inside the orchestrator's 45 s
# per-scraper budget. A cold solve needs the solver to start Chrome and clear
# the challenge; 15 s either succeeds quickly or is not going to make it.
FLARESOLVERR_TIMEOUT = int(
    os.environ.get("XREDWAP_FLARESOLVERR_TIMEOUT_MS") or 15000)
_FLARESOLVERR_EXPLICIT = bool(
    os.environ.get("XREDWAP_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL"))

SCENE_PATH_RE = re.compile(r"^/xvid/video/(?P<id>[^/?#]+)/")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class BlockedError(ScraperError):
    """The site is behind a challenge that this egress cannot clear."""


_proxy_override: Optional[str] = None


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
    ]
    if headers.get("Cookie"):
        cmd += ["-H", f"Cookie: {headers['Cookie']}"]
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "XREDWAP_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: "
            f"{proc.stderr.strip() or proc.returncode}")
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
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set XREDWAP_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    return body.decode("utf-8", "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    return bool(host) and urllib.request.proxy_bypass(host)


def _looks_like_challenge(text: str) -> bool:
    head = (text or "")[:30000]
    return bool(
        "data-pow=" in head
        or "Establishing a secure connection" in head
        or "shield-challenge.js" in head
        or "cf-chl-" in head
        or re.search(
            r"(?is)<title>\s*(?:just a moment|attention required|access denied)",
            head,
        )
    )


def _flaresolverr_text(url: str, proxy: Optional[str] = None) -> Optional[str]:
    """Fetch *url* through FlareSolverr, or return None when unavailable.

    The solver's browser does not inherit the proxy environment, so the
    resolved proxy is forwarded in the payload.  The solver API itself is
    always called directly.
    """
    if not FLARESOLVERR_URL:
        return None
    proxy = proxy or _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    payload = json.dumps(apply_solver_proxy({
        "cmd": "request.get",
        "url": url,
        "maxTimeout": FLARESOLVERR_TIMEOUT,
    }, proxy)).encode("utf-8")
    request = urllib.request.Request(
        FLARESOLVERR_URL, data=payload,
        headers={"Content-Type": "application/json"})
    # FlareSolverr is a local service; never send it through the external proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(
                request, timeout=FLARESOLVERR_TIMEOUT / 1000 + 5) as response:
            data = json.load(response)
    except (OSError, ValueError, urllib.error.URLError):
        return None
    if str(data.get("status") or "").casefold() != "ok":
        return None
    _persist_solution(url, data, proxy)
    solution = data.get("solution") or {}
    html_text = solution.get("response")
    return str(html_text) if html_text else None


def http_text(url: str, proxy: Optional[str] = None) -> str:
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
        if exc.status not in (403, 429, 503) and not _FLARESOLVERR_EXPLICIT:
            raise
        body = None

    if body is not None and not _looks_like_challenge(body):
        return body

    solved = _flaresolverr_text(url)
    if solved is not None:
        return solved
    if body is not None:
        return body
    raise BlockedError(
        f"Request failed for {url}; Cloudflare did not clear and FlareSolverr "
        "is unavailable")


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
    match = re.match(r"(\d+)\s*min", text, re.I)
    return int(match.group(1)) * 60 if match else None


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def _dedupe(values: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for value in values:
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = re.sub(
        r"(?i)\s*-\s*XRedWap\.CoM.*$", "", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    canonical = _canonical(html_text, url)

    title = _clean_text(_match(
        r"<div class='video_headline'[^>]*>(.*?)</div>", html_text))
    if not title:
        title = _clean_text(_match(r"<title>(.*?)</title>", html_text))
        title = re.sub(r"\s*-\s*XRedWap\.CoM.*$", "", title, flags=re.I)
    if not title:
        raise ScraperError("Video has no title")

    poster = _attr(_match(r"(<video\b[^>]*>)", html_text) or "", "poster")
    if poster:
        poster = urllib.parse.urljoin(canonical, poster)

    fragment = {
        "title": title,
        "url": canonical,
        "image": poster,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div id="video_[^"]*")', html_text or "")
    for chunk in chunks:
        if 'id="video_' not in chunk:
            continue
        href = _match(
            r'href="(https?://(?:www\.)?xredwap\.com/xvid/video/[^"]+)"',
            chunk)
        if not href:
            continue
        title = _clean_text(_match(
            r'<a\b[^>]*href="[^"]*xvid/video/[^"]*"[^>]*>(.*?)</a>', chunk))
        if not title:
            title = _attr(
                _match(r'(<a\b[^>]*href="[^"]*xvid/video/[^"]*"[^>]*>)', chunk)
                or "", "title")
        if not title:
            continue
        image = _attr(_match(r"(<img\b[^>]*>)", chunk) or "", "src")
        duration = _parse_duration(_match(
            r'<span class="duration">\s*([^<]+?)\s*</span>', chunk))
        scenes.append({key: value for key, value in {
            "title": title,
            "url": href,
            "image": image,
            "duration": duration,
        }.items() if value not in (None, "", [], {})})
        if limit and len(scenes) >= limit:
            break
    return scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if not SCENE_PATH_RE.search(urllib.parse.urlsplit(text).path or ""):
        raise ScraperError(f"Not an xRedWap scene URL: {value!r}")
    return parse_scene(http_text(text), text)


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/xvid/search.php?k={urllib.parse.quote_plus(query)}"
    return parse_scene_list(http_text(url), limit=limit)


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
    if url and SCENE_PATH_RE.search(urllib.parse.urlsplit(url).path or ""):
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
        description="Scrape xRedWap metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: XREDWAP_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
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
            except BlockedError:
                # The orchestrator treats an empty result as "no match"; a
                # per-lookup ERROR line only inflates the error count.
                result = [] if search_action else {}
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

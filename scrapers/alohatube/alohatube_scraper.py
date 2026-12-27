#!/usr/bin/env python3
"""Scrape scene metadata from alohatube.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``decode``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Alohatube is an index/aggregator.  It has no per-video pages: every card links
to ``/ktm/view.cgi?gid=<id>&u=<destination>`` and that URL returns an HTTP 302
to the partner site.  The card itself supplies the title, thumbnail, duration
and source site, which is what this scraper returns.  The scene URL stays on
alohatube.com so re-scraping remains possible.

Proxy support follows the environment Stash runs in: ``ALOHATUBE_PROXY`` (or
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.alohatube.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "ALOHATUBE_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

OUT_PATH_RE = re.compile(r"/ktm/view\.cgi(?:\?|$)", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:aloha\s*tube\b\s*(?:[.\-]?\s*(?:com|xxx))?"
    r"|free\s+sex\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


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
            "curl is required when a proxy is configured; install curl or "
            "unset ALOHATUBE_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set ALOHATUBE_PROXY, "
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
    match = re.match(r"(\d+)\s*min", text, re.I)
    if match:
        return int(match.group(1)) * 60
    return None


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def clean_title(value: str) -> str:
    """Strip downloader noise and Alohatube branding from a title."""
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _source_name(target: str) -> Optional[str]:
    """Return a readable source-site name from a destination URL."""
    host = urllib.parse.urlsplit(str(target or "")).hostname or ""
    host = re.sub(r"^(?:www|m|mobile|en)\.", "", host, flags=re.I)
    if not host:
        return None
    label = host.split(".")[0]
    label = re.sub(r"[-_]+", " ", label).strip()
    return label.title() or None


# ---------------------------------------------------------------------------
# Outgoing-link resolution
# ---------------------------------------------------------------------------


def decode_redirect(value: Any) -> Optional[str]:
    """Return the destination URL stored in an Alohatube /ktm/view.cgi link."""
    text = str(value or "").strip()
    if not text:
        return None
    url = urllib.parse.urljoin(BASE, _html.unescape(text))
    parsed = urllib.parse.urlsplit(url)
    if not OUT_PATH_RE.search(parsed.path):
        return None
    query = urllib.parse.parse_qs(parsed.query)
    target = (query.get("u") or query.get("url") or [None])[0]
    if not target:
        return None
    target = _html.unescape(str(target)).strip()
    if not re.match(r"^https?://", target, re.I):
        return None
    return target


def _needs_redirect_lookup(value: Any) -> bool:
    """True for a /ktm/view.cgi link that carries only a gid (no u param)."""
    url = urllib.parse.urljoin(BASE, _html.unescape(str(value or "").strip()))
    parsed = urllib.parse.urlsplit(url)
    if not OUT_PATH_RE.search(parsed.path):
        return False
    query = urllib.parse.parse_qs(parsed.query)
    if query.get("u") or query.get("url"):
        return False
    return bool(query.get("gid"))


def _curl_final_url(url: str, proxy: str) -> Optional[str]:
    cmd = [
        "curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", USER_AGENT,
        "-o", "/dev/null", "-w", "%{url_effective}", url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset ALOHATUBE_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout.strip() or None


def _urllib_final_url(url: str, proxy: Optional[str]) -> Optional[str]:
    request = urllib.request.Request(url, method="HEAD", headers={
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
            return response.geturl()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set ALOHATUBE_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
        ) from exc


def resolve_target(value: Any) -> Optional[str]:
    """Resolve a gid-only /ktm/view.cgi link by following its HTTP redirect."""
    if not _needs_redirect_lookup(value):
        return decode_redirect(value)
    url = urllib.parse.urljoin(BASE, _html.unescape(str(value).strip()))
    proxy = _proxy()
    if proxy and not _bypass_proxy(url):
        if shutil.which("curl"):
            final = _curl_final_url(url, proxy)
        elif proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables")
        else:
            final = _urllib_final_url(url, proxy)
    else:
        final = _urllib_final_url(url, None)
    if final and re.match(r"^https?://", final, re.I):
        return final
    return None


def _target_metadata(url: str) -> Dict[str, Any]:
    """Read title/image/duration from a partner page, with a URL fallback."""
    try:
        page = http_text(url)
    except ScraperError:
        page = ""
    data: Dict[str, Any] = {}
    if page:
        for prop in ("og:title", "twitter:title"):
            match = re.search(
                rf'<meta\b[^>]*(?:property|name)=["\']{re.escape(prop)}["\'][^>]*'
                r'content=["\']([^"\']+)["\']', page, re.I)
            if match:
                title = _clean_text(match.group(1))
                if title:
                    data["title"] = title
                    break
        if not data.get("title"):
            match = re.search(
                r"<title\b[^>]*>(.*?)</title>", page, re.S | re.I)
            if match:
                metadata_title = _clean_text(match.group(1))
                if metadata_title:
                    data["title"] = metadata_title
        for prop in ("og:image", "twitter:image"):
            match = re.search(
                rf'<meta\b[^>]*(?:property|name)=["\']{re.escape(prop)}["\'][^>]*'
                r'content=["\']([^"\']+)["\']', page, re.I)
            if match:
                data["image"] = urllib.parse.urljoin(
                    url, _html.unescape(match.group(1)))
                break
        match = re.search(
            r'<meta\b[^>]*(?:property|name)=["\']video:duration["\'][^>]*'
            r'content=["\'](\d+)["\']', page, re.I)
        if match:
            data["duration"] = int(match.group(1))
        else:
            match = re.search(
                r'"duration"\s*:\s*"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?"',
                page, re.I)
            if match:
                hours, minutes, seconds = (
                    int(match.group(1) or 0), int(match.group(2) or 0),
                    int(match.group(3) or 0))
                total = hours * 3600 + minutes * 60 + seconds
                if total:
                    data["duration"] = total

    if not data.get("title"):
        path = urllib.parse.urlsplit(url).path
        slug = path.rstrip("/").rsplit("/", 1)[-1]
        slug = re.sub(r"(?i)\.(?:html?|php|aspx?)$", "", slug)
        slug = re.sub(r"^\d+[-_]?", "", slug)
        slug = slug.replace("-", " ").replace("_", " ")
        title = _clean_text(slug)
        if title:
            data["title"] = title
    return data


# ---------------------------------------------------------------------------
# Card parsing
# ---------------------------------------------------------------------------


def _parse_card(chunk: str) -> Optional[Dict[str, Any]]:
    video_id = _match(r'data-video="([^"]+)"', chunk)
    href = _match(r'href="([^"]*/ktm/view\.cgi\?[^"]+)"', chunk)
    if not href:
        return None
    href = _html.unescape(href)
    out_url = urllib.parse.urljoin(BASE, href)
    target = decode_redirect(out_url)

    title = _clean_text(_match(r'aria-label="([^"]+)"', chunk))
    if not title:
        title = _clean_text(_match(
            r'<span\b[^>]*class=["\']?t["\']?[^>]*>(.*?)</span>', chunk))
    if not title:
        return None

    image_match = re.search(
        r'background-image\s*:\s*url\(\s*(?:\'([^\']+)\'|"([^"]+)"|([^)]+))\s*\)',
        chunk, re.I)
    image = next(
        (group for group in image_match.groups() if group), None
    ) if image_match else None
    if image:
        image = _html.unescape(image).strip()
        if image.startswith("//"):
            image = "https:" + image
        image = urllib.parse.urljoin(BASE, image)
    if not image:
        image = _attr(_match(r"(<img\b[^>]*>)", chunk) or "", "data-src") \
            or _attr(_match(r"(<img\b[^>]*>)", chunk) or "", "src")
        if image:
            image = urllib.parse.urljoin(BASE, image)

    times = TIME_RE.findall(_clean_text(chunk))
    duration = _parse_duration(times[-1]) if times else None

    studio_name = _source_name(target) if target else None
    fragment: Dict[str, Any] = {
        "title": title,
        "url": out_url,
    }
    if video_id:
        fragment["code"] = str(video_id)
    if image:
        fragment["image"] = image
    if duration:
        fragment["duration"] = duration
    if studio_name:
        fragment["studio"] = {"name": studio_name}
    return fragment


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse video cards from an Alohatube search/listing page."""
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div\b[^>]*class="th"[^>]*data-video=")',
                      html_text or "")
    for chunk in chunks:
        card = _parse_card(chunk)
        if not card:
            continue
        scenes.append(card)
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/new/?q={urllib.parse.quote_plus(query)}"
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


def _target_key(url: str) -> str:
    """Compare destination URLs without tracking query strings."""
    parsed = urllib.parse.urlsplit(str(url or ""))
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host + parsed.path.rstrip("/")


def fetch_scene(value: Any) -> Dict[str, Any]:
    """Resolve an Alohatube redirect link and return the matching card."""
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    out_url = urllib.parse.urljoin(BASE, _html.unescape(text))
    target = resolve_target(out_url)
    if not target:
        raise ScraperError(
            f"Not an Alohatube outgoing video URL: {value!r}")

    target_info = _target_metadata(target)
    query = target_info.get("title") or ""
    if query:
        cards = search_scenes(query, limit=40)
        wanted = _target_key(target)
        for card in cards:
            if _target_key(decode_redirect(card.get("url")) or "") == wanted:
                return card

    # The card may have rotated out of the current listing.  Fall back to the
    # destination page rather than returning an unrelated card.
    title = query
    if not title:
        raise ScraperError(f"Could not resolve Alohatube link {value!r}")
    fragment: Dict[str, Any] = {"title": title, "url": out_url}
    gid = (urllib.parse.parse_qs(
        urllib.parse.urlsplit(out_url).query).get("gid") or [None])[0]
    if gid:
        fragment["code"] = str(gid)
    if target_info.get("image"):
        fragment["image"] = target_info["image"]
    if target_info.get("duration"):
        fragment["duration"] = target_info["duration"]
    studio_name = _source_name(target)
    if studio_name:
        fragment["studio"] = {"name": studio_name}
    return fragment


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return None
    return pick_best(search_scenes(query, limit=limit), query)


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and OUT_PATH_RE.search(url):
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


def _cmd_decode(args: argparse.Namespace) -> int:
    target = decode_redirect(args.target)
    if not target:
        print("Could not decode URL.", file=sys.stderr)
        return 1
    print(target)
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
        description="Scrape Alohatube metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: ALOHATUBE_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser(
        "scene", help="Print a scene fragment for an Alohatube redirect URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    decode = sub.add_parser("decode", help="Decode a /ktm/view.cgi link")
    decode.add_argument("target")
    decode.set_defaults(func=_cmd_decode)

    batch = sub.add_parser("batch", help="Scrape many redirect URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603 - simple module-level option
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
            except Exception as exc:  # keep Stash batches alive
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

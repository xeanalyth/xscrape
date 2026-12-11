#!/usr/bin/env python3
"""Scrape scene metadata from bigvideo.net.

BigVideo indexes videos from other tubes. Each scene page carries schema.org
JSON-LD plus the original tube name, categories and occasional performer links.
Search results are served by the site's AJAX endpoint:

    /cache/find/1/?format=ajax&s=<query>

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required. Proxy support follows the
environment Stash runs in: ``BIGVIDEO_PROXY`` (or ``--proxy``) overrides, then
the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
"""

from __future__ import annotations

import argparse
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

BASE = "https://bigvideo.net"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "BIGVIDEO_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(r"/(?:video|embed/)-?(?P<id>[A-Za-z0-9]+)", re.I)
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9]+$")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bbigvideo\b\s*"
    r"(?:[.\-]?\s*(?:net|dot\s*net))?\s*[\)\]\}]*\s*",
    re.I,
)
JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
ITEM_RE = re.compile(
    r'<span\b[^>]*class=["\'][^"\']*\bitem\b[^"\']*["\'][^>]*'
    r'id=["\']post-(?P<id>[^"\']+)["\'][^>]*>(?P<body>.*?)'
    r'(?=<span\b[^>]*class=["\'][^"\']*\bitem\b[^"\']*["\'][^>]*'
    r'id=["\']post-|</div>\s*</div>\s*$|$)',
    re.S | re.I,
)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


def _normalize_proxy(value: Any) -> str:
    text = str(value or "").strip()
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


def _headers() -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
        "X-Requested-With": "XMLHttpRequest",
    }


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml,application/json",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-H", "X-Requested-With: XMLHttpRequest",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset BIGVIDEO_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers())
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set BIGVIDEO_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
        ) from exc
    return body.decode(charset, "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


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
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables"
            )
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    return " ".join(text.split())


def _match(markup: str, pattern: str, flags: int = re.S) -> Optional[str]:
    match = re.search(pattern, markup, flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _absolute(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _json_ld_items(markup: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for match in JSON_LD_RE.finditer(markup):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        graph = data.get("@graph") if isinstance(data, dict) else None
        candidates = graph if isinstance(graph, list) else (
            data if isinstance(data, list) else [data])
        items.extend(item for item in candidates if isinstance(item, dict))
    return items


def _typed_item(markup: str, wanted: str) -> Dict[str, Any]:
    return next(
        (item for item in _json_ld_items(markup)
         if str(item.get("@type") or "").casefold() == wanted.casefold()),
        {},
    )


def _parse_date(value: Any) -> Optional[str]:
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "-".join(match.groups()) if match else None


def _parse_duration(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    iso = re.fullmatch(
        r"P(?:(?P<days>\d+)D)?"
        r"(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?"
        r"(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?",
        text,
        re.I,
    )
    if iso and any(iso.groups()):
        parts = {key: float(val or 0) for key, val in iso.groupdict().items()}
        return int(
            parts["days"] * 86400 + parts["hours"] * 3600
            + parts["minutes"] * 60 + parts["seconds"]
        )
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    match = re.match(r"(\d+)\s*min", text, re.I)
    if match:
        return int(match.group(1)) * 60
    return None


def _dedupe(values: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for value in values:
        text = _clean_text(value)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _anchor_links(markup: str, prefix: str) -> List[str]:
    values = []
    for match in re.finditer(
            r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
            markup, re.S | re.I):
        href = html.unescape(match.group(1))
        if urllib.parse.urlsplit(href).path.startswith(prefix):
            values.append(_clean_text(match.group(2)))
    return _dedupe(values)


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
        r"4k|uhd)\b)+\s*$",
        "",
        text,
    )
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def video_id_from(value: Any) -> str:
    text = str(value or "").strip()
    if VIDEO_ID_RE.fullmatch(text) and not text.startswith("http"):
        return text
    match = VIDEO_PATH_RE.search(text)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find a BigVideo video id in {value!r}")


def scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if VIDEO_PATH_RE.search(text):
        return urllib.parse.urljoin(BASE + "/", text).split("?", 1)[0]
    return f"{BASE}/video-{video_id_from(text)}/"


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _scene_block(markup: str) -> str:
    start = markup.find('id="video-page_details"')
    if start < 0:
        start = markup.find("<div class=\"play-page\">")
    if start < 0:
        return markup
    end = markup.find('<div class="play__side"', start)
    return markup[start:end if end > start else start + 20000]


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    video = _typed_item(markup, "VideoObject")
    title = _clean_text(
        _match(markup, r'<span\b[^>]*class=["\'][^"\']*play-title__text'
                      r'[^"\']*["\'][^>]*>(.*?)</span>')
        or video.get("name")
        or _match(markup, r'<meta\b[^>]*property=["\']og:title["\'][^>]*'
                          r'content=["\']([^"\']*)["\']')
        or _match(markup, r"<title>(.*?)</title>")
    )
    if not title:
        raise ScraperError("Video has no title")

    block = _scene_block(markup)
    tags = [{"name": name} for name in _anchor_links(block, "/category/")]
    performers = [{"name": name} for name in _anchor_links(block, "/star/")]

    tube_block = ""
    tube_match = re.search(
        r'id=["\']video_tube_show["\'].*?(?=id=["\']video_duration_show)',
        block, re.S | re.I)
    if tube_match:
        tube_block = tube_match.group(0)
    studio_name = next(iter(_anchor_links(tube_block, "/tag/")), "")

    details = _clean_text(video.get("description") or "")
    details = re.sub(
        r"\s*Complete on Bigvideo\.(?:Net|net)\.\s*$", "", details).strip()
    if not details or normalize_title(details) == normalize_title(title):
        details = None

    canonical = _match(
        markup,
        r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
    )
    fragment: Dict[str, Any] = {
        "title": title,
        "code": video_id_from(url),
        "url": _absolute(canonical, url) if canonical else scene_url_from(url),
        "date": _parse_date(video.get("uploadDate")),
        "image": _absolute(video.get("thumbnailUrl"), url),
        "details": details,
        "duration": _parse_duration(video.get("duration")),
        "studio": {"name": studio_name} if studio_name else None,
        "performers": performers,
        "tags": tags,
    }
    return _without_empty(fragment)


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


def parse_scene_list(markup: str) -> List[Dict[str, Any]]:
    scenes = []
    for match in ITEM_RE.finditer(markup):
        body = match.group("body")
        href = _match(body, r'<a\b[^>]*href=["\']([^"\']*video-[^"\']+)["\']')
        if not href:
            continue
        title = _match(body, r'<a\b[^>]*\btitle=["\']([^"\']+)["\']')
        if not title:
            title = _match(body, r'<span\b[^>]*item_title_text[^>]*>(.*?)</span>')
        if not title:
            title = _match(body, r'<img\b[^>]*\balt=["\']([^"\']+)["\']')
        title = _clean_text(title)
        if not title:
            continue
        image = _match(body, r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']')
        duration = _parse_duration(
            _match(body, r'<span\b[^>]*class=["\'][^"\']*\bduration\b'
                         r'[^"\']*["\'][^>]*>(.*?)</span>'))
        studio = _match(
            body,
            r'<a\b[^>]*href=["\'][^"\']*/tag/[^"\']*["\'][^>]*>(.*?)</a>',
        )
        tags = [{"name": name} for name in _anchor_links(body, "/category/")]
        scene = {
            "title": title,
            "url": scene_url_from(html.unescape(href)),
            "image": _absolute(image),
            "duration": duration,
            "studio": {"name": _clean_text(studio)} if studio else None,
            "tags": tags,
        }
        scenes.append(_without_empty(scene))
    return scenes


def _search_once(text: str) -> List[Dict[str, Any]]:
    query = urllib.parse.urlencode({"s": text})
    try:
        return parse_scene_list(
            http_text(f"{BASE}/cache/find/1/?format=ajax&{query}"))
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    cleaned = " ".join(title.split())
    scenes = _search_once(cleaned)
    if not scenes:
        # The search backend dislikes punctuation used in some titles
        # ("0$HUN ..."), but the same words separated by spaces work.
        simplified = " ".join(
            re.sub(r"[^\w\s-]", " ", cleaned).split())
        if simplified and simplified != cleaned:
            scenes = _search_once(simplified)
    return scenes[:limit] if limit else scenes


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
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


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    return parse_scene(http_text(url), url)


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
    if not best:
        return None
    try:
        return fetch_scene(str(best.get("url") or ""))
    except ScraperError:
        return best


# ---------------------------------------------------------------------------
# Stash entry point
# ---------------------------------------------------------------------------


STAR_PATH_RE = re.compile(r"/star/([^/?#]+)", re.I)


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    match = STAR_PATH_RE.search(urllib.parse.urlsplit(text).path or text)
    if match:
        url = (text if text.startswith("http")
               else urllib.parse.urljoin(BASE + "/", text))
    else:
        slug = text.rstrip("/").rsplit("/", 1)[-1]
        if not slug:
            raise ScraperError(f"Not a BigVideo star URL: {value!r}")
        url = f"{BASE}/star/{slug}/"
    markup = http_text(url)
    name = _clean_text(_match(markup, r"<h1[^>]*>(.*?)</h1>"))
    name = re.sub(r"(?i)\s+Porn Videos$", "", name).strip()
    if not name:
        raise ScraperError(f"Could not find a star name for {url}")
    image = _absolute(
        _match(markup, r'<meta\b[^>]*property=["\']og:image["\'][^>]*'
                       r'content=["\']([^"\']+)["\']'))
    details = _clean_text(
        _match(markup, r'<meta\b[^>]*property=["\']og:description["\'][^>]*'
                       r'content=["\']([^"\']+)["\']'))
    performer = {
        "name": name,
        "url": _absolute(_match(
            markup,
            r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']'
        ) or url),
        "image": image,
        "details": details,
    }
    return _without_empty(performer)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean_text(name)
    if not query:
        return []
    url = f"{BASE}/cache/find/1/?format=ajax&" + urllib.parse.urlencode(
        {"s": query})
    try:
        markup = http_text(url)
    except ScraperError:
        return []
    results = []
    seen = set()
    tokens = [token.casefold() for token in re.findall(r"[A-Za-z0-9]+", query)]
    for href, label in re.findall(
            r'href=["\'](/star/[^"\']+)["\'][^>]*>(.*?)</a>',
            markup, re.S | re.I):
        performer_name = _clean_text(re.sub(r"<[^>]+>", " ", label))
        if not performer_name:
            continue
        key = performer_name.casefold()
        if tokens and not all(token in key for token in tokens):
            continue
        performer_url = urllib.parse.urljoin(BASE + "/", href)
        if performer_url in seen:
            continue
        seen.add(performer_url)
        results.append({"name": performer_name, "urls": [performer_url]})
        if len(results) >= limit:
            break
    return results


def performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and STAR_PATH_RE.search(urllib.parse.urlsplit(url).path or url):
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
        name = clean_title(str(payload.get("name") or payload.get("title") or ""))
        return search_scenes(name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        if url and VIDEO_PATH_RE.search(str(url)):
            return fetch_scene(url)
        title = payload.get("title") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = os.path.basename(str(files[0].get("path") or ""))
        return scene_for_title(str(title)) or {}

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


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        raise ScraperError(f"Could not read {args.input}: {exc}") from exc
    out = sys.stdout if args.out in (None, "-") else open(args.out, "w", encoding="utf-8")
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
        description="Scrape bigvideo.net metadata (Stash-compatible fragments).")
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL",
                 "performerByName", "performerByFragment"],
        help="Run as a Stash script scraper",
    )
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    batch = sub.add_parser("batch")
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

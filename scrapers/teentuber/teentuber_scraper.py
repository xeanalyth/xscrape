#!/usr/bin/env python3
"""Scrape scene metadata from teentuber.xxx.

TeenTuber publishes schema.org ``VideoObject`` JSON-LD on every scene page,
including a direct MP4 ``contentUrl``. The listing and search pages expose
video cards as ``data-*`` attributes.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or an array of fragments) to stdout.

No third-party Python packages are required. Proxy support follows the
environment Stash runs in: ``TEENTUBER_PROXY`` (or ``--proxy``) overrides, then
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

BASE = "https://www.teentuber.xxx"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "TEENTUBER_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(
    r"/(?:v-nook|v|embed)/(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?", re.I)
VIDEO_ID_RE = re.compile(r"^\d+$")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bteen\s*tuber\b\s*"
    r"(?:[.\-]?\s*(?:xxx|dot\s*xxx))?\s*[\)\]\}]*\s*",
    re.I,
)
JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
ANCHOR_RE = re.compile(r"<a\b(?P<attrs>[^>]*)>(?P<body>.*?)</a>", re.S | re.I)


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
    }


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml,application/json",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset TEENTUBER_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set TEENTUBER_PROXY, "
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
        return int(value) or None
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
        return total or None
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
    if VIDEO_ID_RE.fullmatch(text):
        return text
    match = VIDEO_PATH_RE.search(text)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find a TeenTuber video id in {value!r}")


def scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if VIDEO_PATH_RE.search(text):
        return urllib.parse.urljoin(BASE + "/", text).split("?", 1)[0]
    video_id = video_id_from(text)
    return f"{BASE}/embed/{video_id}/"


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _tags(markup: str, video: Dict[str, Any]) -> List[str]:
    block = _match(
        markup,
        r'<ul\b[^>]*data-blocktags=["\']1["\'][^>]*>(.*?)</ul>',
    ) or ""
    values = re.findall(r'<a\b[^>]*\btitle=["\']([^"\']+)["\']', block, re.I)
    keywords = str(video.get("keywords") or "")
    values.extend(keywords.split(","))
    return _dedupe(values)


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    video = _typed_item(markup, "VideoObject")
    title = _clean_text(
        video.get("name")
        or _match(markup, r"<title>(.*?)</title>")
        or _match(markup, r'<h1\b[^>]*>(.*?)</h1>')
    )
    if not title:
        raise ScraperError("Video has no title")

    details = _clean_text(video.get("description") or "") or None
    if details and normalize_title(details) == normalize_title(title):
        details = None

    canonical = _match(
        markup,
        r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
    )
    image = video.get("thumbnailUrl")
    if isinstance(image, list):
        image = next((item for item in image if item), None)
    fragment: Dict[str, Any] = {
        "title": title,
        "code": video_id_from(url),
        "url": _absolute(canonical, url) if canonical else scene_url_from(url),
        "date": _parse_date(video.get("uploadDate")),
        "image": _absolute(image, url),
        "details": details,
        "duration": _parse_duration(video.get("duration")),
        "tags": [{"name": name} for name in _tags(markup, video)],
    }
    return _without_empty(fragment)


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    return parse_scene(http_text(url), url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def parse_scene_list(markup: str) -> List[Dict[str, Any]]:
    scenes = []
    seen = set()
    for match in ANCHOR_RE.finditer(markup):
        attrs = match.group("attrs")
        video_id = _attr(match.group(0), "data-i")
        data_s = _attr(match.group(0), "data-s")
        data_u = _attr(match.group(0), "data-u")
        if not video_id or not data_s or not data_u:
            continue
        if not video_id.isdigit():
            continue
        title = _clean_text(_attr(match.group(0), "title"))
        if not title:
            continue
        slug = data_u.strip("/")
        url = f"{BASE}{data_s}{video_id}/{slug}/"
        if url in seen:
            continue
        body = match.group("body")
        image = _match(body, r'<img\b[^>]*\bdata-src=["\']([^"\']+)["\']')
        if not image:
            image = _match(body, r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']')
        duration = _parse_duration(_match(
            body, r'<span\b[^>]*class=["\'][^"\']*\bunit-t\b[^"\']*["\']'
                  r'[^>]*>([^<]+)</span>'))
        seen.add(url)
        scenes.append(_without_empty({
            "title": title,
            "url": url,
            "image": _absolute(image),
            "duration": duration,
        }))
    return scenes


def _search_once(text: str) -> List[Dict[str, Any]]:
    query = urllib.parse.urlencode({"hl": "en", "skey": text})
    try:
        return parse_scene_list(http_text(f"{BASE}/teen?{query}"))
    except ScraperError as exc:
        text = str(exc)
        if (exc.status in (404, 410, 429, 503)
                or re.search(r"\b(?:404|410|429|503)\b", text)):
            return []
        raise


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    cleaned = " ".join(title.split())
    words = cleaned.split()
    # TeenTuber's search returns 404 rather than an empty page for some long
    # queries. Try progressively shorter prefixes before giving up.
    variants = [cleaned]
    for count in (6, 5, 4, 3):
        if len(words) > count:
            candidate = " ".join(words[:count])
            if candidate not in variants:
                variants.append(candidate)
    scenes = []
    for variant in variants:
        scenes = _search_once(variant)
        if scenes:
            break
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
        description="Scrape teentuber.xxx metadata (Stash-compatible fragments).")
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment"],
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


def _index_entries(_index_url, _timeout, limit, kind):
    """Return current scenes from the site's search listing."""
    if kind not in {"scene", "auto", "all"}:
        return []
    return [
        {"url": scene["url"], "title": scene["title"]}
        for scene in search_scenes("sex", limit=limit or 20)
    ]


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(
        argv, __file__, entries_provider=_index_entries)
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

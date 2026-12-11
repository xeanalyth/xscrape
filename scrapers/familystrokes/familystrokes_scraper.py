#!/usr/bin/env python3
"""Scrape scene and performer metadata from familystrokes.com.

FamilyStrokes is a TeamSkeet/Gamma tour site. Movie pages are statically
rendered with schema.org ``VideoObject`` JSON-LD, model pages with
``ProfilePage``/``Person`` JSON-LD, and search results as HTML cards.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or an array of fragments) to stdout.

No third-party Python packages are required. Proxy support follows the
environment Stash runs in: ``FAMILYSTROKES_PROXY`` (or ``--proxy``) overrides,
then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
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

BASE = "https://www.familystrokes.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "FAMILYSTROKES_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

MOVIE_PATH_RE = re.compile(r"/movies/(?P<slug>[^/?#]+)", re.I)
MODEL_PATH_RE = re.compile(r"/models/(?P<slug>[^/?#]+)", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b(?:family\s*strokes|familystrokes)\b"
    r"\s*(?:[.\-]?\s*(?:com|dot\s*com))?\s*[\)\]\}]*\s*",
    re.I,
)
JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
VCARD_RE = re.compile(
    r'<a\b(?P<attrs>[^>]*)>(?P<body>.*?)</a>', re.S | re.I)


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
            "unset FAMILYSTROKES_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set FAMILYSTROKES_PROXY, "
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
    text = re.sub(r"(?i)<\s*/?\s*(?:br|p)\s*/?\s*>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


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
    text = re.sub(
        r"(?i)\s*\|\s*[^|]*\b(?:porn\s+video|family\s*strokes)\b.*$",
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


def movie_slug_from(value: Any) -> str:
    text = str(value or "").strip()
    match = MOVIE_PATH_RE.search(text)
    if match:
        return match.group("slug")
    slug = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    if not slug:
        raise ScraperError(f"Could not find a FamilyStrokes movie slug in {value!r}")
    return slug


def model_slug_from(value: Any) -> str:
    text = str(value or "").strip()
    match = MODEL_PATH_RE.search(text)
    if match:
        return match.group("slug")
    slug = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    if not slug:
        raise ScraperError(f"Could not find a FamilyStrokes model slug in {value!r}")
    return slug


def scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if MOVIE_PATH_RE.search(text):
        return f"{BASE}/movies/{movie_slug_from(text)}"
    return f"{BASE}/movies/{movie_slug_from(text)}"


def performer_url_from(value: Any) -> str:
    return f"{BASE}/models/{model_slug_from(value)}"


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    video = _typed_item(markup, "VideoObject")
    title = _clean_text(
        video.get("name")
        or _match(markup, r'<meta\b[^>]*property=["\']og:title["\'][^>]*'
                          r'content=["\']([^"\']*)["\']')
        or _match(markup, r"<title>(.*?)</title>")
    )
    if not title:
        raise ScraperError("Video has no title")

    details = _clean_text(video.get("description") or "") or None
    if details and normalize_title(details) == normalize_title(title):
        details = None

    performers = []
    for actor in video.get("actor") or []:
        if isinstance(actor, dict):
            name = _clean_text(actor.get("name"))
            person = {"name": name} if name else {}
            actor_url = _absolute(actor.get("url"), url)
            if person and actor_url:
                person["url"] = actor_url
            if person:
                performers.append(person)
        else:
            name = _clean_text(actor)
            if name:
                performers.append({"name": name})
    unique_performers = []
    seen_names = set()
    for person in performers:
        key = person["name"].casefold()
        if key in seen_names:
            continue
        seen_names.add(key)
        unique_performers.append(person)
    performers = unique_performers

    tags = []
    for match in re.finditer(
            r'<li\b[^>]*class=["\'][^"\']*\btag\b[^"\']*["\'][^>]*>(.*?)</li>',
            markup, re.S | re.I):
        name = _clean_text(match.group(1))
        if name and name.casefold() != "null":
            tags.append(name)

    series = _clean_text(_match(
        markup,
        r'<a\b[^>]*class=["\'][^"\']*series-link[^"\']*["\'][^>]*>(.*?)</a>',
    ))
    canonical = _match(
        markup,
        r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
    )
    image = video.get("thumbnailUrl")
    if isinstance(image, list):
        image = next((item for item in image if item), None)

    fragment: Dict[str, Any] = {
        "title": title,
        "code": movie_slug_from(url),
        "url": _absolute(canonical, url) if canonical else scene_url_from(url),
        "date": _parse_date(video.get("uploadDate")),
        "image": _absolute(image, url),
        "details": details,
        "studio": {"name": series or "Family Strokes"},
        "performers": performers,
        "tags": [{"name": name} for name in _dedupe(tags)],
    }
    return _without_empty(fragment)


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


def parse_scene_list(markup: str) -> List[Dict[str, Any]]:
    scenes = []
    seen = set()
    for match in VCARD_RE.finditer(markup):
        attrs = match.group("attrs")
        classes = _attr(match.group(0), "class") or ""
        if "vcard" not in classes.split():
            continue
        href = _attr(match.group(0), "href")
        if not href or "/movies/" not in href:
            continue
        url = _absolute(href)
        if not url or url in seen:
            continue
        body = match.group("body")
        title = _match(body, r'<div\b[^>]*class=["\'][^"\']*vcard-title'
                             r'[^"\']*["\'][^>]*>(.*?)</div>')
        if not title:
            title = _match(body, r'<img\b[^>]*\balt=["\']([^"\']+)["\']')
        title = _clean_text(title)
        if not title:
            continue
        image = _match(body, r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']')
        if not image:
            image = _match(body, r'<img\b[^>]*\bdata-src=["\']([^"\']+)["\']')
        series = _match(
            body,
            r'<span\b[^>]*class=["\'][^"\']*vcard-series[^"\']*["\'][^>]*>(.*?)</span>')
        names = _match(
            body,
            r'<span\b[^>]*class=["\'][^"\']*vcard-views[^"\']*["\'][^>]*>(.*?)</span>')
        performers = [
            {"name": name} for name in _dedupe(
                part.strip() for part in re.split(r",", _clean_text(names)))
        ]
        scene = {
            "title": title,
            "url": url,
            "image": _absolute(image),
            "studio": {"name": _clean_text(series)} if series else None,
            "performers": performers,
        }
        seen.add(url)
        scenes.append(_without_empty(scene))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    query = urllib.parse.urlencode({"filter": title.strip()})
    try:
        scenes = parse_scene_list(http_text(f"{BASE}/search?{query}"))
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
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
# Performer parsing
# ---------------------------------------------------------------------------


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    profile = _typed_item(markup, "ProfilePage")
    person = profile.get("mainEntity") if isinstance(profile, dict) else None
    if not isinstance(person, dict):
        person = _typed_item(markup, "Person")
    name = _clean_text(person.get("name") if isinstance(person, dict) else None)
    if not name:
        raise ScraperError("Performer page has no name")
    image = person.get("image") if isinstance(person, dict) else None
    canonical = _match(
        markup,
        r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
    )
    details = _clean_text(person.get("description") if isinstance(person, dict) else "")
    if details and normalize_title(details) == normalize_title(name):
        details = None
    return _without_empty({
        "name": name,
        "url": _absolute(canonical, url) if canonical else url,
        "image": _absolute(image, url),
        "details": details,
    })


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = performer_url_from(value)
    return parse_performer(http_text(url), url)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return []
    try:
        return [fetch_performer(cleaned)]
    except ScraperError:
        return []


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    results = search_performers(name, limit=1)
    return results[0] if results else None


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
        if url and MOVIE_PATH_RE.search(str(url)):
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
        return search_performers(
            str(payload.get("name") or payload.get("title") or ""), limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if url and MODEL_PATH_RE.search(str(url)):
            return fetch_performer(url)
        return performer_for_name(
            str(payload.get("name") or "")) or {}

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


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    results = search_performers(args.name, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Scrape familystrokes.com metadata (Stash-compatible fragments)."
        ))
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
    performer = sub.add_parser("performer")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    performers = sub.add_parser("performers")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)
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

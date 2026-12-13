#!/usr/bin/env python3
"""Scrape scene and performer metadata from zenporn.com.

ZenPorn is a KVS-style aggregator. Its video pages expose schema.org JSON-LD,
a source ("Added from") link, performer links and tag links. Search results are
regular HTML cards.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required. Proxy support follows the
environment Stash runs in: ``ZENPORN_PROXY`` (or ``--proxy``) overrides, then
the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
"""

from __future__ import annotations

import argparse
import datetime as _dt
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

BASE = "https://zenporn.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "ZENPORN_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(r"/video/(?P<id>\d+)", re.I)
PERFORMER_PATH_RE = re.compile(r"/pornstar/(?P<slug>[^/?#]+)", re.I)
VIDEO_ID_RE = re.compile(r"^\d+$")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\bzenporn\b\s*"
    r"(?:[.\-]?\s*(?:com|dot\s*com))?\s*[\)\]\}]*\s*",
    re.I,
)
JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
ARTICLE_RE = re.compile(
    r'<article\b[^>]*class=["\'][^"\']*\bthumb\b[^"\']*["\'][^>]*>'
    r"(.*?)</article>",
    re.S | re.I,
)
GENERIC_DETAILS_RE = re.compile(
    r"^(?:watch\s+(?:free\s+porn\s+)?|watch\s+).*?"
    r"(?:on\s+zenporn\.com|zenporn\.com).*$",
    re.I | re.S,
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


def _headers(referer: Optional[str] = None) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or f"{BASE}/",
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
            "unset ZENPORN_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set ZENPORN_PROXY, "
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


def _meta(markup: str, key: str) -> Optional[str]:
    tag = re.search(
        rf'<meta\b[^>]*(?:property|name)=["\']{re.escape(key)}["\'][^>]*>',
        markup, re.S | re.I)
    if not tag:
        return None
    return _attr(tag.group(0), "content")


def _parse_date(value: Any) -> Optional[str]:
    if not value:
        return None
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(value))
    if match:
        return "-".join(match.groups())
    try:
        parsed = _dt.datetime.strptime(
            " ".join(str(value).split()), "%d %b %Y")
    except ValueError:
        return None
    return parsed.strftime("%Y-%m-%d")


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


def _generic_details(details: str) -> bool:
    return bool(GENERIC_DETAILS_RE.match(details.strip()))


def _info_block(markup: str) -> str:
    start = markup.find('<div class="video__info">')
    if start < 0:
        return markup
    end = markup.find('<div class="video__side"', start)
    return markup[start:end if end > start else len(markup)]


def _anchor_links(markup: str, prefix: str) -> List[str]:
    values = []
    for match in re.finditer(
            r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
            markup, re.S | re.I):
        href = html.unescape(match.group(1))
        if urllib.parse.urlsplit(href).path.startswith(prefix):
            values.append(_clean_text(match.group(2)))
    return _dedupe(values)


_ACTOR_SPLIT_RE = re.compile(r"\s*(?:,|&|\band\b|\+)\s*", re.I)
_TITLE_PERFORMER_RE = re.compile(
    r"(?i)\b(?:with|starring|featuring|ft\.?)\s+(.+)")
_NAME_WORD_RE = re.compile(r"^[A-Z][\w'\u2019.-]*$")


def _actor_names(value: Any) -> List[str]:
    """Normalise the JSON-LD ``actors`` field.

    ZenPorn serialises it as a JSON *string* (often the literal ``"[]"``), so
    iterating it directly yields ``"["`` and ``"]"``. Decode the string first
    and drop empty entries.
    """
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        if not text or text in ("[]", "{}"):
            return []
        if text[0] in "[{":
            try:
                value = json.loads(text)
            except (ValueError, TypeError):
                return []
        else:
            value = _ACTOR_SPLIT_RE.split(text)
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        value = [value]
    names = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("name")
        if isinstance(item, str):
            name = _clean_text(item).strip("[]{}` ")
            if name:
                names.append(name)
    return _dedupe(names)


def performers_from_title(title: str) -> List[str]:
    """Recover names from ``... with <Name>`` when the page lists none."""
    match = _TITLE_PERFORMER_RE.search(title or "")
    if not match:
        return []
    tail = re.split(
        r"\s+[-\u2013\u2014|/]\s+|\s*[\(\[\{]", match.group(1), maxsplit=1)[0]
    tail = re.sub(r"(?i)\b(?:porn\s*stars?|xxx|uhd|hd|4k)\b", " ", tail)
    names = []
    for candidate in _ACTOR_SPLIT_RE.split(tail):
        candidate = _clean_text(candidate).strip(" .-")
        words = candidate.split()
        if (1 <= len(words) <= 4
                and all(_NAME_WORD_RE.match(word) for word in words)):
            names.append(candidate)
    return _dedupe(names)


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
    raise ScraperError(f"Could not find a ZenPorn video id in {value!r}")


def scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if VIDEO_PATH_RE.search(text):
        return urllib.parse.urljoin(BASE + "/", text).split("?", 1)[0]
    return f"{BASE}/video/{video_id_from(text)}/"


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    video = _typed_item(markup, "VideoObject")
    title = _clean_text(
        _match(markup, r'<h1\b[^>]*class=["\'][^"\']*video__title[^"\']*["\'][^>]*>(.*?)</h1>')
        or video.get("name")
        or _meta(markup, "og:title")
        or _match(markup, r"<title>(.*?)</title>")
    )
    if not title:
        raise ScraperError("Video has no title")

    block = _info_block(markup)
    performer_names = _anchor_links(block, "/pornstar/")
    if not performer_names:
        performer_names = _actor_names(video.get("actors"))
    if not performer_names:
        performer_names = performers_from_title(title)
    performers = [{"name": name} for name in _dedupe(performer_names)]

    tags = [{"name": name} for name in _anchor_links(block, "/search/")]
    studio_name = _clean_text(
        _match(block, r'<a\b[^>]*\bid=["\']source["\'][^>]*>(.*?)</a>')
    )

    details = _clean_text(video.get("description") or "")
    if not details:
        details = _clean_text(_meta(markup, "og:description") or "")
    if (not details or _generic_details(details)
            or re.match(r"(?i)^watch\s+free\s+porn\b", details)):
        details = None

    image = video.get("thumbnailUrl") or _meta(markup, "og:image")
    canonical = _match(
        markup,
        r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
    )
    date = _parse_date(video.get("uploadDate") or _meta(
        markup, "og:video:release_date"))
    duration = _parse_duration(
        video.get("duration") or _meta(markup, "og:video:duration"))

    fragment: Dict[str, Any] = {
        "title": title,
        "code": video_id_from(url),
        "url": _absolute(canonical, url) if canonical else scene_url_from(url),
        "date": date,
        "image": _absolute(image, url),
        "details": details,
        "duration": duration,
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
    for match in ARTICLE_RE.finditer(markup):
        block = match.group(1)
        href = _match(block, r'<a\b[^>]*href=["\']([^"\']*/video/[^"\']+)["\']')
        if not href:
            continue
        title = _match(
            block,
            r'<a\b[^>]*class=["\'][^"\']*thumb__title[^"\']*["\'][^>]*>(.*?)</a>',
        )
        if not title:
            title = _match(block, r'<img\b[^>]*\balt=["\']([^"\']+)["\']')
        title = _clean_text(title)
        if not title:
            continue
        image = _match(block, r'<img\b[^>]*\bdata-lazy=["\']([^"\']+)["\']')
        if not image:
            image = _match(block, r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']')
        duration = _parse_duration(
            _match(block, r'<span\b[^>]*class=["\'][^"\']*thumb__time[^"\']*["\'][^>]*>(.*?)</span>'))
        date = _parse_date(_clean_text(
            _match(block, r'<span\b[^>]*class=["\'][^"\']*thumb__date[^"\']*["\'][^>]*>(.*?)</span>')))
        studio = _match(
            block,
            r'<a\b[^>]*class=["\'][^"\']*thumb__site[^"\']*["\'][^>]*>(.*?)</a>',
        )
        scene = {
            "title": title,
            "url": scene_url_from(html.unescape(href)),
            "image": _absolute(image),
            "date": date,
            "duration": duration,
            "studio": {"name": _clean_text(studio)} if studio else None,
        }
        scenes.append(_without_empty(scene))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    query = urllib.parse.urlencode({"s": title.strip()})
    try:
        scenes = parse_scene_list(http_text(f"{BASE}/search/?{query}"))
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


def performer_slug(value: Any) -> str:
    text = str(value or "").strip()
    match = PERFORMER_PATH_RE.search(text)
    if match:
        return match.group("slug")
    slug = re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")
    if not slug:
        raise ScraperError(f"Could not derive a performer slug from {value!r}")
    return slug


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    name = _clean_text(_match(
        markup,
        r'<h1\b[^>]*class=["\'][^"\']*model__name[^"\']*["\'][^>]*>(.*?)</h1>',
    ))
    if not name:
        raise ScraperError("Performer page has no name")
    image = _match(
        markup,
        r'<div\b[^>]*class=["\'][^"\']*model__photo[^"\']*["\'][^>]*>.*?'
        r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']',
    )
    canonical = _match(
        markup,
        r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
    )
    return _without_empty({
        "name": name,
        "url": _absolute(canonical, url) if canonical else url,
        "image": _absolute(image, url),
    })


def fetch_performer(value: Any) -> Dict[str, Any]:
    slug = performer_slug(value)
    url = f"{BASE}/pornstar/{slug}/"
    return parse_performer(http_text(url), url)


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    try:
        return fetch_performer(cleaned)
    except ScraperError:
        return None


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

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        return performer_for_name(
            str(payload.get("name") or payload.get("title") or "")) or {}

    if action == "performerByFragment":
        url = payload.get("url")
        if url and PERFORMER_PATH_RE.search(str(url)):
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
        description="Scrape zenporn.com metadata (Stash-compatible fragments).")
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

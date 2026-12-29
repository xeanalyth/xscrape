#!/usr/bin/env python3
"""Scrape scene metadata from thumbzilla.com.

Thumbzilla is part of the Pornhub network. Watch pages expose schema.org
JSON-LD plus the usual Pornhub-style video metadata. Search results are regular
HTML cards.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required. Proxy support follows the
environment Stash runs in: ``THUMBZILLA_PROXY`` (or ``--proxy``) overrides,
then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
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
from xscrape_common.triggers import run_trigger_words_cli

BASE = "https://www.thumbzilla.com"
TRIGGER_WORDS = ("Thumbzilla",)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "THUMBZILLA_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(
    r"/(?:watch|embed)/(?P<id>\d+)", re.I)
VIDEO_ID_RE = re.compile(r"^\d+$")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b(?:thumbzilla\b\s*"
    r"(?:[.\-]?\s*(?:com|dot\s*com))?|xxx\s+videos?\b)\s*[\)\]\}]*\s*",
    re.I,
)
JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
TAG_ANCHOR_RE = re.compile(
    r'<a\b(?P<attrs>[^>]*)>(?P<text>.*?)</a>', re.S | re.I)
GENERIC_DETAILS_RE = re.compile(
    r"^Watch .+ online on Thumbzilla\.com\..*$", re.I | re.S)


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
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset THUMBZILLA_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = proc.stdout.rpartition(b"\n__HTTP_STATUS__")
    status = int(status_text or 0)
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body.decode("utf-8", "replace")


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
            f"Request failed for {url}: {exc.reason}. Set THUMBZILLA_PROXY, "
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
    if not value:
        return None
    match = re.match(r"(\d{4}-\d{2}-\d{2})", str(value))
    return match.group(1) if match else None


def _parse_duration(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    iso = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        text,
        re.I,
    )
    if iso and any(iso.groups()):
        days, hours, minutes, seconds = iso.groups()
        return (
            int(days or 0) * 86400
            + int(hours or 0) * 3600
            + int(minutes or 0) * 60
            + int(float(seconds or 0))
        )
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    return None


def _generic_details(details: str) -> bool:
    return bool(GENERIC_DETAILS_RE.match(details.strip()))


def _scene_tags(markup: str) -> List[Dict[str, str]]:
    tags = []
    seen = set()
    for match in TAG_ANCHOR_RE.finditer(markup):
        attrs, inner = match.group("attrs"), match.group("text")
        href = _attr(match.group(0), "href") or ""
        classes = _attr(match.group(0), "class") or ""
        if "tm_carousel_tag" not in classes:
            continue
        name = _clean_text(inner)
        if not name or name.casefold() in seen:
            continue
        if not (href.startswith("/category/") or href.startswith("/porntags/")):
            continue
        seen.add(name.casefold())
        tags.append({"name": name})
    return tags


def _scene_performers(markup: str) -> List[Dict[str, str]]:
    performers = []
    seen = set()
    for match in TAG_ANCHOR_RE.finditer(markup):
        attrs, inner = match.group("attrs"), match.group("text")
        href = _attr(match.group(0), "href") or ""
        classes = _attr(match.group(0), "class") or ""
        if "tm_carousel_tag" not in classes or not href.startswith("/pornstar/"):
            continue
        name = _clean_text(inner)
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performers.append({"name": name})
    return performers


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    video = _typed_item(markup, "VideoObject")
    image_obj = _typed_item(markup, "ImageObject")
    title = _clean_text(
        video.get("name")
        or _match(markup, r'<meta\b[^>]*property=["\']og:title["\'][^>]*'
                          r'content=["\']([^"\']*)["\']')
        or _match(markup, r"<title>(.*?)</title>")
    )
    if not title:
        raise ScraperError("Video has no title")

    details = _clean_text(video.get("description") or "")
    if not details or _generic_details(details):
        details = None

    image = (
        video.get("thumbnailUrl")
        or _match(markup, r'<meta\b[^>]*property=["\']og:image["\'][^>]*'
                          r'content=["\']([^"\']*)["\']')
    )
    date = _parse_date(video.get("uploadDate") or image_obj.get("datePublished"))
    duration = _parse_duration(video.get("duration")) or _parse_duration(
        _match(markup, r'<meta\b[^>]*property=["\']video:duration["\'][^>]*'
                       r'content=["\']([^"\']*)["\']')
    )

    studio = None
    author = _clean_text(image_obj.get("author") or video.get("author") or "")
    channel = re.search(
        r'<a\b[^>]*class=["\'][^"\']*author-title-text[^"\']*["\'][^>]*'
        r'href=["\']/channel/[^"\']+["\'][^>]*>(.*?)</a>',
        markup,
        re.S | re.I,
    )
    studio_name = author or (_clean_text(channel.group(1)) if channel else "")
    if studio_name:
        studio = {"name": studio_name}

    canonical = (
        _match(markup, r'<link\b[^>]*rel=["\']canonical["\'][^>]*'
                       r'href=["\']([^"\']*)["\']')
        or url
    )
    fragment: Dict[str, Any] = {
        "title": title,
        "code": str(video.get("embedUrl") or "").rstrip("/").split("/")[-1] or None,
        "url": _absolute(canonical, url),
        "date": date,
        "image": _absolute(image, url),
        "details": details,
        "duration": duration,
        "studio": studio,
        "performers": _scene_performers(markup),
        "tags": _scene_tags(markup),
    }
    return _without_empty(fragment)


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> str:
    text = str(value or "").strip()
    if VIDEO_ID_RE.fullmatch(text):
        return text
    match = VIDEO_PATH_RE.search(text)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find a Thumbzilla video id in {value!r}")


def scene_url_from(value: Any) -> str:
    return f"{BASE}/watch/{video_id_from(value)}/"


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    return parse_scene(http_text(url), url)


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)\b)+\s*$",
        "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def parse_scene_list(markup: str) -> List[Dict[str, Any]]:
    scenes = []
    for match in re.finditer(
            r'<article\b([^>]*data-video-id=["\'](\d+)["\'][^>]*)>'
            r'(.*?)</article>',
            markup, re.S | re.I):
        attrs, video_id, block = match.group(1), match.group(2), match.group(3)
        title = _match(block, r'<a\b[^>]*class=["\'][^"\']*video-title-text'
                              r'[^"\']*["\'][^>]*>(.*?)</a>')
        if not title:
            title = _match(block, r'<img\b[^>]*\balt=["\']([^"\']*)["\']')
        title = _clean_text(title)
        if not title:
            continue
        image = _match(block, r'<img\b[^>]*\bdata-src=["\']([^"\']*)["\']')
        duration = _parse_duration(_match(
            block, r'<div\b[^>]*class=["\'][^"\']*video-duration[^"\']*["\']'
                   r'[^>]*>.*?<span>\s*([^<]+?)\s*</span>'))
        uploader = _attr(match.group(0), "data-uploader-name")
        scene = {
            "title": title,
            "url": f"{BASE}/watch/{video_id}/",
            "image": _absolute(image),
            "duration": duration,
            "studio": {"name": _clean_text(uploader)} if uploader else None,
        }
        scenes.append(_without_empty(scene))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    query = urllib.parse.urlencode({"query": title.strip()})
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


PERFORMER_PATH_RE = re.compile(r"/pornstar/([^/?#]+)", re.I)


def _performer_fields(markup: str) -> Dict[str, str]:
    fields = {}
    for label, value in re.findall(
            r'<li class="info-stat">\s*'
            r'<p class="info-stat-label">(.*?)</p>\s*'
            r'<p class="info-stat-data">(.*?)</p>', markup or "", re.S | re.I):
        fields[_clean_text(re.sub(r"<[^>]+>", " ", label)).casefold()] = (
            _clean_text(re.sub(r"<[^>]+>", " ", value)))
    return fields


def parse_performer_page(markup: str, url: str) -> Dict[str, Any]:
    name = ""
    match = re.search(
        r'<h1\b[^>]*class="[^"]*name-title[^"]*"[^>]*>(.*?)</h1>',
        markup or "", re.S | re.I)
    if match:
        name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(1)))
    if not name:
        title = re.search(r"<title\b[^>]*>(.*?)</title>", markup or "",
                          re.S | re.I)
        name = _clean_text(title.group(1)) if title else ""
        name = re.split(r"\s+Porn Videos", name, maxsplit=1, flags=re.I)[0]
    if not name:
        raise ScraperError(f"Could not find performer name for {url}")

    image = ""
    match = re.search(
        r'<div\b[^>]*class="[^"]*avatar-wrapper[^"]*"[^>]*>.*?'
        r'<img\b[^>]*data-src="([^"]+)"', markup or "", re.S | re.I)
    if match:
        image = _absolute(html.unescape(match.group(1)))
    if not image:
        match = re.search(
            r'<div\b[^>]*class="[^"]*avatar-wrapper[^"]*"[^>]*>.*?'
            r'<img\b[^>]*src="([^"]+)"', markup or "", re.S | re.I)
        if match and not match.group(1).startswith("data:"):
            image = _absolute(html.unescape(match.group(1)))

    bio = ""
    match = re.search(
        r'<div\b[^>]*class="[^"]*profile-bio[^"]*"[^>]*>(.*?)</div>',
        markup or "", re.S | re.I)
    if match:
        bio = _clean_text(re.sub(r"<[^>]+>", " ", match.group(1)))

    fields = _performer_fields(markup)
    aliases = fields.get("performer aka")
    height = fields.get("height", "")
    weight = fields.get("weight", "")
    height_match = re.search(r"\((\d+)\s*cm\)", height)
    weight_match = re.search(r"\((\d+)\s*kg\)", weight)
    birth_place = fields.get("birth place", "")

    performer: Dict[str, Any] = {
        "name": name,
        "urls": [url],
        "image": image or None,
        "details": bio or None,
        "birthdate": fields.get("date of birth"),
        "ethnicity": fields.get("ethnicity"),
        "hair_color": fields.get("hair"),
        "measurements": fields.get("measurements"),
        "height": f"{height_match.group(1)} cm" if height_match else (height or None),
        "weight": f"{weight_match.group(1)} kg" if weight_match else (weight or None),
        "country": "US" if "united states" in birth_place.casefold() else None,
    }
    if aliases:
        performer["aliases"] = aliases
    return _without_empty(performer)


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if PERFORMER_PATH_RE.search(urllib.parse.urlsplit(text).path or text):
        url = (text if text.startswith("http")
               else urllib.parse.urljoin(BASE, text))
    else:
        slug = text.rstrip("/").rsplit("/", 1)[-1]
        if not slug:
            raise ScraperError(f"Not a Thumbzilla performer URL: {value!r}")
        url = f"{BASE}/pornstar/{slug}/"
    return parse_performer_page(http_text(url), url)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean_text(name)
    if not query:
        return []
    markup = http_text(f"{BASE}/search?" + urllib.parse.urlencode(
        {"query": query}))
    results = []
    seen = set()
    tokens = [token.casefold() for token in re.findall(r"[A-Za-z0-9]+", query)]
    for href, label in re.findall(
            r'href="(/pornstar/[^"]+)"[^>]*>(.*?)</a>', markup, re.S | re.I):
        performer_name = _clean_text(re.sub(r"<[^>]+>", " ", label))
        if not performer_name:
            continue
        key = performer_name.casefold()
        if tokens and not all(token in key for token in tokens):
            continue
        url = urllib.parse.urljoin(BASE, href)
        if url in seen:
            continue
        seen.add(url)
        results.append({"name": performer_name, "urls": [url]})
        if len(results) >= limit:
            break
    return results


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = clean_title(str(payload.get("name") or payload.get("title") or ""))
        return search_scenes(name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        if url and VIDEO_PATH_RE.search(urllib.parse.urlsplit(str(url)).path):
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
        url = str(payload.get("url") or "").strip()
        if url and PERFORMER_PATH_RE.search(url):
            return fetch_performer(url)
        name = str(payload.get("name") or "").strip()
        if name:
            results = search_performers(name, limit=1)
            if results:
                return fetch_performer(results[0]["urls"][0])
        return {}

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
        description="Scrape thumbzilla.com metadata (Stash-compatible fragments).")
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

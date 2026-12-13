#!/usr/bin/env python3
"""Scrape scene and performer metadata from redtube.com.

RedTube scene pages publish schema.org ``VideoObject`` JSON-LD and render the
category/tag carousel and performer links in the page.  Search result pages are
plain HTML cards.  No browser is needed.

yt-dlp already ships a built-in ``RedTubeIE``; this package supplies the Stash
scraper and does not override the downloader.

Proxy support: ``REDTUBE_PROXY`` (or ``--proxy``), then the standard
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

BASE = "https://www.redtube.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "REDTUBE_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(r"^/(?:\w\w/)?(?:redtube/)?(?P<id>\d+)/?$")
PERFORMER_PATH_RE = re.compile(r"/pornstar/(?P<slug>[^/?#]+)")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:redtube\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*", re.IGNORECASE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")

ETHNICITY_MAP = {
    "asian": "Asian",
    "black": "Black",
    "ebony": "Black",
    "caucasian": "Caucasian",
    "white": "Caucasian",
    "hispanic": "Hispanic",
    "latin": "Hispanic",
    "latina": "Hispanic",
    "middle eastern": "Middle Eastern",
    "indian": "Indian",
    "native american": "Native American",
    "other": "Other",
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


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
    cmd = ["curl", "-sSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
           "-A", USER_AGENT, "-H", "Accept: text/html,application/xhtml+xml",
           "-H", "Accept-Language: en-US,en;q=0.9",
           "-w", "\n__HTTP_STATUS__%{http_code}", url]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError("curl is required when a proxy is configured") from exc
    if proc.returncode != 0:
        raise ScraperError(
            f"Request failed for {url}: {proc.stderr.strip() or proc.returncode}")
    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    status = int(status_text or 0)
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers={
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
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set REDTUBE_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    return body.decode("utf-8", "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    return bool(host) and urllib.request.proxy_bypass(host)


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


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
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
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
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _ld_video(html_text: str) -> Dict[str, Any]:
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", html_text or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip(), strict=False)
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        for item in items:
            if isinstance(item, dict) and \
                    str(item.get("@type", "")).casefold() == "videoobject":
                return item
    return {}


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    video = _ld_video(html_text)
    canonical = _canonical(html_text, url)

    title = _clean_text(video.get("name"))
    if not title:
        title = _clean_text(_match(
            r'<meta\s+property="og:title"\s+content="([^"]*)"', html_text))
    if not title:
        raise ScraperError("Video has no title")

    thumbs = video.get("thumbnailUrl")
    image = _clean_text(thumbs[0] if isinstance(thumbs, list) and thumbs
                        else thumbs)
    if not image:
        image = _match(
            r'<meta\s+property="og:image"\s+content="([^"]*)"', html_text)
    if image:
        image = urllib.parse.urljoin(canonical, image)

    categories = []
    tags = []
    for match in re.finditer(
            r'<a\b([^>]*class="[^"]*video_carousel_item[^"]*"[^>]*)>'
            r"(.*?)</a>", html_text, re.S | re.I):
        classes = _attr(match.group(0), "class") or ""
        name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
        if not name:
            continue
        if "video_carousel_category" in classes:
            categories.append(name)
        elif "video_carousel_tag" in classes:
            tags.append(name)

    performers = []
    start = html_text.find("video-infobox-ps-wrap")
    end = html_text.find("video-infobox-plus-btn", start)
    block = html_text[start:end] if start >= 0 and end > start else ""
    for match in re.finditer(
            r'<div\b[^>]*class\s*=\s*"[^"]*pornstar-name[^"]*"[^>]*>\s*'
            r'<a\b[^>]*>(.*?)</a>', block, re.S | re.I):
        name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(1)))
        if name:
            performers.append({"name": name})
    performers = [{"name": n} for n in _dedupe(p["name"] for p in performers)]

    code = _match(r"/(\d+)/?$", urllib.parse.urlsplit(canonical).path)

    fragment = {
        "title": title,
        "code": code,
        "url": canonical,
        "date": _date(video.get("uploadDate")),
        "image": image,
        "duration": _parse_duration(video.get("duration")),
        "details": _clean_text(video.get("description")) or None,
        "performers": performers,
        "tags": [{"name": name} for name in _dedupe(categories + tags)],
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<li id="tags_videos_)', html_text or "")
    for chunk in chunks:
        if 'data-video-id="' not in chunk:
            continue
        href = _match(
            r'<a\b[^>]*href="(/\d+)"[^>]*data-video-id="\d+"', chunk)
        if not href:
            continue
        title = _clean_text(_match(
            r'<a\b[^>]*class="[^"]*tm_video_title[^"]*"[^>]*>(.*?)</a>',
            chunk))
        if not title:
            title = _clean_text(_attr(
                _match(r'(<a\b[^>]*class="[^"]*tm_video_title[^"]*"[^>]*>)',
                       chunk) or "", "title"))
        if not title:
            continue
        image = _match(r'\bdata-o_thumb="([^"]+)"', chunk)
        if not image:
            image = _match(r'\bdata-src="([^"]+)"', chunk)
        duration = _parse_duration(_match(
            r'<span class="[^"]*tm_video_duration[^"]*">\s*([^<]+?)\s*</span>',
            chunk))
        scenes.append({key: value for key, value in {
            "title": title,
            "url": urllib.parse.urljoin(BASE, href),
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
    path = urllib.parse.urlsplit(text).path
    if not SCENE_PATH_RE.match(path):
        raise ScraperError(f"Not a RedTube scene URL: {value!r}")
    return parse_scene(http_text(text), text)


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/?search={urllib.parse.quote_plus(query)}"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        # RedTube answers 404 when a query has no results; that is a miss.
        if exc.status in (404, 410):
            return []
        raise
    return parse_scene_list(markup, limit=limit)


def _title_tokens(value: str) -> List[str]:
    return _normalise_title(value).split()


def _title_match_score(candidate: str, wanted: str,
                       wanted_tokens: List[str]) -> float:
    """Score how well a search result title matches the wanted title.

    Exact and prefix matches rank highest. Otherwise the share of the wanted
    words present in the candidate decides: a partial or reordered title such
    as ``shower surprise bellatrix`` still selects
    ``Stepbrother's Shower Surprise: Bellatrix Taboo Encounter``. A small
    precision term prefers the shortest candidate when coverage ties.
    """
    candidate_tokens = _title_tokens(candidate)
    if not candidate_tokens or not wanted_tokens:
        return 0.0
    if candidate_tokens == wanted_tokens:
        return 1.0
    if candidate_tokens[:len(wanted_tokens)] == wanted_tokens or \
            wanted_tokens[:len(candidate_tokens)] == candidate_tokens:
        return 0.95
    overlap = set(wanted_tokens) & set(candidate_tokens)
    if not overlap:
        return 0.0
    coverage = len(overlap) / len(set(wanted_tokens))
    precision = len(overlap) / len(set(candidate_tokens))
    return coverage * 0.9 + precision * 0.1


TITLE_MATCH_THRESHOLD = 0.7


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    candidates = [item for item in items if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = _normalise_title(title)
    if not wanted:
        return candidates[0]
    wanted_tokens = wanted.split()
    best: Optional[Dict[str, Any]] = None
    best_score = 0.0
    for item in candidates:
        score = _title_match_score(
            str(item.get("title") or ""), wanted, wanted_tokens)
        if score > best_score:
            best, best_score = item, score
    if best_score < TITLE_MATCH_THRESHOLD:
        return None
    return best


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


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    canonical = _canonical(html_text, url)
    name = _clean_text(_match(
        r'<h1\b[^>]*class="[^"]*name-title[^"]*"[^>]*>(.*?)</h1>',
        html_text))
    if not name:
        name = _clean_text(_match(r"<title\b[^>]*>(.*?)</title>", html_text))
        name = re.sub(r"\s+Newest\s+Porn\s+Videos.*$", "", name, flags=re.I)
    if not name:
        raise ScraperError("Performer has no name")

    image = _attr(
        _match(r'(<img\b[^>]*class="[^"]*avatar-image[^"]*"[^>]*>)',
               html_text) or "", "data-src")
    if image:
        image = urllib.parse.urljoin(canonical, image)

    stats: Dict[str, str] = {}
    for match in re.finditer(
            r'<p class="info-stat-label">([^<]+)</p>\s*'
            r'<p class="info-stat-data">([^<]+)</p>',
            html_text, re.S | re.I):
        stats[_clean_text(match.group(1)).casefold()] = _clean_text(
            match.group(2))

    ethnicity = ETHNICITY_MAP.get(stats.get("ethnicity", "").casefold())
    tattoos = stats.get("tattoos")
    piercings = stats.get("piercings")

    fragment = {
        "name": name,
        "url": canonical,
        "image": image,
        "ethnicity": ethnicity,
        "tattoos": "Yes" if tattoos and tattoos.casefold() == "yes" else None,
        "piercings": (
            "Yes" if piercings and piercings.casefold() == "yes" else None),
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if not PERFORMER_PATH_RE.search(text):
        slug = "+".join(_clean_text(text).casefold().split())
        if not slug:
            raise ScraperError(f"Could not find a RedTube performer in {value!r}")
        text = f"{BASE}/pornstar/{slug}"
    return parse_performer(http_text(text), text)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return []
    slug = "+".join(cleaned.casefold().split())
    url = f"{BASE}/pornstar/{urllib.parse.quote(slug, safe='+')}"
    try:
        performer = parse_performer(http_text(url), url)
    except ScraperError:
        return []
    return [{"name": performer["name"], "url": performer["url"]}]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    entries = search_performers(name)
    if not entries:
        return None
    try:
        return fetch_performer(entries[0]["url"])
    except ScraperError:
        return None


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and SCENE_PATH_RE.match(urllib.parse.urlsplit(url).path or ""):
        return fetch_scene(url)
    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and PERFORMER_PATH_RE.search(url):
        return fetch_performer(url)
    name = str(payload.get("name") or "")
    return performer_for_name(name) or {} if name else {}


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
        return search_performers(str(payload.get("name") or ""), limit=20)
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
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


def _cmd_model(args: argparse.Namespace) -> int:
    if PERFORMER_PATH_RE.search(str(args.target)):
        result = fetch_performer(args.target)
    else:
        result = performer_for_name(args.target)
        if not result:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def _cmd_models(args: argparse.Namespace) -> int:
    results = search_performers(args.name, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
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
        description="Scrape RedTube metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: REDTUBE_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL", "performerByName",
                 "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    model = sub.add_parser("model", help="Print a performer fragment")
    model.add_argument("target")
    model.set_defaults(func=_cmd_model)
    models = sub.add_parser("models", help="Search performers by name")
    models.add_argument("name")
    models.add_argument("--limit", type=int, default=20)
    models.set_defaults(func=_cmd_models)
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

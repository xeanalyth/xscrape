#!/usr/bin/env python3
"""Scrape scene and performer metadata from thegay.com.

TheGay (and its thegay.tube and thegay.cc mirrors) is a KVS-style tube whose
HTML shell is rendered client-side. The site exposes stable JSON endpoints:

* ``/api/json/video/<lifetime>/<bucket>/<id>.json`` for scene details
* ``/api/json/model/<lifetime>/<prefix>/<dir>.json`` for performer details
* ``/api/videos2.php?params=...&s=<query>`` for search results
* ``/api/suggester.php?c=<query>`` for performer suggestions

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required. Proxy support follows the
environment Stash runs in: ``THEGAY_PROXY`` (or ``--proxy``)
overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY``
variables.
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
import time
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
from xscrape_common.index import kvs_index_entries, run_index_cli

BASE = "https://thegay.com"
SITE_HOSTS = ("thegay.com", "thegay.tube", "thegay.cc")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "THEGAY_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(
    r"/(?:videos?|embed2?)/(?P<id>\d+)", re.I)
VIDEO_ID_RE = re.compile(r"^\d+$")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:"
    r"(?:www\s*[.\-]?\s*)?\bthe\s*gay\b"
    r"\s*(?:[.\-]?\s*(?:com|tube|cc|dot\s*(?:com|tube|cc)))?"
    r"|xxx\s+videos?"
    r")\s*[\)\]\}]*\s*",
    re.I,
)
IGNORED_STUDIOS = {
    "full video", "full videos", "get full video", "premium videos",
    "premium full video", "inplayerad",
}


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
        "Accept": "application/json,text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or f"{BASE}/",
        "X-Requested-With": "XMLHttpRequest",
    }


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: application/json,text/html,application/xhtml+xml",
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
            "unset THEGAY_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set "
            "THEGAY_PROXY, HTTPS_PROXY or HTTP_PROXY if the site "
            "is blocked."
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


def _transient_error(exc: ScraperError) -> bool:
    status = getattr(exc, "status", None)
    if status in (429, 500, 502, 503, 504):
        return True
    text = str(exc).casefold()
    return any(marker in text for marker in (
        "http error 429", "http error 500", "http error 502",
        "http error 503", "http error 504", "returned error: 503",
        "timed out", "timeout", "temporary failure", "connection reset",
        "tls connect error",
    ))


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    def fetch_once() -> str:
        if proxy:
            if shutil.which("curl"):
                return _curl_text(url, proxy)
            if proxy.lower().startswith("socks"):
                raise ScraperError(
                    "curl is required for SOCKS proxies; install curl or "
                    "unset the proxy environment variables"
                )
            return _urllib_text(url, proxy)
        return _urllib_text(url, None)

    last = None
    for attempt in range(3):
        try:
            return fetch_once()
        except ScraperError as exc:
            last = exc
            if attempt >= 2 or not _transient_error(exc):
                raise
            time.sleep(1.0 + attempt)
    raise last or ScraperError(f"Request failed for {url}")


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    try:
        return json.loads(http_text(url, proxy))
    except ValueError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = html.unescape(text)
    return " ".join(text.split())


def _parse_duration(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    match = re.match(r"(\d+)\s*min", text, re.I)
    if match:
        return int(match.group(1)) * 60
    return None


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
    raise ScraperError(
        f"Could not find a TheGay video id in {value!r}")


def is_thegay_url(value: Any) -> bool:
    """Return True only for a thegay.com, thegay.tube or thegay.cc URL."""
    host = (urllib.parse.urlsplit(str(value or "")).hostname or "").casefold()
    return any(
        host == domain or host.endswith("." + domain)
        for domain in SITE_HOSTS
    )


def _base_from(value: Any) -> str:
    host = (urllib.parse.urlsplit(str(value or "")).hostname or "").casefold()
    for domain in SITE_HOSTS:
        if host == domain or host.endswith("." + domain):
            return f"https://{domain}"
    return BASE


def _video_api_url(
        video_id: str, lifetime: int = 86400, base: str = BASE) -> str:
    numeric = int(video_id)
    bucket_m = numeric // 1_000_000 * 1_000_000
    bucket_k = numeric // 1_000 * 1_000
    return (
        f"{base}/api/json/video/{lifetime}/"
        f"{bucket_m}/{bucket_k}/{numeric}.json"
    )


def _video_url(
        video_id: str, slug: Optional[str] = None, base: str = BASE) -> str:
    suffix = f"{slug}/" if slug else ""
    return f"{base}/videos/{video_id}/{suffix}"


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _models(video: Dict[str, Any]) -> List[Dict[str, str]]:
    result = []
    models = video.get("models")
    if isinstance(models, dict):
        for item in models.values():
            if isinstance(item, dict):
                name = _clean_text(item.get("title"))
            else:
                name = _clean_text(item)
            if name:
                result.append({"name": name})
    elif isinstance(models, str):
        for item in models.split(","):
            name = _clean_text(item)
            if name:
                result.append({"name": name})
    for item in video.get("models_suggested") or []:
        name = _clean_text(item)
        if name:
            result.append({"name": name})
    names = _dedupe(item["name"] for item in result)
    return [{"name": name} for name in names]


def _name_list(value: Any) -> List[str]:
    """Return cleaned names from a KVS dict, list or comma-separated string.

    KVS endpoints have returned categories and tags as a mapping of id to
    object (``{"199760": {"title": "Slim"}}``), as a list of objects or
    strings, and as a comma-separated string.  Never stringify a mapping: the
    Python repr becomes fake tag names.
    """
    if isinstance(value, dict):
        items: Iterable[Any] = value.values()
    elif isinstance(value, (list, tuple, set)):
        items = value
    elif isinstance(value, str):
        items = value.split(",")
    else:
        return []

    names: List[Any] = []
    for item in items:
        if isinstance(item, dict):
            item = item.get("title")
        if item is not None:
            names.append(item)
    return _dedupe(names)


def _categories_data(value: Any) -> List[str]:
    """Parse search results' ``dir|id|Title,...`` category strings."""
    if not isinstance(value, str):
        return _name_list(value)
    names = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        if "|" in part:
            part = part.rsplit("|", 1)[-1]
        names.append(part)
    return _dedupe(names)


def _categories(video: Dict[str, Any]) -> List[Dict[str, str]]:
    names = _name_list(video.get("categories"))
    names.extend(_name_list(video.get("tags")))
    names.extend(_categories_data(video.get("categories_data")))
    return [{"name": name} for name in _dedupe(names)]


def _studio(video: Dict[str, Any]) -> Optional[Dict[str, str]]:
    channel = video.get("channel")
    name = ""
    if isinstance(channel, dict):
        name = _clean_text(channel.get("title"))
    if name.casefold() in IGNORED_STUDIOS:
        name = ""
    if not name:
        name = _clean_text(
            video.get("content_source_name")
            or video.get("csg_title")
            or video.get("source_title")
        )
    if name.casefold() in IGNORED_STUDIOS:
        name = ""
    return {"name": name} if name else None


def parse_video(video: Dict[str, Any], url: Optional[str] = None) -> Dict[str, Any]:
    if not isinstance(video, dict):
        raise ScraperError("Unexpected video payload")
    video_id = str(video.get("video_id") or "").strip()
    title = _clean_text(video.get("title"))
    if not video_id or not title:
        raise ScraperError("Video payload has no id or title")
    slug = _clean_text(video.get("dir")) or None
    details = _clean_text(video.get("description")) or None
    if details and normalize_title(details) == normalize_title(title):
        details = None
    return _without_empty({
        "title": title,
        "code": video_id,
        "url": url or _video_url(video_id, slug),
        "date": _parse_date(video.get("post_date")),
        "image": video.get("thumbsrc") or video.get("thumb"),
        "details": details,
        "duration": _parse_duration(video.get("duration")),
        "studio": _studio(video),
        "performers": _models(video),
        "tags": _categories(video),
    })


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


MODEL_PATH_RE = re.compile(r"/models/([^/?#]+)", re.I)


def _model_api_url(slug: str, base: str = BASE) -> str:
    return f"{base}/api/json/model/86400/{slug[:2].lower()}/{slug}.json"


def _birthdate(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    for fmt in ("%d %B, %Y", "%d %b, %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    base = _base_from(text)
    match = MODEL_PATH_RE.search(urllib.parse.urlsplit(text).path or text)
    slug = match.group(1) if match else text.rstrip("/").rsplit("/", 1)[-1]
    if not slug:
        raise ScraperError(f"Not a TheGay model URL: {value!r}")
    payload = http_json(_model_api_url(slug, base))
    model = payload.get("model") if isinstance(payload, dict) else None
    if not isinstance(model, dict):
        raise ScraperError(f"Model {slug} was not found")
    name = _clean_text(model.get("title"))
    if not name:
        raise ScraperError("Model has no name")
    model_dir = _clean_text(model.get("dir")) or slug
    performer = {
        "name": name,
        "urls": [f"{base}/models/{model_dir}/"],
        "image": _clean_text(model.get("screenshot1") or model.get("img"))
        or None,
        "details": _clean_text(model.get("description")) or None,
        "birthdate": _birthdate(model.get("birth_date")),
        "country": (str(model.get("country") or "").strip().upper()
                    if str(model.get("country") or "").strip() else None),
        "height": _clean_text(model.get("height")) or None,
        "weight": _clean_text(model.get("weight")) or None,
        "measurements": _clean_text(model.get("measurements")) or None,
        "aliases": _clean_text(model.get("alias")) or None,
        "tattoos": _clean_text(model.get("tattoo_description")) or None,
        "piercings": _clean_text(model.get("piercing_description")) or None,
        "career_start": _clean_text(model.get("career_start")) or None,
        "career_end": _clean_text(model.get("career_end")) or None,
        "gender": (_clean_text(model.get("gender")).capitalize()
                   if model.get("gender") else None),
    }
    return _without_empty(performer)


def _search_records(title: str, limit: int = 10) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    params = "7200/str/relevance/20/search..1.all..."
    query = urllib.parse.urlencode({"params": params, "s": title.strip()})
    try:
        payload = http_json(f"{BASE}/api/videos2.php?{query}")
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    videos = payload.get("videos") if isinstance(payload, dict) else None
    return [video for video in (videos or []) if isinstance(video, dict)][:limit]


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean_text(name)
    if not query:
        return []
    tokens = [token.casefold() for token in re.findall(r"[A-Za-z0-9]+", query)]

    # KVS model dirs are normally the slugified performer name. Try the direct
    # model API first; it is one request instead of one per search result.
    slug = re.sub(r"[^a-z0-9]+", "-", query.casefold()).strip("-")
    if slug:
        try:
            performer = fetch_performer(f"{BASE}/models/{slug}/")
            found = str(performer.get("name") or "").casefold()
            if not tokens or all(token in found for token in tokens):
                return [performer]
        except ScraperError:
            pass

    # The continuation path searches scenes for the performer name and pulls
    # the linked models out of their full video payloads.
    results = []
    seen = set()
    for record in _search_records(query, limit=3):
        video_id = str(record.get("video_id") or "").strip()
        if not video_id:
            continue
        try:
            payload = http_json(_video_api_url(video_id))
        except ScraperError:
            continue
        video = payload.get("video") if isinstance(payload, dict) else {}
        models = (video or {}).get("models")
        if not isinstance(models, dict):
            continue
        for model in models.values():
            if not isinstance(model, dict):
                continue
            model_name = _clean_text(model.get("title"))
            model_dir = _clean_text(model.get("dir"))
            if not model_name or not model_dir:
                continue
            key = model_name.casefold()
            if tokens and not all(token in key for token in tokens):
                continue
            if model_dir in seen:
                continue
            seen.add(model_dir)
            results.append({
                "name": model_name,
                "urls": [f"{BASE}/models/{model_dir}/"],
                "image": _clean_text(model.get("img")) or None,
            })
            if len(results) >= limit:
                return results
    return results


def performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and MODEL_PATH_RE.search(urllib.parse.urlsplit(url).path or url):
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


def fetch_scene(value: Any) -> Dict[str, Any]:
    video_id = video_id_from(value)
    base = _base_from(value)
    payload = http_json(_video_api_url(video_id, base=base))
    video = payload.get("video") if isinstance(payload, dict) else None
    if not isinstance(video, dict):
        raise ScraperError(f"Video {video_id} was not found")
    return parse_video(
        video, _video_url(video_id, _clean_text(video.get("dir")), base))


def parse_scene_list(payload: Any) -> List[Dict[str, Any]]:
    videos = payload.get("videos") if isinstance(payload, dict) else None
    scenes = []
    for video in videos or []:
        if not isinstance(video, dict):
            continue
        video_id = str(video.get("video_id") or "").strip()
        title = _clean_text(video.get("title"))
        if not video_id or not title:
            continue
        slug = _clean_text(video.get("dir")) or None
        source = _clean_text(video.get("content_source_name"))
        scene = {
            "title": title,
            "url": _video_url(video_id, slug),
            "image": video.get("scr") or video.get("thumb"),
            "date": _parse_date(video.get("post_date")),
            "duration": _parse_duration(video.get("duration")),
            "studio": (
                {"name": source}
                if source and source.casefold() not in IGNORED_STUDIOS
                else None
            ),
            "performers": _models(video),
            "tags": _categories(video),
        }
        scenes.append(_without_empty(scene))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    params = "7200/str/relevance/20/search..1.all..."
    query = urllib.parse.urlencode({"params": params, "s": title.strip()})
    try:
        payload = http_json(f"{BASE}/api/videos2.php?{query}")
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    scenes = parse_scene_list(payload)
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
        url = payload.get("url", "")
        if not is_thegay_url(url):
            return {}
        return fetch_scene(url)

    if action == "sceneByName":
        name = clean_title(str(payload.get("name") or payload.get("title") or ""))
        return search_scenes(name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        if url and is_thegay_url(url) and VIDEO_PATH_RE.search(str(url)):
            return fetch_scene(url)
        title = payload.get("title") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = os.path.basename(str(files[0].get("path") or ""))
        return scene_for_title(str(title)) or {}

    if action == "performerByURL":
        url = payload.get("url", "")
        if not is_thegay_url(url):
            return {}
        return fetch_performer(url)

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


def _cmd_model(args: argparse.Namespace) -> int:
    print(json.dumps(
        fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_models(args: argparse.Namespace) -> int:
    models = search_performers(args.name, limit=args.limit)
    if not models:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(models, indent=2, ensure_ascii=False))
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
        description=(
            "Scrape thegay.com metadata (Stash-compatible fragments)."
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
    model = sub.add_parser("model")
    model.add_argument("target")
    model.set_defaults(func=_cmd_model)
    models = sub.add_parser("models")
    models.add_argument("name")
    models.add_argument("--limit", type=int, default=20)
    models.set_defaults(func=_cmd_models)
    batch = sub.add_parser("batch")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def _index_entries(_index_url, _timeout, limit, kind):
    """Return the latest scenes from the site's KVS JSON listing API."""
    return kvs_index_entries(http_json, lambda video: _video_url(str(video.get("video_id") or ""), str(video.get("dir") or "").strip("/") or None), BASE, limit, kind)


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

#!/usr/bin/env python3
"""Scrape ManyVids scene and performer metadata for Stash.

ManyVids exposes a public BFF search API for the storefront and a profile API
behind it. The previous YAML scraper used ``scrapeJson``; this script reads the
same endpoints so every action runs through the standard
``--stash <operation>`` interface.

Stash mode:

    manyvids_scraper.py --stash sceneByURL

Proxy support follows Stash's environment: ``MANYVIDS_PROXY`` (or ``--proxy``)
overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY``
variables (upper or lower case). SOCKS proxies are supported through ``curl``.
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
from typing import Any, Dict, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.stash import coerce_stash_field as _coerce_stash_field

BASE = "https://www.manyvids.com"
API = "https://api.manyvids.com"
USER_AGENT = "stash-scraper/1.0"
PROXY_ENV_VARS = (
    "MANYVIDS_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
VIDEO_PATH_RE = re.compile(r"/Video/(\d+)", re.I)
POST_PATH_RE = re.compile(r"/Post/(\d+)", re.I)
PROFILE_PATH_RE = re.compile(r"/Profile/(\d+)", re.I)
NUMBER_RE = re.compile(r"\d{6,8}")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")


class ScraperError(RuntimeError):
    """Raised when the API cannot be read or returns unexpected data."""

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


def _curl_json(url: str, proxy: str) -> Any:
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", "Accept: application/json",
        "-H", f"Referer: {BASE}/",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        process = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured") from exc
    if process.returncode != 0:
        detail = process.stderr.strip() or f"exit code {process.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = process.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}") from exc


def _urllib_json(url: str, proxy: Optional[str]) -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Referer": f"{BASE}/",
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
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(f"Request failed for {url}: {exc.reason}") from exc
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ScraperError(f"Invalid JSON from {url}") from exc


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_json(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
        return _urllib_json(url, proxy)
    return _urllib_json(url, None)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


def _clean(value: Any) -> str:
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return " ".join(text.split())


def _absolute(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.startswith("//"):
        return "https:" + text
    if text.startswith("/"):
        return BASE + text
    return text


def _video_id(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return text
    match = VIDEO_PATH_RE.search(urllib.parse.urlsplit(text).path or text)
    return match.group(1) if match else None


def _post_id(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    match = POST_PATH_RE.search(urllib.parse.urlsplit(text).path or text)
    return match.group(1) if match else None


def _post_scene_url(post_id: Any) -> Optional[str]:
    return f"{BASE}/Post/{post_id}" if post_id else None


def _profile_id(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return text
    match = PROFILE_PATH_RE.search(urllib.parse.urlsplit(text).path or text)
    return match.group(1) if match else None


def _scene_url(video_id: Any, slug: Any = None) -> Optional[str]:
    if not video_id:
        return None
    if slug:
        return f"{BASE}/Video/{video_id}/{slug}"
    return f"{BASE}/Video/{video_id}"


def _profile_url(profile: Dict[str, Any]) -> Optional[str]:
    profile_id = profile.get("legacyUserId") or profile.get("id")
    handle = profile.get("urlHandle") or profile.get("handle")
    if not profile_id:
        return None
    if handle:
        return f"{BASE}/Profile/{profile_id}/{handle}/Store/Videos"
    return f"{BASE}/Profile/{profile_id}"


def _date(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    match = re.match(r"(\d{4}-\d{2}-\d{2})", text)
    return match.group(1) if match else None


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _scene_from_data(data: Dict[str, Any]) -> Dict[str, Any]:
    scene: Dict[str, Any] = {
        "title": _clean(data.get("title")) or None,
        "details": _clean(data.get("description")) or None,
        "code": _clean(data.get("id")) or None,
        "date": _date(data.get("launchDate")),
        "image": _absolute(data.get("screenshot")),
    }
    video_id = data.get("id")
    url = _absolute(data.get("url")) or _scene_url(video_id)
    scene["url"] = url

    tags = [
        _clean(tag.get("label"))
        for tag in (data.get("tagList") or [])
        if isinstance(tag, dict) and _clean(tag.get("label"))
    ]
    if tags:
        scene["tags"] = _normalise_tag_list([{"name": name} for name in tags])

    model = data.get("model") or {}
    if isinstance(model, dict):
        name = _clean(model.get("displayName"))
        profile_url = _absolute(model.get("profileUrl"))
        if name:
            performer: Dict[str, Any] = {"name": name}
            if profile_url:
                performer["urls"] = [profile_url]
            scene["performers"] = [performer]
            scene["studio"] = _without_empty(
                {"name": name, "url": profile_url})
    return _without_empty(scene)


def _post_from_data(data: Dict[str, Any], post_id: Optional[str] = None) -> Dict[str, Any]:
    pid = data.get("postId") or data.get("id") or post_id
    raw_text = _clean(data.get("text") or data.get("title"))
    title = _clean(data.get("title")) or raw_text
    details = _clean(data.get("details") or data.get("description"))
    if raw_text and raw_text != title and not details:
        details = raw_text
    if not title:
        raise ScraperError("ManyVids post has no title")
    date_source = data.get("timestamp") or data.get("date") or data.get("createdAt")
    date = _date(date_source)
    if not date and isinstance(date_source, (int, float)):
        import datetime as _datetime
        date = _datetime.datetime.fromtimestamp(
            date_source / 1000 if date_source > 1e11 else date_source,
            _datetime.timezone.utc).date().isoformat()
    scene: Dict[str, Any] = {
        "title": title,
        "details": details or None,
        "code": str(pid) if pid else None,
        "date": date,
        "url": _post_scene_url(pid),
    }
    image = data.get("image") or data.get("thumbnail") or data.get("imageUrl")
    if isinstance(image, dict):
        image = image.get("url")
    if image:
        scene["image"] = _absolute(image)
    handle = _clean(data.get("handle") or data.get("username") or data.get("displayName"))
    if handle:
        scene["performers"] = [{"name": handle}]
        scene["studio"] = {"name": f"{handle} (ManyVids)"}
    tags = []
    for tag in data.get("tags") or []:
        if isinstance(tag, dict):
            tag = tag.get("name") or tag.get("label")
        if tag and _clean(tag):
            tags.append(_clean(tag))
    if tags:
        scene["tags"] = _normalise_tag_list([{"name": name} for name in tags])
    return _without_empty(scene)


def fetch_post(value: Any) -> Dict[str, Any]:
    post_id = _post_id(value)
    if not post_id:
        raise ScraperError(f"Could not find a ManyVids post id in {value!r}")
    payload = http_json(f"{API}/feed/posts/{post_id}")
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(data, dict):
        if isinstance(data.get("post"), dict):
            data = data["post"]
    elif isinstance(payload, dict):
        data = payload
    if not isinstance(data, dict):
        raise ScraperError(f"No ManyVids post found for id {post_id}")
    return _post_from_data(data, post_id)


def _fetch_post_optional(value: Any) -> Dict[str, Any]:
    try:
        return fetch_post(value)
    except ScraperError as exc:
        if getattr(exc, "status", None) in (403, 404, 410):
            return {}
        raise


def fetch_scene(value: Any) -> Dict[str, Any]:
    if _post_id(value):
        return _fetch_post_optional(value)
    video_id = _video_id(value)
    if not video_id:
        raise ScraperError(f"Could not find a ManyVids video id in {value!r}")
    payload = http_json(f"{API}/store/video/{video_id}")
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise ScraperError(f"No ManyVids video found for id {video_id}")
    return _scene_from_data(data)


def _fetch_scene_optional(value: Any) -> Dict[str, Any]:
    """Fetch a scene, treating a deleted or removed video as a normal miss."""
    try:
        return fetch_scene(value)
    except ScraperError as exc:
        if getattr(exc, "status", None) in GONE_STATUSES:
            return {}
        raise


def _search_result(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    title = _clean(item.get("title"))
    video_id = item.get("id")
    url = _absolute(item.get("url")) or _scene_url(video_id, item.get("slug"))
    if not title or not url:
        return None
    result: Dict[str, Any] = {"title": title, "url": url}
    if video_id:
        result["code"] = str(video_id)
    return result


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = str(title or "").strip()
    if not query:
        return []
    payload = http_json(
        f"{BASE}/bff/search/results?" + urllib.parse.urlencode({
            "keywords": query,
            "contentPref": "0",
        }))
    results: List[Dict[str, Any]] = []
    for item in (payload.get("vids") or []) if isinstance(payload, dict) else []:
        if not isinstance(item, dict):
            continue
        result = _search_result(item)
        if result:
            results.append(result)
        if len(results) >= limit:
            break
    return results


# Detail endpoints answer 404/410 for videos that search still lists, and a
# 403 when the video has been made private. Treat all three as an unavailable
# detail (a miss) so the next search result is tried; search and profile
# endpoints keep surfacing their errors.
GONE_STATUSES = (403, 404, 410)


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def _social_url(value: Any, host: str) -> Optional[str]:
    raw = str(value or "").strip()
    if not raw:
        return None
    text = re.sub(r"^https?://", "", raw, flags=re.I)
    text = re.sub(r"^www\.", "", text, flags=re.I).rstrip("/")
    if not text:
        return None
    if "/" in text and "." in text.split("/", 1)[0]:
        return "https://" + text.lower()
    return f"https://{host}/{text.lstrip('@')}"


def _performer_from_data(data: Dict[str, Any]) -> Dict[str, Any]:
    name = _clean(data.get("displayName"))
    if not name:
        raise ScraperError("ManyVids profile has no name")
    urls: List[str] = []
    profile = _profile_url(data)
    if profile:
        urls.append(profile)
    for field, host in (
            ("socLinkInstagram", "instagram.com"),
            ("socLinkTwitter", "twitter.com")):
        url = _social_url(data.get(field), host)
        if url:
            urls.append(url)
    performer: Dict[str, Any] = {
        "name": name,
        "urls": urls,
        "country": _clean(data.get("location")) or None,
        "hairColor": _clean(data.get("hairColor")) or None,
        "careerStart": _date(data.get("createdAt"))[:4]
        if _date(data.get("createdAt")) else None,
        "image": _absolute(data.get("portrait")),
        "details": _clean(data.get("description")) or None,
    }
    return _without_empty(performer)


def _profile_payload(payload: Any) -> Optional[Dict[str, Any]]:
    """Return the profile object from either API response shape.

    The endpoint used to wrap the profile in ``{"data": {...}}``; it now
    returns the profile object directly. Accept both so a future switch back
    does not break the action.
    """
    if not isinstance(payload, dict):
        return None
    inner = payload.get("data")
    if isinstance(inner, dict):
        return inner
    if payload.get("displayName") or payload.get("username"):
        return payload
    return None


def fetch_performer(value: Any) -> Dict[str, Any]:
    profile_id = _profile_id(value)
    if not profile_id:
        raise ScraperError(f"Could not find a ManyVids profile id in {value!r}")
    payload = http_json(f"{API}/profile/profile/{profile_id}")
    data = _profile_payload(payload)
    if data is None:
        raise ScraperError(f"No ManyVids profile found for id {profile_id}")
    return _performer_from_data(data)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = str(name or "").strip()
    if not query:
        return []
    payload = http_json(
        f"{BASE}/bff/search/autocomplete?" + urllib.parse.urlencode({
            "keywords": query,
            "contentPref": "0",
        }))
    results: List[Dict[str, Any]] = []
    for model in (payload.get("models") or []) if isinstance(payload, dict) else []:
        if not isinstance(model, dict):
            continue
        model_name = _clean(model.get("username"))
        handle = str(model.get("url") or model.get("handle") or "").strip()
        if not model_name or not handle:
            continue
        result: Dict[str, Any] = {
            "name": model_name,
            "urls": [_absolute(handle) or f"{BASE}/{handle.lstrip('/')}"],
        }
        avatar = model.get("avatar")
        if isinstance(avatar, dict):
            avatar = avatar.get("url")
        image = _absolute(avatar)
        if image:
            result["image"] = image
        results.append(result)
        if len(results) >= limit:
            break
    return results


# ---------------------------------------------------------------------------
# Fragment handling and Stash actions
# ---------------------------------------------------------------------------


def _fragment_url(payload: Dict[str, Any]) -> Optional[str]:
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, list) and value:
            value = value[0]
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _fragment_title(payload: Dict[str, Any]) -> str:
    title = str(payload.get("title") or payload.get("name") or "").strip()
    if title:
        return title
    files = payload.get("files")
    if isinstance(files, list) and files and isinstance(files[0], dict):
        return os.path.basename(str(files[0].get("path") or ""))
    return ""


def scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = _fragment_url(payload)
    if url and _post_id(url):
        return _fetch_post_optional(url)
    if url and _video_id(url):
        return _fetch_scene_optional(url)
    code = str(payload.get("code") or "").strip()
    if code.isdigit():
        return _fetch_scene_optional(code)
    title = EXTENSION_RE.sub("", _fragment_title(payload))
    match = NUMBER_RE.search(title)
    if match:
        return _fetch_scene_optional(match.group(0))
    # Search can list ids whose detail page is already gone, so skip those
    # results instead of failing the whole fragment lookup.
    for result in search_scenes(title, limit=5):
        scene = _fetch_scene_optional(result["url"])
        if scene:
            return scene
    return {}


def performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = _fragment_url(payload)
    if url and _profile_id(url):
        return fetch_performer(url)
    name = str(payload.get("name") or payload.get("title") or "").strip()
    if name:
        results = search_performers(name, limit=1)
        if results:
            return fetch_performer(results[0]["urls"][0])
    return {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        url = _fragment_url(payload) or ""
        if _post_id(url):
            return _fetch_post_optional(url)
        return _fetch_scene_optional(url)
    if action == "sceneByName":
        return search_scenes(str(payload.get("name") or payload.get("title") or ""))
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(_fragment_url(payload) or "")
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""))
    if action == "performerByFragment":
        return performer_from_fragment(payload)
    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL", "performerByName",
                 "performerByFragment"],
        help="Run as a Stash script scraper",
    )
    return parser


def _stash_result(value):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            key = {"hairColor": "hair_color",
                   "careerStart": "career_start"}.get(key, key)
            result[key] = _coerce_stash_field(key, _stash_result(item))
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


def _index_entries(_index_url, _timeout, limit, kind):
    """Return current storefront results from a broad search term."""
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
    global _proxy_override
    args = build_parser().parse_args(argv)
    _proxy_override = args.proxy
    try:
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
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON input: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

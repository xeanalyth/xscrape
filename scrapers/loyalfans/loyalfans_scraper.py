#!/usr/bin/env python3
"""Scrape scene and performer metadata from loyalfans.com.

LoyalFans is an Angular SPA, so static HTML only carries the site shell. The
public JSON endpoints used by the SPA are enough for metadata:

* ``/api/v2/profile/star/<creator>/`` - public profile.
* ``/api/v2/social/timeline/<creator>?limit=N&page=N`` - public posts. Video
  posts carry a title, content, labels, hashtags, poster and duration.

Both endpoints require browser-like ``User-Agent``/``Referer``/``Origin``
headers; without them they answer HTTP 403. Paid or subscriber-only media is
never fetched, only the public post metadata.
"""

from __future__ import annotations

import argparse
import html as _html
import json
import os
import re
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
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.loyalfans.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "LOYALFANS_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 40
PAGE_SIZE = 20
MAX_PAGES = 8

SCENE_PATH_RE = re.compile(
    r"^/(?P<creator>[A-Za-z0-9_.-]+)/(?P<kind>video|post)/"
    r"(?P<slug>[A-Za-z0-9_.-]+)/?$",
    re.I,
)
PERFORMER_PATH_RE = re.compile(
    r"^/(?P<creator>[A-Za-z0-9_.-]+)/?$", re.I)
HTML_TAG_RE = re.compile(r"<[^>]+>")

_proxy_override: Optional[str] = None


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _opener() -> urllib.request.OpenerDirector:
    handlers: List[Any] = []
    proxy = _proxy()
    if proxy:
        handlers.append(urllib.request.ProxyHandler({
            "http": proxy, "https": proxy}))
    else:
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)


def _clean(value: Any) -> str:
    text = _html.unescape(str(value or ""))
    text = HTML_TAG_RE.sub(" ", text)
    return " ".join(text.split())


def _dedupe(values: List[str]) -> List[str]:
    seen, result = set(), []
    for value in values:
        text = _clean(value)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _get_json(path: str, creator: str) -> Dict[str, Any]:
    url = f"{BASE}{path}"
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Referer": f"{BASE}/{creator}",
        "Origin": BASE,
    })
    try:
        with _opener().open(request, timeout=TIMEOUT) as response:
            data = json.load(response)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ScraperError(f"LoyalFans request failed for {url}: {exc}") from exc
    if not isinstance(data, dict) or not data.get("success"):
        raise ScraperError(f"LoyalFans API returned no data for {url}")
    return data


def parse_scene_url(url: str) -> Optional[Dict[str, str]]:
    parsed = urllib.parse.urlparse(url)
    if (parsed.netloc or "").casefold() not in (
            "loyalfans.com", "www.loyalfans.com"):
        return None
    match = SCENE_PATH_RE.match(parsed.path)
    if not match:
        return None
    return {
        "creator": match.group("creator").casefold(),
        "slug": match.group("slug"),
        "url": (f"{BASE}/{match.group('creator')}/"
                f"{match.group('kind').lower()}/{match.group('slug')}"),
    }


def _find_post(creator: str, slug: str) -> Optional[Dict[str, Any]]:
    for page in range(MAX_PAGES):
        data = _get_json(
            f"/api/v2/social/timeline/{urllib.parse.quote(creator)}"
            f"?limit={PAGE_SIZE}&page={page}", creator)
        batch = data.get("timeline")
        if not isinstance(batch, list) or not batch:
            break
        for item in batch:
            if isinstance(item, dict) and str(item.get("slug") or "") == slug:
                return item
        if len(batch) < PAGE_SIZE:
            break
    return None


def _owner(post: Dict[str, Any]) -> Dict[str, Any]:
    owner = post.get("owner")
    return owner if isinstance(owner, dict) else {}


def _profile_url(owner: Dict[str, Any]) -> Optional[str]:
    slug = str(owner.get("slug") or "").strip()
    return f"{BASE}/{slug}" if slug else None


def _post_thumbnail(post: Dict[str, Any]) -> Optional[str]:
    video = post.get("video_object")
    if isinstance(video, dict):
        poster = str(video.get("poster") or "").strip()
        if poster:
            return poster
    for key in ("photos", "photo"):
        items = post.get(key)
        if isinstance(items, dict):
            items = [items]
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                images = item.get("images")
                if isinstance(images, dict):
                    for size in ("original", "hd", "medium", "large"):
                        if images.get(size):
                            return str(images[size])
    return None


def _post_tags(post: Dict[str, Any]) -> List[str]:
    tags: List[str] = []
    labels = post.get("labels")
    if isinstance(labels, list):
        tags.extend(
            str(item.get("name") or "") for item in labels
            if isinstance(item, dict))
    hashtags = post.get("hashtags")
    if isinstance(hashtags, list):
        for item in hashtags:
            if isinstance(item, dict):
                tags.append(str(item.get("name") or item.get("tag") or ""))
            else:
                tags.append(str(item))
    return _dedupe(tags)


def _date(post: Dict[str, Any]) -> Optional[str]:
    created = post.get("created_at")
    if isinstance(created, dict):
        raw = str(created.get("date") or "")
        match = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw)
        if match:
            return "-".join(match.groups())
    return None


def _duration(post: Dict[str, Any]) -> Optional[int]:
    video = post.get("video_object")
    if not isinstance(video, dict):
        return None
    try:
        value = int(video.get("duration") or 0)
    except (TypeError, ValueError):
        return None
    return value or None


def post_to_scene(post: Dict[str, Any], url: str) -> Dict[str, Any]:
    owner = _owner(post)
    name = _clean(owner.get("display_name") or owner.get("name"))
    profile = _profile_url(owner)
    slug = str(post.get("slug") or "").strip()
    title = _clean(post.get("title"))
    if not title:
        title = _clean(post.get("content"))[:120] or slug
    scene: Dict[str, Any] = {
        "title": title,
        "code": slug or None,
        "urls": [url],
        "details": _clean(post.get("content")) or None,
        "image": _post_thumbnail(post),
        "date": _date(post),
        "duration": _duration(post),
    }
    tags = _post_tags(post)
    if tags:
        scene["tags"] = [{"name": tag} for tag in tags]
    if name:
        performer = {"name": name}
        if profile:
            performer["urls"] = [profile]
        scene["performers"] = [performer]
        studio = {"name": name}
        if profile:
            studio["url"] = profile
        scene["studio"] = studio
    return {key: value for key, value in scene.items()
            if value not in (None, "", [], {})}


def fetch_scene(url: str) -> Dict[str, Any]:
    target = parse_scene_url(url)
    if not target:
        raise ScraperError(f"Not a LoyalFans scene URL: {url}")
    post = _find_post(target["creator"], target["slug"])
    if post:
        return post_to_scene(post, target["url"])
    return {}


def performer_to_fragment(user: Dict[str, Any]) -> Dict[str, Any]:
    name = _clean(user.get("display_name") or user.get("name"))
    if not name:
        return {}
    fragment: Dict[str, Any] = {"name": name}
    url = _profile_url(user)
    if url:
        fragment["urls"] = [url]
    bio = _clean(user.get("bio"))
    if bio:
        fragment["details"] = bio
    photo = user.get("profile_photo")
    if isinstance(photo, dict):
        images = photo.get("images")
        if isinstance(images, dict):
            for size in ("original", "hd", "medium", "square"):
                if images.get(size):
                    fragment["image"] = str(images[size])
                    break
    aliases = _dedupe([str(user.get("name") or "")])
    if aliases and aliases[0].casefold() != name.casefold():
        fragment["aliases"] = aliases
    return fragment


def fetch_performer(url: str) -> Dict[str, Any]:
    parsed = urllib.parse.urlparse(url)
    if (parsed.netloc or "").casefold() not in (
            "loyalfans.com", "www.loyalfans.com"):
        raise ScraperError(f"Not a LoyalFans URL: {url}")
    match = PERFORMER_PATH_RE.match(parsed.path)
    if not match:
        return {}
    creator = match.group("creator")
    data = _get_json(
        f"/api/v2/profile/star/{urllib.parse.quote(creator)}/", creator)
    payload = data.get("data")
    user = payload.get("user") if isinstance(payload, dict) else None
    return performer_to_fragment(user) if isinstance(user, dict) else {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(str(payload.get("url") or ""))
    if action == "performerByURL":
        return fetch_performer(str(payload.get("url") or ""))
    if action in ("sceneByName", "sceneByFragment", "sceneByQueryFragment"):
        # There is no public title-search endpoint. Stash may still pass a URL
        # in the fragment payload, so use it when present.
        candidates = [payload.get("url")]
        urls = payload.get("urls")
        if isinstance(urls, list):
            candidates.extend(urls)
        for candidate in candidates:
            url = str(candidate or "").strip()
            if url:
                return fetch_scene(url)
        return [] if action == "sceneByName" else {}
    if action in ("performerByName", "performerByFragment"):
        return []
    raise ScraperError(f"Unsupported Stash action: {action}")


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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape LoyalFans scene/performer metadata.")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: LOYALFANS_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL",
                 "performerByName", "performerByFragment"],
        help="Run as a Stash script scraper (JSON on stdin/stdout).")
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    performer = sub.add_parser(
        "performer", help="Print a performer fragment for a profile URL")
    performer.add_argument("target")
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
        if args.command == "scene":
            print(json.dumps(fetch_scene(args.target), indent=2,
                             ensure_ascii=False))
            return 0
        if args.command == "performer":
            print(json.dumps(fetch_performer(args.target), indent=2,
                             ensure_ascii=False))
            return 0
        parser.print_help()
        return 2
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON input: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Stash script scraper and CLI for the Blurred Media network.

HotGuysFuck, GayHoopla, SugarDaddyPorn, BiGuysFuck and HotGuysHouse share
``api.hotguysfuck.com`` and the same Next.js scene/model pages.  The network
``SITE`` header selects the brand catalogue; page URLs identify the brand
directly.  Scenes and performers use the public JSON API and model page data.

Stash mode:

    blurredmedia_scraper.py --stash sceneByURL

Standalone mode:

    blurredmedia_scraper.py scene <url-or-slug>
    blurredmedia_scraper.py search '<title>'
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
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

_XSCRAPE_SHARED = Path(__file__).resolve().parents[1] / "_xscrape_shared"
if str(_XSCRAPE_SHARED) not in sys.path:
    sys.path.insert(0, str(_XSCRAPE_SHARED))
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title

API = "https://api.hotguysfuck.com"
TIMEOUT = 30
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
SITES = {
    "hotguysfuck": ("https://www.hotguysfuck.com", "2"),
    "gayhoopla": ("https://www.gayhoopla.com", "1"),
    "sugardaddyporn": ("https://www.sugardaddyporn.com", "4"),
    "biguysfuck": ("https://www.biguysfuck.com", "5"),
    "hotguyshouse": ("https://www.hotguyshouse.com", "9"),
}
STUDIO_NAMES = {
    "hotguysfuck": "Hot Guys Fuck",
    "gayhoopla": "Gay Hoopla",
    "sugardaddyporn": "Sugar Daddy Porn",
    "biguysfuck": "Bi Guys Fuck",
    "hotguyshouse": "Hot Guys House",
}
INDEX_URLS = {
    "hotguysfuck": "https://www.hotguysfuck.com/",
    "gayhoopla": "https://www.gayhoopla.com/",
    "sugardaddyporn": "https://www.sugardaddyporn.com/",
    "biguysfuck": "https://www.biguysfuck.com/",
    "hotguyshouse": "https://www.hotguyshouse.com/videos",
}
DEFAULT_SITE = "hotguysfuck"
MODEL_PATH_RE = re.compile(r"/model/([^/?#]+)", re.I)
SCENE_PATH_RE = re.compile(r"/video/([^/?#]+)", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:hot\s*guys\s*fuck|bi\s*guys\s*fuck|gay\s*hoopla|"
    r"sugar\s*daddy\s*porn|hot\s*guys\s*house)"
    r"(?:\s*[.\-]?\s*com)?\s*[\)\]\}]*\s*")
BRAND_HINTS = {
    "hotguysfuck": re.compile(r"(?i)\bhot\s*guys\s*fuck\b"),
    "gayhoopla": re.compile(r"(?i)\bgay\s*hoopla\b"),
    "sugardaddyporn": re.compile(r"(?i)\bsugar\s*daddy\s*porn\b"),
    "biguysfuck": re.compile(r"(?i)\bbi\s*guys\s*fuck\b"),
    "hotguyshouse": re.compile(r"(?i)\bhot\s*guys\s*house\b"),
}
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:/]+|[\s\-\u2013\u2014_|:/]+$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
PROXY_ENV_VARS = (
    "HOTGUYSFUCK_PROXY", "BIGUYSFUCK_PROXY", "GAYHOOPLA_PROXY",
    "SUGARDADDYPORN_PROXY", "HOTGUYSHOUSE_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
COUNTRY_MAP = {
    "usa": "US",
    "united states": "US",
    "united states of america": "US",
    "uk": "GB",
    "united kingdom": "GB",
    "england": "GB",
    "canada": "CA",
    "australia": "AU",
    "germany": "DE",
    "france": "FR",
    "spain": "ES",
    "italy": "IT",
    "netherlands": "NL",
    "ireland": "IE",
}
_proxy_override: Optional[str] = None


class ScraperError(RuntimeError):
    pass


def _normalize_proxy(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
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


def _headers(site: str, accept: str = "application/json") -> Dict[str, str]:
    base = SITES.get(site, SITES[DEFAULT_SITE])[0]
    site_id = SITES.get(site, SITES[DEFAULT_SITE])[1]
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{base}/",
        "SITE": site_id,
    }


def _curl_text(url: str, proxy: str, site: str,
               accept: str) -> str:
    if not shutil.which("curl"):
        raise ScraperError("curl is required when a proxy is configured")
    headers = _headers(site, accept)
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", f"Accept: {headers['Accept']}",
        "-H", f"Accept-Language: {headers['Accept-Language']}",
        "-H", f"Referer: {headers['Referer']}",
        "-H", f"SITE: {headers['SITE']}",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        process = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise ScraperError("curl is required when a proxy is configured") from exc
    if process.returncode != 0:
        detail = process.stderr.strip() or f"exit code {process.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = process.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}")
    return body


def _urllib_text(url: str, proxy: Optional[str], site: str,
                 accept: str) -> str:
    request = urllib.request.Request(url, headers=_headers(site, accept))
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(f"Request failed for {url}: {exc.reason}") from exc
    return body.decode(charset, "replace")


def http_text(url: str, site: str, accept: str = "application/json") -> str:
    proxy = _proxy()
    if proxy and shutil.which("curl"):
        return _curl_text(url, proxy, site, accept)
    return _urllib_text(url, proxy, site, accept)


def http_json(url: str, site: str) -> Any:
    body = http_text(url, site, accept="application/json")
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc


def _clean(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(html.unescape(text).split())


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


def _country(value: Any) -> Optional[str]:
    text = _clean(value)
    if not text:
        return None
    country = text.rsplit(",", 1)[-1].strip().casefold()
    return COUNTRY_MAP.get(country,
                           country.upper() if len(country) == 2 else None)


def _model_slug(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    match = MODEL_PATH_RE.search(urllib.parse.urlsplit(text).path or text)
    if match:
        return match.group(1)
    slug = text.rstrip("/").rsplit("/", 1)[-1]
    return slug if slug and " " not in slug else None


def _site_for_url(url: str, fallback: str = DEFAULT_SITE) -> str:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    for site, (base, _) in SITES.items():
        base_host = (urllib.parse.urlsplit(base).hostname or "").lower()
        if base_host.startswith("www."):
            base_host = base_host[4:]
        if base_host == host:
            return site
    return fallback


def _site_hint_from_text(value: Any) -> Optional[str]:
    text = str(value or "")
    for site, pattern in BRAND_HINTS.items():
        if pattern.search(text):
            return site
    return None


def _performer_from_model(data: Dict[str, Any], url: str) -> Dict[str, Any]:
    name = _clean(data.get("profileName"))
    if not name:
        raise ScraperError("Model page has no name")
    physic = data.get("physic") or {}
    height = None
    height_data = physic.get("heightData") or {}
    if height_data:
        feet = int(height_data.get("feet") or 0)
        inches = int(height_data.get("inches") or 0)
        if feet or inches:
            height = round((feet * 12 + inches) * 2.54)
    weight = physic.get("weight")
    try:
        weight = round(int(weight) * 0.453592) if weight else None
    except (TypeError, ValueError):
        weight = None
    performer = {
        "name": name,
        "url": url,
        "image": (str(data.get("squareAvatar") or data.get("avatar") or "")
                  .strip() or None),
        "details": _clean(data.get("aboutMe")) or None,
        "gender": _clean(physic.get("sexString")) or None,
        "height": str(height) if height else None,
        "weight": str(weight) if weight else None,
        "country": _country(data.get("location")),
    }
    return _without_empty(performer)


def fetch_performer(value: Any, site: str = DEFAULT_SITE) -> Dict[str, Any]:
    slug = _model_slug(value)
    if not slug:
        raise ScraperError("Not a model URL")
    text = str(value or "").strip()
    if text.startswith("http"):
        site = _site_for_url(text, site)
    base = SITES.get(site, SITES[DEFAULT_SITE])[0]
    url = f"{base}/model/{slug}"
    webpage = http_text(url, site, accept="text/html")
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        webpage, re.S)
    if not match:
        raise ScraperError("Model page has no Next.js data")
    try:
        payload = json.loads(match.group(1))
        queries = payload["props"]["pageProps"]["dehydratedState"]["queries"]
        data = queries[0]["state"]["data"]
    except (KeyError, TypeError, IndexError, json.JSONDecodeError) as exc:
        raise ScraperError(f"Could not parse model page: {exc}") from exc
    return _performer_from_model(data, url)


def _search_performers_site(query: str, site: str,
                            limit: int) -> List[Dict[str, Any]]:
    payload = http_json(
        f"{API}/api/search-all?" + urllib.parse.urlencode({
            "searchType": "models",
            "s": query,
        }), site)
    base = SITES.get(site, SITES[DEFAULT_SITE])[0]
    results = []
    for model in ((payload.get("videos") or {}).get("data") or []):
        if not isinstance(model, dict):
            continue
        name = _clean(model.get("name"))
        slug = _clean(model.get("slug"))
        if not name or not slug:
            continue
        performer = {
            "name": name,
            "url": f"{base}/model/{slug}",
            "image": str(model.get("avatar") or "").strip() or None,
        }
        results.append(_without_empty(performer))
        if len(results) >= limit:
            break
    return results


def _interleave(groups: Iterable[List[Dict[str, Any]]],
                limit: int) -> List[Dict[str, Any]]:
    group_list = list(groups)
    if not group_list:
        return []
    result: List[Dict[str, Any]] = []
    seen = set()
    length = max((len(group) for group in group_list), default=0)
    for index in range(length):
        for group in group_list:
            if index >= len(group):
                continue
            item = group[index]
            key = str(item.get("url") or item.get("name") or "").casefold()
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            result.append(item)
            if limit and len(result) >= limit:
                return result
    return result


def search_performers(query: str, site: Optional[str] = None,
                      limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean(query)
    if not query:
        return []
    sites = [site] if site in SITES else list(SITES)
    groups = [_search_performers_site(query, current, limit)
              for current in sites]
    if len(groups) == 1:
        return groups[0]
    return _interleave(groups, limit)


def _fragment_title(payload: Dict[str, Any]) -> str:
    title = str(payload.get("title") or payload.get("name") or "").strip()
    if title:
        return title
    files = payload.get("files")
    if isinstance(files, list) and files and isinstance(files[0], dict):
        return os.path.basename(str(files[0].get("path") or ""))
    return ""


def _fragment_url(payload: Dict[str, Any]) -> Optional[str]:
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, list) and value:
            value = value[0]
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def performer_from_fragment(payload: Dict[str, Any],
                            site: Optional[str] = None) -> Dict[str, Any]:
    url = _fragment_url(payload)
    if url and MODEL_PATH_RE.search(urllib.parse.urlsplit(url).path or url):
        try:
            return fetch_performer(url, site or DEFAULT_SITE)
        except ScraperError:
            pass
    name = str(payload.get("name") or "").strip()
    if name:
        target_site = site or _site_hint_from_text(name)
        results = search_performers(name, site=target_site, limit=20)
        if results:
            best = _pick_best_title(
                results, name, normalise=normalize_title, keys=("name",))
            chosen = best or results[0]
            return fetch_performer(
                chosen.get("url", ""), target_site or DEFAULT_SITE)
    return {}


# ---------------------------------------------------------------------------
# Scene actions
# ---------------------------------------------------------------------------


def _scene_slug(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    match = SCENE_PATH_RE.search(urllib.parse.urlsplit(text).path or text)
    if match:
        return match.group(1)
    slug = text.rstrip("/").rsplit("/", 1)[-1]
    return slug if slug and " " not in slug else None


def _date(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    match = re.match(r"(\d{4}-\d{2}-\d{2})", text)
    return match.group(1) if match else None


def _duration(value: Any) -> Optional[int]:
    text = _clean(value)
    if not text:
        return None
    if text.isdigit():
        return int(text) or None
    match = re.search(r"(?<!\d)(\d{1,2}:\d{2}(?::\d{2})?)(?!\d)", text)
    if match:
        parts = [int(part) for part in match.group(1).split(":")]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    iso = re.fullmatch(
        r"P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", text, re.I)
    if iso:
        days, hours, minutes, seconds = (
            int(part or 0) for part in iso.groups())
        return ((days * 24 + hours) * 60 + minutes) * 60 + seconds
    return None


def _unique(values: List[str]) -> List[str]:
    result: List[str] = []
    seen = set()
    for value in values:
        key = value.casefold()
        if value and key not in seen:
            seen.add(key)
            result.append(value)
    return result


def _scene_from_video(video: Dict[str, Any], site: str,
                      tags: Optional[List[Any]] = None) -> Dict[str, Any]:
    title = _clean(video.get("title"))
    if not title:
        raise ScraperError("Scene has no title")
    base = SITES.get(site, SITES[DEFAULT_SITE])[0]
    slug = str(video.get("slug") or "").strip()
    scene: Dict[str, Any] = {
        "title": title,
        "code": str(video.get("id") or "").strip() or None,
        "date": _date(video.get("dateRelease")),
        "details": _clean(video.get("description")) or None,
        "image": str(video.get("mainPhoto") or "").strip() or None,
        "url": f"{base}/video/{slug}" if slug else None,
        "duration": _duration(video.get("duration")),
    }
    if tags:
        names = _unique([
            _clean(tag.get("name")) if isinstance(tag, dict) else _clean(tag)
            for tag in tags
        ])
        names = [name for name in names if name]
        if names:
            scene["tags"] = _normalise_tag_list(
                [{"name": name} for name in names])

    performers: List[Dict[str, Any]] = []
    seen = set()
    for model in (video.get("models") or []):
        if not isinstance(model, dict):
            continue
        name = _clean(model.get("name"))
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        performer: Dict[str, Any] = {"name": name}
        image = str(model.get("avatar") or "").strip()
        if image:
            performer["image"] = image
        performers.append(performer)
    if performers:
        scene["performers"] = performers

    studio_name = STUDIO_NAMES.get(site)
    if studio_name:
        scene["studio"] = {"name": studio_name}
    return _without_empty(scene)


def fetch_scene(value: Any, site: str = DEFAULT_SITE) -> Dict[str, Any]:
    slug = _scene_slug(value)
    if not slug:
        raise ScraperError(f"Could not find a scene slug in {value!r}")
    text = str(value or "").strip()
    if text.startswith("http"):
        site = _site_for_url(text, site)
    payload = http_json(f"{API}/api/video?" + urllib.parse.urlencode({
        "slug": slug,
    }), site)
    video = payload.get("video") if isinstance(payload, dict) else None
    if not isinstance(video, dict):
        raise ScraperError(f"No scene found for slug {slug}")
    return _scene_from_video(video, site, payload.get("tags"))


def _search_result(model: Dict[str, Any], site: str) -> Optional[Dict[str, Any]]:
    title = _clean(model.get("title"))
    slug = str(model.get("slug") or "").strip()
    if not title or not slug:
        return None
    base = SITES.get(site, SITES[DEFAULT_SITE])[0]
    result: Dict[str, Any] = {"title": title, "url": f"{base}/video/{slug}"}
    image = str(model.get("mainPhoto") or "").strip()
    if image:
        result["image"] = image
    return result


def _search_scenes_site(query: str, site: str,
                        limit: int) -> List[Dict[str, Any]]:
    payload = http_json(
        f"{API}/api/search-all?" + urllib.parse.urlencode({
            "searchType": "videos",
            "s": query,
        }), site)
    results: List[Dict[str, Any]] = []
    for model in ((payload.get("videos") or {}).get("data") or []):
        if not isinstance(model, dict):
            continue
        result = _search_result(model, site)
        if result:
            results.append(result)
        if len(results) >= limit:
            break
    return results


def search_scenes(query: str, site: Optional[str] = None,
                  limit: int = 20) -> List[Dict[str, Any]]:
    query = _clean(query)
    if not query:
        return []
    sites = [site] if site in SITES else list(SITES)
    groups = [_search_scenes_site(query, current, limit)
              for current in sites]
    if len(groups) == 1:
        return groups[0]
    return _interleave(groups, limit)


def clean_title(value: Any) -> str:
    text = str(value or "").strip()
    text = EXTENSION_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = EDGE_SEPARATORS_RE.sub("", text)
    return " ".join(text.split()).strip()


def normalize_title(value: Any) -> str:
    cleaned = str(value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    """Pick the closest title match, or ``None`` below the confidence floor."""
    return _pick_best_title(
        scenes, title, normalise=normalize_title, keys=("title",))


def scene_for_title(title: Any, site: Optional[str] = None,
                    limit: int = 20) -> Optional[Dict[str, Any]]:
    raw = str(title or "").strip()
    cleaned = clean_title(raw) or raw
    if not cleaned:
        return None
    target_site = site if site in SITES else _site_hint_from_text(raw)
    results = search_scenes(cleaned, site=target_site, limit=limit)
    best = pick_best_scene(results, cleaned)
    if not best:
        return None
    url = best.get("url")
    if url:
        try:
            return fetch_scene(url, target_site or DEFAULT_SITE)
        except ScraperError:
            pass
    return best


def scene_from_fragment(payload: Dict[str, Any],
                        site: Optional[str] = None) -> Dict[str, Any]:
    url = _fragment_url(payload)
    if url and SCENE_PATH_RE.search(urllib.parse.urlsplit(url).path or url):
        return fetch_scene(url, site or DEFAULT_SITE)
    raw_title = _fragment_title(payload)
    if not clean_title(raw_title):
        return {}
    return scene_for_title(raw_title, site=site, limit=20) or {}


def stash_action(action: str, payload: Dict[str, Any],
                 site: Optional[str] = None) -> Any:
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""), site or DEFAULT_SITE)
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""), site=site)
    if action == "performerByFragment":
        return performer_from_fragment(payload, site=site)
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""), site or DEFAULT_SITE)
    if action == "sceneByName":
        return search_scenes(
            str(payload.get("name") or payload.get("title") or ""),
            site=site, limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return scene_from_fragment(payload, site=site)
    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    result = fetch_scene(args.target, args.site or DEFAULT_SITE)
    print(json.dumps(_stash_result(result), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_scenes(query, site=args.site, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best_scene(results, query)
    rows = [
        {
            "title": scene.get("title"),
            "url": scene.get("url"),
            "image": scene.get("image"),
            "best_match": scene is best,
        }
        for scene in results
    ]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _site_option(arguments: Sequence[str]) -> Optional[str]:
    for index, argument in enumerate(arguments):
        if argument == "--site" and index + 1 < len(arguments):
            return arguments[index + 1]
        if argument.startswith("--site="):
            return argument.split("=", 1)[1]
    return None


def _index_arguments(arguments: List[str]) -> List[str]:
    """Insert a brand listing URL for ``--site <key> --index`` when omitted."""
    site = _site_option(arguments)
    if site not in INDEX_URLS:
        return arguments
    if not any(argument == "--index" or argument.startswith("--index=")
               for argument in arguments):
        return arguments
    for index, argument in enumerate(arguments):
        if argument.startswith("--index="):
            return arguments
        if argument == "--index":
            if (index + 1 < len(arguments)
                    and arguments[index + 1]
                    and not arguments[index + 1].startswith("-")):
                return arguments
            return (arguments[:index + 1] + [INDEX_URLS[site]]
                    + arguments[index + 1:])
    return arguments


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape Blurred Media network metadata.")
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--site", choices=sorted(SITES),
        help="Limit name lookups or index discovery to one brand")
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Fetch one scene")
    scene.add_argument("target", help="Video URL or slug")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    return parser


def _stash_result(value: Any) -> Any:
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


def main(argv: Optional[Sequence[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(_index_arguments(arguments), __file__)
    if index_result is not None:
        return index_result

    global _proxy_override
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
                result = stash_action(args.stash, payload, site=args.site)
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


if __name__ == "__main__":
    raise SystemExit(main())

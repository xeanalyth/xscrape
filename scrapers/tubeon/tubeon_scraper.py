#!/usr/bin/env python3
"""Scrape scene and performer metadata from tubeon.com.

Tubeon is a multi-language tube.  Video pages expose the title, poster,
relative publish date, source paysite, category tags and optional model links.
Search result cards expose title, thumbnail and duration, and performer pages
live under /pornstar/<slug>.
"""

from __future__ import annotations

import argparse
import datetime as _dt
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
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import (
    normalise_tag_list as _normalise_tag_list,
    normalise_tag_name as _normalise_tag_name,
)
from xscrape_common.index import run_index_cli

BASE = "https://www.tubeon.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "TUBEON_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 40
MAX_SEARCH_HYDRATE = 8
MAX_SEARCH_WORKERS = 4

VIDEO_PATH_RE = re.compile(
    r"/(?:[a-z]{2}/)?video/(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?/?", re.I)
PERFORMER_PATH_RE = re.compile(
    r"/(?:[a-z]{2}/)?pornstar/(?P<slug>[^/?#]+)/?", re.I)
TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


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
    cmd = [
        "curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset TUBEON_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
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
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set TUBEON_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
        ) from exc
    return body.decode("utf-8", "replace")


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
                "proxy variables")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _strip_tags(value: str) -> str:
    return _clean_text(re.sub(r"<[^>]+>", " ", value or ""))


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _canonical(markup: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", markup or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(BASE, href)
    return fallback


def _parse_duration(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    if not text:
        return None
    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    if re.fullmatch(r"\d+", text):
        return int(text) or None
    return None


def _relative_date(text: Any,
                   today: Optional[_dt.date] = None) -> Optional[str]:
    """Convert Tubeon's localized relative publish date to ISO."""
    value = _clean_text(text)
    if not value:
        return None
    match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", value)
    if match:
        return match.group(0)
    today = today or _dt.date.today()
    match = re.search(
        r"\b(\d+)\s*(second|minute|hour|day|week|month|year)s?\s+"
        r"(?:ago|geleden)\b", value, re.I)
    if not match:
        match = re.search(
            r"\b(\d+)\s*(seconde|minuut|uur|dag|week|maand|jaar)en?\s+"
            r"(?:ago|geleden)\b", value, re.I)
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2).casefold()
    if unit in ("second", "minute", "hour", "seconde", "minuut", "uur"):
        return today.isoformat()
    if unit in ("day", "dag"):
        delta = _dt.timedelta(days=amount)
    elif unit in ("week",):
        delta = _dt.timedelta(weeks=amount)
    elif unit in ("month", "maand"):
        delta = _dt.timedelta(days=30 * amount)
    else:
        delta = _dt.timedelta(days=365 * amount)
    return (today - delta).isoformat()


def _normalise_title(value: Any) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def clean_title(value: Any) -> str:
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return " ".join(text.split()).strip()


def _tag_name(href: str, fallback: str = "") -> str:
    """Prefer the canonical tag slug over Tubeon's localized label."""
    path = urllib.parse.urlsplit(href or "").path.strip("/")
    slug = urllib.parse.unquote(path.rsplit("/", 1)[-1]) if path else ""
    slug = re.sub(r"(?<=[a-z])\d+$", "", slug) if slug else slug
    if slug:
        return _normalise_tag_name(slug.replace("-", " ").replace("_", " "))
    return _normalise_tag_name(fallback)


def _parse_player_tags(markup: str) -> List[Dict[str, str]]:
    block = re.search(
        r'<ul\b[^>]*class=["\'][^"\']*\bplayer-tags\b[^"\']*["\'][^>]*>'
        r"(.*?)</ul>", markup or "", re.S | re.I)
    if not block:
        return []
    tags: List[Dict[str, str]] = []
    for anchor in re.findall(
            r"<a\b([^>]*)>(.*?)</a>", block.group(1), re.S | re.I):
        attrs, body = anchor
        href = _attr(attrs, "href") or ""
        fallback = _attr(attrs, "title") or _strip_tags(body)
        name = _tag_name(href, fallback)
        if not name:
            continue
        if name.casefold() in {tag["name"].casefold() for tag in tags}:
            continue
        tags.append({"name": name})
    return tags


def parse_video(markup: str, url: str,
                today: Optional[_dt.date] = None) -> Dict[str, Any]:
    canonical = _canonical(markup, url)
    match = VIDEO_PATH_RE.search(canonical or url)
    video_id = match.group("id") if match else ""

    title = ""
    h1 = re.search(
        r'<h1\b[^>]*class=["\'][^"\']*\btitle\b[^"\']*["\'][^>]*>(.*?)</h1>',
        markup or "", re.S | re.I)
    if h1:
        title = _strip_tags(h1.group(1))
    if not title:
        doc = re.search(r"<title\b[^>]*>(.*?)</title>", markup, re.S | re.I)
        title = _strip_tags(doc.group(1)) if doc else ""
        title = title.split(" - ", 1)[0].strip()
    if not title:
        raise ScraperError(f"Could not find a title for {url}")

    info_block = re.search(
        r'<div\b[^>]*class=["\'][^"\']*\bplayer-info\b[^"\']*["\'][^>]*>'
        r"(.*?)<div\b[^>]*class=[\"'][^\"']*\bshare_social\b",
        markup or "", re.S | re.I)
    info_markup = info_block.group(1) if info_block else (markup or "")

    image = ""
    poster = re.search(
        r'<video\b[^>]*\bposter=["\']([^"\']+)["\']', markup or "", re.I)
    if poster:
        image = _html.unescape(poster.group(1))
    elif re.search(r'<img\b[^>]*\bclass=["\'][^"\']*partner-img', info_markup):
        partner = re.search(
            r'<img\b[^>]*\bclass=["\'][^"\']*partner-img[^>]*>', info_markup, re.I)
        if partner:
            image = _attr(partner.group(0), "src") or ""
    if image:
        image = urllib.parse.urljoin(BASE, image)

    studio = None
    paysite = re.search(
        r'<a\b[^>]*href=["\'][^"\']*/paysite/[^"\']*["\'][^>]*>(.*?)</a>',
        info_markup, re.S | re.I)
    if paysite:
        name = _strip_tags(paysite.group(1))
        if name:
            studio = {"name": name}

    performers = []
    seen_performers = set()
    for anchor in re.findall(
            r'<a\b([^>]*)>(.*?)</a>', info_markup, re.S | re.I):
        attrs, body = anchor
        href = _attr(attrs, "href") or ""
        if not PERFORMER_PATH_RE.search(href):
            continue
        name = _strip_tags(body)
        if not name or name.casefold() in seen_performers:
            continue
        seen_performers.add(name.casefold())
        performers.append({
            "name": name,
            "url": urllib.parse.urljoin(BASE, href),
        })

    tags = _parse_player_tags(markup)

    date = None
    published = re.search(
        r'Published\s+(.*?)(?:</div>|</span>)', info_markup, re.S | re.I)
    if published:
        date = _relative_date(published.group(1), today=today)

    scene: Dict[str, Any] = {
        "title": title,
        "urls": [canonical],
    }
    if video_id:
        scene["code"] = video_id
    if image:
        scene["image"] = image
    if date:
        scene["date"] = date
    if studio:
        scene["studio"] = studio
    if performers:
        scene["performers"] = performers
    if tags:
        scene["tags"] = tags
    return scene


def parse_scene_list(markup: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(
        r'(?=<div class="thumb(?:\s+wrap-better-content)?">)',
        markup or "")
    for chunk in chunks:
        if not re.match(r'<div class="thumb(?:\s|")', chunk):
            continue
        link = re.search(
            r'<a\b[^>]*class=["\']thumb-link["\'][^>]*href=["\']([^"\']+)["\']',
            chunk, re.I)
        if not link:
            continue
        href = _html.unescape(link.group(1))
        if not VIDEO_PATH_RE.search(href):
            continue
        absolute = urllib.parse.urljoin(BASE, href)
        match = VIDEO_PATH_RE.search(absolute)
        video_id = match.group("id") if match else ""
        title = ""
        img = re.search(r"<img\b[^>]*>", chunk, re.I)
        if img:
            title = _clean_text(_attr(img.group(0), "alt") or "")
        if not title:
            desc = re.search(
                r'<div\b[^>]*class=["\'][^"\']*thumb-desc[^"\']*["\'][^>]*>'
                r"(.*?)</div>", chunk, re.S | re.I)
            if desc:
                title = _strip_tags(desc.group(1))
        if not title or title.endswith("..."):
            title = title.rstrip(".").strip() or title
        if not title:
            continue
        image = ""
        if img:
            image = _attr(img.group(0), "src") or _attr(img.group(0), "data-src") or ""
            if image:
                image = urllib.parse.urljoin(BASE, image)
        duration = None
        dur = re.search(
            r'<div\b[^>]*class=["\'][^"\']*\bduration\b[^"\']*["\'][^>]*>'
            r"(.*?)</div>", chunk, re.S | re.I)
        if dur:
            times = TIME_RE.findall(_strip_tags(dur.group(1)))
            if times:
                duration = _parse_duration(times[-1])
        scene: Dict[str, Any] = {
            "title": title,
            "urls": [absolute],
        }
        if video_id:
            scene["code"] = video_id
        if image:
            scene["image"] = image
        if duration:
            scene["duration"] = duration
        scenes.append(scene)
        if limit and len(scenes) >= limit:
            break
    return scenes


def hydrate_scenes(scenes: Iterable[Dict[str, Any]],
                   max_hydrate: int = MAX_SEARCH_HYDRATE
                   ) -> List[Dict[str, Any]]:
    """Fetch leading search cards so results carry full scene metadata.

    Tubeon search cards only contain title, thumbnail, duration and URL;
    tags, studio, date and performers live on the video pages.  Fetching the
    leading cards keeps ``sceneByName`` previews complete without requesting
    every page in a long result list.
    """
    cards = [dict(card) for card in scenes if isinstance(card, dict)]
    if not cards:
        return []

    def hydrate(card: Dict[str, Any]) -> Dict[str, Any]:
        urls = card.get("urls") or []
        url = str(urls[0]) if urls else ""
        if not url:
            return card
        try:
            scene = parse_video(http_text(url), url)
        except ScraperError:
            return card
        for key in ("title", "code", "image", "duration"):
            if not scene.get(key) and card.get(key):
                scene[key] = card[key]
        if not scene.get("urls") and urls:
            scene["urls"] = urls
        return scene

    count = min(len(cards), max(1, max_hydrate))
    head = cards[:count]
    if count > 1 and MAX_SEARCH_WORKERS > 1:
        with ThreadPoolExecutor(
                max_workers=min(MAX_SEARCH_WORKERS, count)) as pool:
            hydrated = list(pool.map(hydrate, head))
    else:
        hydrated = [hydrate(card) for card in head]
    return hydrated + cards[count:]


def search_scenes(title: Any, limit: int = 20,
                  hydrate: bool = False) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/nl/search/videos/{urllib.parse.quote(query, safe='')}"
    markup = http_text(url)
    results = parse_scene_list(markup, limit=limit)
    if not results and " " in query:
        # Some queries only match when encoded as path words with hyphens.
        url = f"{BASE}/nl/search/videos/{urllib.parse.quote(query.replace(' ', '-'), safe='')}"
        results = parse_scene_list(http_text(url), limit=limit)
    if hydrate:
        results = hydrate_scenes(results)
    return results


def pick_best(items: Iterable[Dict[str, Any]],
              title: Any) -> Optional[Dict[str, Any]]:
    candidates = [item for item in items if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = _normalise_title(title)
    if not wanted:
        return candidates[0]
    for item in candidates:
        if _normalise_title(item.get("title", "")) == wanted:
            return item
    for item in candidates:
        candidate = _normalise_title(item.get("title", ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return item
    return candidates[0]


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    match = PERFORMER_PATH_RE.search(urllib.parse.urlsplit(text).path or text)
    if text.startswith("http"):
        url = text
    elif match:
        url = urllib.parse.urljoin(BASE, text)
    else:
        slug = text.strip("/").rsplit("/", 1)[-1]
        if not slug:
            raise ScraperError(f"Not a Tubeon performer URL: {value!r}")
        url = f"{BASE}/nl/pornstar/{slug}"
    markup = http_text(url)
    canonical = _canonical(markup, url)
    name = ""
    h1 = re.search(
        r'<h1\b[^>]*class=["\'][^"\']*\btitle\b[^"\']*["\'][^>]*>(.*?)</h1>',
        markup, re.S | re.I)
    if h1:
        name = _strip_tags(h1.group(1))
        name = re.sub(
            r"(?i)\s*:\s*(?:pornstar\s+)?(?:videos?|channel\s+page)\s*$",
            "", name).strip()
    if not name:
        doc = re.search(r"<title\b[^>]*>(.*?)</title>", markup, re.S | re.I)
        if doc:
            name = _strip_tags(doc.group(1)).split(" - ", 1)[0].strip()
    if not name:
        raise ScraperError(f"Could not find a performer name for {url}")

    image = ""
    img = re.search(
        r'<img\b[^>]*class=["\'][^"\']*partner-img[^>]*>',
        markup, re.I)
    if img:
        src = _attr(img.group(0), "src") or ""
        if src:
            image = urllib.parse.urljoin(BASE, src)

    performer: Dict[str, Any] = {"name": name, "urls": [canonical]}
    if image:
        performer["image"] = image
    return performer


def search_performers(name: Any, limit: int = 20) -> List[Dict[str, Any]]:
    wanted = clean_title(name)
    if not wanted:
        return []
    # Direct slug lookup works for the common exact-name case.
    slug = re.sub(r"[^a-z0-9]+", "-", wanted.casefold()).strip("-")
    if slug:
        try:
            direct = fetch_performer(slug)
        except ScraperError:
            direct = None
        if direct and _normalise_title(direct.get("name")) == _normalise_title(wanted):
            return [direct]

    markup = http_text(f"{BASE}/nl/pornstars")
    results: List[Dict[str, Any]] = []
    seen = set()
    for link in re.finditer(
            r'<a\b([^>]*)>(.*?)</a>', markup or "", re.S | re.I):
        attrs, body = link.groups()
        href = _attr(attrs, "href") or ""
        if not PERFORMER_PATH_RE.search(href):
            continue
        performer_name = (_attr(attrs, "title")
                          or _strip_tags(body))
        if not performer_name:
            continue
        key = _normalise_title(performer_name)
        if wanted.casefold() not in key:
            continue
        if key in seen:
            continue
        seen.add(key)
        item: Dict[str, Any] = {
            "name": performer_name,
            "urls": [urllib.parse.urljoin(BASE, href)],
        }
        img = re.search(r"<img\b[^>]*>", body, re.I)
        if img:
            src = _attr(img.group(0), "src") or ""
            if src:
                item["image"] = urllib.parse.urljoin(BASE, src)
        results.append(item)
        if len(results) >= limit:
            break
    return results


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    url = urllib.parse.urljoin(BASE, text)
    if not VIDEO_PATH_RE.search(url):
        raise ScraperError(f"Not a Tubeon video URL: {value!r}")
    return parse_video(http_text(url), url)


def scene_for_title(title: Any, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return None
    best = pick_best(search_scenes(query, limit=limit), query)
    if not best:
        return None
    urls = best.get("urls") or []
    if urls:
        try:
            scene = fetch_scene(urls[0])
        except ScraperError:
            return best
        for key in ("title", "code", "image", "duration"):
            if not scene.get(key) and best.get(key):
                scene[key] = best[key]
        return scene
    return best


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and VIDEO_PATH_RE.search(url):
        return fetch_scene(url)
    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    return scene_for_title(title) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(
            str(payload.get("name") or payload.get("title") or ""),
            limit=20, hydrate=True)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(payload.get("name", ""))
    if action == "performerByFragment":
        url = str(payload.get("url") or "").strip()
        if url and PERFORMER_PATH_RE.search(url):
            return fetch_performer(url)
        name = str(payload.get("name") or "").strip()
        if name:
            results = search_performers(name, limit=1)
            if results:
                return fetch_performer(results[0].get("urls", [""])[0])
        return {}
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
        description="Scrape Tubeon metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: TUBEON_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL",
                 "performerByName", "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    batch = sub.add_parser("batch", help="Scrape many video URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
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

#!/usr/bin/env python3
"""Scrape scene and performer metadata from tporn.xxx.

TPorn is an aggregator.  Video pages are server-rendered and expose a
schema.org ``VideoObject`` block plus a source/category panel.  The actual
player is an embed from a partner site, which the yt-dlp plugin delegates to.

Proxy support follows the environment Stash runs in: ``TPORN_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).  SOCKS proxies are supported
through ``curl``.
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
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://tporn.xxx"
LANG = "/en"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "TPORN_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 25
ATTEMPTS = 2

VIDEO_PATH_RE = re.compile(
    r"/(?:[a-z]{2}/)?video/(?P<id>\d+)/(?P<dir>[^/?#]+)", re.I)
MODEL_PATH_RE = re.compile(
    r"/(?:[a-z]{2}/)?pornstars/(?P<slug>[^/?#]+)", re.I)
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
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset TPORN_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set TPORN_PROXY, "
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


def _transient_error(exc: ScraperError) -> bool:
    """Return True for errors that are worth one quick retry.

    TPorn intermittently answers a search redirect with 404 (the redirect
    target appears a moment later) and the proxy occasionally returns 5xx or
    times out.  Treat those as transient but leave genuine 4xx failures alone.
    """
    text = str(exc).casefold()
    if any(marker in text for marker in (
            "timed out", "timeout", "temporary failure",
            "connection reset", "tls connect error")):
        return True
    match = re.search(r"returned error: (\d{3})", text)
    status = match.group(1) if match else ""
    if not status:
        match = re.search(r"\bhttp (\d{3})\b", text)
        status = match.group(1) if match else ""
    return bool(status and (status == "404"
                            or status == "429"
                            or status.startswith("5")))


def http_text(url: str, proxy: Optional[str] = None,
              attempts: int = ATTEMPTS) -> str:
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
                    "curl is required for SOCKS proxies; install curl or unset the "
                    "proxy environment variables")
            return _urllib_text(url, proxy)
        return _urllib_text(url, None)

    last: Optional[ScraperError] = None
    for attempt in range(max(1, attempts)):
        try:
            return fetch_once()
        except ScraperError as exc:
            last = exc
            if attempt >= attempts - 1 or not _transient_error(exc):
                raise
            time.sleep(1.5 * (attempt + 1))
    raise last  # pragma: no cover - loop always returns or raises


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _strip_tags(value: str) -> str:
    return _clean_text(re.sub(r"<[^>]+>", " ", value or ""))


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return " ".join(text.split()).strip()


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _clean_text(value).casefold()).strip("-")


def _parse_duration(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if text.upper().startswith("PT"):
        match = re.match(
            r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", text, re.I)
        if match:
            total = (int(match.group(1) or 0) * 3600
                     + int(match.group(2) or 0) * 60
                     + int(match.group(3) or 0))
            return total or None
    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    return None


def _meta(markup: str, *names: str) -> str:
    for name in names:
        for attr in ("property", "name"):
            match = re.search(
                rf'<meta\b[^>]*{attr}=["\']{re.escape(name)}["\'][^>]*'
                r'content=["\']([^"\']*)["\']', markup or "", re.I | re.S)
            if not match:
                match = re.search(
                    rf'<meta\b[^>]*content=["\']([^"\']*)["\'][^>]*'
                    rf'{attr}=["\']{re.escape(name)}["\']', markup or "",
                    re.I | re.S)
            if match and match.group(1).strip():
                return _clean_text(match.group(1))
    return ""


def _json_ld_video(markup: str) -> Dict[str, Any]:
    for raw in re.findall(
            r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>'
            r'(.*?)</script>', markup or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        for item in items:
            if not isinstance(item, dict):
                continue
            if str(item.get("@type") or "").casefold() in (
                    "videoobject", "movie", "clip", "tvepisode"):
                return item
    return {}


def _video_details(markup: str) -> Dict[str, Any]:
    source = ""
    source_match = re.search(
        r"<span>\s*Source:\s*</span>\s*<a\b[^>]*>(.*?)</a>",
        markup or "", re.S | re.I)
    if source_match:
        source = _strip_tags(source_match.group(1))
    if not source:
        # Some videos have no producer/source row, only the hosting site.
        site_match = re.search(
            r"<span>\s*Site:\s*</span>\s*<a\b[^>]*>(.*?)</a>",
            markup or "", re.S | re.I)
        if site_match:
            source = _strip_tags(site_match.group(1))

    tags = []
    categories_match = re.search(
        r"<span>\s*Categories:\s*</span>(.*?)</div>",
        markup or "", re.S | re.I)
    if categories_match:
        for tag in re.findall(
                r"<a\b[^>]*>(.*?)</a>", categories_match.group(1),
                re.S | re.I):
            name = _strip_tags(tag)
            if name and name.casefold() not in {t.casefold() for t in tags}:
                tags.append(name)

    performers = []
    for match in re.finditer(
            r'<a\b[^>]*href=["\'][^"\']*/pornstars/(?P<slug>[^/"\']+)/'
            r'[^"\']*["\'][^>]*>(?P<name>.*?)</a>', markup or "",
            re.S | re.I):
        slug = match.group("slug")
        name = _strip_tags(match.group("name"))
        if not name or slug in ("1", "popular-now"):
            continue
        if name.casefold() not in {p.casefold() for p in performers}:
            performers.append(name)
    return {"studio": source, "tags": tags, "performers": performers}


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_video(markup: str, url: str) -> Dict[str, Any]:
    ld = _json_ld_video(markup)
    video_id = ""
    match = VIDEO_PATH_RE.search(url or "")
    if match:
        video_id = match.group("id")
    if not video_id and ld.get("url"):
        match = VIDEO_PATH_RE.search(str(ld.get("url")))
        if match:
            video_id = match.group("id")

    title = _meta(markup, "og:title", "twitter:title")
    if not title:
        title = _clean_text(ld.get("name"))
    title = re.sub(
        r"(?i)\s+by\s+.+?,\s*free\s+.*$", "", title).strip() or title
    if not title:
        raise ScraperError(f"Could not find a title for {url}")

    details = _meta(markup, "og:description", "description")
    image = _meta(markup, "og:image", "twitter:image")
    if not image:
        thumb = ld.get("thumbnailUrl") or ld.get("thumbnail") or ""
        if isinstance(thumb, dict):
            thumb = thumb.get("contentUrl") or ""
        image = str(thumb or "").strip()
    if image:
        image = urllib.parse.urljoin(url, _html.unescape(image))

    date = ""
    upload = str(ld.get("uploadDate") or "").strip()
    match = re.search(r"(\d{4}-\d{2}-\d{2})", upload)
    if match:
        date = match.group(1)

    duration = _parse_duration(ld.get("duration"))
    canonical = _meta(markup, "og:url") or str(ld.get("url") or "") or url
    canonical = urllib.parse.urljoin(BASE + LANG + "/", canonical)
    details_panel = _video_details(markup)

    scene: Dict[str, Any] = {
        "title": title,
        "urls": [canonical],
    }
    if video_id:
        scene["code"] = video_id
    if details:
        scene["details"] = details
    if image:
        scene["image"] = image
    if date:
        scene["date"] = date
    if duration:
        scene["duration"] = duration
    if details_panel.get("studio"):
        scene["studio"] = {"name": details_panel["studio"]}
    if details_panel.get("performers"):
        scene["performers"] = [
            {"name": name} for name in details_panel["performers"]]
    if details_panel.get("tags"):
        scene["tags"] = [
            {"name": name} for name in details_panel["tags"]]
    return scene


def parse_scene_list(markup: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    cards = re.findall(
        r'<article class="thumb">(.*?)</article>', markup or "",
        re.S | re.I)
    if not cards:
        cards = re.split(r'(?=<article class="thumb")', markup or "")[1:]
    for card in cards:
        href = ""
        match = re.search(
            r'href="(/[^"]*/video/\d+/[^"]+)"', card, re.I)
        if match:
            href = _html.unescape(match.group(1))
        if not href:
            continue
        title = ""
        match = re.search(
            r'<strong>(.*?)</strong>', card, re.S | re.I)
        if match:
            title = _strip_tags(match.group(1))
        if not title:
            match = re.search(
                r'<a\b[^>]*class="[^"]*thumb__title[^"]*"[^>]*>(.*?)</a>',
                card, re.S | re.I)
            if match:
                title = _strip_tags(match.group(1))
        if not title:
            match = re.search(r'<img\b[^>]*alt="([^"]+)"', card, re.I)
            if match:
                title = re.sub(
                    r"(?i)\s*-\s*free porn video.*$", "",
                    _clean_text(match.group(1)))
        if not title:
            continue
        image = ""
        for pattern in (
                r'<img\b[^>]*\bsrc="([^"]+)"',
                r'<img\b[^>]*\bdata-original="([^"]+)"'):
            match = re.search(pattern, card, re.I)
            if match and not match.group(1).startswith("data:"):
                image = _html.unescape(match.group(1))
                break
        if image:
            image = urllib.parse.urljoin(BASE, image)
        times = TIME_RE.findall(_strip_tags(card))
        duration = _parse_duration(times[-1]) if times else None
        scene: Dict[str, Any] = {
            "title": title,
            "urls": [urllib.parse.urljoin(BASE, href)],
        }
        match = VIDEO_PATH_RE.search(href)
        if match:
            scene["code"] = match.group("id")
        if image:
            scene["image"] = image
        if duration:
            scene["duration"] = duration
        scenes.append(scene)
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = (
        f"{BASE}{LANG}/search/{urllib.parse.quote(query, safe='')}/1/")
    return parse_scene_list(http_text(url), limit=limit)


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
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


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    url = urllib.parse.urljoin(BASE + LANG + "/", text)
    if not VIDEO_PATH_RE.search(url):
        raise ScraperError(f"Not a TPorn video URL: {value!r}")
    return parse_video(http_text(url), url)


def _enrich_scene(scene: Dict[str, Any]) -> Dict[str, Any]:
    """Replace a search card with the fully parsed video page.

    Search result cards only carry a title, URL, code, image and duration.
    Stash's ``sceneByFragment``/``sceneByQueryFragment`` path (used by the
    Scrape Orchestrator and filename lookups) consumes those cards directly,
    so without this the tags, performers, studio and details from the video
    page never reach Stash.
    """
    for candidate in scene.get("urls") or []:
        if VIDEO_PATH_RE.search(str(candidate)):
            try:
                return fetch_scene(candidate)
            except ScraperError:
                continue
    return scene


def _enrich_best(
        scenes: List[Dict[str, Any]], title: str) -> List[Dict[str, Any]]:
    best = pick_best(scenes, title)
    if best is None:
        return scenes
    return [_enrich_scene(scene) if scene is best else scene
            for scene in scenes]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return None
    best = pick_best(search_scenes(query, limit=limit), query)
    return _enrich_scene(best) if best else None


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def _model_url_from_slug(slug: str) -> str:
    return f"{BASE}{LANG}/pornstars/{slug}/popular-now/1/"


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    slug = ""
    match = MODEL_PATH_RE.search(url or "")
    if match:
        slug = match.group("slug")
    if not slug or slug == "1":
        raise ScraperError(f"Not a TPorn performer URL: {url!r}")
    name = " ".join(slug.replace("-", " ").split()).title()
    if not name:
        raise ScraperError("Performer has no name")
    details = _meta(markup, "description")
    image = _meta(markup, "og:image", "twitter:image")
    fragment: Dict[str, Any] = {
        "name": name,
        "url": _model_url_from_slug(slug),
    }
    if details:
        fragment["details"] = details
    if image:
        fragment["image"] = urllib.parse.urljoin(url, image)
    return fragment


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    match = MODEL_PATH_RE.search(text)
    if match:
        url = _model_url_from_slug(match.group("slug"))
    else:
        slug = _slugify(text)
        if not slug:
            raise ScraperError(f"Could not find a TPorn performer in {value!r}")
        url = _model_url_from_slug(slug)
    return parse_performer(http_text(url), url)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return []
    try:
        performer = fetch_performer(cleaned)
    except ScraperError:
        return []
    return [{
        "name": performer["name"],
        "url": performer["url"],
    }]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    results = search_performers(name)
    if not results:
        return None
    try:
        return fetch_performer(results[0]["url"])
    except ScraperError:
        return None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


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


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and MODEL_PATH_RE.search(url):
        return fetch_performer(url)
    name = str(payload.get("name") or "")
    if not name:
        return {}
    return performer_for_name(name) or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        name = str(payload.get("name") or "")
        return _enrich_best(search_scenes(name, limit=20), name)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""), limit=20)
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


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
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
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
        description="Scrape TPorn metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: TPORN_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment", "performerByURL", "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    model = sub.add_parser("model", help="Print a performer fragment")
    model.add_argument("target")
    model.set_defaults(func=_cmd_model)

    models = sub.add_parser("models", help="Check whether a performer exists")
    models.add_argument("name")
    models.add_argument("--limit", type=int, default=20)
    models.set_defaults(func=_cmd_models)

    batch = sub.add_parser("batch", help="Scrape many video URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603 - simple module-level option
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

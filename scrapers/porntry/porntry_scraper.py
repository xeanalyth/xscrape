#!/usr/bin/env python3
"""Scrape scene metadata from porntry.com.

PornTry is a KVS-style user-upload tube.  Video pages expose OpenGraph
metadata, a poster, model/category/site links and direct MP4 download links.
Search result cards expose title, thumbnail, duration and models.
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

BASE = "https://www.porntry.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PORNTRY_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 40

VIDEO_PATH_RE = re.compile(
    r"/videos/(?P<id>\d+)/(?P<hash>[0-9a-f]+)/?", re.I)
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
            "unset PORNTRY_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            f"Request failed for {url}: {exc.reason}. Set PORNTRY_PROXY, "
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


def _meta(markup: str, *names: str) -> str:
    for name in names:
        for attr in ("property", "name"):
            match = re.search(
                rf'<meta\b[^>]*{attr}=["\']{re.escape(name)}["\'][^>]*'
                r'content=["\']([^"\']*)["\']', markup or "", re.I | re.S)
            if match and match.group(1).strip():
                return _clean_text(match.group(1))
    return ""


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


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return " ".join(text.split()).strip()


def _section(markup: str, title: str) -> str:
    match = re.search(
        rf'<span class="video-links__title">\s*{re.escape(title)}:\s*</span>'
        r"(.*?)(?=<div class=\"video-links__row\"|</div>\s*</div>\s*<!--|$)",
        markup or "", re.S | re.I)
    return match.group(1) if match else ""


def _links(block: str, href_part: str) -> List[Dict[str, str]]:
    items = []
    for match in re.finditer(
            r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
            block or "", re.S | re.I):
        href = _html.unescape(match.group(1))
        if href_part not in href:
            continue
        name = _strip_tags(match.group(2))
        if not name:
            continue
        item = {"name": name}
        url = urllib.parse.urljoin(BASE, href)
        if url:
            item["url"] = url
        items.append(item)
    return items


def _tag_names(block: str, href_part: str) -> List[str]:
    names = []
    for item in _links(block, href_part):
        name = item["name"]
        if name.casefold() not in {value.casefold() for value in names}:
            names.append(name)
    return names


def parse_video(markup: str, url: str) -> Dict[str, Any]:
    canonical = _canonical(markup, url)
    match = VIDEO_PATH_RE.search(canonical or url)
    video_id = match.group("id") if match else ""

    title = _meta(markup, "og:title", "twitter:title")
    if not title:
        title = _strip_tags(
            re.search(r'<h1\b[^>]*class="[^"]*headline__title[^"]*"[^>]*>'
                      r"(.*?)</h1>", markup, re.S | re.I).group(1)
            if re.search(r'<h1\b[^>]*class="[^"]*headline__title[^"]*"',
                         markup, re.I) else "")
    if not title:
        doc = re.search(r"<title\b[^>]*>(.*?)</title>", markup, re.S | re.I)
        title = _strip_tags(doc.group(1)) if doc else ""
    title = re.sub(r"(?i)\s*-\s*PornTry\.com\s*$", "", title).strip()
    if not title:
        raise ScraperError(f"Could not find a title for {url}")

    image = _meta(markup, "og:image", "twitter:image")
    poster = re.search(r"\bposter=['\"]([^'\"]+)['\"]", markup, re.I)
    if poster:
        image = _html.unescape(poster.group(1))
    if image:
        image = urllib.parse.urljoin(BASE, image)

    site_block = _section(markup, "Site")
    studio = None
    site_links = _links(site_block, "/sites/")
    if site_links:
        studio = {"name": site_links[0]["name"]}
        if site_links[0].get("url"):
            studio["url"] = site_links[0]["url"]

    performers = [
        ({"name": item["name"], "url": item["url"]}
         if item.get("url") else {"name": item["name"]})
        for item in _links(_section(markup, "Pornstars"), "/models/")
    ]
    tags = [
        {"name": name}
        for name in _tag_names(_section(markup, "Categories"), "/categories/")
    ]

    # The video page has no target-specific duration; related-video cards do,
    # so do not scrape the first card duration here.

    scene: Dict[str, Any] = {
        "title": title,
        "urls": [canonical],
    }
    if video_id:
        scene["code"] = video_id
    if image:
        scene["image"] = image
    if studio:
        scene["studio"] = studio
    if performers:
        scene["performers"] = performers
    if tags:
        scene["tags"] = tags
    return scene


def parse_scene_list(markup: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div class="thumb item\s*">)', markup or "")
    for chunk in chunks:
        if 'class="thumb item' not in chunk:
            continue
        href_match = re.search(
            r'href="(https?://[^"]+/videos/\d+/[0-9a-f]+/)"', chunk, re.I)
        if not href_match:
            continue
        href = _html.unescape(href_match.group(1))
        match = VIDEO_PATH_RE.search(href)
        video_id = match.group("id") if match else ""
        title = _strip_tags(
            re.search(r'<div class="thumb__title">\s*<span>(.*?)</span>',
                      chunk, re.S | re.I).group(1)
            if re.search(r'<div class="thumb__title">', chunk, re.I) else "")
        if not title:
            alt = re.search(r'<img\b[^>]*alt="([^"]*)"', chunk, re.I)
            title = _clean_text(alt.group(1)) if alt else ""
        if not title:
            continue
        image = ""
        img = re.search(r'<img\b[^>]*src="([^"]+)"', chunk, re.I)
        if img:
            image = urllib.parse.urljoin(BASE, _html.unescape(img.group(1)))
        duration = None
        dur = re.search(
            r'<span class="thumb__duration">\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*</span>',
            chunk, re.I)
        if dur:
            duration = _parse_duration(dur.group(1))
        performers = [
            ({"name": item["name"], "url": item["url"]}
             if item.get("url") else {"name": item["name"]})
            for item in _links(chunk, "/models/")
        ]
        scene: Dict[str, Any] = {"title": title, "urls": [href]}
        if video_id:
            scene["code"] = video_id
        if image:
            scene["image"] = image
        if duration:
            scene["duration"] = duration
        if performers:
            scene["performers"] = performers
        scenes.append(scene)
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/search/{urllib.parse.quote(query, safe='')}/1/"
    return parse_scene_list(http_text(url), limit=limit)


def pick_best(items: Iterable[Dict[str, Any]],
              title: str) -> Optional[Dict[str, Any]]:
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


MODEL_PATH_RE = re.compile(r"/models/([^/?#]+)", re.I)


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if MODEL_PATH_RE.search(urllib.parse.urlsplit(text).path or text):
        url = text if text.startswith("http") else urllib.parse.urljoin(BASE, text)
    else:
        slug = text.rstrip("/").rsplit("/", 1)[-1]
        if not slug:
            raise ScraperError(f"Not a PornTry model URL: {value!r}")
        url = f"{BASE}/models/{slug}/"
    markup = http_text(url)
    canonical = _canonical(markup, url)
    name = ""
    match = re.search(
        r'<h1\b[^>]*class="[^"]*model-profile__title[^"]*"[^>]*>(.*?)</h1>',
        markup, re.S | re.I)
    if match:
        name = _strip_tags(match.group(1))
    if not name:
        name = _meta(markup, "og:title", "twitter:title")
    name = re.sub(r"(?i)\s*-\s*PornTry\.com\s*$", "", name).strip()
    if not name:
        raise ScraperError(f"Could not find a model name for {url}")

    image = ""
    match = re.search(
        r'<div\b[^>]*class="[^"]*model-profile__photo[^"]*"[^>]*>.*?'
        r'<img\b[^>]*src=["\']([^"\']+)["\']', markup, re.S | re.I)
    if match:
        image = urllib.parse.urljoin(BASE, _html.unescape(match.group(1)))

    performer = {"name": name, "urls": [canonical]}
    if image:
        performer["image"] = image
    return performer


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen = set()
    for scene in search_scenes(name, limit=max(limit * 2, 20)):
        for performer in scene.get("performers") or []:
            key = performer.get("name", "").casefold()
            if key and key not in seen:
                seen.add(key)
                results.append(performer)
                if len(results) >= limit:
                    return results
    return results


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    url = urllib.parse.urljoin(BASE, text)
    if not VIDEO_PATH_RE.search(url):
        raise ScraperError(f"Not a PornTry video URL: {value!r}")
    return parse_video(http_text(url), url)


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return None
    return pick_best(search_scenes(query, limit=limit), query)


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
        return search_scenes(str(payload.get("name") or ""), limit=20)
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""))
    if action == "performerByFragment":
        url = str(payload.get("url") or "").strip()
        if url and MODEL_PATH_RE.search(url):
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
        description="Scrape PornTry metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: PORNTRY_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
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

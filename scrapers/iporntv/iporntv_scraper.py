#!/usr/bin/env python3
"""Scrape scene and performer metadata from iporntv.net.

The watch page is server-rendered and publishes a schema.org ``VideoObject``
JSON-LD block with title, description, thumbnail, date, duration, actors and
keywords. A ``data-setup`` favourite button also carries the model list with
profile URLs. Search results live at ``/s/<query>/`` and performer pages at
``/pornstar/<slug>/``.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Proxy support: ``IPORNTV_PROXY`` (or ``--proxy``), then the standard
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

BASE = "https://iporntv.net"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "IPORNTV_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(r"/video/(?P<id>\d+)(?:/[^/?#]+)?", re.I)
PERFORMER_PATH_RE = re.compile(r"/pornstar/(?P<slug>[^/?#]+)/?", re.I)
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")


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
    cmd = [
        "curl", "-sSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise ScraperError(
            f"Request failed for {url}: {detail or proc.returncode}")
    stdout = proc.stdout.decode("utf-8", "replace")
    body, _, status_text = stdout.rpartition("\n__HTTP_STATUS__")
    status = int(status_text or 0)
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
    })
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            return response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set IPORNTV_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit:
        host = urllib.parse.urlsplit(url).hostname
        if host and urllib.request.proxy_bypass(host):
            proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
    return _urllib_text(url, proxy)


def _clean_text(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", _html.unescape(text)).strip()


def _match(pattern: str, text: str,
           flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    if not match:
        return None
    return match.group(1) if match.groups() else match.group(0)


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _canonical(markup: str, fallback: str) -> str:
    tag = _match(r"<link\b[^>]*\brel=[\"']?canonical[\"']?[^>]*>", markup)
    href = _attr(tag or "", "href")
    return urllib.parse.urljoin(fallback, href) if href else fallback


def _json_ld(markup: str, wanted: str) -> Dict[str, Any]:
    for raw in re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>'
            r"(.*?)</script>", markup or "", re.S | re.I):
        try:
            data = json.loads(raw.strip(), strict=False)
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == wanted:
                return item
    return {}


def _data_setup(markup: str) -> Dict[str, Any]:
    match = re.search(
        r"data-setup\s*=\s*(['\"])(?P<json>\{.*?\})\1",
        markup or "", re.S | re.I)
    if not match:
        return {}
    try:
        value = json.loads(_html.unescape(match.group("json")), strict=False)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _date(value: Any) -> Optional[str]:
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _duration(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text) or None
    match = re.fullmatch(
        r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
        text, re.I)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    total = (int(days or 0) * 86400 + int(hours or 0) * 3600
             + int(minutes or 0) * 60 + float(seconds or 0))
    return int(total) or None


def _keywords(value: Any) -> List[str]:
    if isinstance(value, list):
        items = value
    else:
        items = str(value or "").split(",")
    result = []
    seen = set()
    for item in items:
        text = _clean_text(item)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _models(data_setup: Dict[str, Any]) -> List[Dict[str, str]]:
    models = []
    for item in data_setup.get("models") or []:
        if not isinstance(item, dict):
            continue
        name = _clean_text(item.get("title"))
        if not name:
            continue
        model = {"name": name}
        url = str(item.get("url") or "").strip()
        if url:
            model["url"] = urllib.parse.urljoin(BASE, url)
        image = str(item.get("img") or "").strip()
        if image and re.search(r"\.(?:jpe?g|png|webp)(?:$|\?)", image, re.I):
            model["image"] = urllib.parse.urljoin(BASE, image)
        models.append(model)
    return models


def _performers(video: Dict[str, Any],
                data_setup: Dict[str, Any]) -> List[Dict[str, str]]:
    models = {item["name"].casefold(): item for item in _models(data_setup)}
    performers = []
    seen = set()
    for actor in video.get("actor") or []:
        if isinstance(actor, dict):
            name = _clean_text(actor.get("name"))
        else:
            name = _clean_text(actor)
        if not name or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        performer = {"name": name}
        model = models.get(name.casefold())
        if model:
            if model.get("url"):
                performer["url"] = model["url"]
                performer["urls"] = [model["url"]]
            if model.get("image"):
                performer["image"] = model["image"]
        performers.append(performer)
    return performers


def parse_scene(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    video = _json_ld(markup, "VideoObject")
    data_setup = _data_setup(markup)
    canonical = _canonical(markup, url or "")

    code = None
    for candidate in (canonical, url, data_setup.get("video_id")):
        match = VIDEO_PATH_RE.search(str(candidate or ""))
        if match:
            code = match.group("id")
            break
    if not code:
        raise ScraperError("Page has no video id")

    title = (_clean_text(video.get("name"))
             or _clean_text(data_setup.get("title"))
             or _clean_text(_match(r"<h1[^>]*>(.*?)</h1>", markup))
             or _clean_text(_match(r"<title>(.*?)</title>", markup)))
    title = re.sub(r"\s*[▶►]\s*iPornTV\s*$", "", title, flags=re.I)
    title = re.sub(r"\s+-\s+iPornTV\s*$", "", title, flags=re.I)
    if not title:
        raise ScraperError("Page has no title")

    thumbnails = video.get("thumbnailUrl") or data_setup.get("screenshot")
    if isinstance(thumbnails, list):
        thumbnails = thumbnails[0] if thumbnails else None
    image = urllib.parse.urljoin(canonical or BASE, str(thumbnails or ""))
    if image and not re.search(r"\.(?:jpe?g|png|webp)(?:$|\?)", image, re.I):
        image = None

    fragment: Dict[str, Any] = {
        "title": title,
        "code": code,
        "urls": [canonical or url],
        "date": _date(video.get("uploadDate")
                      or data_setup.get("post_date")),
        "duration": (_duration(video.get("duration"))
                     or _duration(data_setup.get("duration"))),
        "details": _clean_text(video.get("description")),
        "image": image,
        "tags": [{"name": name}
                 for name in _keywords(video.get("keywords"))],
        "performers": _performers(video, data_setup),
        "studio": {"name": "iPornTV"},
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if not VIDEO_PATH_RE.search(text):
        raise ScraperError(f"Not an iPornTV scene URL: {value!r}")
    return parse_scene(http_text(text), text)


def parse_search(markup: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen = set()
    for block in re.findall(
            r'<div class="th item\b.*?(?=<div class="th item\b|</div>\s*</div>\s*</div>)',
            markup or "", re.S | re.I):
        href = _match(
            r"<a\b[^>]*href=[\"'](https://iporntv\.net/video/[^\"']+)[\"']",
            block)
        image_tag = _match(r"<img\b[^>]*class=[\"'][^\"']*thumb[^\"']*[\"'][^>]*>",
                           block)
        alt = _attr(image_tag or "", "alt")
        image = _attr(image_tag or "", "src")
        if not href or not alt:
            continue
        url = urllib.parse.urljoin(BASE, _html.unescape(href))
        if url in seen:
            continue
        seen.add(url)
        results.append({
            "title": _clean_text(alt),
            "urls": [url],
            "image": urllib.parse.urljoin(BASE, _html.unescape(image))
            if image else None,
        })
        if limit and len(results) >= limit:
            break
    return results


def search_scenes(query: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    query = _clean_text(query)
    if not query:
        return []
    url = f"{BASE}/s/{urllib.parse.quote(query, safe='')}/"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        # A query with no results redirects to a 404 page; that is a miss.
        if exc.status in (404, 410):
            return []
        raise
    return parse_search(markup, limit)


def _term_key(value: str) -> str:
    return " ".join(TITLE_NOISE_RE.sub(" ", str(value or "").casefold()).split())


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    wanted = _term_key(title)
    if not wanted:
        return None
    for result in search_scenes(title, limit=20):
        candidate = _term_key(result.get("title", ""))
        if candidate == wanted or wanted in candidate or candidate in wanted:
            return fetch_scene(result["urls"][0])
    return None


def parse_performer(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    name = _clean_text(_match(r"<h1[^>]*>(.*?)</h1>", markup))
    name = re.sub(r"\s+Porn Videos\s*$", "", name, flags=re.I)
    if not name:
        name = _clean_text(_match(r"<title>(.*?)</title>", markup))
        name = re.sub(r"\s+Porn Videos.*$", "", name, flags=re.I)
    if not name:
        raise ScraperError("Page is not an iPornTV performer page")
    return {"name": name, "urls": [url] if url else []}


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text or not PERFORMER_PATH_RE.search(text):
        raise ScraperError(f"Not an iPornTV performer URL: {value!r}")
    return parse_performer(http_text(text), text)


def performer_for_name(name: str) -> Dict[str, Any]:
    name = _clean_text(name)
    if not name:
        return {}
    slug = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")
    if not slug:
        return {}
    url = f"{BASE}/pornstar/{slug}/"
    try:
        performer = parse_performer(http_text(url), url)
    except ScraperError:
        return {}
    if performer["name"].casefold() != name.casefold():
        return {}
    return performer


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


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        name = _clean_text(
            payload.get("name") or payload.get("title") or "")
        return search_scenes(name, limit=20)
    if action in {"sceneByFragment", "sceneByQueryFragment"}:
        url = payload.get("url")
        if url and VIDEO_PATH_RE.search(str(url)):
            return fetch_scene(url)
        title = payload.get("title") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = os.path.basename(str(files[0].get("path") or ""))
        return scene_for_title(str(title)) or {}
    if action in {"performerByURL", "performerByFragment"}:
        url = payload.get("url")
        if url and PERFORMER_PATH_RE.search(str(url)):
            return fetch_performer(url)
        return performer_for_name(
            str(payload.get("name") or payload.get("title") or ""))
    if action == "performerByName":
        performer = performer_for_name(
            str(payload.get("name") or payload.get("title") or ""))
        return [performer] if performer else []
    raise ScraperError(f"Unsupported Stash action: {action}")


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    print(json.dumps(search_scenes(args.query, limit=args.limit),
                     indent=2, ensure_ascii=False))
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
        description="Scrape iPornTV scene/performer metadata.")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: IPORNTV_PROXY, HTTPS_PROXY, "
              "HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL", "performerByName",
                 "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment by URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    performer = sub.add_parser(
        "performer", help="Print a performer fragment by URL")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    search = sub.add_parser("search", help="Print scene search results")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    batch = sub.add_parser("batch", help="Scrape scene URLs into JSONL")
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
            search_action = args.stash.endswith("ByName")
            try:
                payload = json.load(sys.stdin)
                if not isinstance(payload, dict):
                    raise ScraperError("Stash input must be a JSON object")
                result = stash_action(args.stash, payload)
            except Exception as exc:  # always emit JSON so Stash does not see EOF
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


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Scrape scene metadata from 2beeg.me.

2beeg is a server-rendered PHP tube site.  Scene pages live at
``/video/<id>/<slug>.html`` and carry Open Graph metadata plus a direct MP4
``<source>``.  Tag/search listing pages live at ``/tube/<tag>.html`` and
related scene cards use ``<div class="preview">``.

Two ways to use this module:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``), which reads one
  JSON fragment from stdin and writes one JSON fragment (or array of fragments)
  to stdout.

Proxy support follows the environment Stash runs in: ``TWOBEEG_PROXY`` (or
``--proxy``) overrides, then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or lower case).
``NO_PROXY`` is honoured for environment proxies.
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://2beeg.me"
# The host rejects the full Chrome UA string with HTTP 403 from this client;
# a minimal Mozilla token passes the request without changing the page.
USER_AGENT = "Mozilla/5.0"
PROXY_ENV_VARS = (
    "TWOBEEG_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 40

SCENE_PATH_RE = re.compile(
    r"^/video/(?P<id>\d+)/(?P<slug>[^/?#]+)\.html/?$", re.I)
TAG_PATH_RE = re.compile(r"^/tube/(?P<slug>[^/?#]+)\.html/?$", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?2\s*beeg"
    r"(?:\s*[.\-]?\s*(?:me|mobi|com))?\b\s*[\)\]\}]*\s*",
    re.I,
)
GENERIC_DESCRIPTION_RE = re.compile(
    r"(?i)^(?:look\s+hard\s+porn\s+videos\b|top\s+action\s+in\s+the\s+latest\b)")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _curl_text(url: str, proxy: Optional[str]) -> str:
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-w", "\n__HTTP_STATUS__%{http_code}",
    ]
    if proxy:
        cmd.extend(["--proxy", proxy])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset TWOBEEG_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")

    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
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
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set TWOBEEG_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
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
                "proxy variables")
        return _urllib_text(url, proxy)
    try:
        return _urllib_text(url, None)
    except ScraperError as exc:
        # Cloudflare on this host rejects the urllib TLS/HTTP signature; the
        # curl client with browser headers gets the same page through.
        if exc.status in (403, 429, 503) and shutil.which("curl"):
            return _curl_text(url, None)
        raise


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _clean_details(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line).strip() or None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _meta(markup: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", markup or "", re.I):
        key = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if key == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


def _absolute_url(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = _html.unescape(str(value or "")).strip()
    if not text or text.startswith("data:"):
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _canonical_url(markup: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", markup or "", re.I):
        rel = (_attr(tag, "rel") or "").casefold()
        if "canonical" in rel.split():
            href = _attr(tag, "href")
            if href:
                return _absolute_url(href, fallback) or fallback
    return _absolute_url(_meta(markup, "og:url") or "", fallback) or fallback


def _parse_duration(value: Any) -> Optional[int]:
    if isinstance(value, (int, float)):
        return int(value) or None
    text = _clean_text(value)
    if not text:
        return None
    if re.fullmatch(r"\d+", text):
        return int(text) or None
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    units = {
        "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
        "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
        "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    }
    parts = re.findall(
        r"(\d+(?:\.\d+)?)\s*"
        r"(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
        text, re.I)
    if parts:
        total = sum(float(amount) * units[unit.lower()] for amount, unit in parts)
        return int(total) or None
    return None


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        year, month, day = (int(part) for part in match.groups())
        try:
            return _dt.date(year, month, day).isoformat()
        except ValueError:
            pass
    return None


def _parse_relative_date(
        value: Any, today: Optional[_dt.date] = None) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    lowered = text.casefold()
    if lowered in {"today", "just now"}:
        return today.isoformat()
    if lowered == "yesterday":
        return (today - _dt.timedelta(days=1)).isoformat()
    match = re.search(
        r"\b(\d+|an?|one)\s+"
        r"(second|minute|hour|day|week|month|year)s?\s+ago\b",
        lowered)
    if not match:
        return None
    amount_text, unit = match.groups()
    amount = 1 if amount_text in {"a", "an", "one"} else int(amount_text)
    moments = {
        "second": _dt.timedelta(seconds=amount),
        "minute": _dt.timedelta(minutes=amount),
        "hour": _dt.timedelta(hours=amount),
        "day": _dt.timedelta(days=amount),
        "week": _dt.timedelta(weeks=amount),
        "month": _dt.timedelta(days=30 * amount),
        "year": _dt.timedelta(days=365 * amount),
    }
    return (today - moments[unit]).isoformat()


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items()
            if value not in (None, "", [], {})}


def clean_title(value: Any) -> str:
    text = EXTENSION_RE.sub("", str(value or "").strip())
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"(?i)(?:^|\s)\d{3,4}p\b", " ", text)
    text = re.sub(r"(?i)\s+hot\s+video\s*$", "", text)
    return " ".join(text.split()).strip(" -|:")


def _normalize_title(value: Any) -> str:
    cleaned = str(value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def _slugify(value: Any) -> str:
    text = _clean_text(value).casefold()
    text = re.sub(r"['\u2019]", "", text)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def _is_host(value: Any) -> bool:
    host = (urllib.parse.urlsplit(str(value or "")).hostname or "").casefold()
    return host in {"2beeg.me", "2beeg.mobi", "www.2beeg.me", "www.2beeg.mobi"}


def scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if "://" not in text and not text.startswith("/"):
        text = "https://" + text
    absolute = _absolute_url(text, BASE + "/") or text
    if not _is_host(absolute):
        raise ScraperError(f"Not a 2beeg URL: {value!r}")
    path = urllib.parse.urlsplit(absolute).path or ""
    match = SCENE_PATH_RE.match(path)
    if not match:
        raise ScraperError(f"Not a 2beeg scene URL: {value!r}")
    return f"{BASE}/video/{match.group('id')}/{match.group('slug')}.html"


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------


def _scene_info_block(markup: str) -> str:
    match = re.search(
        r'<div class="info">.*?</div>\s*(?:<span>|<h2>)',
        markup or "", re.S | re.I)
    return match.group(0) if match else ""


def _scene_tags(markup: str) -> List[Dict[str, str]]:
    block = _scene_info_block(markup)
    names: List[str] = []
    for match in re.finditer(
            r'<a\b[^>]*href="[^"]*/tube/[^"]*"[^>]*>(.*?)</a>',
            block, re.S | re.I):
        name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(1)))
        if name:
            names.append(name)
    return _normalise_tag_list(names)


def parse_scene(markup: str, url: str,
                today: Optional[_dt.date] = None) -> Dict[str, Any]:
    """Convert a 2beeg scene page into a Stash scene fragment."""
    canonical = _canonical_url(markup, url)
    title = ""
    h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", markup or "", re.S | re.I)
    if h1:
        title = _clean_text(re.sub(r"<[^>]+>", " ", h1.group(1)))
    if not title:
        title = clean_title(_meta(markup, "og:title"))
    if not title:
        title = clean_title(
            (re.search(r"<title>(.*?)</title>", markup or "",
                       re.S | re.I) or [None, ""])[1])
    if not title:
        raise ScraperError("Scene has no title")

    image = (
        _absolute_url(_meta(markup, "og:image"), canonical)
        or _absolute_url(_meta(markup, "image_src"), canonical)
        or _absolute_url(_meta(markup, "thumbnailUrl"), canonical)
    )
    duration = _parse_duration(_meta(markup, "video:duration"))
    if not duration:
        block = _scene_info_block(markup)
        clock = re.search(
            r'fa-clock-o"[^>]*>\s*</i>\s*([^<]+)', block or "", re.I)
        if clock:
            duration = _parse_duration(clock.group(1))

    date = None
    block = _scene_info_block(markup)
    upload = re.search(
        r'fa-cloud-upload"[^>]*>\s*</i>\s*([^<]+)', block or "", re.I)
    if upload:
        date = _parse_date(upload.group(1)) or _parse_relative_date(
            upload.group(1), today)
    if not date:
        date = _parse_date(_meta(markup, "video:release_date"))

    details = _clean_details(_meta(markup, "description"))
    if details and GENERIC_DESCRIPTION_RE.match(details):
        details = None

    path_match = SCENE_PATH_RE.match(
        urllib.parse.urlsplit(canonical).path or "")
    fragment = {
        "title": title,
        "url": canonical,
        "date": date,
        "image": image,
        "duration": duration,
        "details": details,
        "tags": _scene_tags(markup),
    }
    if path_match:
        fragment["code"] = path_match.group("id")
    return _without_empty(fragment)


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    return parse_scene(http_text(url), url)


def parse_scene_list(markup: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Parse scene cards from a 2beeg listing or tag page."""
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for match in re.finditer(
            r'<div class="preview">(.*?)(?=<div class="preview">|<h2>|</body>)',
            markup or "", re.S | re.I):
        chunk = match.group(1)
        link = re.search(
            r'<a\b[^>]*href="(/video/\d+/[^"#?]+\.html)"[^>]*>',
            chunk, re.I)
        if not link:
            continue
        href = _absolute_url(link.group(1), BASE + "/")
        if not href or href in seen:
            continue
        title = _clean_text(re.search(
            r'<div class="name">(.*?)</div>', chunk, re.S | re.I)
            .group(1) if re.search(
                r'<div class="name">(.*?)</div>', chunk, re.S | re.I) else "")
        if not title:
            img = re.search(r"<img\b[^>]*>", chunk, re.I)
            if img:
                title = _clean_text(_attr(img.group(0), "alt"))
        if not title:
            continue
        image = None
        img = re.search(r"<img\b[^>]*>", chunk, re.I)
        if img:
            image = _absolute_url(
                _attr(img.group(0), "src") or _attr(img.group(0), "data-src"),
                BASE + "/")
        duration = _parse_duration(re.search(
            r'fa-clock-o"[^>]*>\s*</i>\s*([^<]+)', chunk, re.I)
            .group(1) if re.search(
                r'fa-clock-o"[^>]*>\s*</i>\s*([^<]+)', chunk, re.I) else None)
        seen.add(href)
        scenes.append(_without_empty({
            "title": title,
            "url": href,
            "image": image,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def search_scenes(title: str, limit: Optional[int] = 20) -> List[Dict[str, Any]]:
    """Search the site's tag catalogue (the only search it exposes)."""
    cleaned = clean_title(title)
    if not cleaned:
        return []
    slug = _slugify(cleaned)
    if not slug:
        return []
    url = f"{BASE}/tube/{urllib.parse.quote(slug, safe='')}.html"
    try:
        markup = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    return parse_scene_list(markup, limit=limit)


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(
        list(scenes), title, normalise=_normalize_title, keys=("title",))


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
    if not best:
        return None
    url = best.get("url")
    if url:
        try:
            return fetch_scene(url)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url:
        try:
            parsed_url = _absolute_url(str(url), BASE + "/") or ""
            if _is_host(parsed_url) and SCENE_PATH_RE.match(
                    urllib.parse.urlsplit(parsed_url).path or ""):
                return fetch_scene(parsed_url)
        except ScraperError:
            pass
    title = payload.get("title") or ""
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    fragment = scene_for_title(str(title))
    return fragment or {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        name = clean_title(name) or name
        return search_scenes(name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    results = search_scenes(clean_title(args.title) or args.title,
                            limit=args.limit)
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
    print(f"scraped {ok}, skipped {failed}", file=sys.stderr)
    return 0 if ok or not failed else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape 2beeg scene metadata.")
    parser.add_argument(
        "--proxy",
        help="Proxy URL (default: TWOBEEG_PROXY, HTTPS_PROXY, HTTP_PROXY "
             "or ALL_PROXY)")
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by tag/query")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    batch = sub.add_parser("batch", help="Scrape scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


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


def _index_entries(index_url, _timeout, limit, kind):
    if kind not in {"scene", "auto", "all"}:
        return []
    entries = parse_scene_list(http_text(index_url), limit=limit)
    return [{"url": item["url"], "title": item["title"]} for item in entries]


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(
        argv, __file__, entries_provider=_index_entries)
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
            except Exception as exc:  # keep Stash batches alive on scraper failures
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
    sys.exit(main())

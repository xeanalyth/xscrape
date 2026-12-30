#!/usr/bin/env python3
"""Scrape scene metadata from the Noodlemagazine mirror network.

The network serves one catalogue on several independent domains:
noodlemagazine.com (including ``adult.``), mat6tube.com, ukdevilz.com,
tyler-brown.com (including ``18.`` and the historical waterdamagesandiego.org
redirect), exporntoons.net (including ``hot.``) and
actionviewphotography.com.  Watch pages use ``/watch/<owner>_<id>`` and have
two front-end layouts: the classic server-rendered template and the newer
actionviewphotography.com React/Next.js template.  Both publish OpenGraph and
Yandex video metadata (title, thumbnail, upload date, duration, tags).

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

The network has no performer or studio pages; search and tag listings share
the ``/video/<term>`` route and render cards with a title, thumbnail and
duration.

Proxy support follows the environment Stash runs in: ``NOODLEMAGAZINE_PROXY``
(legacy ``UKDEVILZ_PROXY`` also accepted) or ``--proxy`` overrides, then the
standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or
lower case).  SOCKS proxies are supported through ``curl``.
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
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://noodlemagazine.com"
SCENE_HOSTS = {
    "noodlemagazine.com",
    "www.noodlemagazine.com",
    "adult.noodlemagazine.com",
    "mat6tube.com",
    "www.mat6tube.com",
    "ukdevilz.com",
    "www.ukdevilz.com",
    "tyler-brown.com",
    "www.tyler-brown.com",
    "18.tyler-brown.com",
    "exporntoons.net",
    "www.exporntoons.net",
    "hot.exporntoons.net",
    "actionviewphotography.com",
    "www.actionviewphotography.com",
    "waterdamagesandiego.org",
    "www.waterdamagesandiego.org",
}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "NOODLEMAGAZINE_PROXY",
    "UKDEVILZ_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(r"/watch/(?P<id>-?\d+_\d+)(?:/|$)")
WATCH_HREF_RE = re.compile(
    r"(?:https?://[^/\s\"']+)?/watch/-?\d+_\d+")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\[\(\{]*\s*(?:www\s*[.\-]?\s*)?(?:"
    r"noodle\s*magazine|mat\s*6\s*tube|uk\s*devilz|tyler[\s\-]*brown"
    r"|brown\s*porn|ex\s*porn\s*toons|action\s*view\s*photography"
    r")(?:\s*[.\-]?\s*(?:com|net|org))?\s*[\]\)\}]*\s*")
SITE_TITLE_SUFFIX_RE = re.compile(
    r"(?i)\s*-\s*(?:best\s+xxx\s+tube|exporn\s*toons"
    r"|the\s+porn\s+video\s+collection)\s*$")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP helpers (proxy aware)
# ---------------------------------------------------------------------------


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
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "NOODLEMAGAZINE_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int((status_text or "").strip())
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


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
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set NOODLEMAGAZINE_PROXY, "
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
    """GET *url* and return text, using the configured proxy when present."""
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
                "proxy environment variables")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _meta(html_text: str, prop: str) -> Optional[str]:
    for tag in re.findall(r"<meta\b[^>]*>", html_text or "", re.I | re.S):
        key = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if key == prop.casefold():
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    return fallback


def _strip_tags(value: str) -> str:
    return _clean_text(re.sub(r"<[^>]+>", " ", value or ""))


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def clean_title(value: str) -> str:
    """Strip downloader noise and site branding from a title."""
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"(?i)\s+watch online\s*$", "", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-\u2013\u2014|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _parse_duration(value: Any) -> Optional[int]:
    if isinstance(value, (int, float)):
        seconds = int(value)
        return seconds if seconds > 0 else None
    text = _clean_text(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        seconds = int(float(text))
        return seconds if seconds > 0 else None
    parts = text.split(":")
    if not all(part.strip().isdigit() for part in parts):
        return None
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return total if total > 0 else None


def _date(value: Any) -> Optional[str]:
    match = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", str(value or ""))
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    if not (1970 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= 31):
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def _tag_label(tag_html: str, inner: str) -> str:
    opening = _match(tag_html, r"(<a\b[^>]*>)") or ""
    translations: Dict[str, Any] = {}
    raw = _attr(opening, "data-tag-translations")
    if raw:
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                translations = loaded
        except (TypeError, ValueError):
            translations = {}
    candidates = [
        translations.get("en") if isinstance(translations.get("en"), str) else None,
        _attr(opening, "data-tag-base"),
        _strip_tags(inner),
    ]
    for candidate in candidates:
        name = _clean_text(candidate)
        if name:
            return name
    return ""


def _tag_names(html_text: str) -> List[str]:
    names: List[str] = []
    for match in re.finditer(
            r'<a\b[^>]*class="[^"]*\bvtag\b[^"]*"[^>]*>(.*?)</a>',
            html_text or "", re.S | re.I):
        opening = _match(match.group(0), r"(<a\b[^>]*>)") or ""
        label = _tag_label(opening, match.group(1))
        if label:
            names.append(label)
    if not names:
        # ActionView has a page-wide tag rail of unrelated suggestions before
        # the watch body; only read chips inside the video's own tag nav.
        for nav in re.finditer(
                r'<nav\b[^>]*class="[^"]*\bnm-watch-tags\b[^"]*"[^>]*>'
                r'(.*?)</nav>',
                html_text or "", re.S | re.I):
            for match in re.finditer(
                    r'<a\b[^>]*class="[^"]*\bnm-tag-rail__chip\b[^"]*"'
                    r'[^>]*>(.*?)</a>',
                    nav.group(1), re.S | re.I):
                opening = _match(match.group(0), r"(<a\b[^>]*>)") or ""
                label = _tag_label(opening, match.group(1))
                if label:
                    names.append(label)
    if not names:
        keywords = _meta(html_text, "video:tag")
        if keywords:
            names = [part.strip() for part in keywords.split(",") if part.strip()]
    return names


def _page_title(html_text: str) -> Optional[str]:
    match = re.search(
        r'<h1\b[^>]*>.*?<span\b[^>]*data-video-title-base\b[^>]*>(.*?)</span>',
        html_text or "", re.S | re.I)
    if match:
        title = _strip_tags(match.group(1))
        if title:
            return title
    match = re.search(
        r'<h1\b[^>]*class="[^"]*\bnm-watch-title\b[^"]*"[^>]*>(.*?)</h1>',
        html_text or "", re.S | re.I)
    if match:
        title = _strip_tags(match.group(1))
        if title:
            return title
    title = _clean_text(_meta(html_text, "og:title"))
    if title:
        return SITE_TITLE_SUFFIX_RE.sub("", title).strip()
    title = _strip_tags(_match(
        html_text or "", r"<h1\b[^>]*>(.*?)</h1>") or "")
    if title:
        return title
    raw_title = _strip_tags(_match(
        html_text or "", r"<title\b[^>]*>(.*?)</title>") or "")
    raw_title = SITE_TITLE_SUFFIX_RE.sub("", raw_title).strip()
    return re.sub(r"(?i)\s+watch online\s*$", "", raw_title).strip() or None


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def is_scene_url(url: str) -> bool:
    parts = urllib.parse.urlsplit(str(url or ""))
    host = (parts.hostname or "").casefold()
    if host not in SCENE_HOSTS:
        return False
    return bool(SCENE_PATH_RE.search(parts.path))


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    """Convert a network watch page into a Stash scene fragment."""
    canonical = _canonical(html_text, url)
    title = _page_title(html_text)
    if not title:
        raise ScraperError("Scene page has no title")

    image = _meta(html_text, "og:image")
    if image:
        image = urllib.parse.urljoin(canonical, image)

    fragment = {
        "title": title,
        "url": canonical,
        "date": _date(
            _meta(html_text, "ya:ovs:upload_date")
            or _match(html_text, r'"uploadDate"\s*:\s*"([^"]+)"')),
        "image": image,
        "duration": _parse_duration(
            _meta(html_text, "video:duration")
            or _match(html_text, r'"duration"\s*:\s*"([^"]+)"')),
        "tags": _normalise_tag_list(_tag_names(html_text)),
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(html_text: str, url: str = BASE,
                     limit: int = 20) -> List[Dict[str, Any]]:
    """Parse scene cards from a search or tag listing page.

    Classic mirror domains use ``a.item_link`` cards; the
    actionviewphotography.com React layout uses ``a.nm-video-card`` cards.
    """
    scenes: List[Dict[str, Any]] = []
    seen = set()
    card_re = re.compile(
        r'<a\b([^>]*\bclass="[^"]*\b(?:item_link|nm-video-card)\b[^"]*"[^>]*)'
        r'>(.*?)</a>',
        re.S | re.I)
    for match in card_re.finditer(html_text or ""):
        opening = "<a " + match.group(1) + ">"
        inner = match.group(2)
        href = _attr(opening, "href")
        if not href or not WATCH_HREF_RE.search(href):
            continue
        card_url = urllib.parse.urljoin(url, href)
        if card_url in seen:
            continue
        classes = _attr(opening, "class") or ""
        if "nm-video-card" in classes.casefold():
            title = _strip_tags(_match(
                inner,
                r'<div\b[^>]*class="[^"]*\bnm-video-card__title\b[^"]*"[^>]*>'
                r'(.*?)</div>') or "")
            img_tag = _match(
                inner,
                r'(<img\b[^>]*class="[^"]*\bnm-video-card__poster\b[^"]*"[^>]*>)'
            ) or _match(inner, r"(<img\b[^>]*>)")
            duration = _parse_duration(_strip_tags(_match(
                inner,
                r'<span\b[^>]*class="[^"]*\bnm-duration-badge\b[^"]*"[^>]*>'
                r'(.*?)</span>') or ""))
        else:
            title = _strip_tags(_match(
                inner,
                r'<div\b[^>]*class="[^"]*\btitle\b[^"]*"[^>]*>(.*?)</div>') or "")
            if not title:
                title = _clean_text(_attr(
                    _match(inner,
                           r"(<div\b[^>]*\bdata-video-title-base\b[^>]*>)")
                    or "", "data-video-title-base"))
            img_tag = _match(inner, r"(<img\b[^>]*>)")
            duration = _parse_duration(_strip_tags(_match(
                inner,
                r'<div\b[^>]*class="[^"]*\bm_time\b[^"]*"[^>]*>(.*?)</div>')
                or ""))
        image = None
        if img_tag:
            image = _attr(img_tag, "data-src") or _attr(img_tag, "src")
            if image and image.startswith("data:"):
                image = _attr(img_tag, "data-src")
            if image and image.startswith("data:"):
                image = None
        if not title:
            continue
        seen.add(card_url)
        scenes.append({
            key: value for key, value in {
                "title": title,
                "url": card_url,
                "image": urllib.parse.urljoin(url, image) if image else None,
                "duration": duration,
            }.items() if value not in (None, "", [], {})
        })
        if limit and len(scenes) >= limit:
            break
    return scenes

def fetch_scene(value: Any) -> Dict[str, Any]:
    """Fetch and parse a scene from a watch URL."""
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    if not is_scene_url(text):
        raise ScraperError(f"Not a supported network scene URL: {value!r}")
    return parse_scene(http_text(text), text)


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/video/{urllib.parse.quote_plus(query)}"
    try:
        html_text = http_text(url)
    except ScraperError as exc:
        if exc.status in (404, 410):
            return []
        raise
    return parse_scene_list(html_text, url, limit=limit)


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    candidates = [item for item in items if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = _normalise_title(title)
    if not wanted:
        return candidates[0]
    for item in candidates:
        candidate = _normalise_title(item.get("title", ""))
        if candidate == wanted:
            return item
    best = None
    best_score = 0.0
    for item in candidates:
        candidate = _normalise_title(item.get("title", ""))
        if not candidate:
            continue
        score = SequenceMatcher(None, wanted, candidate).ratio()
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            score = max(score, 0.85)
        if score > best_score:
            best = item
            best_score = score
    return best if best_score >= 0.55 else None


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


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and is_scene_url(url):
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
    print(json.dumps(results, indent=2, ensure_ascii=False))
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
            "Scrape Noodlemagazine network metadata "
            "(Stash-compatible fragments)."))
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: NOODLEMAGAZINE_PROXY, UKDEVILZ_PROXY, HTTPS_PROXY, "
              "HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL", "sceneByName", "sceneByFragment",
            "sceneByQueryFragment",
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

    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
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
            except Exception as exc:  # keep Stash batches alive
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

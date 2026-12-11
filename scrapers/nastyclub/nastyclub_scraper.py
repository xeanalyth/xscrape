#!/usr/bin/env python3
"""Scrape scene metadata from the Nasty Club network.

Supported sites: ``nastyclub.com``/``nasty.club`` plus the channel domains
``bangvan.com``, ``cuckold.xxx``, ``homemade.xxx``, ``mature.club`` and
``pickup.club``. Every domain renders every scene, so the host of a scene URL
does not tell us which channel a scene belongs to; each channel's ``/api/feed``
lists exactly its own scenes and is used to resolve the studio.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``batch``).
* Stash script scraper mode (``--stash <camelCaseOperation>``) which reads a
  JSON fragment from stdin and writes a JSON fragment (or array of fragments)
  to stdout.

Both ``sceneByFragment`` and ``sceneByQueryFragment`` are declared. Stash's
``scrapeSingleScene`` only consults ``sceneByQueryFragment`` even though
``listScrapers`` reports either one as ``FRAGMENT``.

A miss returns ``{}`` (not ``null``). Stash 0.32 panics in
``scrapeSingleScene`` when a script fragment scraper prints JSON null, so the
empty object is deliberate.

Proxy support follows the environment Stash runs in: ``NASTYCLUB_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).
"""

from __future__ import annotations

import argparse
import csv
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
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from io import StringIO
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

NETWORK = "Nasty Club"
HUB = "nastyclub.com"
HUB_ALIASES = ("nastyclub.com", "nasty.club")
CHANNELS = {
    "bangvan.com": "BangVan",
    "cuckold.xxx": "Cuckold XXX",
    "homemade.xxx": "Homemade XXX",
    "mature.club": "Mature Club",
    "pickup.club": "Pickup Club",
}
SITE_HOSTS = tuple(CHANNELS) + HUB_ALIASES
FEED_FIELDS = [
    "id", "link", "title", "description", "tags", "performers", "duration",
    "date", "image", "extra",
]
SCENE_PATH_RE = re.compile(
    r"^https?://(?:www\.)?(?P<host>[^/]+)/video/(?P<slug>[^/?#]+)", re.I)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
RESOLUTION_RE = re.compile(r"(?i)\b(?:2160p?|1080p?|720p?|480p?|360p?|4k|uhd)\b")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_.|:]+|[\s\-–—_.|:]+$")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "NASTYCLUB_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

_feeds: Dict[str, List[Dict[str, str]]] = {}
_channel_ids: Optional[Dict[str, str]] = None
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


def _headers(accept: str) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
    }


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept-Language: en-US,en;q=0.9",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset NASTYCLUB_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY") from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str], accept: str) -> str:
    request = urllib.request.Request(url, headers=_headers(accept))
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
            f"Request failed for {url}: {exc.reason}. Set NASTYCLUB_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked in your region."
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
    text = str(exc).casefold()
    return any(marker in text for marker in (
        "http 429", "http 500", "http 502", "http 503", "http 504",
        "returned error: 503", "timed out", "timeout",
        "temporary failure", "connection reset", "tls connect error",
    ))


def http_text(url: str, proxy: Optional[str] = None,
              accept: str = "text/html,application/xhtml+xml") -> str:
    """GET *url* as text, using the configured proxy when present."""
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
                    "unset the proxy environment variables")
            return _urllib_text(url, proxy, accept)
        return _urllib_text(url, None, accept)

    last: Optional[ScraperError] = None
    for attempt in range(3):
        try:
            return fetch_once()
        except ScraperError as exc:
            last = exc
            if attempt >= 2 or not _transient_error(exc):
                raise
            time.sleep(1.5 * (attempt + 1))
    raise last  # pragma: no cover - loop always returns or raises


# ---------------------------------------------------------------------------
# Feed parsing
# ---------------------------------------------------------------------------


def _rows_from_csv(text: str) -> List[Dict[str, str]]:
    reader = csv.DictReader(StringIO(text), fieldnames=FEED_FIELDS)
    return [row for row in reader if (row.get("id") or "").strip()]


def fetch_feed(domain: str) -> List[Dict[str, str]]:
    """Fetch and cache one channel's ``/api/feed`` CSV."""
    if domain not in _feeds:
        text = http_text(f"https://{domain}/api/feed", accept="text/csv")
        _feeds[domain] = _rows_from_csv(text)
    return _feeds[domain]


def channel_map() -> Dict[str, str]:
    """Map scene id -> channel domain using all channel feeds."""
    global _channel_ids
    if _channel_ids is None:
        mapping: Dict[str, str] = {}
        with ThreadPoolExecutor(max_workers=len(CHANNELS)) as executor:
            feeds = list(executor.map(fetch_feed, CHANNELS))
        # Iterate in a stable order so duplicate ids always resolve the same way.
        for domain in CHANNELS:
            for row in _feeds.get(domain, []):
                mapping.setdefault(row["id"], domain)
        _channel_ids = mapping
    return _channel_ids


def host(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")


def slug_from_url(url: str) -> Optional[str]:
    match = SCENE_PATH_RE.search(str(url or "").strip())
    return match.group("slug") if match else None


def channel_of(scene_id: str, preferred: str = "") -> Optional[str]:
    mapping = channel_map()
    if preferred in CHANNELS and mapping.get(scene_id) == preferred:
        return preferred
    return mapping.get(scene_id)


def split(value: str) -> List[str]:
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def _date(value: str) -> Optional[str]:
    text = str(value or "").strip()
    match = re.search(r"\d{4}-\d{2}-\d{2}", text)
    return match.group(0) if match else None


def _duration(value: str) -> Optional[int]:
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def to_scene(row: Dict[str, str], channel: Optional[str]) -> Dict[str, Any]:
    """Convert one feed row into a Stash scene fragment."""
    slug = (row.get("link") or "").rstrip("/").rsplit("/", 1)[-1]
    if not slug:
        raise ScraperError("Feed row has no scene slug")
    public_host = channel or HUB
    scene: Dict[str, Any] = {
        "urls": [f"https://{public_host}/video/{slug}"],
        "studio": (
            {"name": CHANNELS[channel], "parent": {"name": NETWORK}}
            if channel in CHANNELS
            else {"name": NETWORK}
        ),
    }
    if title := (row.get("title") or "").strip():
        scene["title"] = title
    if details := (row.get("description") or "").strip():
        scene["details"] = " ".join(details.split())
    if date := _date(row.get("date") or ""):
        scene["date"] = date
    if (duration := _duration(row.get("duration") or "")) is not None:
        scene["duration"] = duration
    if image := (row.get("image") or "").strip():
        scene["image"] = image
    if tags := split(row.get("tags") or ""):
        scene["tags"] = _normalise_tag_list(tags)
    if performers := split(row.get("performers") or ""):
        scene["performers"] = [{"name": name} for name in performers]
    return scene


# ---------------------------------------------------------------------------
# Page fallback
# ---------------------------------------------------------------------------


def parse_page(text: str) -> Any:
    try:
        return lxml_html.fromstring(text)
    except Exception as exc:  # lxml raises ParserError and ValueError
        raise ScraperError(f"Could not parse HTML: {exc}") from exc


def _text(nodes: Iterable[Any]) -> str:
    text = " ".join(" ".join(str(node) for node in nodes).split())
    return re.sub(r"\s+([,.;:!?])", r"\1", text)


def scene_from_page(url: str) -> Optional[Dict[str, Any]]:
    """Parse a scene page that is missing from every feed."""
    tree = parse_page(http_text(url))
    titles = tree.xpath('//div[contains(@class,"tab-title")]')
    title = _text(titles[0].itertext()) if titles else ""
    if not title:
        return None

    scene: Dict[str, Any] = {"title": title, "urls": [url]}
    if host(url) in CHANNELS:
        scene["studio"] = {
            "name": CHANNELS[host(url)],
            "parent": {"name": NETWORK},
        }
    else:
        scene["studio"] = {"name": NETWORK}

    description = tree.xpath('string(//div[contains(@class,"up_description")])')
    if details := "\n".join(
            " ".join(line.split()) for line in description.strip().splitlines()):
        scene["details"] = details

    if image := tree.xpath("string(//video[@id='video-player']/@poster)"):
        scene["image"] = image.strip()

    performers = [
        _text(anchor.itertext())
        for anchor in tree.xpath(
            '//div[contains(@class,"up_starring")]/a')
    ]
    performers = [name for name in performers if name]
    if performers:
        scene["performers"] = [{"name": name} for name in performers]

    tags = [
        _text(anchor.itertext())
        for anchor in tree.xpath(
            '//div[contains(@class,"up_cat-container")]//a')
    ]
    tags = [tag for tag in tags if tag]
    if tags:
        scene["tags"] = _normalise_tag_list(tags)
    return scene


def scene_from_url(url: str) -> Optional[Dict[str, Any]]:
    slug = slug_from_url(url)
    if not slug:
        raise ScraperError(f"Not a Nasty Club scene URL: {url}")
    row = next(
        (row for row in fetch_feed(HUB_ALIASES[0])
         if (row.get("link") or "").rstrip("/").endswith(f"/video/{slug}")),
        None,
    )
    if row:
        return to_scene(row, channel_of(row["id"], host(url)))
    return scene_from_page(url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def clean_title(value: str) -> str:
    """Strip file extensions, resolution tokens and edge punctuation."""
    text = EXTENSION_RE.sub("", str(value or ""))
    text = text.replace("_", " ").replace(".", " ")
    text = RESOLUTION_RE.sub(" ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def similarity(query: str, title: str) -> float:
    return SequenceMatcher(None, query.casefold(), title.casefold()).ratio()


def match_score(query: str, title: str) -> float:
    """Rank a title, preferring a literal query match over fuzzy similarity.

    Feed titles often append performers and a long suffix, which makes a
    SequenceMatcher score for a short filename/title query misleadingly low.
    A literal containment match is treated as stronger than any fuzzy match,
    and a shorter containing title ranks above a longer one.
    """
    query = " ".join(str(query or "").casefold().split())
    title = " ".join(str(title or "").casefold().split())
    if not query or not title:
        return 0.0
    if title == query:
        return 3.0
    if title.startswith(query):
        return 2.0 + len(query) / max(len(title), 1)
    if query in title:
        return 1.0 + len(query) / max(len(title), 1)
    return similarity(query, title)


def scene_search(query: str, limit: int = 10) -> List[Dict[str, Any]]:
    query = clean_title(query)
    if not query:
        return []
    rows = sorted(
        fetch_feed(HUB_ALIASES[0]),
        key=lambda row: match_score(query, row.get("title") or ""),
        reverse=True,
    )
    matches = [
        row for row in rows
        if match_score(query, row.get("title") or "") >= 0.5
    ][:limit]
    return [to_scene(row, channel_of(row["id"])) for row in matches]


def scene_from_fragment(fragment: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    candidates: List[str] = []
    if isinstance(fragment.get("url"), str):
        candidates.append(fragment["url"])
    urls = fragment.get("urls")
    if isinstance(urls, list):
        candidates.extend(url for url in urls if isinstance(url, str))
    for candidate in candidates:
        if host(candidate) in SITE_HOSTS and slug_from_url(candidate):
            if scene := scene_from_url(candidate):
                return scene

    title = fragment.get("title") or ""
    if not title:
        files = fragment.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    title = str(title or "").strip()
    if not title:
        return None
    title = clean_title(title)

    matches = scene_search(title, limit=10)
    if not matches:
        print(f"No scene in the feed matches '{title}'", file=sys.stderr)
        return None
    best = matches[0]
    if match_score(title, str(best.get("title") or "")) < 1.0:
        print(f"No scene in the feed matches '{title}'", file=sys.stderr)
        return None
    return best


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return scene_from_url(str(payload.get("url") or "")) or {}

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        return scene_search(name)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return scene_from_fragment(payload) or {}

    raise ScraperError(f"Unsupported Stash action: {action}")


def _stash_result(value: Any) -> Any:
    """Recursively normalise tag names in the fragment sent to Stash."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url" and "urls" not in value:
                if item not in (None, "", []):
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


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(scene_from_url(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    matches = scene_search(args.title, limit=args.limit)
    if not matches:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(matches, indent=2, ensure_ascii=False))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        raise ScraperError(f"Could not read {args.input}: {exc}") from exc

    out = sys.stdout if args.out in (None, "-") else open(
        args.out, "w", encoding="utf-8")
    ok = 0
    failed = 0
    try:
        for target in targets:
            if target.startswith("#"):
                continue
            try:
                fragment = scene_from_url(target)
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
        description="Scrape Nasty Club network metadata "
                    "(Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: NASTYCLUB_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
        ),
    )
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL",
            "sceneByName",
            "sceneByFragment",
            "sceneByQueryFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout",
    )
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=10)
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
    except BrokenPipeError:  # e.g. piped into head
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

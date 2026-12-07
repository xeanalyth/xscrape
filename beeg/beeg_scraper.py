#!/usr/bin/env python3
"""Scrape scene metadata from beeg.com.

Two ways to use it:

* Standalone CLI (``scene``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Beeg's front end is a Vue SPA backed by the public Externulls fact API:
``https://store.externulls.com/facts/file/<id>``.  This script reads the file
title, duration, creation date, tags, studio/owner and performers from that
API.

Proxy support follows the environment Stash runs in: ``BEEG_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case). SOCKS proxies are supported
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
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional

BASE = "https://beeg.com"
API = "https://store.externulls.com"
THUMBS = "https://thumbs.externulls.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "BEEG_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"^/(?:video/)?-?(?P<id>\d+)/?$", re.I)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:beeg\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
SKIP_TAG_RE = re.compile(
    r"^\d+p$|^\d+\s*-\s*\d+\s*min$|^from\s+creator$", re.I)


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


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
        "curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: application/json,text/plain,*/*",
        "-H", "Accept-Language: en-US,en;q=0.9",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "BEEG_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            "Accept": "application/json,text/plain,*/*",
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
            f"Request failed for {url}: {exc.reason}. Set BEEG_PROXY, "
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


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    try:
        return json.loads(http_text(url, proxy))
    except ValueError as exc:
        raise ScraperError(f"Invalid JSON from {url}") from exc


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _date(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _dedupe(values: Iterable[str]) -> List[str]:
    out: List[str] = []
    seen = set()
    for value in values:
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)",
        "", text)
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


# ---------------------------------------------------------------------------
# API parsing
# ---------------------------------------------------------------------------


def _file_title(facts: Dict[str, Any]) -> Optional[str]:
    data = ((facts.get("file") or {}).get("data") or [])
    for item in data:
        if not isinstance(item, dict):
            continue
        if str(item.get("cd_column") or "").casefold() in {"sf_name", "title"}:
            title = _clean_text(item.get("cd_value"))
            if title:
                return title
    for item in data:
        if isinstance(item, dict):
            title = _clean_text(item.get("cd_value"))
            if title:
                return title
    return None


def _first_fact(facts: Dict[str, Any]) -> Dict[str, Any]:
    fc_facts = [
        item for item in facts.get("fc_facts") or [] if isinstance(item, dict)
    ]
    if not fc_facts:
        return {}
    return min(fc_facts, key=lambda item: int(item.get("id") or 0))


def _thumbnail(facts: Dict[str, Any], video_id: str) -> Optional[str]:
    file_id = str((facts.get("file") or {}).get("id") or video_id)
    fact = _first_fact(facts)
    thumbs = fact.get("fc_thumbs") or []
    thumb = str(thumbs[-1]) if thumbs else "1"
    return f"{THUMBS}/videos/{file_id}/{thumb}.jpg?size=1280x720"


def _tag_groups(facts: Dict[str, Any]) -> tuple[
        Optional[Dict[str, Any]], List[Dict[str, str]], List[str]]:
    owner = None
    performers: List[Dict[str, str]] = []
    tags: List[str] = []
    for tag in facts.get("tags") or []:
        if not isinstance(tag, dict):
            continue
        name = _clean_text(tag.get("tg_name"))
        if not name:
            continue
        if tag.get("is_owner"):
            if owner is None:
                owner = tag
            continue
        if tag.get("is_person"):
            performers.append({"name": name})
            continue
        if "{" in name or "}" in name or SKIP_TAG_RE.match(name):
            continue
        tags.append(name)
    return owner, performers, _dedupe(tags)


def parse_scene(facts: Dict[str, Any], url: str) -> Dict[str, Any]:
    """Convert a Beeg fact API object into a Stash scene fragment."""
    file_obj = facts.get("file") or {}
    if not file_obj:
        raise ScraperError("Beeg API returned no file data")
    video_id = str(file_obj.get("id") or "")
    title = _file_title(facts)
    if not title:
        raise ScraperError("Beeg scene has no title")

    owner, performers, tags = _tag_groups(facts)
    fact = _first_fact(facts)
    studio = None
    if owner:
        studio = {"name": _clean_text(owner.get("tg_name"))}
        slug = _clean_text(owner.get("tg_slug"))
        if slug:
            studio["url"] = f"{BASE}/tag/{slug}"

    fragment: Dict[str, Any] = {
        "title": title,
        "url": f"{BASE}/{video_id}",
        "date": _date(fact.get("fc_created")),
        "image": _thumbnail(facts, video_id),
        "duration": int(file_obj.get("fl_duration") or 0) or None,
        "code": video_id,
        "studio": studio,
        "performers": performers,
        "tags": [{"name": name} for name in tags],
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _scene_url_from(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    parsed = urllib.parse.urlsplit(text)
    match = SCENE_PATH_RE.match(parsed.path)
    if not match:
        raise ScraperError(f"Not a Beeg scene URL: {value!r}")
    return f"{BASE}/{match.group('id')}"


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = _scene_url_from(value)
    video_id = SCENE_PATH_RE.match(urllib.parse.urlsplit(url).path).group("id")
    facts = http_json(f"{API}/facts/file/{video_id}")
    return parse_scene(facts, url)


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and SCENE_PATH_RE.match(urllib.parse.urlsplit(url).path):
        return fetch_scene(url)
    # Beeg's title search is a WebSocket service; there is no practical REST
    # lookup for filename-only fragments. Return empty rather than an error.
    return {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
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
        description="Scrape beeg.com metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL, e.g. socks5h://user:pass@host:1080 "
              "(default: BEEG_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByFragment", "sceneByQueryFragment"],
        help=("Run as a Stash script scraper: read JSON on stdin, write JSON "
              "on stdout"))
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
    batch.set_defaults(func=_cmd_batch)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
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
            print(json.dumps(result if result is not None
                             else ([] if search_action else {}),
                             ensure_ascii=False))
            return 0
        if not getattr(args, "func", None):
            parser.print_help()
            return 2
        return args.func(args)
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except (BrokenPipeError, KeyboardInterrupt):
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

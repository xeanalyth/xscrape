#!/usr/bin/env python3
"""Scrape movie (Stash group) and performer metadata from adultfilmindex.com.

AdultFilmIndex exposes a public Stash-oriented JSON API for movies:

    https://adultfilmindex.com/api/v1/stash/movie/<id>

with a beta bearer token (the same one used by the CommunityScrapers package).
Performer pages are ordinary HTML and work with the ``stashjson/1.0.0``
User-Agent.

Proxy support: ``ADULTFILMINDEX_PROXY`` (or ``--proxy``), then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
"""

from __future__ import annotations

import argparse
import html as _html
import base64
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.adultfilmindex.com"
API_BASE = "https://adultfilmindex.com/api/v1/stash"
TOKEN = "4vY0iwSUVPH5cGAX1AUZarJ8pbuDUK53"
API_USER_AGENT = "stashjson/1.0.0"
USER_AGENT = "stashjson/1.0.0"
PROXY_ENV_VARS = (
    "ADULTFILMINDEX_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30

MOVIE_PATH_RE = re.compile(r"/movie/(?P<id>\d+)")
ACTOR_PATH_RE = re.compile(r"/actor/(?P<id>\d+)/(?P<slug>[^/?#]+)")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:adultfilmindex\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*", re.IGNORECASE)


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


def _curl_text(url: str, proxy: str, headers: Dict[str, str]) -> str:
    cmd = ["curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
           "-A", headers.get("User-Agent", USER_AGENT),
           "-H", f"Authorization: Bearer {TOKEN}",
           "-H", "Accept: application/json, text/html;q=0.9,*/*;q=0.8"]
    for key, value in headers.items():
        if key.lower() not in {"user-agent", "authorization"}:
            cmd.extend(["-H", f"{key}: {value}"])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError("curl is required when a proxy is configured") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise ScraperError(
            f"Request failed for {url}: {detail or proc.returncode}")
    return proc.stdout.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str],
                 headers: Dict[str, str]) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
        **headers,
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
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set ADULTFILMINDEX_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc
    return body.decode("utf-8", "replace")


def http_text(url: str, proxy: Optional[str] = None,
              headers: Optional[Dict[str, str]] = None) -> str:
    headers = headers or {}
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit:
        host = urllib.parse.urlsplit(url).hostname
        if host and urllib.request.proxy_bypass(host):
            proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy, headers)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
    return _urllib_text(url, proxy, headers)


def _curl_bytes(url: str, proxy: str, headers: Dict[str, str]) -> bytes:
    cmd = ["curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
           "-A", headers.get("User-Agent", USER_AGENT),
           "-H", f"Authorization: Bearer {TOKEN}",
           "-H", "Accept: image/*,*/*;q=0.8"]
    for key, value in headers.items():
        if key.lower() not in {"user-agent", "authorization"}:
            cmd.extend(["-H", f"{key}: {value}"])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError("curl is required when a proxy is configured") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise ScraperError(
            f"Request failed for {url}: {detail or proc.returncode}")
    return proc.stdout


def _urllib_bytes(url: str, proxy: Optional[str],
                  headers: Dict[str, str]) -> bytes:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "image/*,*/*;q=0.8",
        **headers,
    })
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set ADULTFILMINDEX_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def http_bytes(url: str, proxy: Optional[str] = None,
               headers: Optional[Dict[str, str]] = None) -> bytes:
    headers = headers or {}
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit:
        host = urllib.parse.urlsplit(url).hostname
        if host and urllib.request.proxy_bypass(host):
            proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_bytes(url, proxy, headers)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
    return _urllib_bytes(url, proxy, headers)


def _image_mime(body: bytes, url: str) -> str:
    if body.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    return mimetypes.guess_type(url)[0] or "image/jpeg"


def embed_image(url: str) -> str:
    """Return a data URI so Stash does not refetch the CDN with a blocked UA."""
    if not url or url.startswith("data:"):
        return url
    try:
        body = http_bytes(url, headers={"Accept": "image/*,*/*;q=0.8"})
    except ScraperError:
        return url
    if not body:
        return url
    mime = _image_mime(body, url)
    return f"data:{mime};base64,{base64.b64encode(body).decode('ascii')}"


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    text = http_text(url, proxy, {"Accept": "application/json"})
    try:
        return json.loads(text)
    except ValueError as exc:
        raise ScraperError(f"Invalid JSON from {url}") from exc


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", _html.unescape(str(value or ""))).strip()


def _match(pattern: str, text: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text or "", flags)
    if not match:
        return None
    return match.group(1) if match.groups() else match.group(0)


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "",
        re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _canonical(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urllib.parse.urljoin(fallback, href)
    return fallback


def _date(value: Any) -> Optional[str]:
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _duration(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    match = re.match(r"(\d+)\s*min", text, re.I)
    return int(match.group(1)) * 60 if match else None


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
    text = re.sub(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm)$", "",
                  _clean_text(value))
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-–—_|:]+", " ", text)
    return text.strip()


def movie_id_from(value: Any) -> str:
    text = str(value or "").strip()
    if text.isdigit():
        return text
    match = MOVIE_PATH_RE.search(text)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find an AdultFilmIndex movie id in {value!r}")


def fetch_movie(value: Any) -> Dict[str, Any]:
    movie_id = movie_id_from(value)
    payload = http_json(f"{API_BASE}/movie/{movie_id}")
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise ScraperError(f"No movie found for id {movie_id}")
    return data


def group_fragment(movie: Dict[str, Any]) -> Dict[str, Any]:
    title = _clean_text(movie.get("title"))
    if not title:
        raise ScraperError("Movie has no title")

    studio = movie.get("studio")
    studio_name = _clean_text(studio.get("name")) if isinstance(studio, dict) else None
    fragment = {
        "name": title,
        "synopsis": _clean_text(movie.get("description")) or None,
        "url": str(movie.get("url") or "").strip() or None,
        "duration": _duration(movie.get("runtime")),
        "date": _date(movie.get("release_date")),
        "studio": {"name": studio_name} if studio_name else None,
        "front_image": str(movie.get("front_cover") or "").strip() or None,
        "back_image": str(movie.get("back_cover") or "").strip() or None,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    canonical = _canonical(html_text, url)
    name = _clean_text(_match(
        r'<div class="hero-body">.*?<h1[^>]*>(.*?)</h1>', html_text))
    name = re.sub(r"\s+Videos?\s*$", "", name, flags=re.I)
    if not name:
        name = _clean_text(_match(r"<title>(.*?)</title>", html_text))
        name = re.sub(r"\s+Videos on DVD.*$", "", name, flags=re.I)
    if not name:
        raise ScraperError("Performer has no name")

    image = _match(
        r'<img[^>]*class="[^"]*actor-image[^"]*"[^>]*>', html_text)
    image = _attr(image or "", "src")
    if image:
        image = urllib.parse.urljoin(canonical, image)

    info: Dict[str, str] = {}
    for label, value in re.findall(
            r"<p><strong>([^<]+):</strong>\s*(.*?)</p>", html_text, re.S | re.I):
        key = _clean_text(label).rstrip(":").casefold()
        text = _clean_text(re.sub(r"<[^>]+>", " ", value))
        if text.casefold() not in {"", "no data", "unknown", "unknown country"}:
            info[key] = text

    gender = None
    for raw in re.findall(
            r"<script type=\"application/ld\+json\">(.*?)</script>",
            html_text, re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and \
                    str(item.get("@type", "")).casefold() == "person":
                gender = _clean_text(item.get("gender")) or None

    fragment = {
        "name": name,
        "url": canonical,
        "image": image,
        "gender": gender,
        "aliases": info.get("aliases"),
        "birthdate": _date(info.get("date of birth")),
        "ethnicity": info.get("ethnicity"),
        "country": info.get("country"),
        "hair_color": info.get("hair color"),
        "eye_color": info.get("eye color"),
        "height": info.get("height"),
        "weight": info.get("weight"),
        "measurements": info.get("measurements"),
        "tattoos": info.get("tattoos"),
        "piercings": info.get("piercings"),
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if not ACTOR_PATH_RE.search(text):
        raise ScraperError(f"Not an AdultFilmIndex performer URL: {value!r}")
    fragment = parse_performer(http_text(text), text)
    if fragment.get("image"):
        fragment["image"] = embed_image(fragment["image"])
    return fragment


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action in {"groupByURL", "groupByFragment"}:
        fragment = group_fragment(fetch_movie(payload.get("url", "")))
        for key in ("front_image", "back_image"):
            if fragment.get(key):
                fragment[key] = embed_image(fragment[key])
        return fragment
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByFragment":
        url = str(payload.get("url") or "").strip()
        if url and ACTOR_PATH_RE.search(url):
            return fetch_performer(url)
        return {}
    raise ScraperError(f"Unsupported Stash action: {action}")


def _cmd_group(args: argparse.Namespace) -> int:
    print(json.dumps(group_fragment(fetch_movie(args.target)),
                     indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target),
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
                fragment = group_fragment(fetch_movie(target))
            except ScraperError as exc:
                failed += 1
                print(f"skip {target}: {exc}", file=sys.stderr)
                continue
            out.write(json.dumps(fragment, ensure_ascii=False) + "\n")
            ok += 1
    finally:
        if out is not sys.stdout:
            out.close()
    print(f"wrote {ok} group(s), skipped {failed}", file=sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape AdultFilmIndex metadata (Stash group/performer).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: ADULTFILMINDEX_PROXY, HTTPS_PROXY, "
              "HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["groupByURL", "groupByFragment", "performerByURL",
                 "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")
    group = sub.add_parser("group", help="Print a group fragment by movie URL/id")
    group.add_argument("target")
    group.set_defaults(func=_cmd_group)
    performer = sub.add_parser("performer", help="Print a performer fragment")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    batch = sub.add_parser("batch", help="Scrape movies into JSONL")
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
            payload = json.load(sys.stdin)
            if not isinstance(payload, dict):
                raise ScraperError("Stash input must be a JSON object")
            try:
                result = stash_action(args.stash, payload)
            except Exception as exc:
                print(f"error: {exc}", file=sys.stderr)
                result = {}
            print(json.dumps(_stash_result(result if result is not None else {}), ensure_ascii=False))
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

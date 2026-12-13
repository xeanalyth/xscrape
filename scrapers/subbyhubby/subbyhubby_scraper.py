#!/usr/bin/env python3
"""Scrape scene and performer metadata from subbyhubby.com.

Subby Hubby is a paid membership site. The public tour exposes video trailer
pages at ``/tour/trailers/<slug>.html`` with title, release date, runtime,
thumbnail, categories and featured models. The tour search endpoint is
``/tour/search.php?query=<text>`` and returns update links; video results are
mapped back to their trailer page. Model pages live at
``/tour/models/<Name>.html`` and the model index is paginated under
``/tour/models/<page>/name/``.

The free tour does not expose a downloadable stream: the player links to the
join page. This is a Stash metadata scraper only, with no yt-dlp extractor.

Proxy support follows Stash's environment: ``SUBBYHUBBY_PROXY`` (or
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

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://www.subbyhubby.com"
STUDIO = {"name": "Subby Hubby", "url": "https://www.subbyhubby.com/"}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "SUBBYHUBBY_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(r"/tour/(?:trailers|updates)/[^/?#]+\.html", re.I)
MODEL_PATH_RE = re.compile(r"/tour/models/(?P<slug>[^/?#]+)\.html", re.I)
SEARCH_RESULT_PATH_RE = re.compile(r"/tour/updates/[^/?#]+\.html", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[^\w\s]+", re.UNICODE)
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:subby\s*hubby\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*", re.IGNORECASE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
MAX_MODEL_INDEX_PAGES = 30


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
    command = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        process = subprocess.run(command, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured") from exc
    stderr = process.stderr.decode("utf-8", "replace").strip()
    stdout = process.stdout.decode("utf-8", "replace")
    if process.returncode != 0:
        detail = stderr or f"exit code {process.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = stdout.rpartition("\n__HTTP_STATUS__")
    status = int(status_text or 0)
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
            "Referer": f"{BASE}/",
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
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(f"Request failed for {url}: {exc.reason}") from exc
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
            raise ScraperError("curl is required for SOCKS proxies")
        return _urllib_text(url, proxy)
    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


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


def _absolute(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = _html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _parse_duration(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    match = re.match(r"(\d+)\s*(?:min|minutes?)", text, re.I)
    if match:
        return int(match.group(1)) * 60
    return None


def _date(value: Any) -> Optional[str]:
    """Parse an ISO or YYYY/MM/DD date."""
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def _release_date(html_text: str) -> Optional[str]:
    """Parse the tour's US-formatted ``MM/DD/YYYY`` release date."""
    value = _match(
        r"Release date:\s*</strong>\s*(\d{1,2}/\d{1,2}/\d{4})",
        html_text,
    )
    if not value:
        return None
    month, day, year = value.split("/")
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


def _normalise_title(value: str) -> str:
    return " ".join(
        TITLE_NOISE_RE.sub(" ", _clean_text(value).casefold()).split())


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", _clean_text(value))
    text = re.sub(
        r"(?i)[\s\[\(\{]*(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)"
        r"[\s\]\)\}]*$", "", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = re.sub(r"[\s\-\u2013\u2014_|:]+", " ", text)
    return EDGE_SEPARATORS_RE.sub("", " ".join(text.split())).strip()


def _trailer_url(value: Any) -> str:
    """Map a tour update link to the matching trailer page."""
    url = _absolute(value) or ""
    return re.sub(r"/tour/updates/", "/tour/trailers/", url, flags=re.I)


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(html_text: str, url: str) -> Dict[str, Any]:
    canonical = _canonical(html_text, url)
    title = _clean_text(_match(
        r'<div class="title">\s*<h3>(.*?)</h3>', html_text))
    if not title:
        title = _clean_text(_match(
            r'<div class="trailer-info">.*?<h1>(.*?)</h1>', html_text))
    if not title:
        title = _clean_text(_match(r"<title\b[^>]*>(.*?)</title>", html_text))
        title = re.sub(r"^Subby Hubby\s*-\s*", "", title, flags=re.I)
    if not title:
        raise ScraperError("Scene has no title")

    image = (
        _match(r'src0_3x="([^"]+)"', html_text)
        or _match(r'src0_2x="([^"]+)"', html_text)
        or _match(r'src0_1x="([^"]+)"', html_text)
    )
    image = _absolute(image, canonical) if image else None

    duration = _parse_duration(_match(
        r"Runtime:\s*</strong>\s*([^<|]+)", html_text))
    if not duration:
        duration = _parse_duration(_match(
            r'<span class="duration">[^<]*</i>\s*([^<]+)</span>', html_text))

    models_block = _match(
        r'<span class="models_list">(.*?)</ul>', html_text)
    performers: List[Dict[str, str]] = []
    for match in re.finditer(
            r'<a\b[^>]*href="([^"]*/tour/models/[^"]+)"[^>]*>(.*?)</a>',
            models_block or "", re.S | re.I):
        performer_url = _absolute(match.group(1))
        name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
        if name and performer_url:
            performers.append({"name": name, "url": performer_url})

    categories = []
    for match in re.finditer(
            r'<a\b[^>]*href="[^"]*/tour/categories/([^/"]+)/\d+/(?:latest|name|popular)/"'
            r"[^>]*>(.*?)</a>",
            html_text, re.S | re.I):
        if match.group(1).casefold() in {"movies", "photos", "updates"}:
            continue
        name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
        if name:
            categories.append(name)

    fragment = {
        "title": title,
        "url": canonical,
        "date": _release_date(html_text),
        "image": image,
        "duration": duration,
        "studio": dict(STUDIO),
        "performers": performers,
        "tags": [{"name": name} for name in _dedupe(categories)],
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def parse_scene_list(html_text: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(r'(?=<div class="modelfeature\b)', html_text or ""):
        if 'class="modelfeature' not in chunk:
            continue
        href = _match(r'href="([^"]*/tour/updates/[^"]+)"', chunk)
        if not href:
            continue
        meta = _match(r"<p>(.*?)</p>", chunk) or ""
        runtime = _clean_text(meta.split("|", 1)[0])
        if ":" not in runtime:
            # Photo updates have no runtime and no trailer to scrape.
            continue
        title = _clean_text(_match(
            r'<h3>\s*<a\b[^>]*\btitle="([^"]*)"', chunk))
        if not title:
            title = _clean_text(_match(
                r'<h3>\s*<a\b[^>]*>(.*?)</a>', chunk))
        if not title:
            continue
        released = _date(meta.split("|", 1)[1] if "|" in meta else "")
        scenes.append({key: value for key, value in {
            "title": title,
            "url": _trailer_url(href),
            "date": released,
            "duration": _parse_duration(runtime),
        }.items() if value not in (None, "", [], {})})
        if limit and len(scenes) >= limit:
            break
    return scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Scene URL is empty")
    url = _trailer_url(text)
    if not SCENE_PATH_RE.search(url):
        raise ScraperError(f"Not a Subby Hubby scene URL: {value!r}")
    return parse_scene(http_text(url), url)


def search_scenes(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_title(title) or _clean_text(title)
    if not query:
        return []
    url = f"{BASE}/tour/search.php?" + urllib.parse.urlencode({"query": query})
    return parse_scene_list(http_text(url), limit=limit)


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    return _pick_best_title(
        items, title, normalise=_normalise_title, keys=("title",))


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
# Performer parsing
# ---------------------------------------------------------------------------


def parse_performer(html_text: str, url: str) -> Dict[str, Any]:
    canonical = _canonical(html_text, url)
    name = _clean_text(_match(
        r'<div class="title">\s*<h3>\s*Scenes Featuring\s*<strong>(.*?)</strong>',
        html_text))
    if not name:
        name = _clean_text(_match(r"<title\b[^>]*>(.*?)</title>", html_text))
        name = re.sub(r"\s*-\s*Cuckold.*$", "", name, flags=re.I)
    if not name:
        raise ScraperError("Performer has no name")

    fragment = {
        "name": name,
        "url": canonical,
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _model_slug(name: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", _clean_text(name))
    return "".join(word[:1].upper() + word[1:] for word in words)


def _model_entries(html_text: str) -> List[Dict[str, str]]:
    entries: List[Dict[str, str]] = []
    seen = set()
    for chunk in re.split(r'(?=<div class="item")', html_text or ""):
        if 'class="item"' not in chunk:
            continue
        href = _match(r'href="([^"]*/tour/models/[^"]+\.html)"', chunk)
        if not href:
            continue
        url = _absolute(href)
        if not url or url.casefold() in seen:
            continue
        name = _clean_text(_match(
            r'<h2>\s*<a\b[^>]*\btitle="([^"]*)"', chunk))
        if not name:
            name = _clean_text(_match(
                r'<h2>\s*<a\b[^>]*>(.*?)</a>', chunk))
        if not name:
            continue
        image = (
            _match(r'src0_3x="([^"]+)"', chunk)
            or _match(r'src0_2x="([^"]+)"', chunk)
            or _match(r'src0_1x="([^"]+)"', chunk)
        )
        entry = {"name": name, "url": url}
        if image and "images/p" not in image:
            absolute_image = _absolute(image)
            if absolute_image:
                entry["image"] = absolute_image
        seen.add(url.casefold())
        entries.append(entry)
    return entries


def _model_index_pages() -> Iterable[Dict[str, str]]:
    url = f"{BASE}/tour/models/1/name/"
    seen = set()
    for _ in range(MAX_MODEL_INDEX_PAGES):
        if url.casefold() in seen:
            return
        seen.add(url.casefold())
        html_text = http_text(url)
        yield from _model_entries(html_text)
        next_url = _match(r'<li class="next">\s*<a\b[^>]*href="([^"]+)"', html_text)
        if not next_url:
            return
        url = _absolute(next_url) or ""
        if not url:
            return


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer URL is empty")
    if MODEL_PATH_RE.search(text):
        url = _absolute(text)
    else:
        slug = _model_slug(text)
        if not slug:
            raise ScraperError(f"Could not find a Subby Hubby performer in {value!r}")
        url = f"{BASE}/tour/models/{slug}.html"
    return parse_performer(http_text(url), url or text)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, str]]:
    wanted = _normalise_title(name)
    if not wanted:
        return []

    direct = None
    slug = _model_slug(name)
    if slug:
        try:
            direct = fetch_performer(f"{BASE}/tour/models/{slug}.html")
        except ScraperError as exc:
            if exc.status != 404:
                direct = None
    if direct and _normalise_title(direct.get("name", "")) == wanted:
        return [{"name": direct["name"], "url": direct["url"]}]

    matches = []
    for entry in _model_index_pages():
        normalised = _normalise_title(entry["name"])
        if normalised == wanted:
            rank = 0
        elif normalised.startswith(wanted):
            rank = 1
        elif wanted in normalised:
            rank = 2
        elif normalised in wanted:
            rank = 3
        else:
            continue
        matches.append((rank, entry["name"].casefold(), entry))
    matches.sort(key=lambda item: (item[0], item[1]))
    if matches:
        return [entry for _, _, entry in matches[:limit]]
    if direct:
        return [{"name": direct["name"], "url": direct["url"]}]
    return []


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    for entry in search_performers(cleaned):
        try:
            performer = fetch_performer(entry["url"])
        except ScraperError:
            continue
        if _normalise_title(performer.get("name", "")) == _normalise_title(cleaned):
            if entry.get("image") and not performer.get("image"):
                performer["image"] = entry["image"]
            return performer
    return None


# ---------------------------------------------------------------------------
# Stash wiring
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url and SCENE_PATH_RE.search(url):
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
    return performer_for_name(name) or {} if name else {}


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
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_model(args: argparse.Namespace) -> int:
    if MODEL_PATH_RE.search(str(args.target)):
        result = fetch_performer(args.target)
    else:
        result = performer_for_name(args.target)
        if not result:
            print("No matches.", file=sys.stderr)
            return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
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
        description="Scrape Subby Hubby metadata (Stash-compatible fragments).")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: SUBBYHUBBY_PROXY, HTTPS_PROXY, HTTP_PROXY "
              "or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL", "performerByName",
                 "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene", help="Print a scene fragment")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    model = sub.add_parser("model", help="Print a performer fragment")
    model.add_argument("target")
    model.set_defaults(func=_cmd_model)
    models = sub.add_parser("models", help="Search performers by name")
    models.add_argument("name")
    models.add_argument("--limit", type=int, default=20)
    models.set_defaults(func=_cmd_models)
    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input")
    batch.add_argument("--out")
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


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override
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
            print(json.dumps(
                _stash_result(result if result is not None
                              else ([] if search_action else {})),
                ensure_ascii=False))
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

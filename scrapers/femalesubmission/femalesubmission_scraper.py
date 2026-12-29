#!/usr/bin/env python3
"""Scrape scene and performer metadata from femalesubmission.com.

Female Submission is a Gamma/Adult Time series freetour. The public freetour
is a single-page app backed by an Algolia index; the page embeds a
short-lived search key in ``window.env``:

    window.env = {"api":{"algolia":{"applicationID":"...","apiKey":"..."}}}

The ``all_scenes`` index carries the scene metadata (title, description, date,
duration, categories, actors, images, trailer URLs) and
``all_actors_latest_desc`` carries performer profiles. Searches are filtered
to Female Submission's own catalogue entries so the dedicated studio scraper
does not return unrelated Adult Time network scenes.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or an array of fragments) to stdout.

No third-party Python packages are required. Proxy support follows the
environment Stash runs in: ``FEMALESUBMISSION_PROXY`` (or ``--proxy``)
overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY``
variables.
"""

from __future__ import annotations

import argparse
import html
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
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.index import run_index_cli
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://www.femalesubmission.com"
IMAGE_CDN = "https://images03-fame.gammacdn.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "FEMALESUBMISSION_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"/(?:[a-z]{2}/)?video/(?:[^/?#]+/)*?(?P<id>\d+)(?:[/?#]|$)", re.I)
PERFORMER_PATH_RE = re.compile(
    r"/(?:[a-z]{2}/)?pornstar/(?:view/)?(?:[^/?#]+/)*(?P<id>\d+)(?:[/?#]|$)",
    re.I,
)
SCENE_ID_RE = re.compile(r"^\d+$")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b(?:female\s*submission|"
    r"femalesubmission)\b\s*"
    r"(?:[.\-]?\s*(?:com|dot\s*com))?\s*[\)\]\}]*\s*",
    re.I,
)
SITE_FILTER = "sitename:femalesubmission"
DEFAULT_STUDIO = "Female Submission"
ENV_RE = re.compile(r"window\.env\s*=\s*(\{.*?\});", re.S)
BR_RE = re.compile(r"<\s*/?\s*br\s*/?\s*>", re.I)
TAG_RE = re.compile(r"<[^>]+>")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None
_algolia_auth: Optional[Dict[str, str]] = None


def _normalize_proxy(value: Any) -> str:
    text = str(value or "").strip()
    if text.casefold().startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if text.casefold().startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _normalize_proxy(_proxy_override)
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value.strip())
    return None


def _headers(referer: Optional[str] = None) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/json,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or f"{BASE}/",
        "Origin": BASE,
    }


def _curl_text(url: str, proxy: str, data: Optional[bytes] = None,
               headers: Optional[Dict[str, str]] = None) -> str:
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/json,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
    ]
    for name, value in (headers or _headers()).items():
        cmd.extend(["-H", f"{name}: {value}"])
    if data is not None:
        cmd.extend(["--request", "POST", "--data-binary", data.decode("utf-8")])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset FEMALESUBMISSION_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str], data: Optional[bytes] = None,
                 headers: Optional[Dict[str, str]] = None) -> str:
    request = urllib.request.Request(
        url, data=data, headers=headers or _headers(),
        method="POST" if data is not None else "GET")
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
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
            f"Request failed for {url}: {exc.reason}. Set FEMALESUBMISSION_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
        ) from exc
    return body.decode(charset, "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def http_text(url: str, proxy: Optional[str] = None, data: Optional[bytes] = None,
              headers: Optional[Dict[str, str]] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy, data, headers)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables"
            )
        return _urllib_text(url, proxy, data, headers)
    return _urllib_text(url, None, data, headers)


def http_json(url: str, proxy: Optional[str] = None,
              data: Optional[bytes] = None,
              headers: Optional[Dict[str, str]] = None) -> Any:
    try:
        return json.loads(http_text(url, proxy, data, headers))
    except ValueError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc


# ---------------------------------------------------------------------------
# Algolia
# ---------------------------------------------------------------------------


def _extract_auth(markup: str) -> Dict[str, str]:
    match = ENV_RE.search(markup)
    if match:
        try:
            env = json.loads(match.group(1))
        except ValueError:
            env = {}
        algolia = ((env.get("api") or {}).get("algolia") or {})
        app_id = algolia.get("applicationID")
        api_key = algolia.get("apiKey")
        if app_id and api_key:
            return {"app_id": str(app_id), "api_key": str(api_key)}

    direct = re.search(
        r'appId\s*:\s*["\']([^"\']+)["\'][^}]*?apiKey\s*:\s*["\']([^"\']+)["\']',
        markup,
    )
    if direct:
        return {"app_id": direct.group(1), "api_key": direct.group(2)}
    raise ScraperError("Could not find Algolia credentials on the page")


def algolia_auth() -> Dict[str, str]:
    global _algolia_auth  # noqa: PLW0603
    if _algolia_auth is None:
        _algolia_auth = _extract_auth(http_text(f"{BASE}/en/videos/"))
    return _algolia_auth


def algolia_search(index: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    auth = algolia_auth()
    url = (
        f"https://{auth['app_id']}-dsn.algolia.net/1/indexes/"
        f"{urllib.parse.quote(index, safe='')}/query"
    )
    headers = {
        "Content-Type": "application/json",
        "X-Algolia-Application-Id": auth["app_id"],
        "X-Algolia-API-Key": auth["api_key"],
        "Referer": f"{BASE}/",
        "Origin": BASE,
        "User-Agent": USER_AGENT,
    }
    body = json.dumps(payload).encode("utf-8")
    result = http_json(url, data=body, headers=headers)
    if not isinstance(result, dict):
        raise ScraperError("Unexpected Algolia response")
    return result


def scene_search(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    result = algolia_search("all_scenes", {
        "query": query,
        "filters": SITE_FILTER,
        "hitsPerPage": max(1, min(limit, 100)),
        "attributesToHighlight": [],
    })
    return [hit for hit in result.get("hits") or [] if isinstance(hit, dict)]


def scene_by_id(clip_id: str) -> Optional[Dict[str, Any]]:
    result = algolia_search("all_scenes", {
        "query": "",
        "filters": f"clip_id:{clip_id} AND {SITE_FILTER}",
        "hitsPerPage": 1,
        "attributesToHighlight": [],
    })
    hits = [hit for hit in result.get("hits") or [] if isinstance(hit, dict)]
    return hits[0] if hits else None


def performer_search(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    result = algolia_search("all_actors_latest_desc", {
        "query": query,
        "filters": SITE_FILTER,
        "hitsPerPage": max(1, min(limit, 100)),
        "attributesToHighlight": [],
    })
    return [hit for hit in result.get("hits") or [] if isinstance(hit, dict)]


def performer_by_id(actor_id: str) -> Optional[Dict[str, Any]]:
    result = algolia_search("all_actors_latest_desc", {
        "query": "",
        "filters": f"actor_id:{actor_id} AND {SITE_FILTER}",
        "hitsPerPage": 1,
        "attributesToHighlight": [],
    })
    hits = [hit for hit in result.get("hits") or [] if isinstance(hit, dict)]
    return hits[0] if hits else None


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = BR_RE.sub("\n", str(value or ""))
    text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _dedupe(values: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for value in values:
        text = _clean_text(value)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
        r"4k|uhd)\b)+\s*$",
        "",
        text,
    )
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def scene_id_from(value: Any) -> str:
    text = str(value or "").strip()
    if SCENE_ID_RE.fullmatch(text):
        return text
    match = SCENE_PATH_RE.search(text)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find a Female Submission scene id in {value!r}")


def performer_id_from(value: Any) -> str:
    text = str(value or "").strip()
    if SCENE_ID_RE.fullmatch(text):
        return text
    match = PERFORMER_PATH_RE.search(text)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find a Female Submission performer id in {value!r}")


def _scene_url(hit: Dict[str, Any]) -> str:
    sitename = hit.get("sitename") or "femalesubmission"
    url_title = hit.get("url_title") or ""
    clip_id = hit.get("clip_id") or hit.get("objectID") or ""
    if url_title:
        return f"{BASE}/en/video/{sitename}/{url_title}/{clip_id}"
    return f"{BASE}/en/video/{sitename}/{clip_id}"


def _performer_url(hit: Dict[str, Any]) -> str:
    url_name = hit.get("url_name") or ""
    actor_id = hit.get("actor_id") or ""
    return f"{BASE}/en/pornstar/view/{url_name}/{actor_id}"


def _scene_image(hit: Dict[str, Any]) -> Optional[str]:
    pictures = hit.get("pictures")
    if not isinstance(pictures, dict):
        return None
    best: Optional[str] = None
    for group in ("nsfw", "sfw"):
        top = ((pictures.get(group) or {}).get("top") or {})
        if isinstance(top, dict):
            for value in top.values():
                if value:
                    best = str(value)
    if not best:
        for key in ("1920x1080", "1280x720", "960x544", "485x270", "307x224"):
            if pictures.get(key):
                best = str(pictures[key])
                break
    if not best:
        return None
    return f"{IMAGE_CDN}/movies{best}" if best.startswith("/") else best


def _performer_image(hit: Dict[str, Any]) -> Optional[str]:
    pictures = hit.get("pictures")
    if not isinstance(pictures, dict) or not pictures:
        return None
    value = list(pictures.values())[-1]
    if not value:
        return None
    return f"{IMAGE_CDN}/actors{value}" if str(value).startswith("/") else str(value)


def _performer_ref(actor: Dict[str, Any]) -> Dict[str, str]:
    name = _clean_text(actor.get("name"))
    if not name:
        return {}
    ref = {"name": name}
    if actor.get("url_name") and actor.get("actor_id"):
        ref["url"] = _performer_url(actor)
    return ref


def _studio_name(hit: Dict[str, Any]) -> str:
    return _clean_text(
        (hit.get("mainChannel") or {}).get("name")
        or hit.get("mainChannelName")
        or hit.get("serie_name")
        or hit.get("sitename_pretty")
        or DEFAULT_STUDIO
    )


def _studio_for_hit(hit: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    studio_name = _studio_name(hit)
    if not studio_name:
        return None
    studio: Dict[str, Any] = {"name": studio_name}
    network_name = _clean_text(hit.get("network_name"))
    if network_name and normalize_title(network_name) != normalize_title(
            studio_name):
        studio["parent"] = {"name": network_name}
    return studio


def parse_scene(hit: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(hit, dict):
        raise ScraperError("Unexpected scene payload")
    clip_id = str(hit.get("clip_id") or "").strip()
    title = _clean_text(hit.get("title"))
    if not clip_id or not title:
        raise ScraperError("Scene payload has no id or title")

    details = _clean_text(hit.get("description")) or None
    if details and normalize_title(details) == normalize_title(title):
        details = None

    performers = []
    for actor in hit.get("actors") or []:
        if isinstance(actor, dict):
            ref = _performer_ref(actor)
            if ref:
                performers.append(ref)

    tags = []
    for item in hit.get("categories") or []:
        if isinstance(item, dict):
            tags.append(item.get("name") or "")
        elif item:
            tags.append(str(item))
    tags.extend(str(value) for value in hit.get("content_tags") or [])
    tag_names = _dedupe(tags)

    duration = hit.get("length")
    if not isinstance(duration, int):
        duration = _parse_duration(hit.get("clip_length"))

    return _without_empty({
        "title": title,
        "code": clip_id,
        "url": _scene_url(hit),
        "date": hit.get("release_date"),
        "image": _scene_image(hit),
        "details": details,
        "duration": duration if duration and duration >= 10 else None,
        "studio": _studio_for_hit(hit),
        "performers": performers,
        "tags": [{"name": name} for name in tag_names],
    })


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


def _parse_duration(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    return None


def _height_to_cm(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    match = re.match(r"(\d+)\s*['\u2032]\s*(\d+)", text)
    if match:
        feet, inches = int(match.group(1)), int(match.group(2))
        return round((feet * 12 + inches) * 2.54)
    match = re.match(r"(\d+)\s*cm", text, re.I)
    return int(match.group(1)) if match else None


def _weight_to_kg(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    match = re.match(r"(\d+(?:\.\d+)?)\s*lbs?", text, re.I)
    if match:
        return round(float(match.group(1)) * 0.45359237)
    match = re.match(r"(\d+(?:\.\d+)?)\s*kg", text, re.I)
    return round(float(match.group(1))) if match else None


def parse_performer(hit: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(hit, dict):
        raise ScraperError("Unexpected performer payload")
    name = _clean_text(hit.get("name"))
    if not name:
        raise ScraperError("Performer payload has no name")
    attributes = hit.get("attributes") or {}
    height = _height_to_cm(attributes.get("height"))
    weight = _weight_to_kg(attributes.get("weight"))
    performer: Dict[str, Any] = {
        "name": name,
        "url": _performer_url(hit) if hit.get("url_name") and hit.get("actor_id") else None,
        "image": _performer_image(hit),
        "details": _clean_text(hit.get("description")) or None,
        "gender": str(hit.get("gender") or "").upper() or None,
        "aliases": _clean_text(attributes.get("alternate_names")) or None,
        "eye_color": _clean_text(attributes.get("eye_color")) or None,
        "hair_color": _clean_text(attributes.get("hair_color")) or None,
        "ethnicity": _clean_text(attributes.get("ethnicity")) or None,
        "height": str(height) if height else None,
        "weight": str(weight) if weight else None,
        "country": _clean_text(attributes.get("home")) or None,
    }
    return _without_empty(performer)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def fetch_scene(value: Any) -> Dict[str, Any]:
    clip_id = scene_id_from(value)
    hit = scene_by_id(clip_id)
    if not hit:
        raise ScraperError(f"Scene {clip_id} was not found")
    return parse_scene(hit)


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    try:
        hits = scene_search(title.strip(), limit=limit or 20)
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    return [parse_scene(hit) for hit in hits]


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    """Pick the closest title match, or ``None`` below the confidence floor."""
    return _pick_best_title(
        scenes, title, normalise=normalize_title, keys=("title",))


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
    if not best:
        return None
    try:
        return fetch_scene(str(best.get("url") or ""))
    except ScraperError:
        return best


def _rank_performer(hit: Dict[str, Any], name: str) -> tuple:
    exact = normalize_title(str(hit.get("name") or "")) == normalize_title(name)
    on_site = "femalesubmission" in (hit.get("availableOnSite") or [])
    return (not exact, not on_site)


def fetch_performer(value: Any) -> Dict[str, Any]:
    actor_id = performer_id_from(value)
    hit = performer_by_id(actor_id)
    if not hit:
        raise ScraperError(f"Performer {actor_id} was not found")
    return parse_performer(hit)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    if not name or not name.strip():
        return []
    try:
        hits = performer_search(name.strip(), limit=max(limit, 20))
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    hits.sort(key=lambda hit: _rank_performer(hit, name))
    return [parse_performer(hit) for hit in hits[:limit]]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    results = search_performers(cleaned, limit=1)
    return results[0] if results else None


# ---------------------------------------------------------------------------
# Stash entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = clean_title(str(payload.get("name") or payload.get("title") or ""))
        return search_scenes(name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        if url and SCENE_PATH_RE.search(str(url)):
            return fetch_scene(url)
        title = payload.get("title") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = os.path.basename(str(files[0].get("path") or ""))
        return scene_for_title(str(title)) or {}

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        return search_performers(
            str(payload.get("name") or payload.get("title") or ""), limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if url and PERFORMER_PATH_RE.search(str(url)):
            return fetch_performer(url)
        return performer_for_name(
            str(payload.get("name") or "")) or {}

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_scenes(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best_scene(results, query)
    print(json.dumps([
        {**scene, "best_match": scene is best} for scene in results
    ], indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    results = search_performers(args.name, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Scrape femalesubmission.com metadata (Stash-compatible fragments)."
        ))
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL",
                 "performerByName", "performerByFragment"],
        help="Run as a Stash script scraper",
    )
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    performer = sub.add_parser("performer")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    performers = sub.add_parser("performers")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)
    return parser


def _index_entries(_index_url, _timeout, limit, kind):
    """Return the latest scenes from the Algolia catalogue."""
    if kind not in {"scene", "auto", "all"}:
        return []
    entries = []
    for hit in scene_search("", limit=limit or 20):
        title = clean_title(hit.get("title"))
        if title:
            entries.append({"url": _scene_url(hit), "title": title})
    return entries


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(
        argv, __file__, entries_provider=_index_entries)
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
    """Return the Stash JSON shape for a scraper result."""
    return _normalise_stash_result(value)


if __name__ == "__main__":
    sys.exit(main())

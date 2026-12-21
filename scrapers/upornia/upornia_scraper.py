#!/usr/bin/env python3
"""Scrape scene and performer metadata from upornia.com.

Upornia (and its upornia.tube mirror) is a JavaScript single-page app backed
by a public JSON API.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

The site is a JavaScript SPA whose data comes from a public JSON API, so this
script never renders the page. No third-party Python packages are required.

Proxy support follows the environment Stash runs in: ``UPORNIA_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case). SOCKS proxies are supported
through ``curl``.
"""

from __future__ import annotations

import argparse
import datetime as _dt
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
from xscrape_common.index import kvs_index_entries, run_index_cli

BASE = "https://upornia.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
# Checked in order; the first non-empty value wins.
PROXY_ENV_VARS = (
    "UPORNIA_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(r"/(?:videos?|embed)/(\d+)")
MODEL_PATH_RE = re.compile(r"/models?/([^/?#]+)")
MODEL_DIR_RE = re.compile(r"^[A-Za-z0-9._-]+$")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

# Site branding and suffix noise that downloaders append to file names.
# Removed before searching so "Scene - Upornia.com - XXX Videos" matches "Scene".
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:upornia\b\s*(?:[.\-]?\s*(?:com|tube|dot\s*(?:com|tube)))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")

# upornia uses this clickbait channel for reuploaded clips; it is not a studio.
IGNORED_STUDIO_NAMES = {"get full video", "full video", "premium video"}
IGNORED_STUDIO_DIRS = {
    "full-premium-video", "premium-video", "premium-videos",
}

ETHNICITY_MAP = {
    "caucasian": "Caucasian",
    "asian": "Asian",
    "ebony": "Black",
    "latin": "Hispanic",
    "latina": "Hispanic",
    "indian": "Indian",
    "arab": "Middle Eastern",
}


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


def _curl_json(url: str, proxy: str) -> Any:
    cmd = [
        "curl",
        "-fsSL",
        "--max-time",
        str(TIMEOUT),
        "--proxy",
        proxy,
        "-A",
        USER_AGENT,
        "-H",
        "Accept: application/json",
        "-H",
        f"Referer: {BASE}/",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "UPORNIA_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}") from exc


def _urllib_json(url: str, proxy: Optional[str]) -> Any:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Referer": f"{BASE}/",
        },
    )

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
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set UPORNIA_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is blocked "
            "in your region."
        ) from exc

    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ScraperError(f"Invalid JSON from {url}") from exc


def _bypass_proxy(url: str) -> bool:
    """Return True when NO_PROXY/no_proxy matches the URL's host."""
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    """GET *url* and decode JSON, using the configured proxy when present."""
    # An explicit --proxy/proxy argument wins over NO_PROXY, like curl --proxy.
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        # curl handles HTTP(S) and SOCKS proxies, including credentials.
        if shutil.which("curl"):
            return _curl_json(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables"
            )
        return _urllib_json(url, proxy)

    return _urllib_json(url, None)


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------


def is_upornia_url(value: Any) -> bool:
    """Return True only for an upornia.com or upornia.tube page URL."""
    host = (urllib.parse.urlsplit(str(value or "")).hostname or "").casefold()
    return (
        host == "upornia.com"
        or host.endswith(".upornia.com")
        or host == "upornia.tube"
        or host.endswith(".upornia.tube")
    )


def _base_from(value: Any) -> str:
    host = (urllib.parse.urlsplit(str(value or "")).hostname or "").casefold()
    if host == "upornia.tube" or host.endswith(".upornia.tube"):
        return "https://upornia.tube"
    return BASE


def video_id_from(value: Any) -> int:
    """Accept a video id (int/str) or an upornia.com video/embed URL."""
    text = str(value).strip()
    if text.isdigit():
        return int(text)

    match = VIDEO_PATH_RE.search(text)
    if match:
        return int(match.group(1))

    raise ScraperError(f"Could not find an upornia video id in {value!r}")


def fetch_video(value: Any) -> Dict[str, Any]:
    """Fetch the full JSON object for a video id or URL."""
    video_id = video_id_from(value)
    bucket_m = (video_id // 1_000_000) * 1_000_000
    bucket_k = (video_id // 1_000) * 1_000
    base = _base_from(value)
    url = f"{base}/api/json/video/86400/{bucket_m}/{bucket_k}/{video_id}.json"
    data = http_json(url)
    video = data.get("video") if isinstance(data, dict) else None
    if not isinstance(video, dict):
        raise ScraperError(f"No video found for id {video_id}")
    return video


def search_videos(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Return scene search results for *title* (site relevance order)."""
    if not title or not title.strip():
        return []
    params = f"86400/str/relevance/{max(1, int(limit))}/search.0.1.all....."
    url = f"{BASE}/api/videos2.php?params={params}&s={urllib.parse.quote(title)}"
    data = http_json(url)
    videos = data.get("videos") if isinstance(data, dict) else None
    return [v for v in videos if isinstance(v, dict)] if isinstance(videos, list) else []


def model_dir_from(value: Any) -> str:
    """Accept a model directory name or an upornia.com /models/ URL."""
    text = str(value).strip().strip("/")
    match = MODEL_PATH_RE.search(text)
    if match:
        return match.group(1)
    if MODEL_DIR_RE.match(text):
        return text
    raise ScraperError(f"Could not find an upornia model directory in {value!r}")


def fetch_model(value: Any) -> Dict[str, Any]:
    """Fetch the full JSON object for a model directory or URL."""
    directory = model_dir_from(value)
    base = _base_from(value)
    url = f"{base}/api/json/model/86400/{directory[:2].lower()}/{directory}.json"
    data = http_json(url)
    model = data.get("model") if isinstance(data, dict) else None
    if not isinstance(model, dict):
        raise ScraperError(f"No model found for {directory!r}")
    return model


def search_models(name: str) -> List[Dict[str, Any]]:
    """Return model suggestions for *name*."""
    if not name or not name.strip():
        return []
    url = f"{BASE}/api/suggester.php?c={urllib.parse.quote(name)}"
    data = http_json(url)
    models = data.get("models") if isinstance(data, dict) else None
    return [m for m in models if isinstance(m, dict)] if isinstance(models, list) else []


# ---------------------------------------------------------------------------
# Fragment conversion (Stash script-scraper shape)
# ---------------------------------------------------------------------------


def _slug_url(video: Dict[str, Any], base: str = BASE) -> str:
    """Return the canonical video URL used by the site's router."""
    video_id = video.get("video_id") or ""
    directory = str(video.get("dir") or "").strip("/")
    if directory:
        return f"{base}/videos/{video_id}/{directory}/"
    return f"{base}/videos/{video_id}/"


def _performers(video: Dict[str, Any]) -> List[Dict[str, str]]:
    models = video.get("models")
    if isinstance(models, dict):
        names = [
            item.get("title")
            for item in models.values()
            if isinstance(item, dict) and item.get("title")
        ]
    elif isinstance(models, str):
        names = [part.strip() for part in models.split(",")]
    else:
        names = []

    if not names:
        suggestions = video.get("models_suggested")
        if isinstance(suggestions, list):
            names = [str(name) for name in suggestions if name]

    seen = set()
    result = []
    for name in names:
        cleaned = name.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append({"name": cleaned})
    return result


def _tag_names(value: Any) -> List[str]:
    """Read tag/category names from the API's several shapes.

    Video JSON uses an id-keyed ``categories`` object, while search results
    carry a ``categories_data`` string such as ``hd|32|HD,pov|46|POV``.
    """
    if isinstance(value, dict):
        return [
            str(item.get("title"))
            for item in value.values()
            if isinstance(item, dict) and item.get("title")
        ]
    if isinstance(value, list):
        return [
            str(item.get("title") if isinstance(item, dict) else item)
            for item in value
            if (isinstance(item, dict) and item.get("title")) or isinstance(item, str)
        ]
    if isinstance(value, str):
        names = []
        for part in value.split(","):
            part = part.strip()
            if not part:
                continue
            # categories_data entries are "dir|id|Title".
            names.append(part.rsplit("|", 1)[-1].strip())
        return names
    return []


def _tags(video: Dict[str, Any]) -> List[Dict[str, str]]:
    """Collect the video's categories and tags into one deduplicated list."""
    names: List[str] = []
    for key in ("categories", "tags", "categories_data"):
        names.extend(_tag_names(video.get(key)))

    seen = set()
    result = []
    for name in names:
        cleaned = name.strip()
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            result.append({"name": cleaned})
    return result


def _ignored_studio(name: Any, directory: Any) -> bool:
    return (
        str(name or "").strip().casefold() in IGNORED_STUDIO_NAMES
        or str(directory or "").strip().casefold() in IGNORED_STUDIO_DIRS
    )


def _studio(
        video: Dict[str, Any], base: str = BASE) -> Optional[Dict[str, str]]:
    channel = video.get("channel")
    if isinstance(channel, dict) and channel.get("title"):
        name = str(channel["title"]).strip()
        directory = str(channel.get("dir") or "").strip()
        if not _ignored_studio(name, directory):
            studio = {"name": name}
            if directory:
                studio["url"] = f"{base}/channel/{directory}/"
            return studio

    name = (
        video.get("content_source_name")
        or video.get("source_title")
    )
    directory = (
        video.get("content_source_dir")
        or video.get("source_dir")
    )
    if name and not _ignored_studio(name, directory):
        studio = {"name": str(name)}
        if directory:
            studio["url"] = f"{base}/channel/{directory}/"
        return studio

    return None


def _date(value: Any) -> Optional[str]:
    if not value or not isinstance(value, str):
        return None
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", value.strip())
    return match.group(1) if match else None


def _parse_duration(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    match = re.match(r"^(?:(\d+):)?(\d{1,2}):(\d{2})$", text)
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return (int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds))


def scene_fragment(
        video: Dict[str, Any], base: str = BASE) -> Dict[str, Any]:
    """Convert a Upornia API video object into a Stash scene fragment."""
    title = (video.get("title") or "").strip()
    if not title:
        raise ScraperError("Video has no title")

    fragment: Dict[str, Any] = {
        "title": title,
        "url": _slug_url(video, base),
        "date": _date(video.get("post_date")),
        "image": video.get("thumb") or video.get("thumbsrc") or video.get("scr"),
        "duration": _parse_duration(video.get("duration")),
        "details": (video.get("description") or "").strip() or None,
        "studio": _studio(video, base),
        "performers": _performers(video),
        "tags": _tags(video),
    }
    return _without_empty(fragment)


def parse_birthdate(value: Any) -> Optional[str]:
    """Parse Upornia's '31 December, 1993' (or ISO) into YYYY-MM-DD."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    for fmt in ("%d %B, %Y", "%d %b, %Y", "%Y-%m-%d", "%d %B %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def performer_fragment(
        model: Dict[str, Any], base: str = BASE) -> Dict[str, Any]:
    """Convert an upornia API model object into a Stash performer fragment."""
    name = (model.get("title") or "").strip()
    if not name:
        raise ScraperError("Model has no name")

    ethnicity = ETHNICITY_MAP.get(str(model.get("race") or "").strip().lower())
    country = (model.get("country") or "").strip().upper() or None

    fragment: Dict[str, Any] = {
        "name": name,
        "url": (
            f"{base}/models/{model['dir']}/" if model.get("dir") else None
        ),
        "aliases": (model.get("alias") or "").strip() or None,
        "gender": (model.get("gender") or "").strip() or None,
        "birthdate": parse_birthdate(model.get("birth_date")),
        "ethnicity": ethnicity,
        "country": country,
        "height": _as_int(model.get("height")),
        "weight": _as_int(model.get("weight")),
        "measurements": (model.get("measurements") or "").strip() or None,
        "tattoos": (model.get("tattoo_description") or "").strip() or None,
        "piercings": (model.get("piercing_description") or "").strip() or None,
        "image": model.get("img") or model.get("screenshot1") or None,
        "details": (model.get("description") or "").strip() or None,
    }
    return _without_empty(fragment)


def _as_int(value: Any) -> Optional[str]:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return str(number) if number > 0 else None


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# Title matching
# ---------------------------------------------------------------------------


def clean_title(value: str) -> str:
    """Strip site branding and downloader suffix noise from a title."""
    text = SITE_NOISE_RE.sub(" ", value or "")
    text = " ".join(text.split())
    text = EDGE_SEPARATORS_RE.sub("", text)
    return text.strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def pick_best(videos: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    """Pick the exact title match, then a prefix match, else the first result."""
    candidates = [video for video in videos if isinstance(video, dict)]
    if not candidates:
        return None

    wanted = normalize_title(title)
    if not wanted:
        return candidates[0]

    for video in candidates:
        if normalize_title(str(video.get("title") or "")) == wanted:
            return video

    for video in candidates:
        candidate = normalize_title(str(video.get("title") or ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return video

    return candidates[0]


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    """Search by (full) title and return the best matching scene fragment."""
    cleaned = clean_title(EXTENSION_RE.sub("", (title or "").strip()))
    if not cleaned:
        return None
    best = pick_best(search_videos(cleaned, limit=limit), cleaned)
    return scene_fragment(best) if best else None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        url = payload.get("url", "")
        if not is_upornia_url(url):
            return {}
        return scene_fragment(fetch_video(url), base=_base_from(url))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        name = clean_title(name) or name
        return [scene_fragment(video) for video in search_videos(name, limit=20)]

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        # The fragment carries the scene's URL for whatever site it came
        # from; only take it as an upornia id when the host is upornia.com
        # or upornia.tube.
        if url and is_upornia_url(url) and VIDEO_PATH_RE.search(str(url)):
            return scene_fragment(fetch_video(url), base=_base_from(url))

        title = payload.get("title") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = os.path.basename(str(files[0].get("path") or ""))
        fragment = scene_for_title(str(title))
        return fragment or {}

    if action == "performerByURL":
        url = payload.get("url", "")
        return performer_fragment(fetch_model(url), base=_base_from(url))

    if action == "performerByName":
        name = payload.get("name") or ""
        results = []
        for model in search_models(name)[:20]:
            entry: Dict[str, Any] = {"name": model.get("title")}
            if model.get("dir"):
                entry["url"] = f"{BASE}/models/{model['dir']}/"
            if entry["name"]:
                results.append(entry)
        return results

    if action == "performerByFragment":
        url = payload.get("url")
        if url and is_upornia_url(url) and MODEL_PATH_RE.search(str(url)):
            return performer_fragment(fetch_model(url), base=_base_from(url))

        name = payload.get("name") or ""
        models = search_models(name)
        best = pick_best(models, name)
        if not best or not best.get("dir"):
            return {}
        return performer_fragment(fetch_model(best["dir"]))

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(
        scene_fragment(fetch_video(args.target), base=_base_from(args.target)),
        indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_videos(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best(results, query)
    rows = []
    for video in results:
        rows.append(
            {
                "video_id": video.get("video_id"),
                "title": video.get("title"),
                "url": _slug_url(video),
                "date": _date(video.get("post_date")),
                "performers": [
                    item["name"] for item in _performers(video)
                ],
                "studio": (_studio(video) or {}).get("name"),
                "best_match": video is best,
            }
        )
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_model(args: argparse.Namespace) -> int:
    print(json.dumps(
        performer_fragment(fetch_model(args.target), base=_base_from(args.target)),
        indent=2, ensure_ascii=False))
    return 0


def _cmd_models(args: argparse.Namespace) -> int:
    models = search_models(args.name)
    if not models:
        print("No matches.", file=sys.stderr)
        return 1
    rows = [
        {
            "model_id": model.get("model_id"),
            "name": model.get("title"),
            "url": f"{BASE}/models/{model['dir']}/" if model.get("dir") else None,
        }
        for model in models[: args.limit]
    ]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        raise ScraperError(f"Could not read {args.input}: {exc}") from exc

    out = sys.stdout if args.out in (None, "-") else open(args.out, "w", encoding="utf-8")
    ok = 0
    failed = 0
    try:
        for target in targets:
            if target.startswith("#"):
                continue
            try:
                fragment = scene_fragment(fetch_video(target))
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
        description="Scrape upornia.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: UPORNIA_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
        ),
    )
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL",
            "sceneByName",
            "sceneByFragment",
            "sceneByQueryFragment",
            "performerByURL",
            "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout",
    )
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL or id")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by (full) title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    model = sub.add_parser("model", help="Print a performer fragment for a URL or dir")
    model.add_argument("target")
    model.set_defaults(func=_cmd_model)

    models = sub.add_parser("models", help="Search performers by name")
    models.add_argument("name")
    models.add_argument("--limit", type=int, default=20)
    models.set_defaults(func=_cmd_models)

    batch = sub.add_parser("batch", help="Scrape many scene URLs/ids into JSONL")
    batch.add_argument("input", help="Text file with one URL/id per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


def _index_entries(_index_url, _timeout, limit, kind):
    """Return the latest scenes from the site's KVS JSON listing API."""
    return kvs_index_entries(http_json, lambda video: _slug_url(video), BASE, limit, kind)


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
    except BrokenPipeError:  # e.g. piped into head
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

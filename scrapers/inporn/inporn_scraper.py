#!/usr/bin/env python3
"""Scrape scene and performer metadata from inporn.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``model``, ``models``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

inporn.com is a JavaScript single-page app whose data comes from a public JSON
API, so this script never renders the page. No third-party Python packages are
required.

Proxy support follows the environment Stash runs in: ``INPORN_PROXY`` (or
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
import time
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

BASE = "https://inporn.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
# Checked in order; the first non-empty value wins.
PROXY_ENV_VARS = (
    "INPORN_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
# Keep a stalled request inside the orchestrator's 45 s per-scraper budget:
# a page normally answers in a few seconds, and a second request may follow.
TIMEOUT = 20

VIDEO_PATH_RE = re.compile(r"/(?:video|videos|embed)/(?P<id>\d+)")
MODEL_PATH_RE = re.compile(r"/pornstar/(?P<dir>[^/?#]+)")
MODEL_DIR_RE = re.compile(r"^[A-Za-z0-9._-]+$")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
BRACKETED_ID_RE = re.compile(r"(?i)\s*[\[\(\{]\s*\d{3,12}\s*[\]\)\}]\s*")

# Site branding and suffix noise that downloaders append to file names.
# Removed before searching so "Scene - InPorn.com - XXX Videos" matches "Scene".
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:in[\s\-]?porn\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")

# inporn uses this clickbait channel for reuploaded clips; it is not a studio.
IGNORED_STUDIO_NAMES = {"full video", "get full video"}
IGNORED_STUDIO_DIRS = {"full-premium-video"}

GENDER_MAP = {
    "1": "Male",
    "male": "Male",
    "man": "Male",
    "2": "Female",
    "female": "Female",
    "woman": "Female",
    "3": "Transgender Female",
    "shemale": "Transgender Female",
    "trans": "Transgender Female",
    "transgender": "Transgender Female",
    "transgender female": "Transgender Female",
    "transgender male": "Transgender Male",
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

HAIR_MAP = {
    "1": "Brunette",
    "2": "Black",
    "3": "Red",
    "4": "Brown",
    "5": "Blonde",
}

EYE_MAP = {
    "1": "Blue",
    "2": "Gray",
    "3": "Green",
    "4": "Amber",
    "5": "Brown",
    "6": "Hazel",
    "7": "Black",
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
            "INPORN_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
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
            "Set INPORN_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is blocked "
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


def _transient_error(exc: ScraperError) -> bool:
    text = str(exc).casefold()
    return any(marker in text for marker in (
        "http 429", "http 500", "http 502", "http 503", "http 504",
        "returned error: 503", "timed out", "timeout",
        "temporary failure", "connection reset", "tls connect error",
    ))


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    """GET *url* and decode JSON, using the configured proxy when present."""
    # An explicit --proxy/proxy argument wins over NO_PROXY, like curl --proxy.
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    def fetch_once() -> Any:
        if proxy:
            # curl handles HTTP(S) and SOCKS proxies, including credentials.
            if shutil.which("curl"):
                return _curl_json(url, proxy)
            if proxy.lower().startswith("socks"):
                raise ScraperError(
                    "curl is required for SOCKS proxies; install curl or "
                    "unset the proxy environment variables"
                )
            return _urllib_json(url, proxy)
        return _urllib_json(url, None)

    last = None
    for attempt in range(3):
        try:
            return fetch_once()
        except ScraperError as exc:
            last = exc
            if attempt >= 2 or not _transient_error(exc):
                raise
            time.sleep(1.0 + attempt)
    raise last or ScraperError(f"Request failed for {url}")


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> int:
    """Accept a video id (int/str) or an inporn.com video/embed URL."""
    text = str(value).strip()
    if text.isdigit():
        return int(text)

    match = VIDEO_PATH_RE.search(text)
    if match:
        return int(match.group("id"))

    raise ScraperError(f"Could not find an inporn video id in {value!r}")


def fetch_video(value: Any) -> Dict[str, Any]:
    """Fetch the full JSON object for a video id or URL."""
    video_id = video_id_from(value)
    bucket_m = (video_id // 1_000_000) * 1_000_000
    bucket_k = (video_id // 1_000) * 1_000
    url = f"{BASE}/api/json/video/86400/{bucket_m}/{bucket_k}/{video_id}.json"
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
    """Accept a model directory name or an inporn.com /pornstar/ URL."""
    text = str(value).strip().strip("/")
    match = MODEL_PATH_RE.search(text)
    if match:
        return match.group("dir")
    if text and "/" not in text and MODEL_DIR_RE.match(text):
        return text
    raise ScraperError(f"Could not find an inporn performer in {value!r}")


def fetch_model(value: Any) -> Dict[str, Any]:
    """Fetch the full JSON object for a performer directory or URL."""
    directory = model_dir_from(value)
    url = f"{BASE}/api/json/model/86400/{directory[:2]}/{directory}.json"
    data = http_json(url)
    model = data.get("model") if isinstance(data, dict) else None
    if not isinstance(model, dict):
        raise ScraperError(f"No performer found for {directory!r}")
    return model


def search_models(name: str) -> List[Dict[str, Any]]:
    """Return performer suggestions for *name*."""
    if not name or not name.strip():
        return []
    url = f"{BASE}/api/suggester.php?c={urllib.parse.quote(name)}"
    data = http_json(url)
    models = data.get("models") if isinstance(data, dict) else None
    return [m for m in models if isinstance(m, dict)] if isinstance(models, list) else []


# ---------------------------------------------------------------------------
# Fragment conversion (Stash script-scraper shape)
# ---------------------------------------------------------------------------


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


def _titles(value: Any) -> List[str]:
    """Return titles from an id-keyed object, a list or a CSV string."""
    raw: List[Any]
    if isinstance(value, dict):
        raw = [
            item.get("title") if isinstance(item, dict) else item
            for item in value.values()
        ]
    elif isinstance(value, list):
        raw = [
            item.get("title") if isinstance(item, dict) else item
            for item in value
        ]
    elif isinstance(value, str):
        raw = [part.strip() for part in value.split(",")]
    else:
        raw = []

    names = []
    seen = set()
    for item in raw:
        name = str(item or "").strip()
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)
    return names


def _suggested_names(value: Any) -> List[str]:
    if isinstance(value, dict):
        raw: Iterable[Any] = value.values()
    elif isinstance(value, list):
        raw = value
    else:
        raw = []

    names = []
    seen = set()
    for item in raw:
        if isinstance(item, dict):
            item = item.get("title") or item.get("name")
        name = str(item or "").strip()
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)
    return names


def _performers(video: Dict[str, Any]) -> List[Dict[str, str]]:
    names = _titles(video.get("models"))
    if not names:
        names = _suggested_names(video.get("models_suggested"))
    return [{"name": name} for name in names]


def _tags(video: Dict[str, Any]) -> List[Dict[str, str]]:
    """Combine categories and tags; most inporn scenes only have categories."""
    names = []
    seen = set()
    for field in ("categories", "tags"):
        for name in _titles(video.get(field)):
            if name.casefold() not in seen:
                seen.add(name.casefold())
                names.append(name)
    return [{"name": name} for name in names]


def _ignored_studio(name: Any, directory: Any) -> bool:
    return (
        str(name or "").strip().casefold() in IGNORED_STUDIO_NAMES
        or str(directory or "").strip().casefold() in IGNORED_STUDIO_DIRS
    )


def _studio_candidate(name: Any, directory: Any) -> Optional[Dict[str, str]]:
    name = str(name or "").strip()
    directory = str(directory or "").strip().strip("/")
    if not name or _ignored_studio(name, directory):
        return None

    studio = {"name": name}
    if directory:
        studio["url"] = f"{BASE}/pornsite/{directory}/"
    return studio


def _studio(video: Dict[str, Any]) -> Optional[Dict[str, str]]:
    channel = video.get("channel")
    if isinstance(channel, dict):
        studio = _studio_candidate(channel.get("title"), channel.get("dir"))
        if studio:
            return studio

    for name_key, dir_key in (
        ("content_source_name", "content_source_dir"),
        ("source_title", "source_dir"),
    ):
        studio = _studio_candidate(video.get(name_key), video.get(dir_key))
        if studio:
            return studio

    return None


def _date(value: Any) -> Optional[str]:
    if not value or not isinstance(value, str):
        return None
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", value.strip())
    return match.group(1) if match else None


def _duration_seconds(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None

    total = 0
    for part in str(value).strip().split(":"):
        try:
            total = total * 60 + int(part)
        except ValueError:
            return None
    return total or None


def _slug_url(video: Dict[str, Any]) -> str:
    video_id = video.get("video_id") or ""
    directory = str(video.get("dir") or "").strip("/")
    if directory:
        return f"{BASE}/video/{video_id}/{directory}/"
    return f"{BASE}/video/{video_id}/"


def scene_fragment(video: Dict[str, Any]) -> Dict[str, Any]:
    """Convert an inporn API video object into a Stash scene fragment."""
    title = str(video.get("title") or "").strip()
    if not title:
        raise ScraperError("Video has no title")

    fragment: Dict[str, Any] = {
        "title": title,
        "url": _slug_url(video),
        "date": _date(video.get("post_date")),
        "image": video.get("thumb") or video.get("thumbsrc") or video.get("scr"),
        "details": str(video.get("description") or "").strip() or None,
        "duration": _duration_seconds(video.get("duration")),
        "studio": _studio(video),
        "performers": _performers(video),
        "tags": _tags(video),
    }
    return _without_empty(fragment)


def parse_birthdate(value: Any) -> Optional[str]:
    """Parse inporn's '31 December, 1993' (or ISO) into YYYY-MM-DD."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    for fmt in ("%d %B, %Y", "%d %b, %Y", "%Y-%m-%d", "%d %B %Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _mapped(value: Any, mapping: Dict[str, str]) -> Optional[str]:
    key = str(value or "").strip().casefold()
    return mapping.get(key)


def _body_art(model: Dict[str, Any], field: str) -> Optional[str]:
    description = str(model.get(f"{field}_description") or "").strip()
    if description and description.casefold() not in {"none", "no"}:
        return description
    if model.get(field) in (1, "1", True):
        return "Yes"
    return None


def performer_fragment(model: Dict[str, Any]) -> Dict[str, Any]:
    """Convert an inporn API model object into a Stash performer fragment."""
    name = str(model.get("title") or "").strip()
    if not name:
        raise ScraperError("Model has no name")

    country = str(model.get("country") or "").strip().upper()
    if len(country) != 2:
        country = ""

    measurements = str(model.get("measurements") or "").strip()

    fragment: Dict[str, Any] = {
        "name": name,
        "url": (
            f"{BASE}/pornstar/{model['dir']}/" if model.get("dir") else None
        ),
        "aliases": str(model.get("alias") or "").strip() or None,
        "gender": _mapped(model.get("gender"), GENDER_MAP),
        "birthdate": parse_birthdate(model.get("birth_date")),
        "ethnicity": _mapped(model.get("race"), ETHNICITY_MAP),
        "country": country or None,
        "hair_color": _mapped(model.get("hair"), HAIR_MAP),
        "eye_color": _mapped(model.get("eye"), EYE_MAP),
        "height": _as_int(model.get("height")),
        "weight": _as_int(model.get("weight")),
        "measurements": measurements or None,
        "tattoos": _body_art(model, "tattoo"),
        "piercings": _body_art(model, "piercing"),
        "image": model.get("img") or model.get("screenshot1") or None,
        "details": str(model.get("description") or "").strip() or None,
    }
    return _without_empty(fragment)


def _as_int(value: Any) -> Optional[str]:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return str(number) if number > 0 else None


# ---------------------------------------------------------------------------
# Title and filename matching
# ---------------------------------------------------------------------------


def clean_title(value: str) -> str:
    """Strip paths, extensions, ids and site branding from a title/filename."""
    text = re.split(r"[\\/]", str(value or "").strip())[-1]
    text = EXTENSION_RE.sub("", text)
    text = BRACKETED_ID_RE.sub(" ", text)
    text = SITE_NOISE_RE.sub(" ", text)
    # Dots inside titles are usually separators, not sentence punctuation.
    text = re.sub(r"(?<=[A-Za-z0-9])\.(?=[A-Za-z0-9])", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def filename_video_id(value: str) -> Optional[int]:
    """Extract an inporn video id from a downloaded file name."""
    base = re.split(r"[\\/]", str(value or ""))[-1]
    patterns = (
        # yt-dlp's default "<title> [<id>].mp4"
        r"\[(\d{3,12})\]",
        # JDownloader's "<id>_<title>.mp4"
        r"^(\d{4,12})[_\-. ]",
        # Titles that carry the id after the site name.
        r"(?i)\bin[\s\-]?porn[_\-. ]*(\d{3,12})\b",
    )
    for pattern in patterns:
        match = re.search(pattern, base)
        if match:
            return int(match.group(1))
    return None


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
    """Search by title and return the best matching scene fragment."""
    cleaned = clean_title(title)
    if not cleaned:
        return None
    best = pick_best(search_videos(cleaned, limit=limit), cleaned)
    return scene_fragment(best) if best else None


def scene_for_filename(value: str) -> Optional[Dict[str, Any]]:
    """Try an embedded video id first, then fall back to a title search."""
    video_id = filename_video_id(value)
    if video_id:
        try:
            return scene_fragment(fetch_video(video_id))
        except ScraperError:
            pass
    return scene_for_title(value)


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return scene_fragment(fetch_video(payload.get("url", "")))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        name = clean_title(name) or name
        return [scene_fragment(video) for video in search_videos(name, limit=20)]

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        if url and VIDEO_PATH_RE.search(str(url)):
            return scene_fragment(fetch_video(url))

        title = payload.get("title") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = os.path.basename(str(files[0].get("path") or ""))
        fragment = scene_for_filename(str(title))
        return fragment or {}

    if action == "performerByURL":
        return performer_fragment(fetch_model(payload.get("url", "")))

    if action == "performerByName":
        name = payload.get("name") or ""
        results = []
        for model in search_models(name)[:20]:
            entry: Dict[str, Any] = {"name": model.get("title")}
            if model.get("dir"):
                entry["url"] = f"{BASE}/pornstar/{model['dir']}/"
            if entry["name"]:
                results.append(entry)
        return results

    if action == "performerByFragment":
        url = payload.get("url")
        if url and MODEL_PATH_RE.search(str(url)):
            return performer_fragment(fetch_model(url))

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
    print(json.dumps(scene_fragment(fetch_video(args.target)), indent=2, ensure_ascii=False))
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
    print(json.dumps(performer_fragment(fetch_model(args.target)), indent=2, ensure_ascii=False))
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
            "url": f"{BASE}/pornstar/{model['dir']}/" if model.get("dir") else None,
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
        description="Scrape inporn.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: INPORN_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

#!/usr/bin/env python3
"""Scrape scene and performer metadata from Pornbox.

Pornbox (``pornbox.com``) is a GTFlix storefront. Its HTML pages are a
JavaScript shell, but the public JSON endpoints used by the site expose the
metadata directly:

* ``/contents/<id>`` for a scene
* ``/store/search?q=<query>&skip=0`` for scenes and models
* ``/model/info/<id>`` for a performer profile
* ``/store/trending`` for the listing used by ``--index``

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

The script defines both ``sceneByFragment`` and ``sceneByQueryFragment`` so
Stash's scene Scrape button and ``scrapeSingleScene`` both work. A miss returns
``{}`` rather than ``null``, which would panic Stash's fragment scraper.

Proxy support follows the environment Stash runs in: ``PORNBOX_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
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
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list

BASE = "https://pornbox.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "PORNBOX_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"^https?://(?:www\.)?pornbox\.com/application/watch-page/"
    r"(?P<id>\d+)(?:/|$|[?#])",
    re.IGNORECASE,
)
MODEL_PATH_RE = re.compile(
    r"^https?://(?:www\.)?pornbox\.com/application/model/"
    r"(?P<id>\d+)(?:/|$|[?#])",
    re.IGNORECASE,
)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_SUFFIX_RE = re.compile(
    r"(?:[\s\-–—|_.\[\]()]+)(?:porn\s*box(?:\.com)?)\s*$",
    re.IGNORECASE,
)
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
RESOLUTION_RE = re.compile(r"(?i)\b(?:2160p?|1080p?|720p?|480p?|360p?|4k|uhd)\b")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_.|:]+|[\s\-–—_.|:]+$")
BR_RE = re.compile(r"(?i)<\s*br\s*/?\s*>")
RUNTIME_RE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})")

# A trailing production code such as GP3561, SZ39 or Dtw 3128. The word list
# keeps ordinary title endings ("Part 12", "Anal 18") out.
CODE_SUFFIX_RE = re.compile(
    r"(?:^|[\s_.\-])([A-Za-z]{2,4})\s*(\d{2,4})\s*$")
CODE_BAD_WORDS = {
    "anal", "ass", "bbc", "cum", "deep", "disc", "dvd", "ep", "epi",
    "episode", "fuck", "gape", "gapes", "hard", "hd", "milf", "part",
    "porn", "scene", "sex", "teen", "vol", "xxx",
}

GENDER_MAP = {
    "female": "Female",
    "male": "Male",
    "gay": "Male",
    "shemale": "Transgender Female",
    "trans": "Transgender Female",
    "transgender": "Transgender Female",
    "transsexual": "Transgender Female",
}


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


def _headers(accept: str) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }


def _curl_text(url: str, proxy: str, accept: str) -> str:
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", f"Accept: {accept}",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "PORNBOX_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        status = None
        match = re.search(r"returned error: (\d{3})", detail)
        if match:
            status = int(match.group(1))
        raise ScraperError(f"Request failed for {url}: {detail}", status=status)
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str], accept: str) -> str:
    request = urllib.request.Request(url, headers=_headers(accept))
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
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set PORNBOX_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
        ) from exc
    return body.decode("utf-8", "replace")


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
    if exc.status in (429, 500, 502, 503, 504):
        return True
    text = str(exc).casefold()
    return any(marker in text for marker in (
        "http 429", "http 500", "http 502", "http 503", "http 504",
        "returned error: 503", "timed out", "timeout",
        "temporary failure", "connection reset", "tls connect error",
    ))


def http_text(url: str, proxy: Optional[str] = None,
              accept: str = "application/json,text/html") -> str:
    """GET *url* as text, using the configured proxy when present."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    def fetch_once() -> str:
        if proxy:
            if shutil.which("curl"):
                return _curl_text(url, proxy, accept)
            if proxy.lower().startswith("socks"):
                raise ScraperError(
                    "curl is required for SOCKS proxies; install curl or "
                    "unset the proxy environment variables"
                )
            return _urllib_text(url, proxy, accept)
        return _urllib_text(url, None, accept)

    last = None
    for attempt in range(3):
        try:
            return fetch_once()
        except ScraperError as exc:
            last = exc
            if exc.status == 404:
                raise
            if attempt >= 2 or not _transient_error(exc):
                raise
            time.sleep(1.5 * (attempt + 1))
    raise last  # pragma: no cover - loop always returns or raises


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    body = http_text(url, proxy, accept="application/json")
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}") from exc


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean(value: Any) -> str:
    return html.unescape(" ".join(str(value or "").split())).strip()


def _clean_details(value: Any) -> str:
    text = str(value or "")
    if text.strip().casefold() == "none":
        return ""
    text = BR_RE.sub("\n", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _extract_code(value: str) -> Optional[str]:
    match = CODE_SUFFIX_RE.search(value or "")
    if not match:
        return None
    word = match.group(1).casefold()
    if word in CODE_BAD_WORDS:
        return None
    return (match.group(1) + match.group(2)).upper()


def clean_title(value: str) -> str:
    """Strip extensions, resolution tokens and site branding from a title."""
    text = EXTENSION_RE.sub("", str(value or ""))
    text = text.replace("_", " ").replace(".", " ")
    text = SITE_SUFFIX_RE.sub("", text)
    text = RESOLUTION_RE.sub(" ", text)
    text = " ".join(text.split())
    text = EDGE_SEPARATORS_RE.sub("", text)
    return text.strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def scene_id_from(value: Any) -> Optional[str]:
    match = SCENE_PATH_RE.search(str(value or "").strip())
    return match.group("id") if match else None


def model_id_from(value: Any) -> Optional[str]:
    match = MODEL_PATH_RE.search(str(value or "").strip())
    return match.group("id") if match else None


def scene_url(scene_id: Any) -> str:
    return f"{BASE}/application/watch-page/{scene_id}"


def model_url(model_id: Any) -> str:
    return f"{BASE}/application/model/{model_id}"


def _parse_date(value: Any) -> Optional[str]:
    """Convert an ISO/epoch timestamp to the site's CET calendar date."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        stamp = dt.datetime.fromtimestamp(value / 1000.0, tz=dt.timezone.utc)
    else:
        text = str(value).strip()
        if text.isdigit():
            stamp = dt.datetime.fromtimestamp(
                int(text) / 1000.0, tz=dt.timezone.utc)
        else:
            try:
                stamp = dt.datetime.fromisoformat(
                    text[:-1] + "+00:00" if text.endswith("Z") else text)
            except ValueError:
                return None
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=dt.timezone.utc)
    # Pornbox stores midnight CET as 23:00Z on the previous day.
    stamp = stamp.astimezone(dt.timezone.utc) + dt.timedelta(hours=2)
    return stamp.strftime("%Y-%m-%d")


def _parse_duration(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    match = RUNTIME_RE.fullmatch(text)
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)


def _image_from(data: Dict[str, Any]) -> Optional[str]:
    poster = str(data.get("player_poster") or "").strip()
    if poster:
        return poster
    thumbnail = data.get("thumbnail")
    if isinstance(thumbnail, dict):
        for key in ("large", "list", "mosaic", "small"):
            value = str(thumbnail.get(key) or "").strip()
            if value:
                return value
    elif isinstance(thumbnail, str) and thumbnail.strip():
        return thumbnail.strip()
    headshot = str(data.get("headshot") or "").strip()
    if headshot:
        return headshot
    best = str(data.get("best_screenshot") or "").strip()
    return best or None


def _studio_from(data: Dict[str, Any]) -> Optional[str]:
    studio = _clean(data.get("studio"))
    if studio:
        return studio
    for item in data.get("studios") or []:
        if isinstance(item, dict):
            name = _clean(item.get("name"))
            if name:
                return name
    return None


def _performers_from(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    performers: List[Dict[str, Any]] = []
    seen = set()
    for key in ("models", "male_models"):
        for item in data.get(key) or []:
            if not isinstance(item, dict):
                continue
            name = _clean(item.get("model_name") or item.get("name"))
            if not name:
                continue
            model_id = item.get("model_id") or item.get("id")
            marker = (str(model_id), name.casefold()) if model_id else (
                name.casefold(),)
            if marker in seen:
                continue
            seen.add(marker)
            entry: Dict[str, Any] = {"name": name}
            if model_id:
                entry["urls"] = [model_url(model_id)]
            sex = str(item.get("sex") or "").strip().casefold()
            gender = GENDER_MAP.get(sex)
            if gender:
                entry["gender"] = gender
            performers.append(entry)
    return performers


def _tag_names(names: Iterable[Any]) -> List[str]:
    result = []
    for name in names:
        value = _clean(name)
        if value:
            result.append(value)
    return result


def scene_fragment_from_json(data: Any, page_url: Optional[str] = None
                             ) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise ScraperError("Unexpected scene response")
    title = _clean(data.get("scene_name") or data.get("customName"))
    if not title:
        raise ScraperError("Scene has no title")
    scene_id = data.get("id") or data.get("content_id")
    if not scene_id and page_url:
        scene_id = scene_id_from(page_url)
    if not scene_id:
        raise ScraperError("Scene has no id")

    canonical = scene_url(scene_id)
    if page_url and scene_id_from(page_url):
        canonical = page_url.split("?", 1)[0].split("#", 1)[0]

    code = _extract_code(title)
    date = _parse_date(data.get("publish_date") or data.get("release_date"))
    details = _clean_details(data.get("small_description"))
    if details and details.casefold() == title.casefold():
        details = ""
    studio = _studio_from(data)
    performers = _performers_from(data)
    tags = [
        _clean(item.get("niche") or item.get("name"))
        for item in data.get("niches") or []
        if isinstance(item, dict)
    ]
    tags = [tag for tag in tags if tag]
    image = _image_from(data)
    duration = _parse_duration(data.get("runtime"))

    fragment: Dict[str, Any] = {
        "title": title,
        "urls": [canonical],
    }
    if code:
        fragment["code"] = code
    if date:
        fragment["date"] = date
    if duration:
        fragment["duration"] = duration
    if details:
        fragment["details"] = details
    if studio:
        fragment["studio"] = {"name": studio}
    if performers:
        fragment["performers"] = performers
    if tags:
        fragment["tags"] = normalise_tag_list(tags)
    if image:
        fragment["image"] = image
    return fragment


def performer_fragment_from_json(data: Any, page_url: Optional[str] = None
                                 ) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise ScraperError("Unexpected performer response")
    name = _clean(data.get("name"))
    if not name:
        raise ScraperError("Performer has no name")
    model_id = data.get("model_id") or data.get("id")
    if not model_id and page_url:
        model_id = model_id_from(page_url)
    if not model_id:
        raise ScraperError("Performer has no id")

    canonical = model_url(model_id)
    if page_url and model_id_from(page_url):
        canonical = page_url.split("?", 1)[0].split("#", 1)[0]

    fragment: Dict[str, Any] = {
        "name": name,
        "urls": [canonical],
    }
    sex = str(data.get("sex") or "").strip().casefold()
    gender = GENDER_MAP.get(sex)
    if gender:
        fragment["gender"] = gender

    nationalities = data.get("nationality") or []
    if isinstance(nationalities, list):
        for item in nationalities:
            if not isinstance(item, dict):
                continue
            country = _clean(item.get("name") or item.get("nationality"))
            if country:
                fragment["country"] = country
                break
    else:
        country = _clean(nationalities)
        if country:
            fragment["country"] = country

    aliases = []
    seen_aliases = {name.casefold()}
    for alias in data.get("stage_name") or []:
        value = _clean(alias)
        if value and value.casefold() not in seen_aliases:
            seen_aliases.add(value.casefold())
            aliases.append(value)
    if aliases:
        fragment["aliases"] = ", ".join(aliases)

    tags = [
        _clean(item.get("name") or item.get("niche"))
        for item in data.get("niches") or []
        if isinstance(item, dict)
    ]
    tags = [tag for tag in tags if tag]
    if tags:
        fragment["tags"] = normalise_tag_list(tags)

    image = _image_from(data)
    if image:
        fragment["image"] = image
    return fragment


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------


def scene_fragment_by_id(scene_id: Any) -> Dict[str, Any]:
    data = http_json(f"{BASE}/contents/{scene_id}")
    return scene_fragment_from_json(data, scene_url(scene_id))


def scene_fragment(url: str) -> Dict[str, Any]:
    scene_id = scene_id_from(url)
    if not scene_id:
        raise ScraperError(f"Not a Pornbox scene URL: {url}")
    data = http_json(f"{BASE}/contents/{scene_id}")
    return scene_fragment_from_json(data, url)


def performer_fragment_by_id(model_id: Any) -> Dict[str, Any]:
    data = http_json(f"{BASE}/model/info/{model_id}")
    return performer_fragment_from_json(data, model_url(model_id))


def performer_fragment(url: str) -> Dict[str, Any]:
    model_id = model_id_from(url)
    if not model_id:
        raise ScraperError(f"Not a Pornbox model URL: {url}")
    data = http_json(f"{BASE}/model/info/{model_id}")
    return performer_fragment_from_json(data, url)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def _search_payload(query: str, skip: int = 0) -> Dict[str, Any]:
    query = " ".join(str(query or "").split())
    if not query:
        return {}
    params = urllib.parse.urlencode({"q": query, "skip": max(0, int(skip))})
    data = http_json(f"{BASE}/store/search?{params}")
    return data if isinstance(data, dict) else {}


def _search_contents(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    content = data.get("content") or {}
    rows = content.get("contents") if isinstance(content, dict) else None
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    data = _search_payload(query)
    scenes = []
    seen = set()
    for item in _search_contents(data):
        scene_id = item.get("id") or item.get("content_id")
        title = _clean(item.get("scene_name") or item.get("customName"))
        if not scene_id or not title:
            continue
        key = str(scene_id)
        if key in seen:
            continue
        seen.add(key)
        scenes.append({
            "id": str(scene_id),
            "name": title,
            "url": scene_url(scene_id),
            "data": item,
        })
        if len(scenes) >= limit:
            break
    return scenes


def search_models(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    data = _search_payload(name)
    rows = data.get("model")
    if not isinstance(rows, list):
        return []
    models = []
    seen = set()
    for item in rows:
        if not isinstance(item, dict):
            continue
        model_id = item.get("model_id") or item.get("id")
        model_name = _clean(item.get("name"))
        if not model_id or not model_name:
            continue
        key = str(model_id)
        if key in seen:
            continue
        seen.add(key)
        models.append({
            "id": key,
            "name": model_name,
            "url": model_url(model_id),
            "image": _image_from(item),
            "data": item,
        })
        if len(models) >= limit:
            break
    return models


def title_similarity(candidate: str, title: str) -> float:
    left = normalize_title(candidate)
    right = normalize_title(title)
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def _rounds(terms: Iterable[Dict[str, Any]], title: str,
            code: Optional[str]) -> List[Tuple[float, Dict[str, Any]]]:
    scored = []
    for term in terms:
        name = str(term.get("name") or "")
        score = title_similarity(name, title)
        if code and _extract_code(name) == code:
            score = max(score, 0.99)
        scored.append((score, term))
    return sorted(scored, key=lambda item: item[0], reverse=True)


def pick_best(terms: Iterable[Dict[str, Any]], title: str,
              code: Optional[str] = None) -> Optional[Dict[str, Any]]:
    scored = _rounds(terms, title, code)
    if not scored:
        return None
    best_score, best = scored[0]
    if best_score < 0.62:
        return None
    if (len(scored) > 1 and scored[1][0] >= 0.62
            and abs(best_score - scored[1][0]) < 0.02
            and not (code and _extract_code(str(best.get("name") or "")) == code)):
        return None
    return best


def title_query_variants(title: str) -> List[str]:
    """Progressively shorter, punctuation-free search queries."""
    base = clean_title(title)
    words = re.sub(r"[^\w\s]+", " ", base, flags=re.UNICODE).split()
    candidates = [base, " ".join(words)]
    for size in (12, 10, 8, 6, 4):
        if len(words) > size:
            candidates.append(" ".join(words[:size]))
    seen, result = set(), []
    for query in candidates:
        key = query.casefold()
        if query and key not in seen:
            seen.add(key)
            result.append(query)
    return result


def search_scenes_ranked(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search by title/code and return scenes ordered by title similarity."""
    cleaned = clean_title(title)
    if not cleaned:
        return []
    code = _extract_code(cleaned)

    queries: List[str] = []
    if code:
        queries.append(code)
    queries += title_query_variants(cleaned)

    collected: Dict[str, Dict[str, Any]] = {}
    for query in queries:
        terms = search_scenes(query, limit=limit)
        for term in terms:
            key = str(term.get("id") or term.get("url") or "")
            if key and key not in collected:
                collected[key] = term
        if pick_best(terms, cleaned, code) is not None:
            break
    scored = _rounds(collected.values(), cleaned, code)
    return [term for _score, term in scored]


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    """Search by title (and trailing code) and return the best scene."""
    cleaned = clean_title(title)
    if not cleaned:
        return None
    code = _extract_code(cleaned)

    queries: List[str] = []
    if code:
        queries.append(code)
    queries += title_query_variants(cleaned)

    for query in queries:
        best = pick_best(search_scenes(query), cleaned, code)
        if not best:
            continue
        try:
            return scene_fragment_by_id(best.get("id"))
        except ScraperError:
            continue
    return None


def scene_for_filename(value: Any) -> Optional[Dict[str, Any]]:
    text = str(value or "").strip()
    if not text:
        return None
    return scene_for_title(os.path.basename(text))


def _pick_model(models: Iterable[Dict[str, Any]], name: str
                ) -> Optional[Dict[str, Any]]:
    wanted = normalize_title(name)
    rows = list(models)
    for model in rows:
        if normalize_title(str(model.get("name") or "")) == wanted:
            return model
    return pick_best(rows, name)


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    models = search_models(name)
    best = _pick_model(models, name)
    if not best:
        return None
    try:
        return performer_fragment_by_id(best.get("id"))
    except ScraperError:
        return None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _minimal_scene(term: Dict[str, Any]) -> Dict[str, Any]:
    data = term.get("data") if isinstance(term.get("data"), dict) else term
    title = _clean(data.get("scene_name") or data.get("name"))
    scene_id = data.get("id") or data.get("content_id") or term.get("id")
    result: Dict[str, Any] = {
        "title": title,
        "urls": [scene_url(scene_id) if scene_id else str(term.get("url") or "")],
    }
    image = _image_from(data)
    if image:
        result["image"] = image
    return result


def _minimal_performer(term: Dict[str, Any]) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "name": str(term.get("name") or ""),
        "urls": [str(term.get("url") or "")],
    }
    image = term.get("image")
    if image:
        result["image"] = image
    return result


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if isinstance(url, str) and scene_id_from(url):
        return scene_fragment(url)

    urls = payload.get("urls")
    if isinstance(urls, list):
        for candidate in urls:
            if isinstance(candidate, str) and scene_id_from(candidate):
                return scene_fragment(candidate)

    title = payload.get("title") or ""
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    return scene_for_filename(title) or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if isinstance(url, str) and model_id_from(url):
        return performer_fragment(url)

    urls = payload.get("urls")
    if isinstance(urls, list):
        for candidate in urls:
            if isinstance(candidate, str) and model_id_from(candidate):
                return performer_fragment(candidate)

    name = str(payload.get("name") or payload.get("title") or "")
    if name:
        return performer_for_name(name) or {}
    return {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return scene_fragment(str(payload.get("url") or ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        results = []
        for term in search_scenes_ranked(name):
            try:
                results.append(scene_fragment_by_id(term.get("id")))
            except ScraperError:
                results.append(_minimal_scene(term))
            if len(results) >= 5:
                break
        return results

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)

    if action == "performerByURL":
        return performer_fragment(str(payload.get("url") or ""))

    if action == "performerByName":
        name = str(payload.get("name") or "")
        return [
            _minimal_performer(term)
            for term in search_models(name, limit=20)
        ]

    if action == "performerByFragment":
        return _performer_from_fragment(payload)

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# Index discovery
# ---------------------------------------------------------------------------


def _index_entries(index_url: str, _timeout: float, limit: Optional[int],
                   kind: str) -> List[Dict[str, str]]:
    if kind not in {"scene", "auto", "all"}:
        return []
    url = index_url or f"{BASE}/store/trending"
    data = http_json(url)
    if isinstance(data, dict):
        rows = data.get("contents")
        if not isinstance(rows, list):
            rows = (data.get("content") or {}).get("contents")
    else:
        rows = None
    if not isinstance(rows, list):
        return []
    entries = []
    seen = set()
    for item in rows:
        if not isinstance(item, dict):
            continue
        scene_id = item.get("id") or item.get("content_id")
        title = _clean(item.get("scene_name") or item.get("customName"))
        if not scene_id or not title:
            continue
        link = scene_url(scene_id)
        if link in seen:
            continue
        seen.add(link)
        entries.append({"url": link, "title": title})
        if limit and len(entries) >= limit:
            break
    return entries


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(scene_fragment(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_scenes(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best(results, query, _extract_code(query))
    rows = []
    for term in results:
        data = term.get("data") or {}
        rows.append({
            "scene_id": term.get("id"),
            "title": term.get("name"),
            "url": term.get("url"),
            "studio": data.get("studio"),
            "date": _parse_date(data.get("publish_date")),
            "best_match": term is best,
        })
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(performer_fragment(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    models = search_models(args.name, limit=args.limit)
    if not models:
        print("No matches.", file=sys.stderr)
        return 1
    rows = [
        {
            "model_id": model.get("id"),
            "name": model.get("name"),
            "url": model.get("url"),
        }
        for model in models
    ]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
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
                fragment = scene_fragment(target)
            except ScraperError as exc:
                failed += 1
                print(f"skip {target}: {exc}", file=sys.stderr)
                continue
            out.write(json.dumps(
                _stash_result(fragment), ensure_ascii=False) + "\n")
            ok += 1
    finally:
        if out is not sys.stdout:
            out.close()

    print(f"wrote {ok} scene(s), skipped {failed}", file=sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape Pornbox metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: PORNBOX_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title or code")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser("performer", help="Print a performer fragment for a URL")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)

    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


def _stash_result(value: Any) -> Any:
    """Normalise field names and tags for Stash JSON output.

    Stash's ``ScrapedScene.duration`` is an integer, so do not coerce numeric
    fields here (unlike movie duration and performer height/weight).
    """
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url" and "urls" not in value:
                if item not in (None, "", []):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "tags" and isinstance(item, list):
                result[key] = normalise_tag_list(item)
                continue
            result[key] = _stash_result(item)
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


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

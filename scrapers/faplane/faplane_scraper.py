#!/usr/bin/env python3
"""Scrape scene and performer metadata from faplane.com.

The site exposes a small public JSON API behind its Next.js frontend. The
video endpoint (``/api/v1/videos/<slug>``) returns the scene fields used by
Stash, and the model detail endpoint (``/api/v1/models/<slug>``) returns the
model name, bio, gender, country, avatar/cover URLs, counts and a ``stats``
mapping with height, weight, ethnicity, hair/eye colour, measurements and
similar fields. The model index (``/api/v1/models?limit=200&sort=name``) is
used when a name is not the plain slug.

Scene pages do not link their models, and the video object's ``performers``
list is always empty. Scene performers are therefore resolved from the model
names mentioned in the scene description or title: each candidate is looked up
in the model API and attached only when the API returns a model with the same
name. This is best effort, because the site does not publish an explicit
scene-to-model relation.

Two ways to use it:

* Standalone CLI (``scene``, ``performer``, ``search``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

Proxy support: ``FAPLANE_PROXY`` (or ``--proxy``), then the standard
``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
"""

from __future__ import annotations

import argparse
import difflib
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
from typing import Any, Dict, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://faplane.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "FAPLANE_PROXY",
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
TIMEOUT = 30

MODEL_PATH_RE = re.compile(r"/model/(?P<slug>[^/?#]+)/?", re.I)
SCENE_PATH_RE = re.compile(r"/video/(?P<id>\d+)/(?P<slug>[^/?#]+)", re.I)
NAME_RUN_RE = re.compile(r"[A-Z][A-Za-z'’.-]*(?:\s+[A-Z][A-Za-z'’.-]*)+")
MAX_NAME_LOOKUPS = 12
COUNTRY_ALIASES = {
    "us": "USA",
    "usa": "USA",
    "united states": "USA",
    "united states of america": "USA",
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


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-fsSL", "--max-time", str(TIMEOUT), "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: application/json,text/html;q=0.9",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise ScraperError(
            f"Request failed for {url}: {detail or proc.returncode}")
    return proc.stdout.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json,text/html;q=0.9",
    })
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            return response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set FAPLANE_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked.") from exc


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit:
        host = urllib.parse.urlsplit(url).hostname
        if host and urllib.request.proxy_bypass(host):
            proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError("curl is required for SOCKS proxies")
    return _urllib_text(url, proxy)


def _clean_text(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", _html.unescape(text)).strip()


def _abs_url(value: Any, base: str = BASE) -> str:
    text = _clean_text(value)
    return urllib.parse.urljoin(base, text) if text else ""


def _name_key(value: Any) -> str:
    return " ".join(re.sub(
        r"[^a-z0-9]+", " ", str(value or "").casefold()).split())


def _slugify(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").casefold()).strip("-")


def _country(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    if "," in text:
        text = text.rsplit(",", 1)[-1].strip()
    key = text.casefold()
    return COUNTRY_ALIASES.get(key, text)


def _cm(value: Any) -> Optional[str]:
    match = re.search(r"\((\d+(?:\.\d+)?)\s*cm\)", str(value or ""), re.I)
    if match:
        return str(int(float(match.group(1))))
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:cm)?\s*", str(value or ""),
                         re.I)
    return str(int(float(match.group(1)))) if match else None


def _kg(value: Any) -> Optional[str]:
    match = re.search(r"\((\d+(?:\.\d+)?)\s*kg\)", str(value or ""), re.I)
    if match:
        return str(int(float(match.group(1))))
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:kg)?\s*", str(value or ""),
                         re.I)
    return str(int(float(match.group(1)))) if match else None


def _gender(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    key = text.casefold().replace("_", " ")
    if key in {"female", "woman"}:
        return "Female"
    if key in {"male", "man"}:
        return "Male"
    if key in {"transgender female", "trans woman", "tswoman"}:
        return "Transgender Female"
    if key in {"transgender male", "trans man", "tsman"}:
        return "Transgender Male"
    if key in {"non binary", "nonbinary"}:
        return "Non-Binary"
    return text


def _field(stats: Dict[str, Any], *names: str) -> Optional[str]:
    lowered = {str(key).casefold(): value for key, value in stats.items()}
    for name in names:
        value = lowered.get(name.casefold())
        if value not in (None, ""):
            return _clean_text(value)
    return None


def _parse_stats(stats: Any) -> Dict[str, str]:
    if not isinstance(stats, dict):
        return {}
    result: Dict[str, str] = {}

    def put(key: str, value: Optional[str]) -> None:
        if value:
            result[key] = value

    put("gender", _gender(_field(stats, "Gender")))
    put("country", _country(_field(stats, "Birth Place", "Country")))
    put("ethnicity", _field(stats, "Ethnicity"))
    put("eye_color", _field(stats, "Eye Color", "Eye Colour"))
    put("hair_color", _field(stats, "Hair Color", "Hair Colour"))
    put("height", _cm(_field(stats, "Height")))
    put("weight", _kg(_field(stats, "Weight")))
    put("measurements", _field(stats, "Measurements"))
    put("fake_tits", _field(stats, "Fake Boobs", "Fake Tits"))
    put("tattoos", _field(stats, "Tattoos"))
    put("piercings", _field(stats, "Piercings"))

    career_start = _field(stats, "Career Start")
    career_end = _field(stats, "Career End")
    if career_start:
        match = re.search(r"\d{4}", career_start)
        if match:
            put("career_start", match.group(0))
    if career_end:
        match = re.search(r"\d{4}", career_end)
        if match:
            put("career_end", match.group(0))
    return result


def _model_url(slug: str) -> str:
    return f"{BASE}/model/{urllib.parse.quote(slug, safe='')}"


def model_fragment(model: Dict[str, Any], url: Optional[str] = None) -> Dict[str, Any]:
    """Turn an API model object into a Stash performer fragment."""
    name = _clean_text(model.get("name"))
    if not name:
        raise ScraperError("Model has no name")
    slug = _clean_text(model.get("slug")) or _slugify(name)
    fragment: Dict[str, Any] = {
        "name": name,
        "urls": [url or _model_url(slug)],
    }
    image = _abs_url(model.get("avatar_url") or model.get("cover_url"))
    if image:
        fragment["image"] = image
    details = _clean_text(model.get("bio"))
    if details:
        fragment["details"] = details
    country = _country(model.get("country"))
    if country:
        fragment["country"] = country
    fragment.update(_parse_stats(model.get("stats")))
    gender = _gender(model.get("gender"))
    if gender:
        fragment["gender"] = gender
    return fragment


def parse_model(payload: Any, url: Optional[str] = None) -> Dict[str, Any]:
    """Parse a model detail API response (``{model: {...}, videos: ...}``)."""
    model = payload
    if isinstance(payload, dict) and isinstance(payload.get("model"), dict):
        model = payload["model"]
    if not isinstance(model, dict):
        raise ScraperError("Model response is not an object")
    return model_fragment(model, url)


def parse_model_html(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    """Fallback parser for the server-rendered model profile page."""
    heading = re.search(r"<h1[^>]*>(.*?)</h1>", markup or "", re.S | re.I)
    name = _clean_text(heading.group(1)) if heading else ""
    if not name:
        raise ScraperError("Page is not a Faplane model profile")
    fragment: Dict[str, Any] = {
        "name": name,
        "urls": [url or ""],
    }
    fragment["urls"] = [item for item in fragment["urls"] if item]
    bio = re.search(
        r'<p[^>]*class="[^"]*max-w-3xl[^"]*"[^>]*>\s*'
        r'<span[^>]*>(.*?)</span>', markup or "", re.S | re.I)
    details = _clean_text(bio.group(1)) if bio else ""
    if details:
        fragment["details"] = details
    image = re.search(
        r'<meta[^>]*property="og:image"[^>]*content="([^"]+)"',
        markup or "", re.S | re.I)
    if image:
        fragment["image"] = _abs_url(image.group(1))
    stats = {}
    for key, value in re.findall(
            r'<span class="text-neutral-500">(.*?)</span>\s*'
            r'<span class="text-right text-neutral-200">(.*?)</span>',
            markup or "", re.S | re.I):
        stats[_clean_text(key)] = _clean_text(value)
    fragment.update(_parse_stats(stats))
    if "gender" not in fragment:
        badge = re.search(
            r'<span class="[^"]*capitalize[^"]*">(.*?)</span>',
            markup or "", re.S | re.I)
        gender = _gender(badge.group(1)) if badge else None
        if gender:
            fragment["gender"] = gender
    return fragment


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    match = MODEL_PATH_RE.search(text)
    if not text or not match:
        raise ScraperError(f"Not a Faplane model URL: {value!r}")
    slug = urllib.parse.unquote(match.group("slug"))
    url = _model_url(slug)
    try:
        payload = json.loads(http_text(
            f"{BASE}/api/v1/models/{urllib.parse.quote(slug, safe='')}?page=1"))
        return parse_model(payload, url)
    except (ScraperError, ValueError):
        return parse_model_html(http_text(url), url)


def _models_index() -> List[Dict[str, Any]]:
    payload = json.loads(http_text(
        f"{BASE}/api/v1/models?limit=200&sort=name"))
    if not isinstance(payload, list):
        raise ScraperError("Unexpected model index response")
    return [item for item in payload if isinstance(item, dict)]


def performer_for_name(name: str) -> Dict[str, Any]:
    name = _clean_text(name)
    wanted = _name_key(name)
    if not wanted:
        return {}
    slug = _slugify(name)
    if slug:
        try:
            payload = json.loads(http_text(
                f"{BASE}/api/v1/models/{urllib.parse.quote(slug, safe='')}"
                "?page=1"))
            model = payload.get("model") if isinstance(payload, dict) else None
            if (isinstance(model, dict)
                    and _name_key(model.get("name")) == wanted):
                return model_fragment(model)
        except (ScraperError, ValueError):
            pass
    try:
        for model in _models_index():
            if _name_key(model.get("name")) == wanted:
                return model_fragment(model)
    except (ScraperError, ValueError):
        return {}
    return {}


def _attr(tag: str, name: str) -> str:
    match = re.search(
        r"\b" + re.escape(name) + r"\s*=\s*(?:\"([^\"]*)\"|'([^']*)')",
        tag or "", re.I)
    if not match:
        return ""
    return match.group(1) if match.group(1) is not None else match.group(2)


def _name_candidates(text: str) -> List[str]:
    """Return capitalised 2-3 word sequences that could be model names."""
    candidates: List[str] = []
    seen = set()
    for run in NAME_RUN_RE.findall(_clean_text(text)):
        words = run.split()
        for size in (2, 3):
            for start in range(len(words) - size + 1):
                candidate = " ".join(words[start:start + size])
                key = candidate.casefold()
                if key not in seen:
                    seen.add(key)
                    candidates.append(candidate)
    return candidates


def _lookup_model(name: str) -> Optional[Dict[str, Any]]:
    """Return the API model object when ``name`` is an exact model name."""
    slug = _slugify(name)
    if not slug:
        return None
    try:
        payload = json.loads(http_text(
            f"{BASE}/api/v1/models/{urllib.parse.quote(slug, safe='')}?page=1"))
    except (ScraperError, ValueError):
        return None
    model = payload.get("model") if isinstance(payload, dict) else None
    if (isinstance(model, dict)
            and _name_key(model.get("name")) == _name_key(name)):
        return model
    return None


def _performer_brief(model: Dict[str, Any]) -> Dict[str, Any]:
    fragment = model_fragment(model)
    return {key: fragment[key] for key in ("name", "urls", "image")
            if fragment.get(key)}


def scene_performers(video: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Resolve scene performers from the video object and named models.

    The API's ``performers`` list is currently always empty. Model names are
    read from the title and description and attached only when the model API
    returns a matching model, which keeps the result free of title-case noise.
    """
    performers: List[Dict[str, Any]] = []
    seen = set()

    def add(model: Dict[str, Any]) -> None:
        key = _name_key(model.get("name"))
        if not key or key in seen:
            return
        seen.add(key)
        performers.append(_performer_brief(model))

    for item in video.get("performers") or []:
        if isinstance(item, dict) and _clean_text(item.get("name")):
            add(item)

    text = " ".join([
        _clean_text(video.get("title")),
        _clean_text(video.get("description")),
    ])
    lookups = 0
    for candidate in _name_candidates(text):
        if _name_key(candidate) in seen:
            continue
        if lookups >= MAX_NAME_LOOKUPS:
            break
        lookups += 1
        model = _lookup_model(candidate)
        if model:
            add(model)
    return performers


def _scene_tags(video: Dict[str, Any],
                performers: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    names = video.get("categories") or video.get("tags") or []
    performer_keys = {_name_key(item.get("name")) for item in performers}
    tags = []
    for name in names:
        text = _clean_text(name)
        if text and _name_key(text) not in performer_keys:
            tags.append({"name": text})
    return tags


def _parse_iso_duration(value: Any) -> Optional[int]:
    match = re.fullmatch(
        r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
        str(value or ""), re.I)
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    total = (int(hours or 0) * 3600 + int(minutes or 0) * 60
             + float(seconds or 0))
    return int(total) if total else None


def scene_fragment(video: Dict[str, Any], url: str) -> Dict[str, Any]:
    public_id = video.get("public_id")
    performers = scene_performers(video)
    fragment = {
        "title": _clean_text(video.get("title")),
        "date": str(video.get("created_at") or "")[:10],
        "image": _abs_url(video.get("thumbnail_url")),
        "code": str(public_id) if public_id not in (None, "") else "",
        "urls": [url],
        "details": _clean_text(video.get("description")),
        "duration": video.get("duration_seconds"),
        "performers": performers,
        "tags": _scene_tags(video, performers),
        "studio": {"name": "Faplane"},
    }
    return {key: value for key, value in fragment.items()
            if value not in (None, "", [], {})}


def _scene_from_html(markup: str, url: str) -> Dict[str, Any]:
    video: Dict[str, Any] = {}
    for raw in re.findall(
            r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
            markup or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw))
        except ValueError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "VideoObject":
                video = item
                break
        if video:
            break

    title = _clean_text(video.get("name"))
    if not title:
        heading = re.search(r"<h1[^>]*>(.*?)</h1>", markup or "", re.S | re.I)
        title = _clean_text(heading.group(1)) if heading else ""
    if not title:
        raise ScraperError("Page is not a Faplane scene page")

    image = video.get("thumbnailUrl")
    if isinstance(image, list):
        image = image[0] if image else ""
    tags = []
    for name in re.findall(
            r'<a[^>]+href="/category/[^"]*"[^>]*>(.*?)</a>',
            markup or "", re.S | re.I):
        text = _clean_text(name)
        if text:
            tags.append(text)

    match = SCENE_PATH_RE.search(url)
    scene = {
        "title": title,
        "description": _clean_text(video.get("description")),
        "thumbnail_url": image,
        "created_at": video.get("uploadDate"),
        "duration_seconds": _parse_iso_duration(video.get("duration")),
        "categories": tags,
        "public_id": int(match.group("id")) if match else None,
        "slug": match.group("slug") if match else "",
    }
    return scene_fragment(scene, url)


def fetch_scene(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    match = SCENE_PATH_RE.search(text)
    if not text or not match:
        raise ScraperError(f"Not a Faplane scene URL: {value!r}")
    slug = urllib.parse.unquote(match.group("slug"))
    public_id = int(match.group("id"))
    canonical = f"{BASE}/video/{public_id}/{slug}/"
    try:
        payload = json.loads(http_text(
            f"{BASE}/api/v1/videos/{urllib.parse.quote(slug, safe='')}"))
        if isinstance(payload, dict):
            return scene_fragment(payload, canonical)
    except (ScraperError, ValueError):
        pass
    return _scene_from_html(http_text(canonical), canonical)


def parse_search_html(markup: str) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for href, body in re.findall(
            r'<a\b[^>]*href="(/video/[^"]+)"[^>]*>(.*?)</a>',
            markup or "", re.S | re.I):
        image = re.search(r"<img\b[^>]*>", body or "", re.I)
        if not image:
            continue
        url = _abs_url(href)
        if url in seen:
            continue
        seen.add(url)
        scenes.append({
            "title": _clean_text(_attr(image.group(0), "alt")),
            "urls": [url],
            "image": _abs_url(_attr(image.group(0), "src")),
        })
    return scenes


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = _clean_text(query)
    if not text:
        return []
    url = f"{BASE}/search?q={urllib.parse.quote(text)}"
    return parse_search_html(http_text(url))[:limit]


def pick_best(scenes: List[Dict[str, Any]],
              title: str) -> Optional[Dict[str, Any]]:
    wanted = _name_key(title)
    if not wanted:
        return None
    best = None
    best_ratio = 0.0
    for scene in scenes:
        key = _name_key(scene.get("title"))
        if key == wanted:
            return scene
        ratio = difflib.SequenceMatcher(None, wanted, key).ratio()
        if ratio > best_ratio:
            best = scene
            best_ratio = ratio
    return best if best_ratio >= 0.85 else None


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if not url:
        urls = payload.get("urls")
        if isinstance(urls, list) and urls:
            url = urls[0]
    if url and SCENE_PATH_RE.search(str(url)):
        return fetch_scene(url)
    title = str(payload.get("title") or payload.get("name") or "")
    if title:
        best = pick_best(search_scenes(title, limit=10), title)
        if best:
            return fetch_scene(best["urls"][0])
    return {}


def _stash_result(value: Any) -> Any:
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


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(
            str(payload.get("name") or payload.get("title") or ""), limit=20)
    if action in {"sceneByFragment", "sceneByQueryFragment"}:
        return _scene_from_fragment(payload)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action in {"performerByName", "performerByFragment"}:
        name = str(payload.get("name") or payload.get("title") or "")
        if action == "performerByFragment":
            url = payload.get("url")
            if not url:
                urls = payload.get("urls")
                if isinstance(urls, list) and urls:
                    url = urls[0]
            if url and MODEL_PATH_RE.search(str(url)):
                return fetch_performer(url)
        performer = performer_for_name(name)
        if action == "performerByName":
            return [performer] if performer else []
        return performer or {}
    raise ScraperError(f"Unsupported Stash action: {action}")


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    print(json.dumps(performer_for_name(args.query), indent=2,
                     ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape Faplane scene and performer metadata.")
    parser.add_argument(
        "--proxy",
        help=("Proxy URL (default: FAPLANE_PROXY, HTTPS_PROXY, "
              "HTTP_PROXY or ALL_PROXY)"))
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL", "performerByName",
                 "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout")
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser(
        "scene", help="Print a scene fragment by URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    performer = sub.add_parser(
        "performer", help="Print a performer fragment by URL")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    search = sub.add_parser(
        "search", help="Look up a performer fragment by name")
    search.add_argument("query")
    search.set_defaults(func=_cmd_search)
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
            result = stash_action(args.stash, payload)
            print(json.dumps(_stash_result(result), ensure_ascii=False))
            return 0
        if not getattr(args, "func", None):
            parser.print_help()
            return 2
        return args.func(args)
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

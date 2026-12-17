#!/usr/bin/env python3
"""Scrape scene and performer metadata from xhamster.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

The desktop video page is server-rendered and carries metadata and tags in its
``window.initials`` JSON. When xhamster shows an age wall instead of a player
(common on datacenter IPs), the desktop page still supplies the scene metadata;
a second request with a mobile user agent is used as a fallback. No third-party
Python packages are required.

Proxy support follows the environment Stash runs in: ``XHAMSTER_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case). SOCKS proxies are supported
through ``curl``.
"""

from __future__ import annotations

import argparse
import datetime as _dt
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

BASE = "https://xhamster.com"
DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
# The mobile site still embeds player sources when the desktop page is showing
# an age-verification/geo wall with ``xplayerSettings: null``.
MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
)
# Checked in order; the first non-empty value wins.
PROXY_ENV_VARS = (
    "XHAMSTER_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

HOST_RE = re.compile(
    r"(?i)(?:^|\.)(?:xhamster(?:[0-9]*\.(?:com|desi)|\.(?:com|one|desi))"
    r"|xhaccess\.com|xhms\.pro|xhday\.com|xhvid\.com)$"
)
VIDEO_PATH_RE = re.compile(
    r"(?i)/(?:videos|movies)/(?:[^/?#]*-)?(?P<id>[A-Za-z0-9]+)(?:/|\.html|$)"
)
PERFORMER_PATH_RE = re.compile(
    r"(?i)/(?:pornstars|creators)/(?P<slug>[^/?#]+)")
PERFORMER_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+$")
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:xhamster\d*\b\s*(?:[.\-]?\s*(?:com|desi|one))?"
    r"|xhaccess\b\s*(?:[.\-]?\s*com)?"
    r"|xhday\b\s*(?:[.\-]?\s*com)?"
    r"|xhvid\b\s*(?:[.\-]?\s*com)?"
    r"|xxx\s+videos?\b|free\s+porn\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")
BRACKETED_ID_RE = re.compile(r"(?i)\s*[\[\(\{]\s*[a-z0-9]{3,12}\s*[\]\)\}]\s*")
# JDownloader and the Scrape Orchestrator put the numeric video id before the
# title ("5200970 Painful anal sex ..." or "5200970_Title_720p.mp4").
LEADING_ID_RE = re.compile(r"^\s*\d{5,12}(?:[_\-. ]+|$)")
PROMO_SPONSOR_RE = re.compile(r"(?i)\bjoin\b|free[\s-]*promo|https?://|\.com/")

GENDER_MAP = {
    "man": "Male",
    "male": "Male",
    "woman": "Female",
    "female": "Female",
    "trans man": "Transgender Male",
    "trans woman": "Transgender Female",
    "transgender male": "Transgender Male",
    "transgender female": "Transgender Female",
}

# Categories that are site navigation rather than useful scene tags.
IGNORED_TAGS = {
    "4k porn",
    "hd videos",
    "in english",
    "the handy",
    "vr",
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


_proxy_override: Optional[str] = None


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override

    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()

    return None


def _headers(mobile: bool = False) -> Dict[str, str]:
    return {
        "User-Agent": MOBILE_UA if mobile else DESKTOP_UA,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }


def _curl_proxy(proxy: str) -> str:
    """Make curl resolve hostnames through SOCKS proxies.

    The standard proxy variables are often written as ``socks5://``; curl then
    resolves the target locally, which fails in a container with no DNS path to
    the site. ``socks5h://`` sends the hostname to the proxy instead.
    """
    if proxy.lower().startswith("socks5://"):
        return "socks5h://" + proxy[len("socks5://"):]
    if proxy.lower().startswith("socks4://"):
        return "socks4a://" + proxy[len("socks4://"):]
    return proxy


def _curl_text(url: str, proxy: str, mobile: bool = False) -> str:
    cmd = [
        "curl",
        "-fsSL",
        "--compressed",
        "--max-time",
        str(TIMEOUT),
        "--proxy",
        _curl_proxy(proxy),
        "-A",
        MOBILE_UA if mobile else DESKTOP_UA,
        "-H",
        "Accept: text/html,application/xhtml+xml",
        "-H",
        "Accept-Language: en-US,en;q=0.9",
        "-H",
        f"Referer: {BASE}/",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "XHAMSTER_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}"
        )
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str], mobile: bool = False) -> str:
    request = urllib.request.Request(url, headers=_headers(mobile))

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
            "Set XHAMSTER_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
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


def http_text(url: str, mobile: bool = False, proxy: Optional[str] = None) -> str:
    """GET *url* and return the decoded body, using the configured proxy."""
    # An explicit --proxy/proxy argument wins over NO_PROXY, like curl --proxy.
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        # curl handles HTTP(S) and SOCKS proxies, including credentials.
        if shutil.which("curl"):
            return _curl_text(url, proxy, mobile)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables"
            )
        return _urllib_text(url, proxy, mobile)

    return _urllib_text(url, None, mobile)


# ---------------------------------------------------------------------------
# Page data helpers
# ---------------------------------------------------------------------------


def _obj(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def _clean_text(value: Any) -> str:
    """Decode HTML entities, strip tags and collapse whitespace."""
    if value is None:
        return ""
    text = str(value)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _html.unescape(text)
    return " ".join(text.split())


def _dedupe(names: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for name in names:
        cleaned = _clean_text(name)
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _epoch_date(value: Any) -> Optional[str]:
    timestamp = _int(value)
    if not timestamp or timestamp <= 0:
        return None
    try:
        return _dt.datetime.fromtimestamp(timestamp, _dt.timezone.utc).strftime(
            "%Y-%m-%d"
        )
    except (OverflowError, OSError, ValueError):
        return None


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


def _image_width(url: Optional[str]) -> int:
    """Return the requested width from an xhcdn image URL.

    Signed URLs contain a transform such as ``s(w:640,h:360)``. A URL with no
    transform points at the original image, so it sorts above every resized
    variant.
    """
    if not url:
        return -1
    match = re.search(r"s\(w:(\d+),h:(\d+)\)", str(url))
    if match:
        return int(match.group(1))
    match = re.search(r"/(\d{1,4})x(\d{1,4})\.", str(url))
    if match:
        return int(match.group(1))
    return 10000


def _best_image(*values: Any) -> Optional[str]:
    """Pick the largest image URL from scalars, dicts and lists."""
    urls: List[str] = []

    def collect(value: Any) -> None:
        if isinstance(value, str):
            if value:
                urls.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    for value in values:
        collect(value)
    return max(urls, key=_image_width) if urls else None


def _merge_scenes(primary: Dict[str, Any], secondary: Dict[str, Any]) -> Dict[str, Any]:
    """Merge a desktop scene with its mobile fallback, preferring larger images."""
    merged = dict(primary)
    image = _best_image(primary.get("image"), secondary.get("image"))
    if image:
        merged["image"] = image

    for key in ("title", "urls", "date", "details", "duration", "studio"):
        if not merged.get(key) and secondary.get(key):
            merged[key] = secondary[key]

    for key in ("performers", "tags"):
        combined = []
        seen = set()
        for item in [*(primary.get(key) or []), *(secondary.get(key) or [])]:
            if not isinstance(item, dict):
                continue
            name = _clean_text(item.get("name"))
            if name and name.casefold() not in seen:
                seen.add(name.casefold())
                combined.append({"name": name})
        if combined:
            merged[key] = combined

    return merged


def _initials(markup: str) -> Dict[str, Any]:
    """Return the JSON object assigned to ``window.initials``.

    The site renders a large JavaScript object; a balanced-brace scan is safer
    than a non-greedy regex because strings inside it can contain braces.
    """
    match = re.search(r"window\.initials\s*=\s*", markup)
    if not match:
        return {}

    text = markup[match.end():]
    depth = 0
    in_string = False
    escaped = False
    end = None
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        else:
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break

    if end is None:
        return {}
    try:
        data = json.loads(text[:end])
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _video_parts(initials: Dict[str, Any]) -> Dict[str, Any]:
    video = _obj(initials.get("videoModel"))
    entity = _obj(initials.get("videoEntity"))
    player = _obj(initials.get("xplayerSettings"))
    player_info = _obj(player.get("videoInfo"))
    # Some layouts nest the player's own videoInfo object.
    nested_info = _obj(player_info.get("videoInfo"))
    if nested_info:
        player_info = nested_info
    tags = _list(_obj(initials.get("videoTagsComponent")).get("tags"))
    return {
        "video": video,
        "entity": entity,
        "player": player,
        "player_info": player_info,
        "tags": tags,
    }


def _tag_entries(tags: List[Any]) -> List[Dict[str, Any]]:
    return [item for item in tags if isinstance(item, dict)]


def _performers_from_tags(tags: List[Any], entity: Dict[str, Any]) -> List[Dict[str, str]]:
    names = [
        _clean_text(item.get("name"))
        for item in _tag_entries(tags)
        if item.get("isPornstar")
    ]
    for model in _list(entity.get("pornstarModels")):
        if isinstance(model, dict) and model.get("type") == "pornstar":
            names.append(_clean_text(model.get("name")))
    return [{"name": name} for name in _dedupe(names)]


def _studio_from_parts(video: Dict[str, Any]) -> Optional[Dict[str, str]]:
    channel = _obj(video.get("channelModel"))
    name = _clean_text(channel.get("channelName"))
    if name:
        studio = {"name": name}
        url = channel.get("channelURL")
        if url:
            studio["urls"] = [urllib.parse.urljoin(BASE, _clean_text(url))]
        return studio

    landing = _obj(video.get("landing"))
    name = _clean_text(landing.get("name"))
    if name:
        studio = {"name": name}
        url = landing.get("link")
        if url:
            studio["urls"] = [urllib.parse.urljoin(BASE, _clean_text(url))]
        return studio

    return None


def _tags_from_parts(
    tags: List[Any], performers: List[Dict[str, str]], studio: Optional[Dict[str, str]]
) -> List[Dict[str, str]]:
    excluded = {item["name"].casefold() for item in performers}
    if studio:
        excluded.add(studio["name"].casefold())

    names = []
    for item in _tag_entries(tags):
        if not (item.get("isCategory") or item.get("isTag")):
            continue
        name = _clean_text(item.get("name"))
        if not name or name.casefold() in IGNORED_TAGS:
            continue
        if name.casefold() in excluded:
            continue
        names.append(name)
    return [{"name": name} for name in _dedupe(names)]


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def _validate_host(value: str) -> str:
    parsed = urllib.parse.urlsplit(value)
    host = (parsed.hostname or "").lower()
    if not host:
        raise ScraperError(f"Not an xhamster URL: {value!r}")
    if not HOST_RE.search(host):
        raise ScraperError(f"Not an xhamster URL: {value!r}")
    return value


def video_id_from(value: Any) -> str:
    """Accept a video id, a /videos/ URL or a legacy /movies/ URL."""
    text = str(value).strip()
    if not text:
        raise ScraperError("No video URL or id supplied")

    if "/" not in text and not re.match(r"(?i)^https?:", text):
        if re.fullmatch(r"[A-Za-z0-9]{4,12}", text):
            return text
        raise ScraperError(f"Could not find an xhamster video id in {value!r}")

    _validate_host(text)
    path = urllib.parse.urlsplit(text).path
    match = VIDEO_PATH_RE.search(path)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find an xhamster video id in {value!r}")


def video_url_from(value: Any) -> str:
    """Return a canonical video page URL for an id or any video URL."""
    return f"{BASE}/videos/{video_id_from(value)}"


def performer_slug_from(value: Any) -> str:
    """Accept a pornstar slug or an xhamster /pornstars/ URL."""
    text = str(value).strip().strip("/")
    match = PERFORMER_PATH_RE.search(text)
    if match:
        return match.group("slug")
    if text and "/" not in text and PERFORMER_SLUG_RE.match(text):
        return text
    raise ScraperError(f"Could not find an xhamster performer in {value!r}")


# ---------------------------------------------------------------------------
# Scene and performer parsing
# ---------------------------------------------------------------------------


def parse_scene(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    """Convert an xhamster video page into a Stash scene fragment."""
    initials = _initials(markup)
    if not initials:
        raise ScraperError("Page has no window.initials data")

    parts = _video_parts(initials)
    video = parts["video"]
    entity = parts["entity"]
    player_info = parts["player_info"]
    tags = parts["tags"]

    title = (
        _clean_text(entity.get("title"))
        or _clean_text(video.get("titleLocalized"))
        or _clean_text(video.get("title"))
        or _clean_text(player_info.get("title"))
    )
    if not title:
        raise ScraperError("Page has no scene title")

    performers = _performers_from_tags(tags, entity)
    studio = _studio_from_parts(video)
    scene_url = (
        _clean_text(video.get("pageURL"))
        or _clean_text(player_info.get("url"))
        or url
    )

    fragment: Dict[str, Any] = {
        "title": title,
        "urls": [scene_url] if scene_url else [],
        "date": _epoch_date(video.get("created") or entity.get("created")),
        "image": _best_image(
            player_info.get("thumbUrl"),
            entity.get("thumbBig"),
            entity.get("previewThumbURL"),
            video.get("thumbURL"),
            video.get("previewThumbURL"),
            entity.get("thumbs"),
        ),
        "details": (
            _clean_text(entity.get("description"))
            or _clean_text(video.get("description"))
        ),
        "duration": _int(entity.get("duration") or video.get("duration")),
        "studio": studio,
        "performers": performers,
        "tags": _tags_from_parts(tags, performers, studio),
    }
    return _without_empty(fragment)


def parse_search(markup: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse the search results page into scene fragments."""
    initials = _initials(markup)
    props = _list(_obj(initials.get("searchResult")).get("videoThumbProps"))
    results: List[Dict[str, Any]] = []

    for item in props:
        if not isinstance(item, dict):
            continue
        title = _clean_text(item.get("title"))
        page_url = _clean_text(item.get("pageURL"))
        if not title or not page_url:
            continue
        result = _without_empty(
            {
                "title": title,
                "urls": [urllib.parse.urljoin(BASE, page_url)],
                "image": _clean_text(item.get("imageURL"))
                or _clean_text(item.get("thumbURL")),
                "date": _epoch_date(item.get("created")),
                "duration": _int(item.get("duration")),
            }
        )
        results.append(result)
        if len(results) >= limit:
            return results

    if results:
        return results

    # Fallback for a text-only search page.
    seen = set()
    for match in re.finditer(
        r'<a[^>]+href="(?P<url>https?://[^"]*/videos/[^"]+)"[^>]*'
        r'[^>]*>(?P<title>[^<]{3,})</a>',
        markup,
        re.IGNORECASE | re.DOTALL,
    ):
        page_url = urllib.parse.urljoin(BASE, _html.unescape(match.group("url")))
        title = _clean_text(match.group("title"))
        if not title or page_url in seen:
            continue
        seen.add(page_url)
        results.append({"title": title, "urls": [page_url]})
        if len(results) >= limit:
            break
    return results


def _performer_value(items: Any, label: str) -> str:
    for item in _list(items):
        if not isinstance(item, dict):
            continue
        if str(item.get("label") or "").strip().casefold() == label.casefold():
            return _clean_text(item.get("value"))
    return ""


def _first_parenthesised_number(value: str, unit: str) -> str:
    match = re.search(
        rf"\(\s*(\d+(?:\.\d+)?)\s*{re.escape(unit)}\s*\)",
        value,
        re.IGNORECASE,
    )
    if match:
        return match.group(1)
    match = re.search(r"\d+(?:\.\d+)?", value)
    return match.group(0) if match else ""


def parse_performer(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    """Convert an xhamster /pornstars/ page into a Stash performer fragment."""
    initials = _initials(markup)
    if not initials:
        raise ScraperError("Page has no window.initials data")

    info = _obj(initials.get("infoComponent"))
    top = _obj(info.get("pornstarTop"))
    about = _obj(initials.get("aboutMeComponent")) or _obj(
        info.get("aboutMeDialogProps")
    )

    name = _clean_text(top.get("name")) or _clean_text(info.get("pageTitle"))
    if not name:
        raise ScraperError("Page is not an xhamster performer profile")

    personal = about.get("personalInfoList")
    appearance = about.get("appearanceInfoList")
    gender_text = _performer_value(personal, "I am")
    gender = None
    # Longest key first so "female" wins over "male".
    for key in sorted(GENDER_MAP, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", gender_text.casefold()):
            gender = GENDER_MAP[key]
            break

    country = _clean_text(top.get("country")).upper()
    if len(country) != 2:
        country = ""

    profile_url = url
    if not profile_url:
        slug = _clean_text(_obj(initials.get("channelInfo")).get("slug"))
        if slug:
            profile_url = f"{BASE}/pornstars/{slug}"

    fragment: Dict[str, Any] = {
        "name": name,
        "urls": [profile_url] if profile_url else [],
        "image": _clean_text(top.get("thumbUrl")),
        "gender": gender,
        "aliases": _clean_text(info.get("aliases")),
        "country": country,
        "ethnicity": _performer_value(appearance, "Ethnicity"),
        "hair_color": _performer_value(appearance, "Hair color"),
        "eye_color": _performer_value(appearance, "Eye color"),
        "height": _first_parenthesised_number(
            _performer_value(appearance, "Height"), "cm"
        ),
        "weight": _first_parenthesised_number(
            _performer_value(appearance, "Weight"), "kg"
        ),
        "measurements": re.split(
            r"\s*\(", _performer_value(appearance, "Measurements")
        )[0].strip(),
        "tattoos": _performer_value(appearance, "Tattoo"),
        "piercings": _performer_value(appearance, "Piercing"),
    }
    return _without_empty(fragment)


# ---------------------------------------------------------------------------
# Fetching and lookup
# ---------------------------------------------------------------------------


def _iter_creator_suggestions(node: Any) -> Iterable[Dict[str, Any]]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("creators", "suggestionCreators") and isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        yield item
            yield from _iter_creator_suggestions(value)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_creator_suggestions(item)


def _find_creator_logo(
    initials: Dict[str, Any], slug: str, name: str
) -> Optional[str]:
    wanted_slug = slug.casefold().strip("/")
    wanted_name = normalize_title(name)
    for item in _iter_creator_suggestions(initials):
        logo = _clean_text(item.get("logo"))
        if not logo:
            continue
        link = _clean_text(item.get("link"))
        item_slug = link.rstrip("/").rsplit("/", 1)[-1].casefold()
        if wanted_slug and item_slug == wanted_slug:
            return logo
        if wanted_name and normalize_title(item.get("name")) == wanted_name:
            return logo
    return None


def fetch_performer_avatar(name: str, slug: str) -> Optional[str]:
    """Find the full-size portrait from xhamster's search suggestions.

    The profile page exposes only a signed 16:9 avatar crop
    (``s(w:16,h:9)``). The search page's creator suggestions use the original
    square image, e.g. 480x480.
    """
    query = _clean_text(name) or slug.replace("-", " ")
    if not query:
        return None
    url = f"{BASE}/search/{urllib.parse.quote_plus(query)}"
    for mobile in (False, True):
        try:
            logo = _find_creator_logo(
                _initials(http_text(url, mobile=mobile)), slug, name
            )
            if logo:
                return logo
        except ScraperError:
            continue
    return None


def fetch_video(value: Any) -> Dict[str, Any]:
    """Fetch and parse the full scene for a video id or URL."""
    url = video_url_from(value)
    desktop: Optional[Dict[str, Any]] = None
    mobile_scene: Optional[Dict[str, Any]] = None
    last_error: Optional[ScraperError] = None

    try:
        desktop = parse_scene(http_text(url), url)
    except ScraperError as exc:
        last_error = exc

    # The desktop page is age-gated on many datacenter IPs and serves a tiny
    # 16:9 thumbnail. The mobile page still carries a 640x360 player image and
    # sometimes the only description. Do not stop early while details are
    # missing.
    if (desktop and desktop.get("details")
            and _image_width(desktop.get("image")) >= 640):
        return desktop

    try:
        mobile_scene = parse_scene(http_text(url, mobile=True), url)
    except ScraperError as exc:
        last_error = exc

    fragment = None
    if desktop and mobile_scene:
        fragment = _merge_scenes(desktop, mobile_scene)
    elif desktop or mobile_scene:
        fragment = desktop or mobile_scene  # type: ignore[assignment]

    if fragment is None:
        raise ScraperError(f"Could not scrape {url}: {last_error}")

    # A desktop response can occasionally carry the JSON-LD/performer graph
    # without the description field. Retry once so a title search still gets
    # the copy the site publishes.
    if not fragment.get("details"):
        try:
            retry = parse_scene(http_text(url), url)
            if retry.get("details"):
                fragment = _merge_scenes(retry, fragment)
        except ScraperError:
            pass

    # Some pages only expose the signed 16:9 crop everywhere. Search results
    # often use a 1280x720 image for the same video.
    if _image_width(fragment.get("image")) < 640 and fragment.get("title"):
        video_id = video_id_from(url).casefold()
        try:
            for result in search_videos(fragment["title"], limit=20):
                candidate_url = " ".join(result.get("urls") or [])
                if video_id not in candidate_url.casefold():
                    continue
                if _image_width(result.get("image")) > _image_width(
                        fragment.get("image")):
                    fragment["image"] = result["image"]
                break
        except ScraperError:
            pass

    return fragment


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse an xhamster performer profile."""
    slug = performer_slug_from(value)
    path = "/creators/" if "/creators/" in str(value) else "/pornstars/"
    url = f"{BASE}{path}{slug}"
    last_error: Optional[ScraperError] = None
    for mobile in (False, True):
        try:
            fragment = parse_performer(http_text(url, mobile=mobile), url)
            if fragment:
                avatar = fetch_performer_avatar(fragment.get("name", ""), slug)
                if avatar:
                    fragment["image"] = avatar
                return fragment
        except ScraperError as exc:
            last_error = exc
    raise ScraperError(f"Could not scrape {url}: {last_error}")


def search_videos(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Return scene search results for *title* (site relevance order)."""
    if not str(title or "").strip():
        return []
    query = clean_title(title) or str(title).strip()
    url = f"{BASE}/search/{urllib.parse.quote_plus(query)}"
    for mobile in (False, True):
        try:
            results = parse_search(http_text(url, mobile=mobile), limit=limit)
            if results:
                return results
        except ScraperError:
            continue
    return []


# ---------------------------------------------------------------------------
# Title and filename matching
# ---------------------------------------------------------------------------


def clean_title(value: str) -> str:
    """Strip paths, extensions, ids and site branding from a title/filename."""
    text = re.split(r"[\\/]", str(value or "").strip())[-1]
    text = EXTENSION_RE.sub("", text)
    text = BRACKETED_ID_RE.sub(" ", text)
    text = LEADING_ID_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"(?i)^\s*(?:xh[a-z0-9]{4,})\s*[-_ ]*", "", text)
    text = text.replace("_", " ")
    # Dots inside titles are usually separators, not sentence punctuation.
    text = re.sub(r"(?<=[A-Za-z0-9])\.(?=[A-Za-z0-9])", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def filename_video_id(value: str) -> Optional[str]:
    """Extract an xhamster id from a downloaded file name."""
    base = re.split(r"[\\/]", str(value or ""))[-1]
    patterns = (
        # yt-dlp's default "<title> [<id>].mp4"
        (r"\[([A-Za-z0-9]{3,12})\]", False),
        # JDownloader's "<id>_<title>.mp4"
        (r"^([A-Za-z0-9]{4,12})[_\-. ]", True),
        # Short xhamster ids visible in the title.
        (r"(?i)\b(xh[a-z0-9]{4,})\b", False),
    )
    for pattern, needs_digit in patterns:
        match = re.search(pattern, base)
        if not match:
            continue
        candidate = match.group(1)
        if candidate.casefold() in {"xhamster", "xhday", "xhvid", "xhms"}:
            continue
        if not re.search(r"[A-Za-z]", candidate) and not re.fullmatch(r"\d{3,12}", candidate):
            continue
        if (
            needs_digit
            and not re.search(r"\d", candidate)
            and not candidate.casefold().startswith("xh")
        ):
            continue
        return candidate
    return None


def pick_best(
    candidates: Iterable[Dict[str, Any]], title: str
) -> Optional[Dict[str, Any]]:
    """Pick the exact title match, then a prefix match, else the first result."""
    results = [item for item in candidates if isinstance(item, dict)]
    if not results:
        return None

    wanted = normalize_title(title)
    if not wanted:
        return results[0]

    for item in results:
        if normalize_title(str(item.get("title") or "")) == wanted:
            return item

    for item in results:
        candidate = normalize_title(str(item.get("title") or ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return item

    return results[0]


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    """Search by title, then load the best match's full scene page."""
    cleaned = clean_title(title)
    if not cleaned:
        return None
    results = search_videos(cleaned)
    best = pick_best(results, cleaned)
    if not best:
        return None
    best_url = (best.get("urls") or [None])[0]
    try:
        return fetch_video(best_url)
    except ScraperError:
        return _without_empty(
            {
                "title": best.get("title"),
                "urls": best.get("urls") or [],
                "image": best.get("image"),
            }
        )


def _enrich_scene(scene: Dict[str, Any]) -> Dict[str, Any]:
    """Replace a search card with the fully parsed video page.

    Search results only carry a title, URL, thumbnail, date and duration.
    Stash consumes those cards directly for ``sceneByName``, so without a
    detail fetch the description, tags, performers and studio never reach it.
    """
    for candidate in scene.get("urls") or []:
        if VIDEO_PATH_RE.search(str(candidate)):
            try:
                return fetch_video(candidate)
            except ScraperError:
                continue
    return scene


def _enrich_best(
    scenes: List[Dict[str, Any]], title: str
) -> List[Dict[str, Any]]:
    best = pick_best(scenes, title)
    if best is None:
        return scenes
    return [_enrich_scene(scene) if scene is best else scene for scene in scenes]


def scene_for_filename(value: str) -> Optional[Dict[str, Any]]:
    """Try an embedded video id first, then fall back to a title search."""
    video_id = filename_video_id(value)
    if video_id:
        try:
            return fetch_video(video_id)
        except ScraperError:
            pass
    return scene_for_title(value)


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_video(payload.get("url", ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        cleaned = clean_title(name) or name.strip()
        return _enrich_best(search_videos(cleaned, limit=20), cleaned)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        if url:
            try:
                return fetch_video(url)
            except ScraperError:
                pass

        title = payload.get("title") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = str(files[0].get("path") or "")
        fragment = scene_for_filename(str(title))
        return fragment or {}

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByFragment":
        url = payload.get("url")
        if url and PERFORMER_PATH_RE.search(str(url)):
            return fetch_performer(url)
        return {}

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_video(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_videos(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best(results, query)
    rows = []
    for result in results:
        row = dict(result)
        row["best_match"] = result is best
        rows.append(row)
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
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
                fragment = fetch_video(target)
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
        description="Scrape xhamster.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: XHAMSTER_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout",
    )
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL or id")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser(
        "performer", help="Print a performer fragment for a URL or slug"
    )
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    batch = sub.add_parser("batch", help="Scrape many scene URLs/ids into JSONL")
    batch.add_argument("input", help="Text file with one URL/id per line")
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

#!/usr/bin/env python3
"""Scrape scene and performer metadata from xnxx.com.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

xnxx.com is server-rendered HTML. Scene metadata is taken from the page's
JSON-LD ``VideoObject`` block and from the ``window.xv.conf`` JavaScript object,
which also carries the performer list that is not rendered as links. No
third-party Python packages are required.

Proxy support follows the environment Stash runs in: ``XNXX_PROXY`` (or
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

BASE = "https://www.xnxx.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
# Checked in order; the first non-empty value wins.
PROXY_ENV_VARS = (
    "XNXX_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

VIDEO_PATH_RE = re.compile(
    r"^/(?:video-?|embedframe/)([A-Za-z0-9]+)", re.IGNORECASE
)
PERFORMER_PATH_RE = re.compile(r"/pornstar/([^/?#]+)")
PERFORMER_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+$")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$"
)
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)

# Site branding and suffix noise that downloaders append to file names.
# Removed before searching so "Title - XNXX.COM - XXX Videos" matches "Title".
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:xnxx\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"|xxx\s+videos?\b)"
    r"\s*[\)\]\}]*\s*",
    re.IGNORECASE,
)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_|:]+|[\s\-–—_|:]+$")
BRACKETED_ID_RE = re.compile(r"(?i)\s*[\[\(\{]\s*[a-z0-9]{6,8}\s*[\]\)\}]\s*")
PROMO_SPONSOR_RE = re.compile(
    r"(?i)\bjoin\b|free[\s-]*promo|https?://|\.com/"
)

GENDER_MAP = {
    "man": "Male",
    "male": "Male",
    "woman": "Female",
    "female": "Female",
    "trans man": "Transgender Male",
    "trans woman": "Transgender Female",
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


def _headers() -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{BASE}/",
    }


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl",
        "-fsSL",
        "--compressed",
        "--max-time",
        str(TIMEOUT),
        "--proxy",
        proxy,
        "-A",
        USER_AGENT,
        "-H",
        "Accept: text/html,application/xhtml+xml",
        "-H",
        "Accept-Language: en-US,en;q=0.9",
        "-H",
        f"Referer: {BASE}/",
        "-w",
        "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "XNXX_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}"
        )
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = proc.stdout.rpartition(b"\n__HTTP_STATUS__")
    status = int(status_text or 0)
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers())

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
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set XNXX_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is blocked "
            "in your region."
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


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return the decoded body, using the configured proxy."""
    # An explicit --proxy/proxy argument wins over NO_PROXY, like curl --proxy.
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        # curl handles HTTP(S) and SOCKS proxies, including credentials.
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables"
            )
        return _urllib_text(url, proxy)

    return _urllib_text(url, None)


# ---------------------------------------------------------------------------
# HTML helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    """Decode HTML entities, strip tags and collapse whitespace."""
    if value is None:
        return ""
    text = str(value)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _html.unescape(text)
    return " ".join(text.split())


def _og_value(markup: str, prop: str) -> str:
    match = re.search(
        rf'<meta[^>]+property=["\']{re.escape(prop)}["\'][^>]+content=["\']([^"\']*)["\']',
        markup,
        re.IGNORECASE,
    )
    return _clean_text(match.group(1)) if match else ""


def _json_ld(markup: str) -> Dict[str, Any]:
    """Return the page's schema.org VideoObject block, if present."""
    pattern = re.compile(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        re.IGNORECASE | re.DOTALL,
    )
    for match in pattern.finditer(markup):
        try:
            data = json.loads(match.group(1))
        except (TypeError, ValueError):
            continue
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            if candidate.get("@type") == "VideoObject":
                return candidate
    return {}


def _conf_data(markup: str) -> Dict[str, Any]:
    """Return ``window.xv.conf.data`` from the page.

    The page's JavaScript config carries the performer list and uploader,
    which are not present in the rendered HTML.
    """
    match = re.search(
        r"window\.xv\.conf\s*=\s*(\{.*?\});\s*</script>", markup, re.DOTALL
    )
    if not match:
        return {}
    try:
        conf = json.loads(match.group(1))
    except (TypeError, ValueError):
        return {}
    data = conf.get("data") if isinstance(conf, dict) else None
    return data if isinstance(data, dict) else {}


def _video_title(markup: str, ld: Dict[str, Any]) -> str:
    candidates = [
        ld.get("name"),
        _og_value(markup, "og:title"),
    ]
    visible = re.search(
        r'<div[^>]+class="[^"]*\bvideo-title\b[^"]*"[^>]*>\s*<strong>(.*?)</strong>',
        markup,
        re.DOTALL | re.IGNORECASE,
    )
    if visible:
        candidates.append(visible.group(1))
    page_title = re.search(r"<title>(.*?)</title>", markup, re.DOTALL)
    if page_title:
        candidates.append(page_title.group(1))

    for candidate in candidates:
        title = _clean_text(candidate)
        title = re.sub(r"(?i)\s+-\s+XNXX\.COM\s*$", "", title).strip()
        if title:
            return title
    return ""


def _video_date(ld: Dict[str, Any]) -> Optional[str]:
    raw = ld.get("uploadDate")
    if not raw:
        return None
    match = re.match(r"^(\d{4}-\d{2}-\d{2})", str(raw).strip())
    return match.group(1) if match else None


def _video_image(markup: str, ld: Dict[str, Any]) -> Optional[str]:
    thumbnails = ld.get("thumbnailUrl")
    if isinstance(thumbnails, str):
        thumbnails = [thumbnails]
    if isinstance(thumbnails, list):
        for thumbnail in thumbnails:
            if thumbnail:
                return _clean_text(thumbnail)
    return _og_value(markup, "og:image") or None


def _same_title(first: str, second: str) -> bool:
    return normalize_title(first) == normalize_title(second)


def _video_details(markup: str, ld: Dict[str, Any], title: str) -> Optional[str]:
    visible = re.search(
        r'<p[^>]+class="[^"]*\bvideo-description\b[^"]*"[^>]*>(.*?)</p>',
        markup,
        re.DOTALL | re.IGNORECASE,
    )
    details = _clean_text(visible.group(1)) if visible else ""
    if not details:
        details = _clean_text(ld.get("description"))
    if not details or (title and _same_title(details, title)):
        return None
    if title and details.casefold() == f"{title.casefold()}, free sex video":
        return None
    return details or None


def _performers_from_conf(data: Dict[str, Any]) -> List[Dict[str, str]]:
    models = data.get("video_models")
    names: List[str] = []
    if isinstance(models, dict):
        for model in models.values():
            if isinstance(model, dict):
                name = _clean_text(model.get("name"))
                if name:
                    names.append(name)
    elif isinstance(models, list):
        for model in models:
            if isinstance(model, dict):
                name = _clean_text(model.get("name"))
                if name:
                    names.append(name)
    return _dedupe(names)


def _performers_from_html(markup: str) -> List[Dict[str, str]]:
    names = [
        _clean_text(match.group(1))
        for match in re.finditer(
            r'<a[^>]+class="[^"]*\bis-pornstar\b[^"]*"[^>]*>(.*?)</a>',
            markup,
            re.DOTALL | re.IGNORECASE,
        )
    ]
    return _dedupe(names)


def _tags(markup: str, data: Dict[str, Any]) -> List[Dict[str, str]]:
    tags = data.get("video_tags")
    names: List[str] = []
    if isinstance(tags, list):
        names = [_clean_text(tag) for tag in tags if _clean_text(tag)]
    if not names:
        names = [
            _clean_text(match.group(1))
            for match in re.finditer(
                r'<a[^>]+class="[^"]*\bis-keyword\b[^"]*"[^>]*>(.*?)</a>',
                markup,
                re.DOTALL | re.IGNORECASE,
            )
        ]
    return _dedupe(names)


def _studio(markup: str, data: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Use the uploader channel shown on the page; fall back to the sponsor."""
    plate = re.search(
        r'<a[^>]*class="[^"]*(?:free|gold)-plate[^"]*"[^>]*>(.*?)</a>',
        markup,
        re.DOTALL | re.IGNORECASE,
    )
    if plate:
        tag = plate.group(0)
        name = _clean_text(plate.group(1))
        href = re.search(r'href="([^"]+)"', tag, re.IGNORECASE)
        if name:
            studio = {"name": name}
            if href:
                studio["url"] = urllib.parse.urljoin(BASE, _html.unescape(href.group(1)))
            return studio

    sponsors = data.get("sponsors")
    if isinstance(sponsors, list):
        for sponsor in sponsors:
            if not isinstance(sponsor, dict):
                continue
            name = _clean_text(sponsor.get("n"))
            if name and not PROMO_SPONSOR_RE.search(name):
                studio = {"name": name}
                if sponsor.get("u"):
                    studio["url"] = _clean_text(sponsor["u"])
                return studio

    uploader = _clean_text(data.get("uploader"))
    if uploader:
        return {
            "name": uploader.replace("_", " ").replace("-", " ").title(),
            "url": f"{BASE}/porn-maker/{uploader}",
        }

    return None


def _dedupe(names: Iterable[str]) -> List[Dict[str, str]]:
    seen = set()
    result = []
    for name in names:
        cleaned = name.strip()
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            result.append({"name": cleaned})
    return result


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in data.items() if value not in (None, "", [], {})}


# ---------------------------------------------------------------------------
# Scene and performer parsing
# ---------------------------------------------------------------------------


def parse_scene(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    """Convert an xnxx video page into a Stash scene fragment."""
    ld = _json_ld(markup)
    data = _conf_data(markup)

    title = _video_title(markup, ld)
    if not title:
        raise ScraperError("Page has no scene title")

    performers = _performers_from_conf(data) or _performers_from_html(markup)

    fragment: Dict[str, Any] = {
        "title": title,
        "url": _og_value(markup, "og:url") or url,
        "date": _video_date(ld),
        "image": _video_image(markup, ld),
        "details": _video_details(markup, ld, title),
        "studio": _studio(markup, data),
        "performers": performers,
        "tags": _tags(markup, data),
    }
    return _without_empty(fragment)


def parse_performer(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    """Convert an xnxx /pornstar/ page into a Stash performer fragment."""
    data = _conf_data(markup)
    user = data.get("user") if isinstance(data, dict) else None
    if not isinstance(user, dict):
        raise ScraperError("Page is not an xnxx performer profile")

    name = _clean_text(user.get("display") or user.get("username"))
    if not name:
        raise ScraperError("Performer page has no name")

    profile = _clean_text(user.get("url")) or url
    gender = GENDER_MAP.get(
        _clean_text(user.get("sex")).casefold(), _clean_text(user.get("sex")) or None
    )

    fragment: Dict[str, Any] = {
        "name": name,
        "url": urllib.parse.urljoin(BASE, profile) if profile else None,
        "image": _clean_text(user.get("profile_picture"))
        or _clean_text(user.get("profile_picture_small"))
        or None,
        "gender": gender,
    }
    return _without_empty(fragment)


def parse_search(markup: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse the search results page into scene fragments."""
    results: List[Dict[str, Any]] = []
    chunks = re.split(r'<div id="video_', markup, flags=re.IGNORECASE)[1:]
    for chunk in chunks:
        href = re.search(r'href="(/video-[^"]+)"', chunk, re.IGNORECASE)
        if not href:
            continue
        title_match = re.search(
            r'<div class="thumb-under">.*?<p>.*?<a[^>]*title="([^"]*)"',
            chunk,
            re.IGNORECASE | re.DOTALL,
        )
        image = re.search(r'(?<!-)\bdata-src="([^"]+)"', chunk)
        result: Dict[str, Any] = {
            "title": _clean_text(title_match.group(1)) if title_match else "",
            "url": urllib.parse.urljoin(BASE, _html.unescape(href.group(1))),
            "image": _clean_text(image.group(1)) if image else None,
        }
        result = _without_empty(result)
        if result.get("title") and result.get("url"):
            results.append(result)
        if len(results) >= limit:
            break
    return results


# ---------------------------------------------------------------------------
# Fetching and lookup
# ---------------------------------------------------------------------------


def video_id_from(value: Any) -> str:
    """Accept a video id, an xnxx video URL, or an embedframe URL."""
    text = str(value).strip()
    if not text:
        raise ScraperError("No video URL or id supplied")

    if "/" not in text and not re.match(r"(?i)^https?:", text):
        if re.fullmatch(r"[A-Za-z0-9]{4,12}", text):
            return text
        raise ScraperError(f"Could not find an xnxx video id in {value!r}")

    parsed = urllib.parse.urlsplit(text)
    host = (parsed.hostname or "").lower()
    if host and not (host == "xnxx.com" or host.endswith(".xnxx.com")):
        raise ScraperError(f"Not an xnxx.com URL: {value!r}")

    match = VIDEO_PATH_RE.search(parsed.path)
    if match:
        return match.group(1)
    raise ScraperError(f"Could not find an xnxx video id in {value!r}")


def video_url(value: Any) -> str:
    """Return a canonical video page URL for an id or any video URL."""
    return f"{BASE}/video-{video_id_from(value)}/x"


def fetch_video(value: Any) -> Dict[str, Any]:
    """Fetch and parse the full scene for a video id or URL."""
    url = video_url(value)
    try:
        return parse_scene(http_text(url), url)
    except ScraperError as exc:
        raise ScraperError(f"{exc} ({url})") from exc


def performer_id_from(value: Any) -> str:
    """Accept a pornstar slug or an xnxx /pornstar/ URL."""
    text = str(value).strip().strip("/")
    match = PERFORMER_PATH_RE.search(text)
    if match:
        return match.group(1)
    if PERFORMER_SLUG_RE.match(text) and "/" not in text:
        return text
    raise ScraperError(f"Could not find an xnxx performer in {value!r}")


def fetch_performer(value: Any) -> Dict[str, Any]:
    """Fetch and parse an xnxx performer profile."""
    slug = performer_id_from(value)
    url = f"{BASE}/pornstar/{slug}"
    try:
        return parse_performer(http_text(url), url)
    except ScraperError as exc:
        raise ScraperError(f"{exc} ({url})") from exc


def search_url(title: str) -> str:
    query = clean_title(title) or str(title or "").strip()
    return f"{BASE}/search/{urllib.parse.quote_plus(query)}"


def search_videos(title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Return scene search results for *title* (site relevance order)."""
    if not str(title or "").strip():
        return []
    try:
        markup = http_text(search_url(title))
    except ScraperError as exc:
        # XNXX answers 404 when a query has no results; that is a miss.
        if exc.status in (404, 410):
            return []
        raise
    return parse_search(markup, limit=limit)


# ---------------------------------------------------------------------------
# Title and filename matching
# ---------------------------------------------------------------------------


def clean_title(value: str) -> str:
    """Strip paths, extensions, ids and site branding from a title/filename."""
    text = re.split(r"[\\/]", str(value or "").strip())[-1]
    text = EXTENSION_RE.sub("", text)
    text = BRACKETED_ID_RE.sub(" ", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"(?i)^\s*video-?[a-z0-9]{4,12}\s*[-_ ]*", "", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def filename_video_id(value: str) -> Optional[str]:
    """Extract an xnxx encoded id from a downloaded file name."""
    base = re.split(r"[\\/]", str(value or ""))[-1]
    patterns = (
        (r"\[([A-Za-z0-9]{6,8})\]", False),
        (r"(?i)\bvideo-([A-Za-z0-9]{6,8})\b", False),
        # JDownloader names files "<id>_<title>". Require a digit so an
        # ordinary word at the start of a title is not mistaken for an id.
        (r"^([A-Za-z0-9]{6,8})[_\-. ]", True),
    )
    for pattern, needs_digit in patterns:
        match = re.search(pattern, base)
        if not match:
            continue
        candidate = match.group(1)
        if not re.search(r"[A-Za-z]", candidate):
            continue
        if needs_digit and not re.search(r"\d", candidate):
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
    try:
        return fetch_video(best["url"])
    except ScraperError:
        return _without_empty(
            {
                "title": best.get("title"),
                "url": best.get("url"),
                "image": best.get("image"),
            }
        )


def _enrich_scene(scene: Dict[str, Any]) -> Dict[str, Any]:
    """Replace a search card with the fully parsed video page.

    Search results only carry a title, URL and thumbnail. Stash consumes those
    cards directly for ``sceneByName``, so without a detail fetch the
    description, tags, performers, studio and date never reach it.
    """
    url = str(scene.get("url") or "")
    if url and VIDEO_PATH_RE.search(urllib.parse.urlsplit(url).path):
        try:
            return fetch_video(url)
        except ScraperError:
            pass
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
        return _enrich_best(search_videos(name, limit=20), clean_title(name) or name)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        if url and VIDEO_PATH_RE.search(urllib.parse.urlsplit(str(url)).path):
            return fetch_video(url)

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
        # xnxx has no performer search endpoint, so a name-only lookup cannot
        # be resolved reliably.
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
        description="Scrape xnxx.com metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: XNXX_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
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

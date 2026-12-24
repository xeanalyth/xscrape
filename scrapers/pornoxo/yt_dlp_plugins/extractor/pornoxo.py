"""yt-dlp extractor plugin for pornoxo.com (PornoXO).

Scene pages live at ``/videos/<id>/<slug>/`` and embed pages at
``/embed/<id>/<token>/<width>/<height>/``.  The player configuration is a
JavaScript object on the page with a ``sources`` mapping (an adaptive HLS URL
under ``hlsAuto``, or ``hls``/``mp4`` lists) and a numeric ``videoDuration``;
scene pages also carry schema.org ``VideoObject`` JSON-LD with the title,
thumbnail, upload date and tags.

For visitors in regions with mandatory age verification the site returns an
age-gate shell on scene URLs.  When the page is age-gated or behind a
Cloudflare challenge the extractor retries through the configured
FlareSolverr/Byparr endpoint, forwarding yt-dlp's proxy so the solver can
follow a remote egress.
"""

from __future__ import annotations

import html as _html
import json
import os
import re
from urllib.parse import urljoin

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    parse_duration,
    str_or_none,
    url_or_none,
)

try:
    from yt_dlp_plugins.extractor._xscrape_flaresolverr import (
        request_with_session as _request_with_session_shared,
        solver_default_url as _solver_default_url_shared,
    )
except ImportError:  # repo tests load plugins via spec_from_file_location
    import sys as _sys
    from pathlib import Path as _Path
    _shared_plugins = (
        _Path(__file__).resolve().parents[3]
        / "hqporner" / "yt_dlp_plugins" / "extractor"
    )
    if str(_shared_plugins) not in _sys.path:
        _sys.path.insert(0, str(_shared_plugins))
    from _xscrape_flaresolverr import (  # type: ignore[no-redef]
        request_with_session as _request_with_session_shared,
        solver_default_url as _solver_default_url_shared,
    )

__all__ = ["PornoXOIE"]

FLARESOLVERR_URL = (
    os.environ.get("PORNOXO_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or _solver_default_url_shared()
)
FLARESOLVERR_TIMEOUT = 180000
FLARESOLVERR_SESSION = (
    os.environ.get("PORNOXO_FLARESOLVERR_SESSION") or "pornoxo-ytdlp")

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_SITE_TITLE_RE = re.compile(
    r"^(?:PornoXO(?:\.com)?\s*[-|]\s*|\s*[-|]\s*PornoXO(?:\.com)?)$", re.I)
_GENERIC_DESCRIPTION_PREFIX = "porno tube videos and adult tube movies"
_JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I)
_META_RE = re.compile(r"<meta\b[^>]*>", re.I)
_ATTR_RE = re.compile(
    r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*"""
    r"""(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""",
)


def _attr(tag, name):
    for match in _ATTR_RE.finditer(tag or ""):
        if match.group(1).casefold() != name.casefold():
            continue
        value = match.group(2)
        if value is None:
            value = match.group(3)
        if value is None:
            value = match.group(4)
        return _html.unescape(value or "").strip()
    return None


def _clean(value):
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    text = _html.unescape(text)
    return re.sub(r"\s+", " ", text).strip() or None


def _meta_content(webpage, *names):
    wanted = {name.casefold() for name in names}
    for tag in _META_RE.findall(webpage or ""):
        key = (_attr(tag, "name") or _attr(tag, "property") or "").casefold()
        if key in wanted:
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _json_ld_nodes(webpage):
    nodes = []
    for match in _JSON_LD_RE.finditer(webpage or ""):
        raw = _html.unescape(match.group(1)).strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            nodes.extend(node for node in data["@graph"]
                         if isinstance(node, dict))
        elif isinstance(data, dict):
            nodes.append(data)
        elif isinstance(data, list):
            nodes.extend(node for node in data if isinstance(node, dict))
    return nodes


def _video_ld(webpage):
    for node in _json_ld_nodes(webpage):
        kind = node.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "VideoObject" in kinds:
            return node
    return {}


def _js_unescape(value):
    text = str(value or "")
    text = text.replace("\\/", "/")
    text = re.sub(
        r"\\u([0-9a-fA-F]{4})",
        lambda match: chr(int(match.group(1), 16)),
        text,
    )
    return _html.unescape(text)


def _balanced_object(text, start):
    """Return the balanced ``{...}`` object beginning at *start*."""
    if start < 0 or start >= len(text) or text[start] != "{":
        return None
    depth = 0
    quote = None
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in ('"', "'"):
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def _extract_sources(webpage):
    for match in re.finditer(r'(?:"sources"|(?<![\w$])sources)\s*:\s*',
                             webpage or ""):
        start = webpage.find("{", match.end())
        if start < 0 or start - match.end() > 8:
            continue
        candidate = _balanced_object(webpage, start)
        if not candidate:
            continue
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict) and data:
            return data
    return {}


def _player_value(webpage, name):
    match = re.search(
        rf'\b{re.escape(name)}\s*:\s*(?:"([^"]*)"|\'([^\']*)\')',
        webpage or "", re.S)
    if not match:
        return None
    value = match.group(1) if match.group(1) is not None else match.group(2)
    return _js_unescape(value)


def _player_number(webpage, name):
    match = re.search(
        rf'\b{re.escape(name)}\s*:\s*(\d+(?:\.\d+)?)', webpage or "")
    return int_or_none(float(match.group(1))) if match else None


def _upload_date(value):
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    if not match:
        return None
    return "".join(match.groups())


def _looks_blocked(webpage):
    return (
        "Age Verification is required" in webpage
        or "Just a moment..." in webpage
        or "cf-chl-" in webpage
        or "ageRequired: true" in webpage
    )


def _flaresolverr_page(url, proxy=None):
    """Return *url* through FlareSolverr/Byparr, or None if unavailable."""
    if not FLARESOLVERR_URL:
        return None
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": FLARESOLVERR_TIMEOUT,
    }
    data = _request_with_session_shared(
        FLARESOLVERR_URL, payload, FLARESOLVERR_TIMEOUT / 1000 + 25,
        session=FLARESOLVERR_SESSION, proxy=proxy)
    if not isinstance(data, dict):
        return None
    if str(data.get("status") or "").casefold() != "ok":
        return None
    solution = data.get("solution") or {}
    body = solution.get("response")
    return str(body) if body else None


def _title_from_document(title):
    text = _clean(title)
    if not text:
        return None
    if text.casefold().startswith("pornoxo.com - "):
        return text[len("pornoxo.com - "):].strip() or None
    text = re.sub(r"\s*[|\-]\s*PornoXO(?:\.com)?\s*$", "", text, flags=re.I)
    text = re.sub(r"^PornoXO(?:\.com)?\s*[|\-]\s*", "", text, flags=re.I)
    text = text.strip()
    if not text or _SITE_TITLE_RE.match(text):
        return None
    return text


def _extract_title(webpage, video_ld, display_id=None):
    candidates = [
        video_ld.get("name"),
        _html.unescape(re.search(
            r"<h1\b[^>]*>(.*?)</h1>", webpage or "", re.S | re.I
        ).group(1)) if re.search(
            r"<h1\b[^>]*>(.*?)</h1>", webpage or "", re.S | re.I) else None,
        _meta_content(webpage, "og:title", "twitter:title"),
        re.search(
            r"<title\b[^>]*>(.*?)</title>", webpage or "", re.S | re.I
        ).group(1) if re.search(
            r"<title\b[^>]*>(.*?)</title>", webpage or "", re.S | re.I) else None,
    ]
    for candidate in candidates:
        title = _clean(candidate)
        if not title:
            continue
        if candidate is candidates[-1]:
            title = _title_from_document(title)
        else:
            title = _title_from_document(title) or title
        if title:
            return title
    if display_id:
        return _clean(display_id.replace("-", " ")) or f"PornoXO {display_id}"
    return "PornoXO video"


def _extract_tags(webpage, video_ld):
    tags = []
    keywords = video_ld.get("keywords")
    if isinstance(keywords, list):
        raw_values = keywords
    elif isinstance(keywords, str):
        raw_values = re.split(r"[,|]", keywords)
    else:
        raw_values = []
    for value in raw_values:
        tag = _clean(value)
        if tag:
            tags.append(tag)
    if not tags:
        for match in re.finditer(
                r'<a\b[^>]*class=["\'][^"\']*\bbtn-tag\b[^"\']*["\'][^>]*>'
                r"(.*?)</a>", webpage or "", re.S | re.I):
            tag = _clean(match.group(1))
            if tag:
                tags.append(tag)
    if not tags:
        meta_keywords = _meta_content(webpage, "keywords")
        if meta_keywords:
            tags = [
                _clean(value) for value in re.split(r"[,|]", meta_keywords)
                if _clean(value)
            ]
    result = []
    seen = set()
    for tag in tags:
        key = tag.casefold()
        if key not in seen:
            seen.add(key)
            result.append(tag)
    return result


def _extract_description(webpage, video_ld, title, tags):
    description = _meta_content(
        webpage, "og:description", "twitter:description", "description")
    if not description:
        description = video_ld.get("description")
    description = _clean(description)
    if not description:
        return None
    if description.casefold().startswith(_GENERIC_DESCRIPTION_PREFIX):
        description = _clean(video_ld.get("description"))
    if not description:
        return None
    if title and description.casefold() in (
            title.casefold(),
            f"{title} featuring {', '.join(tags)}".casefold()):
        return None
    if tags and description.casefold() == ", ".join(tags).casefold():
        return None
    return description


def _extract_uploader(webpage):
    match = re.search(
        r'<a\b[^>]*class=["\'][^"\']*\buser-uploader\b[^"\']*["\'][^>]*>'
        r"(.*?)</a>", webpage or "", re.S | re.I)
    if not match:
        return None
    tag = match.group(0).split(">", 1)[0] + ">"
    named = _attr(tag, "title")
    return _clean(named) or _clean(match.group(1))


def _extract_thumbnail(webpage, video_ld):
    thumbs = video_ld.get("thumbnailUrl")
    if isinstance(thumbs, list):
        for value in thumbs:
            url = url_or_none(value)
            if url:
                return url
    elif isinstance(thumbs, str):
        url = url_or_none(thumbs)
        if url:
            return url
    poster = _player_value(webpage, "poster")
    if poster:
        url = url_or_none(urljoin("https://www.pornoxo.com/", poster))
        if url:
            return url
    for name in ("og:image", "twitter:image"):
        url = url_or_none(_meta_content(webpage, name))
        if url:
            return url
    return None


def _parse_quality(value):
    match = re.search(r"(\d{3,4})", str(value or ""))
    return int_or_none(match.group(1)) if match else None


class PornoXOIE(InfoExtractor):
    IE_NAME = "PornoXO"
    _VALID_URL = (
        r"https?://(?:www\.|m\.)?pornoxo\.com/"
        r"(?:videos/(?P<id>\d+)/(?P<display_id>[^/?#]+)(?:\.html)?/?"
        r"|embed/(?P<embed_id>\d+)(?:/[^?#]*)?)(?:[?#].*)?$"
    )
    _TESTS = [{
        "url": (
            "https://www.pornoxo.com/videos/3013690/"
            "japanese-hot-girl-in-stockings-satisfies-horny-legs-lover/"
        ),
        "info_dict": {
            "id": "3013690",
            "display_id": (
                "japanese-hot-girl-in-stockings-satisfies-horny-legs-lover"
            ),
            "title": (
                "Japanese hot girl in stockings satisfies horny legs lover"
            ),
            "ext": "mp4",
            "duration": 858,
            "upload_date": "20261224",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }, {
        "url": (
            "https://www.pornoxo.com/embed/3013690/9260/600/370/"
        ),
        "only_matching": True,
    }, {
        "url": (
            "https://www.pornoxo.com/videos/2013033/"
            "raunchy-threesome-session-starring-dani-and-gigi/"
        ),
        "only_matching": True,
    }]

    def _solver_proxy(self):
        proxy = self.get_param("proxy")
        if proxy:
            return proxy
        for name in ("PORNOXO_PROXY", "HTTPS_PROXY", "https_proxy",
                     "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            value = os.environ.get(name)
            if value and value.strip():
                return value.strip()
        return None

    def _download_page(self, url, video_id):
        webpage = None
        error = None
        try:
            webpage = self._download_webpage(
                url, video_id, note="Downloading PornoXO page",
                headers={"User-Agent": _USER_AGENT})
        except Exception as exc:
            error = exc
        if webpage and not _looks_blocked(webpage):
            return webpage
        solved = _flaresolverr_page(url, self._solver_proxy())
        if solved and not _looks_blocked(solved):
            return solved
        if webpage and "Age Verification is required" in webpage:
            raise ExtractorError(
                "PornoXO requires age verification for this egress; use a "
                "verified browser cookie jar (--cookies) or run through the "
                "configured solver/proxy", expected=True)
        if webpage and _looks_blocked(webpage):
            raise ExtractorError(
                "PornoXO page is behind an age/Cloudflare gate and the "
                "configured solver could not retrieve it", expected=True)
        if error:
            raise error
        raise ExtractorError(
            "Unable to download PornoXO page", expected=True)

    def _formats_from_sources(self, sources, video_id, referer):
        headers = {"Referer": referer, "User-Agent": _USER_AGENT}
        formats = []
        hls_auto = sources.get("hlsAuto")
        if isinstance(hls_auto, str) and hls_auto.strip():
            hls_url = url_or_none(_js_unescape(hls_auto).strip())
            if hls_url:
                extracted = self._extract_m3u8_formats(
                    hls_url, video_id, "mp4",
                    entry_protocol="m3u8_native", m3u8_id="hls",
                    headers=headers, fatal=False)
                for fmt in extracted or []:
                    fmt.setdefault("http_headers", {}).update(headers)
                formats.extend(extracted or [])
                if not extracted:
                    formats.append({
                        "url": hls_url,
                        "format_id": "hls-auto",
                        "ext": "mp4",
                        "protocol": "m3u8_native",
                        "http_headers": headers,
                    })
        for kind in ("hls", "mp4"):
            entries = sources.get(kind)
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                src = entry.get("src") or entry.get("url")
                if not isinstance(src, str):
                    continue
                format_url = url_or_none(_js_unescape(src).strip())
                if not format_url:
                    continue
                quality = entry.get("quality") or entry.get("label")
                height = _parse_quality(quality)
                if kind == "hls" or determine_ext(
                        format_url.split("?")[0]) == "m3u8":
                    extracted = self._extract_m3u8_formats(
                        format_url, video_id, "mp4",
                        entry_protocol="m3u8_native",
                        m3u8_id=f"hls-{quality or len(formats)}",
                        headers=headers, fatal=False)
                    for fmt in extracted or []:
                        if height and not fmt.get("height"):
                            fmt["height"] = height
                        fmt.setdefault("http_headers", {}).update(headers)
                    formats.extend(extracted or [])
                    continue
                fmt = {
                    "url": format_url,
                    "format_id": str(quality) if quality else f"mp4-{len(formats)}",
                    "ext": determine_ext(format_url.split("?")[0]) or "mp4",
                    "http_headers": dict(headers),
                }
                if height:
                    fmt["height"] = height
                    fmt["format_note"] = f"{height}p"
                formats.append(fmt)
        return formats

    def _real_extract(self, url):
        match = self._match_valid_url(url)
        video_id = match.group("id") or match.group("embed_id")
        display_id = match.group("display_id") or str_or_none(video_id)
        webpage = self._download_page(url, video_id)

        video_ld = _video_ld(webpage)
        title = _extract_title(webpage, video_ld, display_id)
        tags = _extract_tags(webpage, video_ld)
        sources = _extract_sources(webpage)
        formats = self._formats_from_sources(sources, video_id, url)
        if not formats:
            raise ExtractorError(
                "No downloadable video source found on the PornoXO page",
                expected=True)

        duration = _player_number(webpage, "videoDuration")
        if not duration:
            duration = parse_duration(video_ld.get("duration"))
        upload_date = _upload_date(
            video_ld.get("uploadDate") or video_ld.get("datePublished"))
        if not upload_date:
            added = re.search(
                r"\bAdded\s+(\d{4}-\d{2}-\d{2})", webpage or "", re.I)
            upload_date = _upload_date(added.group(1)) if added else None
        view_count = int_or_none(
            (video_ld.get("interactionStatistic") or {}).get(
                "userInteractionCount")
            if isinstance(video_ld.get("interactionStatistic"), dict) else None)
        if view_count is None:
            views = re.search(r"([\d,]+)\s*Views", webpage or "", re.I)
            view_count = int_or_none(
                views.group(1).replace(",", "")) if views else None

        info = {
            "id": video_id,
            "display_id": display_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
            "thumbnail": _extract_thumbnail(webpage, video_ld),
            "description": _extract_description(
                webpage, video_ld, title, tags),
            "duration": duration,
            "upload_date": upload_date,
            "view_count": view_count,
            "tags": tags or None,
            "uploader": _extract_uploader(webpage),
        }
        return info

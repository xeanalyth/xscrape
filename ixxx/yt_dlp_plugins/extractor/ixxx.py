"""yt-dlp extractor plugin for ixxx.com.

iXXX is an aggregator.  A scene card on a category, search or performer page
links through ``/out/?l=...``; that payload contains the original source URL.
The plugin decodes the URL and hands it to yt-dlp's normal extractor selection,
so a supported source site (Xozilla, EPorner, FapHouse, ...) is handled by its
own extractor and the generic extractor is the fallback.

iXXX also has legacy/self-hosted scene paths (``/video/``, ``/videos/``,
``/v/``, ``/watch/`` and ``/embed/``).  For those the page is parsed directly:
JSON-LD, OpenGraph, ``<video>``/``<source>`` tags and JavaScript player payloads
can all provide direct MP4, HLS (``.m3u8``) or DASH (``.mpd``) formats.

The site enforces a server-side age gate backed by AgeGO, AgeVerif and Yoti.
An unverified request is redirected to ``/age-verification`` and the server
deletes the ``ageVerification`` cookie.  A verified browser cookie can be
supplied with the usual yt-dlp ``--cookies``/``--cookies-from-browser``
options.  The plugin reports a clear error instead of a bare redirect.

Install from this folder::

    mkdir -p ~/.config/yt-dlp/plugins/ixxx
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/ixxx/yt_dlp_plugins
"""

from __future__ import annotations

import base64
import html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    parse_duration,
    parse_iso8601,
    url_or_none,
    urljoin,
)

__all__ = ["IxxxIE", "IxxxOutIE"]

BASE = "https://www.ixxx.com"
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
BROWSER_HEADERS = {
    "User-Agent": _USER_AGENT,
    "Referer": f"{BASE}/",
}

AGE_GATE_ERROR = (
    "iXXX requires age verification from this network. The request was "
    "redirected to https://www.ixxx.com/age-verification and the server sent "
    "ageVerification=deleted. The gate is backed by AgeGO, AgeVerif or Yoti; "
    "static cookies and headers do not bypass it. Pass a verified browser "
    "cookie with --cookies/--cookies-from-browser, or use yt-dlp from a "
    "verified session/proxy."
)

CLOUDFLARE_ERROR = (
    "iXXX returned a Cloudflare challenge or a 403/429/503 response. yt-dlp "
    "needs TLS impersonation: install curl_cffi (pip install curl_cffi, or "
    "pip install \"yt-dlp[default]\") and retry."
)

_URL_RE = re.compile(
    r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+")
_B64_PREFIX_RE = re.compile(
    r"(?:aHR0cHM6|aHR0cDov|aHR0cDovLw)[A-Za-z0-9+/=_-]+")
_LD_JSON_RE = re.compile(
    r"<script\b[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.I | re.S,
)
_SOURCE_RE = re.compile(r"<source\b(?P<attrs>[^>]*)>", re.I)
_VIDEO_RE = re.compile(r"<video\b(?P<attrs>[^>]*)>", re.I)
_ATTR_RE = re.compile(
    r"(?P<key>[^\s=/>]+)\s*=\s*(?P<quote>[\"'])(?P<value>.*?)(?P=quote)",
    re.S,
)
_MEDIA_URL_RE = re.compile(
    r"(?:https?:)?//[^\"'<>\s\\]+?\.(?:m3u8|mpd|mp4|webm|mkv)"
    r"(?:\?[^\"'<>\s\\]*)?",
    re.I,
)


def _attrs(tag):
    return {
        match.group("key").lower(): html.unescape(match.group("value"))
        for match in _ATTR_RE.finditer(tag)
    }


def _clean_title(value):
    text = html.unescape(re.sub(r"<[^>]+>", " ", value or ""))
    text = re.sub(r"(?i)\.(?:mp4|mkv|webm|avi|mov|m4v)$", "", text.strip())
    text = re.sub(
        r"(?i)\s*[-\u2013|]\s*(?:i\s*xxx(?:\.com)?|xxx videos?)\s*$",
        "", text)
    return " ".join(text.split()).strip(" -–—|:")


def _parse_date(value):
    timestamp = parse_iso8601(str(value or ""))
    if timestamp is not None:
        import datetime
        return datetime.datetime.fromtimestamp(
            timestamp, datetime.timezone.utc).strftime("%Y%m%d")
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "".join(match.groups()) if match else None


def _format_height(value):
    text = str(value or "")
    match = re.search(r"(?<!\d)(\d{3,4})\s*p(?:\d+)?\b", text, re.I)
    if match:
        return int(match.group(1))
    match = re.fullmatch(r"\s*(\d{3,4})\s*", text)
    return int(match.group(1)) if match else None


def _looks_like_age_gate(webpage, final_url=None):
    path = urllib.parse.urlsplit(final_url or "").path.casefold()
    if path.endswith("/age-verification"):
        return True
    head = (webpage or "")[:40000]
    return bool(
        re.search(r'id=["\']age-verification["\']', head, re.I)
        or "age-verification-title" in head
        or re.search(r'<html\b[^>]*\bbody-locked\b', head, re.I)
        or (
            "agego-config" in head
            and "age-verification" in head
            and "Please verify your age" in head
        )
    )


def _looks_like_cloudflare(webpage):
    head = (webpage or "")[:20000]
    return bool(
        re.search(
            r"(?is)<title>\s*(?:just a moment\.\.\.|attention required!?|"
            r"access denied)\s*</title>",
            head,
        )
        or "cf-error-details" in head
        or ("Just a moment..." in head and "challenge-platform" in head)
    )


def _urls_from_payload(value):
    text = urllib.parse.unquote(html.unescape(value or ""))
    found = []
    direct = _URL_RE.search(text)
    if direct:
        found.append(direct.group(0))

    for match in _B64_PREFIX_RE.finditer(text):
        raw = match.group(0)
        for cut in range(0, 9):
            candidate = raw[:len(raw) - cut] if cut else raw
            candidate = candidate.replace("-", "+").replace("_", "/")
            candidate += "=" * ((4 - len(candidate) % 4) % 4)
            try:
                decoded = base64.b64decode(candidate, validate=False)
                decoded_text = decoded.decode("utf-8", "replace")
            except (ValueError, TypeError):
                continue
            for url_match in _URL_RE.finditer(decoded_text):
                url = url_match.group(0)
                if url not in found:
                    found.append(url)
    return found


def _outbound_target(url):
    parts = urllib.parse.urlsplit(html.unescape(url or ""))
    for match in re.finditer(r"(?:^|[?&])([^=&#]+)=([^&#]*)", parts.query):
        key = urllib.parse.unquote_plus(match.group(1))
        value = urllib.parse.unquote(match.group(2))
        if key not in ("l", "url", "u", "target", "to"):
            continue
        candidates = _urls_from_payload(value) if key == "l" else [value]
        for candidate in candidates:
            candidate = html.unescape(candidate).strip().rstrip(".,;)")
            if candidate.startswith(("http://", "https://")):
                host = (urllib.parse.urlsplit(candidate).hostname or "").casefold()
                if not (host == "ixxx.com" or host.endswith(".ixxx.com")):
                    return candidate
    return None


def _json_ld_objects(webpage):
    objects = []

    def add(value):
        if isinstance(value, list):
            for item in value:
                add(item)
        elif isinstance(value, dict):
            objects.append(value)
            if value.get("@graph") is not None:
                add(value["@graph"])

    for match in _LD_JSON_RE.finditer(webpage):
        raw = match.group(1).strip()
        raw = re.sub(r"^\s*(?:<!--|//\s*<!\[CDATA\[)", "", raw)
        raw = re.sub(r"(?:-->|//\s*\]\]>)\s*$", "", raw).strip()
        try:
            import json
            add(json.loads(raw))
        except (TypeError, ValueError):
            continue
    return objects


def _video_json_ld(webpage):
    wanted = {"videoobject", "movie", "clip", "tvepisode", "episode"}
    for item in _json_ld_objects(webpage):
        types = item.get("@type")
        if isinstance(types, str):
            types = [types]
        if any(str(value).casefold() in wanted for value in types or []):
            return item
    return {}


def _names(value):
    if isinstance(value, (str, dict)):
        value = [value]
    if not isinstance(value, list):
        return []
    names = []
    for item in value:
        if isinstance(item, dict):
            name = _clean_title(item.get("name"))
        else:
            name = _clean_title(item)
        if name and name.casefold() not in {n.casefold() for n in names}:
            names.append(name)
    return names


def _images(value, base_url):
    if isinstance(value, (str, dict)):
        value = [value]
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("url") or item.get("contentUrl")
        if not item:
            continue
        url = url_or_none(urljoin(base_url, str(item)))
        if url and url not in result:
            result.append(url)
    return result


def _source_entries(webpage, page_url):
    order = []
    entries = {}
    for regex in (_SOURCE_RE, _VIDEO_RE):
        for match in regex.finditer(webpage):
            attrs = _attrs(match.group("attrs"))
            src = attrs.get("src")
            if not src:
                continue
            if attrs.get("type") and not attrs["type"].lower().startswith(
                    ("video/", "application/")):
                continue
            format_url = url_or_none(urljoin(page_url, src))
            if not format_url:
                continue
            label = (
                attrs.get("label")
                or attrs.get("title")
                or attrs.get("res")
                or attrs.get("data-res")
                or ""
            )
            if format_url not in entries:
                entries[format_url] = {"url": format_url, "label": label}
                order.append(format_url)
            elif label and not entries[format_url]["label"]:
                entries[format_url]["label"] = label
    return [entries[url] for url in order]


def _page_media_urls(webpage, page_url):
    text = html.unescape(webpage or "").replace("\\/", "/")
    urls = []
    for match in _MEDIA_URL_RE.finditer(text):
        url = match.group(0)
        if url.startswith("//"):
            url = "https:" + url
        url = url_or_none(urljoin(page_url, url))
        if url and url not in urls:
            urls.append(url)
    return urls


class IxxxOutIE(InfoExtractor):
    """Resolve an iXXX /out/ redirect to the source site's extractor."""

    IE_NAME = "iXXX (outbound)"
    _VALID_URL = r"https?://(?:www\.)?ixxx\.com/(?P<id>out)/?(?:\?.*)?$"
    _TESTS = [{
        "url": (
            "https://www.ixxx.com/out/?l=3AASPc4U%2BTz9q0xqSVpnQ3FpV2Q0"
            "AtlJaHR0cHM6Ly94b3ppbGxhLnh4eC92aWRlb3MvMzIzMjI0L2hvdC1taWxm"
            "LWFuZ2VsYS13aGl0ZS1jcmF6eS1vZmZpY2Utc2V4L80CSKJ0YwHNBsCncG9w"
            "dWxhcgHZMHsiYWxsIjoiIiwib3JpZW50YXRpb24iOiJzdHJhaWdodCIsInBy"
            "aWNpbmciOiIifc0MX85qGIGDqHBvcm5zdGFyzc5jwNk9W3siMSI6IlNyQ2JN"
            "b2N5a1JLIn0seyIyIjoienQxQzE0RGo3ZE0ifSx7IjMiIjo1cUJTdUI2czU0"
            "WCJ9XQ%3D%3D&c=364d0949b277ea82&v=3&"
        ),
        "only_matching": True,
    }]

    def _real_extract(self, url):
        target = _outbound_target(url)
        if not target:
            raise ExtractorError(
                "Could not decode the target URL in this iXXX outbound link",
                expected=True)

        ext = determine_ext(target.split("?")[0])
        if ext in ("m3u8", "mpd", "mp4", "webm", "mkv"):
            title = _clean_title(urllib.parse.unquote(
                urllib.parse.urlsplit(target).path.rstrip("/").split("/")[-1]
            ).replace("-", " ").replace("_", " "))
            formats = []
            if ext == "m3u8":
                formats = self._extract_m3u8_formats(
                    target, "outbound", "mp4", entry_protocol="m3u8_native",
                    m3u8_id="hls", fatal=False)
            elif ext == "mpd":
                formats = self._extract_mpd_formats(
                    target, "outbound", mpd_id="dash", fatal=False)
            else:
                formats = [{
                    "url": target,
                    "format_id": "http",
                    "ext": ext,
                }]
            for fmt in formats:
                fmt.setdefault("http_headers", {})["Referer"] = url
            return {
                "id": "outbound",
                "title": title or "iXXX video",
                "formats": formats,
                "age_limit": 18,
                "webpage_url": url,
            }

        # The source site owns the media.  Delegate to its extractor (or the
        # generic extractor) instead of pretending iXXX hosts the file.
        return self.url_result(target, url_transparent=True)


class IxxxIE(InfoExtractor):
    """Extract legacy/self-hosted iXXX scene pages."""

    IE_NAME = "iXXX"
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?ixxx\.com/
        (?:[a-z]{2}(?:-[a-z]{2})?/)?
        (?:video|videos|v|watch|embed)/
        (?P<id>[^/?#]+)
    """
    _TESTS = [{
        "url": "https://www.ixxx.com/video/12345/example-scene",
        "only_matching": True,
    }, {
        "url": "https://www.ixxx.com/embed/12345",
        "only_matching": True,
    }, {
        "url": "https://www.ixxx.com/v/12345",
        "only_matching": True,
    }]

    def _extract_formats(self, webpage, video_id, page_url):
        formats = []
        seen = set()

        def add(format_url, label="", format_id=None):
            if not format_url or format_url in seen:
                return
            seen.add(format_url)
            ext = determine_ext(format_url.split("?")[0])
            height = _format_height(label) or _format_height(format_url)
            if ext == "m3u8":
                parsed = self._extract_m3u8_formats(
                    format_url, video_id, "mp4",
                    entry_protocol="m3u8_native",
                    m3u8_id=format_id or "hls", fatal=False)
                for fmt in parsed:
                    fmt.setdefault("http_headers", {})["Referer"] = page_url
                formats.extend(parsed)
                return
            if ext == "mpd":
                parsed = self._extract_mpd_formats(
                    format_url, video_id, mpd_id=format_id or "dash",
                    fatal=False)
                for fmt in parsed:
                    fmt.setdefault("http_headers", {})["Referer"] = page_url
                formats.extend(parsed)
                return
            fmt = {
                "url": format_url,
                "format_id": format_id or (f"{height}p" if height else ext
                                           or "source"),
                "ext": ext or "mp4",
                "http_headers": {"Referer": page_url},
            }
            if height:
                fmt["height"] = height
            formats.append(fmt)

        for entry in _source_entries(webpage, page_url):
            add(entry["url"], entry["label"])

        for media_url in _page_media_urls(webpage, page_url):
            add(media_url)

        # Sort direct formats by resolution, keeping HLS/DASH entries stable.
        direct = [fmt for fmt in formats if fmt.get("height")]
        other = [fmt for fmt in formats if not fmt.get("height")]
        direct.sort(key=lambda fmt: fmt.get("height") or 0)
        return other + direct

    def _extract_performers(self, webpage, page_url):
        names = []
        for match in re.finditer(
                r"<a\b[^>]*\bhref=([\"'])(?P<href>[^\"']+)\1[^>]*>"
                r"(?P<body>.*?)</a>",
                webpage, re.I | re.S):
            href = html.unescape(match.group("href"))
            path = urllib.parse.urlsplit(urljoin(page_url, href)).path
            if not re.search(
                    r"/(?:pornstar(?:-gay|-shemale)?|models?|pornstars|girls|"
                    r"actors?|actress|performers?)/[^/]+/?$",
                    path, re.I):
                continue
            name = _clean_title(re.sub(r"[♂♀]", " ", match.group("body")))
            if name and name.casefold() not in {n.casefold() for n in names}:
                names.append(name)
        return names

    def _extract_tags(self, webpage, page_url):
        tags = []
        for match in re.finditer(
                r"<a\b[^>]*\bhref=([\"'])(?P<href>[^\"']+)\1[^>]*>"
                r"(?P<body>.*?)</a>",
                webpage, re.I | re.S):
            href = html.unescape(match.group("href"))
            path = urllib.parse.urlsplit(urljoin(page_url, href)).path
            if not re.match(r"^/(?:c|category)/[^/?#]+/?$|^/tag/.+", path, re.I):
                continue
            name = _clean_title(match.group("body"))
            if name and name.casefold() not in {n.casefold() for n in tags}:
                tags.append(name)
        return tags

    def _extract_studio(self, webpage, page_url):
        for match in re.finditer(
                r"<a\b[^>]*\bhref=([\"'])(?P<href>[^\"']*?/source/"
                r"[^\"']+)\1[^>]*>(?P<body>.*?)</a>",
                webpage, re.I | re.S):
            name = _clean_title(match.group("body"))
            if name:
                return {
                    "name": name,
                    "url": urljoin(page_url, html.unescape(match.group("href"))),
                }
        return None

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id")

        try:
            webpage, urlh = self._download_webpage_handle(
                url, video_id, note="Downloading video page",
                headers=BROWSER_HEADERS, impersonate=True)
        except ExtractorError as exc:
            message = str(exc)
            lower = message.lower()
            if ("impersonate" in lower or "curl_cffi" in lower
                    or "http error 403" in lower or "forbidden" in lower):
                raise ExtractorError(CLOUDFLARE_ERROR, expected=True) from exc
            raise

        final_url = getattr(urlh, "url", None) or url
        if _looks_like_cloudflare(webpage):
            raise ExtractorError(CLOUDFLARE_ERROR, expected=True)
        if _looks_like_age_gate(webpage, final_url):
            raise ExtractorError(AGE_GATE_ERROR, expected=True)

        data = _video_json_ld(webpage)

        title = _clean_title(
            data.get("name")
            or self._html_search_regex(
                r'<h1\b[^>]*class=["\'][^"\']*content-header-title[^"\']*'
                r'["\'][^>]*>(?P<value>.*?)</h1>',
                webpage, "title", default=None, flags=re.S)
            or self._og_search_title(webpage, default=None)
            or self._html_extract_title(webpage, default=None)
        )
        if not title:
            title = video_id

        description = (
            data.get("description")
            or self._og_search_description(webpage, default=None)
        )
        description = _clean_title(description) if description else None

        thumbnails = _images(data.get("thumbnailUrl"), final_url)
        thumbnails += _images(data.get("image"), final_url)
        og_image = self._og_search_thumbnail(webpage, default=None)
        if og_image:
            thumbnails.append(og_image)
        poster = self._html_search_regex(
            r'<video\b[^>]*\bposter=(["\'])(?P<value>[^"\']+)\1',
            webpage, "poster", default=None)
        if poster:
            thumbnails.append(urljoin(final_url, poster))
        thumbnails = list(dict.fromkeys(
            thumb for thumb in thumbnails if url_or_none(thumb)))

        duration = parse_duration(data.get("duration"))
        if duration is None:
            duration = parse_duration(
                self._og_search_property(
                    "video:duration", webpage, default=None)
                or self._html_search_meta(
                    "video:duration", webpage, default=None))

        raw_date = (
            data.get("uploadDate")
            or data.get("datePublished")
            or self._og_search_property(
                "published_time", webpage, default=None)
            or self._html_search_regex(
                r"<time\b[^>]*\bdatetime=[\"'](?P<value>[^\"']+)",
                webpage, "date", default=None)
        )
        upload_date = _parse_date(raw_date)
        timestamp = parse_iso8601(str(raw_date or ""))

        performers = _names(data.get("actor"))
        for name in self._extract_performers(webpage, final_url):
            if name.casefold() not in {n.casefold() for n in performers}:
                performers.append(name)

        tags = []
        for value in (data.get("genre"), data.get("keywords"),
                      self._html_search_meta("keywords", webpage, default=None)):
            if not value:
                continue
            values = value if isinstance(value, (list, tuple)) else [value]
            for raw_name in values:
                if isinstance(raw_name, dict):
                    raw_name = raw_name.get("name")
                for name in re.split(r"[,;|]", str(raw_name or "")):
                    name = _clean_title(name)
                    if name and name.casefold() not in {
                            tag.casefold() for tag in tags}:
                        tags.append(name)
        for name in self._extract_tags(webpage, final_url):
            if name.casefold() not in {tag.casefold() for tag in tags}:
                tags.append(name)

        studio = None
        publisher = data.get("publisher") or data.get("productionCompany")
        if isinstance(publisher, str):
            publisher = {"name": publisher}
        if isinstance(publisher, dict):
            name = _clean_title(publisher.get("name"))
            if name and name.casefold() not in {
                    "ixxx", "i xxx", "ixxx.com", "www.ixxx.com"}:
                studio = {"name": name}
                if publisher.get("url"):
                    studio["url"] = urljoin(
                        final_url, str(publisher["url"]))
        if not studio:
            studio = self._extract_studio(webpage, final_url)

        formats = self._extract_formats(webpage, video_id, final_url)
        if not formats:
            raise ExtractorError(
                "No video formats found; iXXX may be showing a removed video "
                "or a new player payload.", expected=True)

        return {
            "id": video_id,
            "title": title,
            "description": description,
            "thumbnails": [{"url": thumb} for thumb in thumbnails],
            "thumbnail": thumbnails[0] if thumbnails else None,
            "duration": duration,
            "timestamp": timestamp,
            "upload_date": upload_date,
            "cast": performers or None,
            "tags": tags or None,
            "studio": studio.get("name") if studio else None,
            "uploader": studio.get("name") if studio else None,
            "uploader_url": studio.get("url") if studio else None,
            "age_limit": 18,
            "webpage_url": final_url,
            "formats": formats,
            "_format_sort_fields": ("res", "tbr", "proto"),
        }

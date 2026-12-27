"""yt-dlp extractor plugin for pornlux.com.

PornLUX indexes videos sourced from Pornhub and xHamster.  Scene pages either
embed the source player in an iframe (``pornhub.com/embed/<key>`` or
``xh.video/embed/<id>``) or use PornLUX's Playerjs player whose
``/videofile/<base64>`` entries decode to ``["xh", "<id>", "<quality>"]``
tuples.  This plugin resolves the source reference and delegates playback to
the bundled Pornhub or xHamster extractor via ``url_transparent``.
"""

from __future__ import annotations

import base64
import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    url_or_none,
    urljoin,
)

__all__ = ["PornLuxIE"]

_IFRAME_RE = re.compile(
    r'<iframe\b[^>]*\bsrc\s*=\s*["\']([^"\']+)["\']', re.S | re.I)
_VIDEOFILES_RE = re.compile(r"/videofile/([A-Za-z0-9_%=-]+)")
_VIDEO_ID_RE = re.compile(r"/embed/([A-Za-z0-9]+)")
_PAGE_TITLE_SUFFIX_RE = re.compile(
    r"\s*[\-|:\u2013\u2014]\s*Porn\s*LUX(?:\.[A-Za-z]+)?\s*$", re.I)
_PH_HOSTS = ("pornhub.com", "pornhub.org", "pornhub.net")


def _clean_text(value):
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    return " ".join(_html.unescape(text).split()).strip() or None


def _clean_title(value):
    title = _clean_text(value)
    if not title:
        return None
    return _clean_text(_PAGE_TITLE_SUFFIX_RE.sub("", title)) or None


def _host_matches(host, domains):
    return any(host == domain or host.endswith("." + domain)
               for domain in domains)


def _decode_videofile(token):
    try:
        raw = base64.b64decode(
            urllib.parse.unquote(token) + "===").decode("utf-8")
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, list) else None


def _source_from_iframe(webpage):
    match = _IFRAME_RE.search(webpage or "")
    if not match:
        return None
    src = _html.unescape(match.group(1)).strip()
    if not src:
        return None
    src = urljoin("https://pornlux.com/", src)
    parts = urllib.parse.urlsplit(src)
    host = (parts.hostname or "").casefold()
    if _host_matches(host, _PH_HOSTS):
        if "/embed/" in parts.path or "/view_video.php" in parts.path:
            return src
        return None
    if host == "xh.video" or host.endswith(".xh.video") \
            or "xhamster" in host or host.endswith(".desi"):
        id_match = _VIDEO_ID_RE.search(parts.path or "")
        source_id = id_match.group(1) if id_match else None
        if not source_id:
            query = urllib.parse.parse_qs(parts.query)
            source_id = (query.get("video") or [None])[0]
        if source_id:
            return f"https://xhamster.com/videos/{source_id}"
    return None


def _source_from_playerjs(webpage):
    for token in _VIDEOFILES_RE.findall(webpage or ""):
        data = _decode_videofile(token)
        if not data or len(data) < 2:
            continue
        kind = str(data[0] or "").casefold()
        source_id = str(data[1] or "").strip()
        if not source_id:
            continue
        if kind in ("xh", "xhamster"):
            return f"https://xhamster.com/videos/{source_id}"
        if kind in ("ph", "pornhub"):
            key = source_id if source_id.startswith("ph") else "ph" + source_id
            return f"https://www.pornhub.com/view_video.php?viewkey={key}"
    return None


def _page_title(webpage):
    title = _clean_title(re.search(
        r"<title\b[^>]*>(.*?)</title>", webpage or "", re.S | re.I).group(1)) \
        if re.search(
            r"<title\b[^>]*>(.*?)</title>", webpage or "", re.S | re.I) else None
    if title:
        return title
    return _clean_text(re.search(
        r"<h1\b[^>]*>(.*?)</h1>", webpage or "", re.S | re.I).group(1)) \
        if re.search(
            r"<h1\b[^>]*>(.*?)</h1>", webpage or "", re.S | re.I) else None


def _thumbnail(webpage, video_id):
    for pattern in (
            r"\bposter\s*:\s*[\"']([^\"']+)",
            r"background-image\s*:\s*url\([\"']?([^\"')]+)"):
        match = re.search(pattern, webpage or "", re.I)
        if match:
            value = url_or_none(urljoin(
                "https://pornlux.com/", _html.unescape(match.group(1))))
            if value:
                return value
    if video_id:
        return f"https://t.porniux.com/videos/{video_id}.webp"
    return None


class PornLuxIE(InfoExtractor):
    IE_NAME = "pornlux"
    _VALID_URL = (
        r"https?://(?:www\.)?pornlux\.com/video/"
        r"(?P<id>[A-Za-z0-9]+)(?:/[^/?#]*)?/?(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": "https://pornlux.com/video/phph5eb399e1e6b91",
            "only_matching": True,
        },
        {
            "url": "https://pornlux.com/video/xhxhN6db",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        source = _source_from_iframe(webpage)
        if not source:
            source = _source_from_playerjs(webpage)
        if not source:
            raise ExtractorError(
                "Unable to find a supported PornLUX source embed",
                expected=True)
        title = _page_title(webpage) or f"PornLUX {video_id}"
        thumbnail = _thumbnail(webpage, video_id)
        return self.url_result(
            source,
            url_transparent=True,
            video_title=title,
            webpage_url=url,
            thumbnail=thumbnail,
            age_limit=18,
        )

"""yt-dlp extractor plugin for xhamster.tv.

xHamster TV is a server-rendered tube that plays its videos through a player
iframe.  The iframe points at ``xh.video/e/<token>`` (or directly at a
``xhamster.com`` embed); the xH video URL redirects to the matching
``xhamster.com/embed/<id>`` page.  This plugin resolves that id and delegates
transparently to the xHamster extractor for
``https://xhamster.com/videos/<id>`` so the existing xHamster plugin/bundled
extractor handles the player cipher and formats.
"""

from __future__ import annotations

import html as _html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, url_or_none

__all__ = ["XHamsterTvIE"]

_IFRAME_RE = re.compile(
    r'<iframe\b[^>]*\bsrc=["\']([^"\']+)["\']', re.S | re.I)
_VIDEO_ID_RE = re.compile(
    r'(?:xhamster(?:[0-9]+)?\.(?:com|desi|xxx|one|porn)|rdrfw\.com)/'
    r'(?:embed/|videos/(?:[^"\'/?#\s]*-)?)(\d+)', re.I)
_H1_RE = re.compile(
    r'<h1\b[^>]*\bclass=["\'][^"\']*\byt\b[^"\']*["\'][^>]*>(.*?)</h1>',
    re.S | re.I)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
_TU_RE = re.compile(
    r'<em\b[^>]*\bclass=["\'][^"\']*\btu\b[^"\']*["\'][^>]*>(.*?)</em>',
    re.S | re.I)
_MY_RE = re.compile(
    r'<div\b[^>]*\bclass=["\'][^"\']*\bmy\b[^"\']*["\'][^>]*>(.*?)</div>',
    re.S | re.I)
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_CLOCK_RE = re.compile(r"^\d+(?::\d+)+$")
_META_RE = re.compile(r"<meta\b[^>]*>", re.S | re.I)


def _clean(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(_html.unescape(text).split())


def _meta_content(webpage, key):
    wanted = key.casefold()
    for tag in _META_RE.findall(webpage or ""):
        name_match = re.search(
            r'\b(?:property|name)=["\']([^"\']+)["\']', tag, re.I)
        if not name_match or name_match.group(1).casefold() != wanted:
            continue
        content_match = re.search(
            r'\bcontent=["\']([^"\']*)["\']', tag, re.I)
        if content_match and content_match.group(1):
            return _clean(content_match.group(1))
    return ""


def _normalise_image(value, base_url):
    text = _clean(value)
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    elif text.startswith("/"):
        text = urllib.parse.urljoin(base_url, text)
    parts = urllib.parse.urlsplit(text)
    if parts.scheme.casefold() not in ("http", "https") or not parts.netloc:
        return None
    path = re.sub(r"/{2,}", "/", parts.path or "")
    return url_or_none(urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, path, parts.query, "")))


def _parse_clock(value):
    text = _clean(value)
    if not text:
        return None
    if _CLOCK_RE.fullmatch(text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total or None
    if text.isdigit():
        return int(text) or None
    return None


def _extract_iframe(webpage):
    for match in _IFRAME_RE.finditer(webpage or ""):
        candidate = _clean(match.group(1))
        if not candidate:
            continue
        host = (urllib.parse.urlsplit(candidate).hostname or "").casefold()
        if host in ("xh.video", "www.xh.video", "xhamster.com",
                    "www.xhamster.com"):
            return candidate
    return ""


def _xhamster_id(value):
    match = _VIDEO_ID_RE.search(str(value or ""))
    return match.group(1) if match else None


def _page_metadata(webpage, page_url):
    h1 = _H1_RE.search(webpage or "")
    title = _clean(h1.group(1)) if h1 else ""
    if not title:
        title = _meta_content(webpage, "og:title")
    if not title:
        raw = _clean(_TITLE_RE.search(webpage or "").group(1)) \
            if _TITLE_RE.search(webpage or "") else ""
        raw = re.sub(r"(?i)^\s*watch\s+", "", raw)
        raw = re.sub(
            r"(?i)\s+porn\s+video\s*-\s*x\s*hamster\s*tv\s*$", "", raw)
        raw = re.sub(r"(?i)\s*-\s*x\s*hamster\s*tv\s*$", "", raw)
        title = raw.strip()

    duration = None
    match = _TU_RE.search(webpage or "")
    if match:
        duration = _parse_clock(match.group(1))
    if duration is None:
        block = _MY_RE.search(webpage or "")
        if block:
            for raw in re.findall(r"<em[^>]*>(.*?)</em>", block.group(1),
                                  re.S | re.I):
                duration = _parse_clock(raw)
                if duration:
                    break

    upload_date = None
    release = _meta_content(webpage, "og:video:release_date")
    date_match = _DATE_RE.search(release)
    if not date_match:
        block = _MY_RE.search(webpage or "")
        if block:
            date_match = _DATE_RE.search(_clean(block.group(1)))
    if date_match:
        upload_date = date_match.group(1).replace("-", "")

    thumbnail = _normalise_image(
        _meta_content(webpage, "og:image"), page_url)
    page = _meta_content(webpage, "og:url") or page_url
    return {
        "title": title or None,
        "duration": duration,
        "upload_date": upload_date,
        "thumbnail": thumbnail,
        "webpage_url": page,
    }


class XHamsterTvIE(InfoExtractor):
    IE_NAME = "xhamstertv"
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?xhamster\.tv/
        (?:(?:[a-z]{2}|gay|shemale)/)*
        video/(?P<id>[^/?#]+)/?
        (?:[?#].*)?$
    """
    _TESTS = [{
        "url": "https://xhamster.tv/video/example-video/",
        "only_matching": True,
    }, {
        "url": "https://xhamster.tv/de/gay/video/another-example/",
        "only_matching": True,
    }]

    def _resolve_embed(self, iframe_url, video_id, page_url):
        absolute = urllib.parse.urljoin(page_url, iframe_url)
        host = (urllib.parse.urlsplit(absolute).hostname or "").casefold()
        if host in ("xhamster.com", "www.xhamster.com"):
            xhamster_id = _xhamster_id(absolute)
            if xhamster_id:
                return xhamster_id
        elif host not in ("xh.video", "www.xh.video"):
            raise ExtractorError(
                f"Unsupported xHamster TV player host: {host}", expected=True)

        webpage, urlh = self._download_webpage_handle(
            absolute, video_id, note="Resolving xHamster TV embed",
            headers={"Referer": page_url})
        final_url = getattr(urlh, "url", "") or ""
        xhamster_id = _xhamster_id(final_url) or _xhamster_id(webpage)
        if not xhamster_id:
            raise ExtractorError(
                "xHamster TV embed did not resolve to an xHamster video id",
                expected=True)
        return xhamster_id

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        iframe_url = _extract_iframe(webpage)
        if not iframe_url:
            raise ExtractorError(
                "Could not find the xHamster TV player iframe", expected=True)
        xhamster_id = self._resolve_embed(iframe_url, video_id, url)
        metadata = _page_metadata(webpage, url)
        target = f"https://xhamster.com/videos/{xhamster_id}"
        return self.url_result(
            target,
            url_transparent=True,
            video_id=xhamster_id,
            video_title=metadata.get("title"),
            webpage_url=metadata.get("webpage_url") or url,
            thumbnail=metadata.get("thumbnail"),
            duration=metadata.get("duration"),
            upload_date=metadata.get("upload_date"),
            age_limit=18,
        )

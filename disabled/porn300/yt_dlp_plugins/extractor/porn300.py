"""yt-dlp extractor plugin for porn300.com.

Porn300 serves a single HTML5 ``<source>`` from ``cdnst*.servitubes.com`` and
puts the clean metadata in schema.org microdata.  The stock generic extractor
finds the media, but labels it ``format_id: 0`` and keeps the ``- Porn300.com``
suffix in the title.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/porn300
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/porn300/yt_dlp_plugins
"""

from __future__ import annotations

import datetime
import html
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    parse_duration,
    parse_iso8601,
    urljoin,
)

__all__ = ["Porn300IE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

_SOURCE_RE = re.compile(r"<source\b(?P<attrs>[^>]*)>", re.I)
_ATTR_RE = re.compile(
    r"(?P<key>[^\s=/>]+)\s*=\s*(?P<quote>[\"'])(?P<value>.*?)(?P=quote)",
    re.S,
)


def _attrs(tag):
    return {
        match.group("key").lower(): html.unescape(match.group("value"))
        for match in _ATTR_RE.finditer(tag)
    }


def _canonical_url(webpage):
    for match in re.finditer(r"<link\b[^>]*>", webpage, re.I):
        tag = match.group(0)
        if not re.search(r"rel=[\"']canonical[\"']", tag, re.I):
            continue
        href = re.search(r"href=[\"']([^\"']+)", tag, re.I)
        if href:
            return html.unescape(href.group(1))
    return None


def _clean_title(value):
    title = html.unescape(re.sub(r"<[^>]+>", "", str(value or ""))).strip()
    return re.sub(
        r"\s*[-\u2013|]\s*Porn300(?:\.com)?\s*$", "", title, flags=re.I
    )


def _height(value):
    text = str(value or "")
    match = re.search(r"(?<!\d)(\d{3,4})\s*p\b", text, re.I)
    if match:
        return int(match.group(1))
    match = re.fullmatch(r"\s*(\d{3,4})\s*", text)
    return int(match.group(1)) if match else None


def _upload_date(value):
    timestamp = parse_iso8601(str(value or ""))
    if timestamp is not None:
        return datetime.datetime.fromtimestamp(
            timestamp, datetime.timezone.utc
        ).strftime("%Y%m%d")
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "".join(match.groups()) if match else None


def _source_formats(webpage, page_url):
    """Return one format per unique video source URL."""
    order = []
    entries = {}
    for match in _SOURCE_RE.finditer(webpage):
        attrs = _attrs(match.group("attrs"))
        src = attrs.get("src")
        if not src:
            continue
        if attrs.get("type") and not attrs["type"].lower().startswith("video/"):
            continue
        format_url = urljoin(page_url, src)
        if not format_url.startswith(("http://", "https://")):
            continue

        label = (
            attrs.get("label")
            or attrs.get("title")
            or attrs.get("res")
            or attrs.get("data-res")
            or ""
        )
        if format_url not in entries:
            entries[format_url] = {"url": format_url, "height": None}
            order.append(format_url)
        height = _height(label) or _height(format_url)
        if height:
            entries[format_url]["height"] = max(
                entries[format_url]["height"] or 0, height
            )

    formats = []
    used_ids = set()
    for format_url in order:
        height = entries[format_url]["height"]
        ext = determine_ext(format_url) or "mp4"
        fmt = {
            "url": format_url,
            "ext": ext,
            "http_headers": {
                "User-Agent": _USER_AGENT,
                "Referer": page_url,
            },
        }
        if height:
            fmt["height"] = height
        format_id = f"{height}p" if height else ext
        if format_id in used_ids:
            base = format_id
            index = 2
            while f"{base}-{index}" in used_ids:
                index += 1
            format_id = f"{base}-{index}"
        used_ids.add(format_id)
        fmt["format_id"] = format_id
        formats.append(fmt)

    formats.sort(key=lambda item: item.get("height") or 0)
    return formats


def _absolute_url(value, base):
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urljoin(base, text)


def _thumbnail_url(webpage, page_url):
    """Return the best thumbnail the watch page exposes.

    Porn300 usually has ``itemprop="thumbnailUrl"`` but a few templates only
    keep the player poster or the mobile-player preview image.
    """
    for match in re.finditer(r"<link\b[^>]*>", webpage, re.I):
        attrs = _attrs(match.group(0))
        if attrs.get("itemprop") == "thumbnailUrl" and attrs.get("href"):
            return _absolute_url(attrs["href"], page_url)

    for match in re.finditer(r"<meta\b[^>]*>", webpage, re.I):
        attrs = _attrs(match.group(0))
        if attrs.get("itemprop") == "thumbnailUrl" and attrs.get("content"):
            return _absolute_url(attrs["content"], page_url)
        if attrs.get("property") == "og:image" and attrs.get("content"):
            return _absolute_url(attrs["content"], page_url)

    poster = re.search(
        r'<video\b[^>]*\bposter=["\']([^"\']+)["\']', webpage, re.I
    )
    if poster:
        return _absolute_url(poster.group(1), page_url)

    for match in re.finditer(r"<img\b[^>]*>", webpage, re.I):
        attrs = _attrs(match.group(0))
        css_class = attrs.get("class", "").casefold()
        if (
            "mobile-player__img-preview" not in css_class
            and "jsblur" not in css_class
        ):
            continue
        for key in ("data-src", "src"):
            value = attrs.get(key)
            if value and not value.startswith("data:"):
                return _absolute_url(value, page_url)
    return None


def _channel(webpage):
    match = re.search(
        r"href=[\"']/channel/(?P<id>[^\"']+)/[\"'][^>]*>"
        r".*?<span>(?P<name>[^<]+)</span>",
        webpage,
        re.I | re.S,
    )
    if not match:
        return None, None
    return html.unescape(match.group("name")).strip(), match.group("id")


class Porn300IE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?porn300\.com/video/
        (?P<slug>[^/?#]+)/?
        (?:embed/?)?
    """

    _TESTS = [
        {
            "url": "https://www.porn300.com/video/babe-ass-fucked/",
            "info_dict": {
                "id": "30667",
                "ext": "mp4",
                "title": "Babe ass fucked",
                "upload_date": "20261127",
                "duration": 480,
                "age_limit": 18,
                "uploader": "Babes",
                "thumbnail": (
                    "https://pics.servitubes.com/thumbs/3/e/9/4/5/"
                    "3e945de0e1e6ee39751430e59dc05402b582f42a.mp4/"
                    "3e945de0e1e6ee39751430e59dc05402b582f42a.mp4-30667.jpg"
                ),
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://porn300.com/video/babe-ass-fucked/",
            "only_matching": True,
        },
        {
            "url": "https://www.porn300.com/video/babe-ass-fucked/embed/",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        display_id = mobj.group("slug")

        # The embed page only contains the player; the watch page has all the
        # metadata and the same source URL.
        page_url = (
            f"https://www.porn300.com/video/{display_id}/"
            if re.search(r"/embed/?$", url)
            else url
        )
        webpage = self._download_webpage(
            page_url,
            display_id,
            note="Downloading video page",
            headers={"User-Agent": _USER_AGENT},
        )
        page_url = (
            _canonical_url(webpage)
            or self._og_search_url(webpage, default=None)
            or page_url
        )

        video_id = (
            self._search_regex(
                r'<button\b[^>]+data-video-id=["\'](\d+)["\']',
                webpage,
                "video id",
                default=None,
            )
            or self._search_regex(
                r'data-video-id=["\'](\d+)["\']',
                webpage,
                "video id",
                default=None,
            )
            or display_id
        )

        title = _clean_title(
            self._search_regex(
                r'<h[12]\b[^>]+itemprop=["\']name["\'][^>]*>(.*?)</h[12]>',
                webpage,
                "title",
                default=None,
                flags=re.S,
            )
            or self._og_search_title(webpage, default=None)
            or self._html_extract_title(webpage, default=None)
        )
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        formats = _source_formats(webpage, page_url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True
            )

        duration = parse_duration(
            self._search_regex(
                r'itemprop=["\']duration["\'][^>]*datetime=["\']([^"\']+)',
                webpage,
                "duration",
                default=None,
            )
        )
        if duration is None:
            duration = parse_duration(
                self._search_regex(
                    r'itemprop=["\']duration["\'][^>]*>.*?<strong>([^<]+)',
                    webpage,
                    "duration",
                    default=None,
                    flags=re.S,
                )
            )

        upload_date = _upload_date(
            self._search_regex(
                r'itemprop=["\']uploadDate["\'][^>]*datetime=["\']([^"\']+)',
                webpage,
                "upload date",
                default=None,
            )
        )

        uploader, uploader_id = _channel(webpage)
        info = {
            "id": str(video_id),
            "display_id": display_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
            "thumbnail": _thumbnail_url(webpage, page_url),
            "description": self._og_search_description(webpage, default=None),
            "duration": duration,
            "upload_date": upload_date,
        }
        if uploader:
            info["uploader"] = uploader
        if uploader_id:
            info["uploader_id"] = uploader_id
            info["uploader_url"] = (
                f"https://www.porn300.com/channel/{uploader_id}/"
            )
        return info

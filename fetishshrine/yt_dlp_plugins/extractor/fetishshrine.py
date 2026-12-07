"""yt-dlp extractor for fetishshrine.com.

FetishShrine uses a KVS-style ``flashvars`` object inside the watch page.
It provides the title, categories/tags/models and one or more direct MP4
URLs, while a schema.org ``VideoObject`` block supplies the clean title,
description, thumbnail, duration and publish date.
"""

from __future__ import annotations

import datetime
import html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    parse_duration,
    parse_iso8601,
    url_or_none,
    urljoin,
)

__all__ = ["FetishShrineIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

_VIDEO_URL_KEY_RE = re.compile(
    r"\b(?P<key>video(?:_alt)?_url(?:_hd)?(?:_\d+)?)\s*:\s*"
    r"(?P<quote>['\"])(?P<url>.*?)(?P=quote)",
    re.S | re.I,
)


def _clean_text(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(html.unescape(text).split())


def _meta(webpage, prop):
    match = re.search(
        rf'<meta[^>]+(?:property|name|itemprop)=["\']{re.escape(prop)}["\']'
        rf'[^>]+content=["\']([^"\']*)',
        webpage,
        re.I,
    )
    return html.unescape(match.group(1)).strip() if match else None


def _json_ld(webpage, wanted):
    for match in re.finditer(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>'
        r"(.*?)</script>",
        webpage,
        re.S | re.I,
    ):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == wanted:
                return item
    return {}


def _flashvars_block(webpage):
    start = webpage.find("var flashvars")
    if start < 0:
        start = webpage.find("flashvars =")
    if start < 0:
        return ""
    end = webpage.find("};", start)
    return webpage[start:end + 2] if end >= 0 else webpage[start:]


def _flashvar(block, key):
    match = re.search(
        rf"\b{re.escape(key)}\s*:\s*(['\"])(.*?)\1", block, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _split_list(value):
    result = []
    seen = set()
    for item in str(value or "").split(","):
        text = " ".join(item.split())
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _upload_date(value):
    timestamp = parse_iso8601(str(value or ""))
    if timestamp is None:
        return None
    return datetime.datetime.fromtimestamp(
        timestamp, datetime.timezone.utc).strftime("%Y%m%d")


class FetishShrineIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:(?:[a-z]{2}|www)\.)*fetishshrine\.com/
        (?:videos/(?P<id>\d+)(?:/[^/?#]+)?|embed/(?P<embed_id>\d+))
    """
    _TESTS = [{
        "url": (
            "https://www.fetishshrine.com/videos/4912805/"
            "watch-as-busty-housewife-gets-banged-while-husband-watches-"
            "in-awe/"
        ),
        "info_dict": {
            "id": "4912805",
            "ext": "mp4",
            "title": (
                "Watch as busty housewife gets banged while husband "
                "watches in awe"),
            "duration": 2287,
            "upload_date": "20251118",
            "age_limit": 18,
            "cast": ["Zoey Uso"],
        },
        "params": {"skip_download": True},
    }]

    def _formats_from_flashvars(self, webpage, page_url):
        block = _flashvars_block(webpage)
        formats = []
        seen = set()
        headers = {"User-Agent": _USER_AGENT, "Referer": page_url}
        hd_available = (_flashvar(block, "video_url_hd") or "").casefold() in (
            "1", "true", "yes")
        for match in _VIDEO_URL_KEY_RE.finditer(block):
            raw_url = html.unescape(match.group("url")).strip()
            if not re.match(r"^(?:https?:)?//", raw_url):
                continue
            source_url = url_or_none(urljoin(page_url, raw_url))
            if not source_url or source_url in seen:
                continue
            seen.add(source_url)
            key = match.group("key").casefold()
            is_hd = "_hd" in key or (key == "video_url" and hd_available)
            fmt = {
                "url": source_url,
                "ext": determine_ext(source_url, "mp4"),
                "format_id": "hd" if is_hd else "mp4",
                "http_headers": headers,
            }
            if is_hd:
                fmt["preference"] = 1
            formats.append(fmt)
        if not formats:
            source_url = url_or_none(_meta(webpage, "contentUrl"))
            if source_url:
                formats.append({
                    "url": urljoin(page_url, source_url),
                    "ext": determine_ext(source_url, "mp4"),
                    "format_id": "mp4",
                    "http_headers": headers,
                })
        return formats

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group("id") or mobj.group("embed_id")

        webpage = self._download_webpage(
            url, video_id, note="Downloading video page",
            headers={"User-Agent": _USER_AGENT})

        video = _json_ld(webpage, "VideoObject")
        block = _flashvars_block(webpage)
        title = _clean_text(
            video.get("name")
            or _flashvar(block, "video_title")
            or _meta(webpage, "og:title")
            or self._html_extract_title(webpage, default=None)
        )
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        page_url = (
            url_or_none(_meta(webpage, "og:url"))
            or self._og_search_url(webpage, default=None)
            or url
        )
        formats = self._formats_from_flashvars(webpage, page_url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        thumbnails = video.get("thumbnailUrl") or _flashvar(block, "preview_url")
        if isinstance(thumbnails, str):
            thumbnails = [thumbnails]
        thumbnail = next(
            (urljoin(page_url, item) for item in thumbnails if item), None)

        duration = parse_duration(video.get("duration"))
        if duration is None:
            duration = parse_duration(_flashvar(block, "timeline_screens_count"))

        categories = _split_list(_flashvar(block, "video_categories"))
        tags = _split_list(_flashvar(block, "video_tags"))
        all_tags = []
        seen_tags = set()
        for name in [*categories, *tags]:
            key = name.casefold()
            if key not in seen_tags:
                seen_tags.add(key)
                all_tags.append(name)

        return {
            "id": video_id,
            "title": title,
            "formats": formats,
            "webpage_url": page_url,
            "description": (
                video.get("description")
                or _meta(webpage, "og:description")
                or self._og_search_description(webpage, default=None)
            ),
            "thumbnail": thumbnail,
            "duration": duration,
            "upload_date": _upload_date(video.get("uploadDate")),
            "age_limit": 18,
            "cast": _split_list(_flashvar(block, "video_models")),
            "categories": categories,
            "tags": all_tags,
        }

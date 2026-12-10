"""yt-dlp extractor plugin for BoyFriendTV.

BoyFriendTV (boyfriend.tv, boyfriendtv.in and mirrors) serves free MP4/HLS
media from a signed ``<source>``/``sources`` player. Scene pages also carry a
schema.org ``VideoObject`` block with the title, tags, thumbnail, duration and
upload date.

The site age-gates Australian and some other egresses. Use ``--cookies`` with a
verified browser session when the page shows ``Age Verification is required``.
"""

from __future__ import annotations

import html as _html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    urljoin,
)

__all__ = ["BoyFriendTVIE"]


def _clean(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _parse_duration(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value) or None
    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None
    match = re.match(
        r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
        text, re.I)
    if match:
        days, hours, minutes, seconds = match.groups()
        total = (int(days or 0) * 86400 + int(hours or 0) * 3600
                 + int(minutes or 0) * 60 + float(seconds or 0))
        return int(total) or None
    if ":" in text:
        try:
            total = 0
            for part in text.split(":"):
                total = total * 60 + int(part)
            return total or None
        except ValueError:
            return None
    return None


def _upload_date(value):
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})",
                      str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}{int(month):02d}{int(day):02d}"


def _ld_video(webpage):
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            if str(item.get("@type", "")).casefold() == "videoobject":
                return item
            graph = item.get("@graph")
            if isinstance(graph, list):
                for entry in graph:
                    if (isinstance(entry, dict)
                            and str(entry.get("@type", "")).casefold()
                            == "videoobject"):
                        return entry
    return {}


def _sources(webpage):
    raw_sources = []
    for raw in re.findall(
            r"var\s+sources\s*=\s*(\[.*?\]);", webpage or "", re.S | re.I):
        try:
            parsed = json.loads(_html.unescape(raw))
        except (ValueError, TypeError):
            continue
        if isinstance(parsed, list):
            raw_sources.extend(item for item in parsed if isinstance(item, dict))
    for match in re.finditer(
            r'<source\b[^>]*\bsrc="([^"]+)"[^>]*>', webpage or "", re.I):
        raw_sources.append({"src": _html.unescape(match.group(1)),
                            "desc": "mp4", "hls": False})
    multi = re.search(
        r"var\s+multiSource\s*=\s*['\"]([^'\"]+)['\"]", webpage or "", re.I)
    if multi:
        raw_sources.append({"src": _html.unescape(multi.group(1)),
                            "desc": "auto", "hls": True})
    return raw_sources


class BoyFriendTVIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?(?:boyfriend\.tv|boyfriendtv\.(?:in|net|org|fun)"
        r"|bftv\.tv|boyfriendfans\.com|boyfriendstar\.com|boyfriendfan\.com)"
        r"/(?:videos|embed)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.boyfriendtv.in/videos/814614/"
                "white-bull-destroys-black-boy-hole/"
            ),
            "info_dict": {
                "id": "814614",
                "ext": "mp4",
                "age_limit": 18,
            },
            "skip": "age verification / Cloudflare from this egress",
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        if "Age Verification is required" in webpage:
            raise ExtractorError(
                "Age verification required. Use --cookies with a verified "
                "browser session or a non-gated proxy.", expected=True)
        if "Just a moment..." in webpage or "cf-chl-" in webpage:
            raise ExtractorError(
                "Cloudflare challenge. Use --cookies with cf_clearance or a "
                "residential proxy.", expected=True)

        video = _ld_video(webpage)
        title = (_clean(video.get("name"))
                 or self._og_search_title(webpage, default=None)
                 or self._html_search_regex(
                     r"<h1[^>]*>(.*?)</h1>", webpage, "title", default=None))
        if not title:
            raise ExtractorError("Scene page has no title", expected=True)

        webpage_url = video.get("mainEntityOfPage") or url
        if isinstance(webpage_url, dict):
            webpage_url = webpage_url.get("@id") or webpage_url.get("url") or url
        webpage_url = urljoin(url, str(webpage_url))

        formats = []
        seen = set()
        for source in _sources(webpage):
            src = _clean(source.get("src"))
            if not src:
                continue
            format_url = urljoin(webpage_url, src)
            if format_url in seen:
                continue
            seen.add(format_url)
            is_hls = bool(source.get("hls")) or determine_ext(
                format_url) == "m3u8"
            quality = _clean(source.get("desc")) or "auto"
            fmt = {
                "url": format_url,
                "format_id": ("hls-" if is_hls else "mp4-") + quality,
                "http_headers": {"Referer": webpage_url},
            }
            if is_hls:
                fmt["ext"] = "mp4"
                fmt["protocol"] = "m3u8_native"
            else:
                fmt["ext"] = "mp4"
            formats.append(fmt)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page", expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        thumbnail = video.get("thumbnailUrl")
        if isinstance(thumbnail, list):
            thumbnail = thumbnail[0] if thumbnail else None
        if thumbnail:
            info["thumbnail"] = urljoin(webpage_url, thumbnail)
        duration = _parse_duration(video.get("duration"))
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        description = _clean(video.get("description"))
        if description:
            info["description"] = description
        tags = video.get("keywords")
        if isinstance(tags, str):
            tags = [tag.strip() for tag in tags.split(",") if tag.strip()]
        if tags:
            info["tags"] = tags
        actors = video.get("actor")
        if isinstance(actors, dict):
            actors = [actors]
        if isinstance(actors, list):
            cast = [_clean(actor.get("name")) for actor in actors
                    if isinstance(actor, dict)]
            cast = [name for name in cast if name]
            if cast:
                info["cast"] = cast
        return info

"""yt-dlp extractor plugin for vidzx.org.

VidZX publishes a schema.org VideoObject block with a direct MP4 ``contentUrl``
and a server-rendered ``<video>`` fallback. Embed pages redirect to the canonical
``/video/<id>/...`` page, so both forms are supported.
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    parse_duration,
    unified_timestamp,
    url_or_none,
)

__all__ = ["VidZXIE"]


def _clean(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _ld_video(webpage):
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip(), strict=False)
        except (ValueError, TypeError):
            continue
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            items = data["@graph"]
        for item in items:
            if isinstance(item, dict) and \
                    str(item.get("@type", "")).casefold() == "videoobject":
                return item
    return {}


class VidZXIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?vidzx\.org/"
        r"(?:video/(?P<id>\d+)(?:/[^/?#]*)?|embed/(?P<slug>[^/?#]+))"
    )
    _TESTS = [{
        "url": (
            "https://vidzx.org/video/136987/"
            "submissive-girlfriend-punished-by-two-black-men-682aeddb/"
        ),
        "info_dict": {
            "id": "136987",
            "ext": "mp4",
            "title": "Submissive girlfriend punished by two black men",
            "duration": 706,
            "upload_date": "20261008",
            "age_limit": 18,
        },
        "params": {"skip_download": True},
    }, {
        "url": (
            "https://vidzx.org/embed/"
            "submissive-girlfriend-punished-by-two-black-men-682aeddb"
        ),
        "only_matching": True,
    }]

    def _real_extract(self, url):
        match = self._match_valid_url(url)
        video_id = match.group("id") or match.group("slug")
        webpage = self._download_webpage(url, video_id)

        if not match.group("id"):
            canonical = self._search_regex(
                r"<link\b[^>]*rel=[\"']canonical[\"'][^>]*"
                r"href=[\"']([^\"']+)", webpage, "canonical URL",
                default=None)
            if canonical:
                video_id = self._search_regex(
                    r"/video/(\d+)/", canonical, "video id",
                    default=video_id)
                webpage = self._download_webpage(
                    canonical, video_id, note="Downloading video page")

        video = _ld_video(webpage)
        content_url = video.get("contentUrl")
        if isinstance(content_url, list):
            content_url = content_url[0] if content_url else None
        if not content_url:
            content_url = self._search_regex(
                r"<video\b[^>]+src=[\"']([^\"']+\.mp4[^\"']*)",
                webpage, "video source", default=None)
        content_url = url_or_none(content_url)
        if not content_url:
            raise ExtractorError(
                "Could not find a video source", expected=True)

        ext = determine_ext(content_url, "mp4")
        formats = [{
            "format_id": "source",
            "url": content_url,
            "ext": ext,
            "http_headers": {"Referer": url},
        }]

        title = (
            _clean(video.get("name"))
            or self._og_search_title(webpage, default=None)
            or f"Video {video_id}"
        )
        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
        }

        duration = parse_duration(video.get("duration"))
        if duration:
            info["duration"] = duration
        timestamp = unified_timestamp(video.get("uploadDate"))
        if timestamp:
            info["timestamp"] = timestamp
        description = _clean(video.get("description"))
        if description:
            info["description"] = description

        thumbnails = video.get("thumbnailUrl")
        if isinstance(thumbnails, list):
            thumbnails = thumbnails[0] if thumbnails else None
        thumbnail = url_or_none(thumbnails)
        if thumbnail:
            info["thumbnail"] = thumbnail

        tags = []
        for raw in re.findall(r"href=[\"']/category/([^\"'/]+)[\"']", webpage):
            name = _clean(urllib.parse.unquote(raw))
            if name and name.casefold() not in {tag.casefold() for tag in tags}:
                tags.append(name)
        if tags:
            info["tags"] = tags

        return info

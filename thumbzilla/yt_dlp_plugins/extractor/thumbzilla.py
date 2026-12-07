"""yt-dlp extractor plugin for thumbzilla.com.

Current Thumbzilla watch pages embed a schema.org VideoObject plus a player
configuration containing signed HLS and MP4 URLs. Older ``/video/<viewkey>/``
links are also accepted.
"""

from __future__ import annotations

import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    parse_duration,
    urljoin,
)

__all__ = ["ThumbzillaIE"]


def _json_ld_items(webpage):
    items = []
    for match in re.finditer(
        r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>'
        r'(.*?)</script>',
        webpage,
        re.S | re.I,
    ):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        graph = data.get("@graph") if isinstance(data, dict) else None
        candidates = graph if isinstance(graph, list) else (
            data if isinstance(data, list) else [data])
        items.extend(item for item in candidates if isinstance(item, dict))
    return items


def _typed_item(webpage, wanted):
    return next(
        (item for item in _json_ld_items(webpage)
         if str(item.get("@type") or "").casefold() == wanted.casefold()),
        {},
    )


def _clean(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(text.split())


def _media_definitions(webpage):
    match = re.search(
        r'"mediaDefinitions"\s*:\s*(\[.*?\])\s*,\s*"video_unavailable_country"',
        webpage,
        re.S,
    )
    if not match:
        return []
    try:
        data = json.loads(match.group(1))
    except ValueError:
        return []
    return data if isinstance(data, list) else []


class ThumbzillaIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?thumbzilla\.com/"
        r"(?:watch|embed|video)/(?P<id>[\da-z]+)"
    )
    _TESTS = [
        {
            "url": "https://www.thumbzilla.com/watch/314883491/",
            "info_dict": {
                "id": "314883491",
                "ext": "mp4",
                "title": (
                    "I Stroked His Cock While He Grabbed My Ass at the "
                    "Pool Party"
                ),
                "upload_date": "20261206",
                "duration": 979,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.thumbzilla.com/embed/314883491/",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        display_id = self._match_id(url)
        webpage = self._download_webpage(url, display_id)
        page_url = self._og_search_url(webpage, default=None) or url

        video = _typed_item(webpage, "VideoObject")
        image_obj = _typed_item(webpage, "ImageObject")
        title = _clean(
            video.get("name")
            or self._og_search_title(webpage, default=None)
            or self._html_extract_title(webpage, default=None)
             or f"Video {display_id}"
        )

        formats = []
        seen = set()

        def add_format(format_url, format_id, **extra):
            format_url = urljoin(page_url, format_url)
            if not format_url.startswith(("http://", "https://")):
                return
            if format_url in seen:
                return
            seen.add(format_url)
            fmt = {
                "url": format_url,
                "format_id": format_id,
                "http_headers": {"Referer": page_url},
            }
            ext = determine_ext(format_url)
            if ext:
                fmt["ext"] = ext
            fmt.update(extra)
            formats.append(fmt)

        for item in _media_definitions(webpage):
            if not isinstance(item, dict):
                continue
            video_url = item.get("videoUrl")
            if not video_url:
                continue
            kind = str(item.get("format") or "").casefold()
            if kind == "hls":
                add_format(
                    video_url, "hls", ext="mp4", protocol="m3u8_native")
            elif kind == "mp4":
                add_format(video_url, "mp4", ext="mp4")

        content_url = video.get("contentUrl") or image_obj.get("contentUrl")
        if content_url:
            add_format(content_url, "json-ld", ext="mp4", height=720)

        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        thumbnail = (
            video.get("thumbnailUrl")
            or self._og_search_thumbnail(webpage, default=None)
        )
        if isinstance(thumbnail, list):
            thumbnail = next((item for item in thumbnail if item), None)

        description = _clean(video.get("description"))
        if re.match(r"^Watch .+ online on Thumbzilla\.com\.", description, re.I):
            description = None

        tags = []
        cast = []
        for match in re.finditer(
            r'<a\b[^>]*class=["\'][^"\']*tm_carousel_tag[^"\']*["\'][^>]*'
            r'href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
            webpage,
            re.S | re.I,
        ):
            href, text = match.group(1), _clean(match.group(2))
            if not text:
                continue
            if href.startswith("/pornstar/"):
                cast.append(text)
            elif href.startswith(("/category/", "/porntags/")):
                tags.append(text)

        info = {
            "id": display_id,
            "display_id": display_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
            "thumbnail": urljoin(page_url, thumbnail) if thumbnail else None,
            "description": description,
            "duration": parse_duration(video.get("duration")),
            "upload_date": None,
            "cast": list(dict.fromkeys(cast)) or None,
            "tags": list(dict.fromkeys(tags)) or None,
        }
        upload_date = str(video.get("uploadDate") or "")
        match = re.match(r"(\d{4})-(\d{2})-(\d{2})", upload_date)
        if match:
            info["upload_date"] = "".join(match.groups())
        author = _clean(image_obj.get("author") or video.get("author"))
        if author:
            info["uploader"] = author
        return info

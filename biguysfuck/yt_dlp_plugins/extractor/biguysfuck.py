"""yt-dlp extractor plugin for biguysfuck.com.

BiGuysFuck is part of the HotGuysFuck network.  Scene pages are Next.js front
ends for the public JSON API at ``api.hotguysfuck.com``; the ``SITE`` header
(``5`` for BiGuysFuck) selects this catalogue.  This plugin reads

    https://api.hotguysfuck.com/api/video?slug=<slug>

which returns the title, description, release date, duration, models, tags and
the public trailer HLS stream.  Member streams are exposed as well when the
API includes them for the requesting session.
"""

from __future__ import annotations

import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    clean_html,
    determine_ext,
    int_or_none,
    parse_duration,
    url_or_none,
)

__all__ = ["BiGuysFuckIE"]

API_URL = "https://api.hotguysfuck.com/api/video"
BASE_URL = "https://www.biguysfuck.com"
SITE_ID = "5"
SITE_NAME = "Bi Guys Fuck"

_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_RESOLUTION_RE = re.compile(r"(\d{3,4})")


def _clean(value):
    return " ".join(clean_html(str(value or "")).split())


def _iso_date(value):
    match = _DATE_RE.match(str(value or "").strip())
    return "".join(match.groups()) if match else None


def _schema(payload):
    """Return the schema.org VideoObject embedded in the payload."""
    video = payload.get("video") if isinstance(payload, dict) else None
    if not isinstance(video, dict):
        return {}
    schema = video.get("schema")
    if isinstance(schema, str):
        try:
            schema = json.loads(schema)
        except ValueError:
            return {}
    return schema if isinstance(schema, dict) else {}


def _names(items):
    """Collect unique display names from model/tag objects or plain strings."""
    names = []
    seen = set()
    for item in items or []:
        name = _clean(item.get("name") if isinstance(item, dict) else item)
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            names.append(name)
    return names


def _stream_formats(entries, page_url):
    """Turn API stream/download records into yt-dlp format dictionaries."""
    formats = []
    seen = set()
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        format_url = url_or_none(
            entry.get("url")
            or entry.get("src")
            or entry.get("file")
            or entry.get("videoUrl")
        )
        if not format_url or format_url in seen:
            continue
        seen.add(format_url)
        label = _clean(
            entry.get("quality")
            or entry.get("label")
            or entry.get("height")
            or entry.get("resolution")
        )
        height = int_or_none(label)
        if not height:
            match = _RESOLUTION_RE.search(label)
            height = int_or_none(match.group(1)) if match else None
        kind = " ".join(
            str(entry.get(key) or "")
            for key in ("format", "type", "mimeType", "mime")
        ).casefold()
        is_hls = (
            "m3u8" in format_url.casefold()
            or "hls" in kind
            or determine_ext(format_url) == "m3u8"
        )
        if is_hls:
            fmt = {
                "url": format_url,
                "format_id": "hls" + (f"-{height}p" if height else ""),
                "ext": "mp4",
                "protocol": "m3u8_native",
            }
        else:
            fmt = {
                "url": format_url,
                "format_id": f"http-{height}p" if height else "http",
                "ext": determine_ext(format_url) or "mp4",
            }
        if height:
            fmt["height"] = height
        fmt["http_headers"] = {"Referer": page_url}
        formats.append(fmt)
    return formats


def _parse_payload(payload, page_url):
    """Parse an ``/api/video`` response into a yt-dlp info dictionary."""
    if not isinstance(payload, dict):
        raise ExtractorError("Unexpected video payload", expected=True)
    video = payload.get("video")
    if not isinstance(video, dict):
        raise ExtractorError(
            _clean(payload.get("error")) or "Video not found", expected=True)

    title = _clean(video.get("title"))
    if not title:
        raise ExtractorError("Video has no title", expected=True)
    slug = _clean(video.get("slug")) or None
    video_id = str(video.get("id") or slug or "")
    if not video_id:
        raise ExtractorError("Video has no id", expected=True)

    schema = _schema(payload)
    webpage_url = url_or_none(schema.get("url")) or page_url

    thumbnails = []
    for thumb_url, thumb_id, preference in (
        (video.get("mainPhoto"), "main", 1),
        (video.get("smallMainPhoto"), "small", None),
    ):
        thumb_url = url_or_none(thumb_url)
        if not thumb_url:
            continue
        thumbnail = {"url": thumb_url, "id": thumb_id}
        if preference:
            thumbnail["preference"] = preference
        thumbnails.append(thumbnail)
    for index, sprite in enumerate(payload.get("previewSprites") or [], 1):
        if not isinstance(sprite, dict):
            continue
        sprite_url = url_or_none(sprite.get("sprite"))
        if sprite_url:
            thumbnails.append({
                "url": sprite_url,
                "id": f"preview-{index}",
            })

    entries = []
    for key in ("streams", "downloadStreams"):
        value = payload.get(key)
        if isinstance(value, list):
            entries.extend(value)

    return {
        "id": video_id,
        "display_id": slug,
        "title": title,
        "uploader": SITE_NAME,
        "description": _clean(video.get("description")) or None,
        "duration": parse_duration(video.get("duration")),
        "upload_date": (
            _iso_date(video.get("dateRelease"))
            or _iso_date(schema.get("uploadDate"))
        ),
        "thumbnails": thumbnails or None,
        "cast": _names(video.get("models")) or None,
        "tags": _names(payload.get("tags")) or None,
        "webpage_url": webpage_url,
        "_hls_url": (
            url_or_none(payload.get("hlsStream"))
            or url_or_none(schema.get("contentUrl"))
        ),
        "_direct_formats": _stream_formats(entries, page_url),
    }


class BiGuysFuckIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?biguysfuck\.com/video/(?P<id>[^/?#]+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.biguysfuck.com/video/"
                "jayden-marcos-last-anal-kendrick-drivers-first-time-"
                "fucking-a-guy-with-mixed-bombshell-laylani-wyld"
            ),
            "info_dict": {
                "id": "2492",
                "ext": "mp4",
                "title": (
                    "Jayden Marcos LAST ANAL & Kendrick Driver's First Time "
                    "Fucking a Guy with mixed bombshell Laylani Wyld!"
                ),
                "duration": 543,
                "upload_date": "20210620",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "http://biguysfuck.com/video/example-slug",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        slug = self._match_id(url)
        payload = self._download_json(
            API_URL,
            slug,
            note="Downloading video metadata",
            query={"slug": slug},
            headers={
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "Referer": f"{BASE_URL}/",
                "SITE": SITE_ID,
            },
        )
        info = _parse_payload(payload, url)
        hls_url = info.pop("_hls_url")
        formats = info.pop("_direct_formats")

        headers = {"Referer": info["webpage_url"]}
        if hls_url:
            hls_formats = self._extract_m3u8_formats(
                hls_url,
                info["id"],
                "mp4",
                m3u8_id="hls",
                fatal=False,
                headers=headers,
            )
            if hls_formats:
                formats = hls_formats + formats
            else:
                formats.insert(0, {
                    "url": hls_url,
                    "format_id": "hls",
                    "ext": "mp4",
                    "protocol": "m3u8_native",
                    "http_headers": headers,
                })

        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        seen = set()
        unique = []
        for fmt in formats:
            if fmt["url"] not in seen:
                seen.add(fmt["url"])
                unique.append(fmt)
        info["formats"] = unique
        info["age_limit"] = 18
        return info

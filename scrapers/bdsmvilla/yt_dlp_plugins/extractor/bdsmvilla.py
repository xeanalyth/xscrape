# SPDX-License-Identifier: AGPL-3.0-or-later
"""yt-dlp extractor plugin for BdsmVilla (bdsmvilla.com).

The site exposes a public video API at ``/api/videos/<id>``.  Newer records
carry a direct MP4 URL, while older records point at the
``bdsmstreak.com/embed/<id>`` player, whose page contains the same direct CDN
MP4 source.  This plugin resolves either form and reuses the site's metadata
fields (title, description, thumbnail, upload date, duration, cast and tags).
"""

from __future__ import annotations

import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    urljoin,
)

__all__ = ["BdsmvillaIE"]

BASE = "https://bdsmvilla.com"
_SOURCE_RE = re.compile(
    r'<source\b[^>]*\bsrc=["\']([^"\']+)["\']', re.IGNORECASE)
_VIDEO_SRC_RE = re.compile(
    r'<video\b[^>]*\bsrc=["\']([^"\']+)["\']', re.IGNORECASE)


def _duration(value):
    if value in (None, "") or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = int(round(float(value)))
        return number if number > 0 else None
    text = str(value).strip()
    try:
        number = int(round(float(text)))
        return number if number > 0 else None
    except ValueError:
        pass
    total = 0
    for part in text.split(":"):
        try:
            total = total * 60 + int(part)
        except ValueError:
            return None
    return total or None


def _dedupe(values):
    result = []
    seen = set()
    for value in values:
        name = str(value or "").strip()
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            result.append(name)
    return result


class BdsmvillaIE(InfoExtractor):
    IE_NAME = "bdsmvilla"
    _VALID_URL = (
        r"https?://(?:www\.)?(?:bdsmvilla\.com/video|"
        r"bdsmstreak\.com/embed)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://bdsmvilla.com/video/24889/"
                "dominating-chanel-preston-with-james-deen-and-isis-love"
            ),
            "info_dict": {
                "id": "24889",
                "ext": "mp4",
                "title": (
                    "Dominating Chanel Preston with James Deen and Isis Love"
                ),
                "upload_date": "20180902",
                "duration": 5139,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://bdsmvilla.com/video/72446/james-deen-and-dana-dearmond",
            "only_matching": True,
        },
        {
            "url": "https://bdsmstreak.com/embed/24889?nc=1",
            "only_matching": True,
        },
    ]

    def _embed_sources(self, embed_url, video_id, page_url):
        webpage = self._download_webpage(
            embed_url, video_id,
            note="Downloading embed player",
            headers={"Referer": page_url},
        )
        candidates = []
        for match in _SOURCE_RE.findall(webpage or ""):
            if match and match not in candidates:
                candidates.append(match)
        for match in _VIDEO_SRC_RE.findall(webpage or ""):
            if match and match not in candidates:
                candidates.append(match)
        formats = []
        for index, source in enumerate(candidates):
            source_url = urljoin(embed_url, source)
            formats.append({
                "url": source_url,
                "ext": determine_ext(source_url) or "mp4",
                "format_id": "embed" if index == 0 else f"embed-{index}",
                "http_headers": {"Referer": page_url},
            })
        return formats

    def _real_extract(self, url):
        video_id = self._match_id(url)
        payload = self._download_json(
            f"{BASE}/api/videos/{video_id}", video_id,
            note="Downloading video metadata",
            headers={"Referer": f"{BASE}/"},
        )
        video = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(video, dict) or not video.get("title"):
            raise ExtractorError(
                f"Unable to extract BdsmVilla metadata for {video_id}",
                expected=True,
            )

        page_url = urljoin(
            BASE + "/",
            video.get("path") or f"/video/{video_id}/",
        )
        formats = []
        mp4 = str(video.get("mp4") or "").strip()
        if mp4:
            mp4_url = urljoin(BASE + "/", mp4)
            formats.append({
                "url": mp4_url,
                "ext": determine_ext(mp4_url) or "mp4",
                "format_id": "mp4",
                "http_headers": {"Referer": page_url},
            })
        if not formats:
            embed_url = str(video.get("embed_url") or "").strip()
            if not embed_url:
                embed_url = f"https://bdsmstreak.com/embed/{video_id}?nc=1"
            formats.extend(self._embed_sources(embed_url, video_id, page_url))
        if not formats:
            raise ExtractorError(
                f"No downloadable video found for {video_id}", expected=True)

        upload_raw = str(video.get("published_at") or "")
        upload_match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", upload_raw)
        upload_date = (
            "".join(upload_match.groups()) if upload_match else None
        )

        categories = [
            item.get("name") if isinstance(item, dict) else item
            for item in (video.get("categories") or [])
        ]
        raw_tags = [
            item.get("name") if isinstance(item, dict) else item
            for item in (video.get("tags") or [])
        ]
        cast = [
            str(item.get("name") or "").strip()
            for item in (video.get("models") or [])
            if isinstance(item, dict)
        ]
        cast = _dedupe(cast)
        tags = _dedupe(categories + raw_tags)

        info = {
            "id": video_id,
            "title": str(video.get("title")).strip(),
            "formats": formats,
            "webpage_url": page_url,
            "thumbnail": video.get("cover") or video.get("hero_image"),
            "description": (
                str(video.get("description") or "").strip() or None
            ),
            "duration": _duration(video.get("duration")),
            "upload_date": upload_date,
            "view_count": int_or_none(video.get("views")),
            "like_count": int_or_none(video.get("likes")),
            "dislike_count": int_or_none(video.get("dislikes")),
            "age_limit": 18,
            "cast": cast or None,
            "tags": tags or None,
        }
        return info

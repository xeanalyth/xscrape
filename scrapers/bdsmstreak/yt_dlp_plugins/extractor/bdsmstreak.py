# SPDX-License-Identifier: AGPL-3.0-or-later
"""yt-dlp extractor for BDSMStreak video pages."""

from __future__ import annotations

import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError, clean_html, int_or_none, unified_timestamp,
)


class BdsmstreakIE(InfoExtractor):
    IE_NAME = "bdsmstreak"
    _VALID_URL = (
        r"https?://(?:(?:www|v\d+)\.)?bdsmstreak\.com/"
        r"(?:video|playertw)/(?P<id>\d+)"
    )
    _JSON_LD_RE = re.compile(
        r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        re.S | re.I,
    )
    _SOURCE_RE = re.compile(
        r'<source\b[^>]*\bsrc=["\']([^"\']+)["\']', re.I)
    _DURATION_RE = re.compile(
        r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?$", re.I)

    def _video_object(self, webpage):
        for raw in self._JSON_LD_RE.findall(webpage or ""):
            try:
                data = json.loads(raw.strip())
            except (TypeError, ValueError):
                continue
            stack = [data]
            while stack:
                item = stack.pop()
                if isinstance(item, list):
                    stack.extend(item)
                    continue
                if not isinstance(item, dict):
                    continue
                item_type = item.get("@type")
                if item_type == "VideoObject" or (
                        isinstance(item_type, list)
                        and "VideoObject" in item_type):
                    return item
                graph = item.get("@graph")
                if isinstance(graph, list):
                    stack.extend(graph)
        return {}

    def _duration(self, value):
        if isinstance(value, (int, float)):
            return int(value) if value > 0 else None
        text = str(value or "").strip()
        if not text:
            return None
        if text.isdigit():
            return int(text) if int(text) > 0 else None
        match = self._DURATION_RE.match(text)
        if not match:
            return None
        days, hours, minutes, seconds = match.groups()
        total = (
            int(days or 0) * 86400 + int(hours or 0) * 3600
            + int(minutes or 0) * 60 + int(float(seconds or 0))
        )
        return total if total > 0 else None

    def _meta(self, webpage, prop):
        return self._search_regex(
            rf'<meta\b[^>]*property=["\']{re.escape(prop)}["\'][^>]*'
            r'content=["\']([^"\']*)["\']',
            webpage or "", prop, default="", flags=re.I)

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        if "/playertw/" in url:
            canonical = self._search_regex(
                r'<link\b[^>]*rel=["\']canonical["\'][^>]*'
                r'href=["\']([^"\']+)["\']',
                webpage, "canonical URL", default=None, flags=re.I)
            if canonical and "/video/" in canonical:
                webpage = self._download_webpage(canonical, video_id)
                url = canonical

        video = self._video_object(webpage)
        title = (
            clean_html(video.get("name"))
            or self._html_search_regex(
                r"<h1[^>]*>(.*?)</h1>", webpage, "title", default="")
            or self._meta(webpage, "og:title")
        )
        title = re.sub(r"\s*-\s*Bdsmstreak$", "", title or "", flags=re.I)
        title = " ".join(title.split())
        if not title:
            raise ExtractorError("Could not find the video title")

        thumbnail = (
            video.get("thumbnailUrl")
            or self._meta(webpage, "og:image")
        )
        description = clean_html(video.get("description"))
        upload_raw = str(video.get("uploadDate") or "").strip()
        upload_date_string = None
        if upload_raw:
            match = re.match(r"^(\d{4})-(\d{2})-(\d{2})", upload_raw)
            if match:
                upload_date_string = "".join(match.groups())
        timestamp = unified_timestamp(upload_raw) if upload_raw else None

        duration = self._duration(video.get("duration"))
        if duration is None:
            duration = self._duration(self._search_regex(
                r'<video\b[^>]*\bdata-main-duration=["\'](\d+)["\']',
                webpage, "duration", default=None))

        view_count = None
        interaction = video.get("interactionStatistic")
        if isinstance(interaction, dict):
            view_count = int_or_none(interaction.get("userInteractionCount"))

        width = int_or_none(self._meta(webpage, "og:video:width"))
        height = int_or_none(self._meta(webpage, "og:video:height"))

        candidates = []
        for candidate in self._SOURCE_RE.findall(webpage or ""):
            if candidate and candidate not in candidates:
                candidates.append(candidate)
        content_url = str(video.get("contentUrl") or "").strip()
        if content_url and content_url not in candidates:
            candidates.append(content_url)
        og_video = self._meta(webpage, "og:video")
        if og_video and og_video not in candidates:
            candidates.append(og_video)
        if not candidates:
            raise ExtractorError("No video source found on the page")

        formats = []
        for index, video_url in enumerate(candidates):
            if video_url.lower().endswith(".m3u8") or ".m3u8" in video_url.lower():
                formats.extend(self._extract_m3u8_formats(
                    video_url, video_id, "mp4", m3u8_id="hls",
                    fatal=False))
                continue
            ext = "mp4"
            path = video_url.split("?", 1)[0]
            suffix = path.rsplit(".", 1)[-1].lower() if "." in path else ""
            if suffix in ("mp4", "m4v", "webm", "mov"):
                ext = suffix
            format_id = "http"
            if height:
                format_id = f"http-{height}p"
            if index:
                format_id = f"{format_id}-{index}"
            formats.append({
                "url": video_url,
                "format_id": format_id,
                "ext": ext,
                "width": width,
                "height": height,
                "http_headers": {
                    "Referer": url,
                },
            })

        return {
            "id": video_id,
            "title": title,
            "description": description or None,
            "thumbnail": thumbnail,
            "upload_date": upload_date_string,
            "timestamp": timestamp,
            "duration": duration,
            "view_count": view_count,
            "age_limit": 18,
            "formats": formats,
            "webpage_url": url,
        }

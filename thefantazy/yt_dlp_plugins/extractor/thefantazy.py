"""yt-dlp extractor plugin for thefantazy.com.

TheFantazy is a Next.js site.  Scene metadata is in schema.org ``VideoObject``
JSON-LD.  The media API requires a client-token cookie:

    GET https://api.thefantazy.com/pub/client-token
    GET https://api.thefantazy.com/pub/video-sources/<video-id>

This plugin performs both requests with yt-dlp's shared cookiejar and builds
formats from the returned source list.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/thefantazy
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/thefantazy/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["TheFantazyIE"]

API_BASE = "https://api.thefantazy.com"


def _clean_text(value):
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
    if text.startswith("P"):
        match = re.fullmatch(
            r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
            text, re.I)
        if match:
            days, hours, minutes, seconds = match.groups()
            total = (int(days or 0) * 86400 + int(hours or 0) * 3600
                     + int(minutes or 0) * 60 + float(seconds or 0))
            return int(total) or None
    if ":" in text:
        total = 0
        try:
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


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            match = re.search(
                r"\bhref\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
            if match:
                return urljoin(fallback, match.group(1))
    return fallback


class TheFantazyIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?thefantazy\.com/video/"
        r"(?P<id>[A-Za-z0-9-]+)"
    )
    _TESTS = [
        {
            "url": (
                "https://thefantazy.com/video/"
                "5e836692fb59747046875e53"
            ),
            "info_dict": {
                "id": "5e836692fb59747046875e53",
                "title": (
                    "Zefirka white - Unplanned Jerk off - "
                    "Helping my Friend get Cum"
                ),
                "ext": "mp4",
                "duration": 112,
                "upload_date": "20200331",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        video = _ld_video(webpage)
        webpage_url = _canonical(webpage, url)

        title = _clean_text(video.get("name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"

        api_headers = {
            "Origin": "https://thefantazy.com",
            "Referer": "https://thefantazy.com/",
        }
        self._download_json(
            f"{API_BASE}/pub/client-token", video_id,
            note="Fetching client token", headers=api_headers)
        data = self._download_json(
            f"{API_BASE}/pub/video-sources/{video_id}", video_id,
            note="Fetching video sources", headers=api_headers)
        if not isinstance(data, dict):
            raise ExtractorError("Unexpected video source response", expected=True)
        if data.get("error"):
            raise ExtractorError(
                f"Video source API returned {data['error']!r}", expected=True)

        formats = []
        for source in data.get("sources") or []:
            if not isinstance(source, dict) or source.get("blocked"):
                continue
            src = source.get("src")
            if not isinstance(src, str) or not src.startswith("http"):
                continue
            label = _clean_text(source.get("label"))
            height = None
            if label:
                match = re.search(r"(\d{3,4})p", label)
                if match:
                    height = int(match.group(1))
            ext = determine_ext(src)
            if ext == "unknown_video":
                ext = "mp4"
            fmt = {
                "url": src,
                "ext": ext,
                "format_id": label or f"source-{len(formats) + 1}",
                "http_headers": {
                    "Referer": webpage_url,
                    "Origin": "https://thefantazy.com",
                },
            }
            if height:
                fmt["height"] = height
            formats.append(fmt)

        if not formats:
            raise ExtractorError(
                "No downloadable video sources found", expected=True)

        thumbs = video.get("thumbnailUrl")
        thumbnail = _clean_text(thumbs[0] if isinstance(thumbs, list) and thumbs
                                else thumbs)

        tags = []
        categories = []
        for match in re.finditer(
                r'<a\b[^>]*href="/(tag|category)/[^"]+"[^>]*>'
                r'(.*?)</a>', webpage, re.S | re.I):
            kind, inner = match.groups()
            name = _clean_text(re.sub(r"<[^>]+>", " ", inner)).lstrip("#").strip()
            if not name:
                continue
            if kind == "tag" and name.casefold() not in {t.casefold() for t in tags}:
                tags.append(name)
            elif kind == "category" and \
                    name.casefold() not in {c.casefold() for c in categories}:
                categories.append(name)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        if thumbnail:
            info["thumbnail"] = urljoin(webpage_url, thumbnail)
        duration = _parse_duration(video.get("duration"))
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        description = _clean_text(video.get("description"))
        if description:
            info["description"] = description
        if categories:
            info["categories"] = categories
        if tags:
            info["tags"] = tags
        return info

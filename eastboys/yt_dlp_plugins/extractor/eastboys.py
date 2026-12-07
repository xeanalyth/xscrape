"""yt-dlp extractor plugin for eastboys.com.

Scene pages publish a schema.org ``VideoObject`` JSON-LD block with the free
trailer URL, title, description, duration, thumbnail, upload date and actors.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/eastboys
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/eastboys/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["EastBoysIE"]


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
    if text.startswith("P"):
        match = re.fullmatch(
            r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
            text, re.I)
        if match:
            days, hours, minutes, seconds = match.groups()
            total = (int(days or 0) * 86400 + int(hours or 0) * 3600
                     + int(minutes or 0) * 60 + float(seconds or 0))
            return int(total) or None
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


class EastBoysIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?eastboys\.com/tour/eastboys-trailer/"
        r"(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.eastboys.com/tour/eastboys-trailer/3701/"
                "valentin-bonett-handjob-in-medellin"
            ),
            "info_dict": {
                "id": "3701",
                "title": "Valentin Bonett - Handjob in Medellin",
                "ext": "mp4",
                "duration": 1008,
                "upload_date": "20260201",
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
        title = re.sub(r"^Eastboys present\s+", "", title, flags=re.I)
        title = re.sub(r"\s+from eastboys\.com gallery\.?$", "", title,
                       flags=re.I)

        formats = []
        seen = set()
        for key in ("contentUrl",):
            value = video.get(key)
            if not isinstance(value, str) or not value.strip():
                continue
            format_url = urljoin(webpage_url, value.strip())
            if not format_url.startswith(("http://", "https://")):
                continue
            if format_url in seen:
                continue
            seen.add(format_url)
            ext = determine_ext(format_url)
            if ext == "unknown_video":
                ext = "mp4"
            height = None
            match = re.search(r"(\d{3,4})p", format_url)
            if match:
                height = int(match.group(1))
            fmt = {
                "url": format_url,
                "ext": ext,
                "format_id": f"{height}p" if height else "source",
                "http_headers": {"Referer": webpage_url},
            }
            if height:
                fmt["height"] = height
            formats.append(fmt)

        if not formats:
            for match in re.finditer(
                    r"<source\b[^>]*\bsrc=[\"']([^\"']+)[\"']",
                    webpage, re.I):
                format_url = urljoin(
                    webpage_url, _html.unescape(match.group(1)))
                if format_url not in seen:
                    seen.add(format_url)
                    formats.append({
                        "url": format_url,
                        "ext": "mp4",
                        "format_id": "source",
                        "http_headers": {"Referer": webpage_url},
                    })

        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page", expected=True)

        thumbs = video.get("thumbnailUrl")
        thumbnail = _clean_text(thumbs[0] if isinstance(thumbs, list) and thumbs
                                else thumbs)
        if thumbnail:
            thumbnail = urljoin(webpage_url, thumbnail)

        actors = video.get("actor")
        if isinstance(actors, dict):
            actors = [actors]
        cast = []
        for actor in actors or []:
            if isinstance(actor, dict):
                name = _clean_text(actor.get("name"))
                if name and name.casefold() not in {c.casefold() for c in cast}:
                    cast.append(name)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        duration = _parse_duration(video.get("duration"))
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        description = _clean_text(video.get("description"))
        if description:
            info["description"] = description
        if cast:
            info["cast"] = cast
        info["uploader"] = "Eastboys"
        return info

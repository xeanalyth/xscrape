"""yt-dlp extractor plugin for manporn.xxx.

ManPorn scene pages carry a schema.org ``VideoObject`` JSON-LD block and a
plain ``<video><source>`` player with 480p and 1080p MP4s.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/manporn
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/manporn/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["ManPornIE"]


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


def _dedupe(values):
    out = []
    seen = set()
    for value in values:
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def _ld_video(webpage):
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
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


class ManPornIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?manporn\.xxx/videos/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://manporn.xxx/videos/3414133/"
                "a-personal-trainer-helps-his-client-get-in-shape-with-"
                "some-intense-action/"
            ),
            "info_dict": {
                "id": "3414133",
                "title": (
                    "A personal trainer helps his client get in shape with "
                    "some intense action"
                ),
                "ext": "mp4",
                "duration": 415,
                "upload_date": "20261028",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        video = _ld_video(webpage)

        title = _clean_text(video.get("name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"
        title = re.sub(r"\s*-\s*manporn\.xxx\s*$", "", title, flags=re.I)

        formats = []
        seen = set()
        for match in re.finditer(
                r"<source\b([^>]*)>", webpage, re.I):
            tag = match.group(1)
            src = re.search(r"\bsrc=[\"']([^\"']+)[\"']", tag, re.I)
            if not src:
                continue
            format_url = urllib.parse.urljoin(
                url, _html.unescape(src.group(1)))
            if format_url in seen:
                continue
            seen.add(format_url)
            label = None
            title_match = re.search(
                r"\btitle=[\"']([^\"']+)[\"']", tag, re.I)
            if title_match:
                label = title_match.group(1)
            height = None
            if label:
                h = re.search(r"(\d{3,4})p", label)
                if h:
                    height = int(h.group(1))
            if not height:
                h = re.search(r"_(\d{3,4})\.mp4", format_url)
                if h:
                    height = int(h.group(1))
            ext = determine_ext(format_url)
            if ext == "unknown_video":
                ext = "mp4"
            fmt = {
                "url": format_url,
                "ext": ext,
                "format_id": f"{height}p" if height else "source",
                "http_headers": {"Referer": url},
            }
            if height:
                fmt["height"] = height
            formats.append(fmt)

        if not formats:
            content = video.get("contentUrl")
            if isinstance(content, str) and content:
                formats.append({
                    "url": urllib.parse.urljoin(url, content),
                    "ext": "mp4",
                    "format_id": "source",
                    "http_headers": {"Referer": url},
                })
        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page", expected=True)

        thumbs = video.get("thumbnailUrl")
        thumbnail = _clean_text(thumbs[0] if isinstance(thumbs, list) and thumbs
                                else thumbs)
        if thumbnail:
            thumbnail = urljoin(url, thumbnail)

        tag_names = []
        for key in ("genre", "keywords"):
            value = video.get(key)
            if isinstance(value, str):
                tag_names.extend(part.strip() for part in value.split(","))
            elif isinstance(value, list):
                tag_names.extend(value)
        tags = [tag for tag in _dedupe(tag_names)
                if tag.casefold() not in {"gaysex", "gay sex"}]

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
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
        if tags:
            info["tags"] = tags
        info["uploader"] = "ManPorn"
        return info

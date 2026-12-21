"""yt-dlp extractor plugin for pornslash.com.

PornSlash watch pages publish schema.org ``VideoObject`` JSON-LD, models, tags
and the current video's HLS master playlist URL.  The master playlist carries
144p through 720p variants.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/pornslash
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/pornslash/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, urljoin

__all__ = ["PornSlashIE"]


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


def _master_url(webpage):
    return re.search(
        r"(https?://[^\"'\s\\]+/master(?:/[A-Za-z0-9_-]+"
        r"|\.m3u8(?:\?[^\"'\s\\]*)?))", webpage or "")


class PornSlashIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?pornslash\.com/(?:watch|embed)/"
        r"(?P<id>[A-Za-z0-9]+)"
    )
    _TESTS = [
        {
            "url": "https://www.pornslash.com/watch/P1xNo765gwa",
            "info_dict": {
                "id": "P1xNo765gwa",
                "title": (
                    "owen gray and lucy everleigh intense and passionate sex "
                    "tape - beautiful babes big tits big ass natural tits "
                    "milf daddy"
                ),
                "ext": "mp4",
                "duration": 1637,
                "upload_date": "20180723",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.pornslash.com/embed/P1xNo765gwa",
            "only_matching": True,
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
            title = self._html_extract_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"
        title = re.sub(r"\s*-\s*PornSlash\s*$", "", title, flags=re.I)

        master = _master_url(webpage)
        master_url = master.group(1) if master else None
        if not master_url:
            # The embed page carries the same player configuration.
            embed_url = f"https://www.pornslash.com/embed/{video_id}"
            embed_page = self._download_webpage(
                embed_url, video_id, note="Downloading embed page")
            master = _master_url(embed_page)
            master_url = master.group(1) if master else None
        if not master_url:
            raise ExtractorError(
                "Could not find the HLS master playlist", expected=True)

        formats = self._extract_m3u8_formats(
            master_url, video_id, "mp4", m3u8_id="hls", fatal=False)
        if not formats:
            raise ExtractorError(
                "No downloadable video formats found", expected=True)

        thumbs = video.get("thumbnailUrl")
        thumbnail = _clean_text(thumbs[0] if isinstance(thumbs, list) and thumbs
                                else thumbs)

        performers = []
        for match in re.finditer(
                r'<a\b[^>]*href="/pornstar/[^"]+"[^>]*'
                r'class="[^"]*video-model[^"]*"[^>]*>(.*?)</a>',
                webpage, re.S | re.I):
            name = _clean_text(re.search(
                r'<div class="video-model-name">(.*?)</div>',
                match.group(1), re.S | re.I).group(1)
                if re.search(r'<div class="video-model-name">(.*?)</div>',
                             match.group(1), re.S | re.I) else None)
            if name and name.casefold() not in {p.casefold() for p in performers}:
                performers.append(name)

        tags = []
        for match in re.finditer(
                r'<a\b[^>]*class="[^"]*video-tag[^"]*"[^>]*>(.*?)</a>',
                webpage, re.S | re.I):
            name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(1)))
            if name and name.casefold() not in {t.casefold() for t in tags}:
                tags.append(name)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
        }
        if thumbnail:
            info["thumbnail"] = urljoin(url, thumbnail)
        duration = _parse_duration(video.get("duration"))
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        description = _clean_text(video.get("description"))
        if description:
            info["description"] = description
        if performers:
            info["cast"] = performers
        if tags:
            info["tags"] = tags
        return info

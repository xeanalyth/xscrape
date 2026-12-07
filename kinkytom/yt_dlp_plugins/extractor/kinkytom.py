"""yt-dlp extractor plugin for kinkytom.com.

Kinky Tom scene pages publish a schema.org ``VideoObject`` JSON-LD graph with
the direct MP4 URL, title, description, duration, upload date, actors, studio
and thumbnail.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/kinkytom
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/kinkytom/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["KinkyTomIE"]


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
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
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


def _ld_graph(webpage):
    objects = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        if isinstance(data, list):
            objects.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            graph = data.get("@graph")
            if isinstance(graph, list):
                objects.extend(item for item in graph if isinstance(item, dict))
            objects.append(data)
    return objects


def _typed(graph, type_name):
    wanted = type_name.casefold()
    return [
        item for item in graph
        if str(item.get("@type", "")).casefold() == wanted
    ]


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = re.search(r"\bhref\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
            if href:
                return urljoin(fallback, href.group(1))
    return fallback


def _image_url(value, base):
    if isinstance(value, list) and value:
        value = value[0]
    if isinstance(value, dict):
        value = value.get("url")
    text = _clean_text(value)
    return urljoin(base, text) if text else None


class KinkyTomIE(InfoExtractor):
    IE_NAME = "kinkytom"
    _VALID_URL = (
        r"https?://(?:www\.)?kinkytom\.com/"
        r"(?P<id>\d{8}/[^/?#]+)(?:/videos/\d+/auto)?/?(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://www.kinkytom.com/20261201/"
                "early-christmas-gift-exchange-melia-avelin-dicked-down-by-"
                "enzo-east"
            ),
            "info_dict": {
                "id": (
                    "20261201/early-christmas-gift-exchange-melia-avelin-"
                    "dicked-down-by-enzo-east"
                ),
                "title": (
                    "Early Christmas Gift Exchange - Melia Avelin Dicked "
                    "Down By Enzo East"
                ),
                "ext": "mp4",
                "duration": 115,
                "upload_date": "20261201",
                "age_limit": 18,
                "uploader": "Nubiles Porn",
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        webpage_url = _canonical(webpage, url)

        videos = _typed(_ld_graph(webpage), "VideoObject")
        if not videos:
            raise ExtractorError(
                "Unable to find VideoObject metadata", expected=True)
        video = videos[0]

        title = _clean_text(video.get("name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"

        sources = []
        content = video.get("contentUrl")
        if isinstance(content, list):
            sources.extend(item for item in content if isinstance(item, str))
        elif isinstance(content, str):
            sources.append(content)
        for match in re.finditer(
                r"<(?:video|source)\b[^>]*\bsrc=['\"]([^'\"]+)['\"]",
                webpage, re.I):
            sources.append(_html.unescape(match.group(1)))

        formats = []
        seen = set()
        for raw in sources:
            format_url = urljoin(webpage_url, raw)
            if not format_url.startswith(("http://", "https://")):
                continue
            if format_url in seen:
                continue
            seen.add(format_url)
            ext = determine_ext(format_url)
            if ext in ("unknown_video", ""):
                ext = "mp4"
            formats.append({
                "url": format_url,
                "ext": ext,
                "format_id": "source" if len(sources) == 1 else ext,
                "http_headers": {"Referer": webpage_url},
            })
        if not formats:
            raise ExtractorError(
                "No downloadable video file found on the page", expected=True)

        cast = []
        for actor in video.get("actor") or []:
            if isinstance(actor, dict):
                name = _clean_text(actor.get("name"))
            else:
                name = _clean_text(actor)
            if name:
                cast.append(name)
        cast = _dedupe(cast)

        tags = [
            part.strip()
            for part in str(video.get("keywords") or "").split(",")
            if part.strip()
        ]
        cast_keys = {name.casefold() for name in cast}
        tags = [tag for tag in _dedupe(tags)
                if tag.casefold() not in cast_keys]

        author = video.get("author")
        if isinstance(author, dict):
            uploader = _clean_text(author.get("name"))
        else:
            uploader = _clean_text(author)

        description = _clean_text(video.get("description"))

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        thumbnail = _image_url(video.get("thumbnailUrl"), webpage_url)
        if not thumbnail:
            thumbnail = self._og_search_thumbnail(webpage, default=None)
        if thumbnail:
            info["thumbnail"] = thumbnail
        duration = _parse_duration(video.get("duration"))
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        if uploader:
            info["uploader"] = uploader
        if description:
            info["description"] = description
        if cast:
            info["cast"] = cast
        if tags:
            info["tags"] = tags
        return info

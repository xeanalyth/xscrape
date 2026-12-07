"""yt-dlp extractor plugin for xcavy.com.

xcavy.com is a KVS site using a newer template: the player configuration is a
plain ``<video><source ...></video>`` element instead of the classic
``flashvars`` object, and scene metadata is available from Open Graph tags and
a schema.org ``VideoObject`` JSON-LD block.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/xcavy
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/xcavy/yt_dlp_plugins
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
    parse_resolution,
    urljoin,
)

__all__ = ["XcavyIE"]


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _strip_tags(value):
    return _clean_text(re.sub(r"<[^>]+>", " ", value or ""))


def _match(pattern, text, flags=re.S | re.I):
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _attr(tag, name):
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _meta(webpage, prop):
    for tag in re.findall(r"<meta\b[^>]*>", webpage or "", re.I):
        name = _attr(tag, "property") or _attr(tag, "name")
        if name and name.casefold() == prop.casefold():
            return _attr(tag, "content")
    return None


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return urljoin(fallback, href)
    return fallback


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
    text = str(value or "")
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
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


def _ld_objects(webpage):
    objects = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
            webpage or "", re.S | re.I):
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


def _ld_video(webpage):
    for item in _ld_objects(webpage):
        if str(item.get("@type", "")).casefold() == "videoobject":
            return item
    return {}


def _section_names(webpage, label):
    match = re.search(
        rf"<div\s+class=\"item\">\s*{label}:\s*(.*?)</div>",
        webpage or "", re.S | re.I)
    if not match:
        return []
    return _dedupe(
        _strip_tags(inner)
        for inner in re.findall(r"<a\b[^>]*>(.*?)</a>", match.group(1),
                                re.S | re.I)
    )


class XcavyIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?xcavy\.com/(?:videos|embed)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://xcavy.com/videos/1652/"
                "lala-and-the-bizarre-dungeon-gallery/"
            ),
            "info_dict": {
                "id": "1652",
                "title": (
                    "Lala and the Bizarre Dungeon Gallery - hentai bdsm videos"
                ),
                "ext": "mp4",
                "duration": 878,
                "upload_date": "20200820",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://xcavy.com/embed/1652",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        video = _ld_video(webpage)
        webpage_url = _canonical(webpage, url)

        title = _clean_text(video.get("name"))
        if not title:
            title = _clean_text(_meta(webpage, "og:title"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"
        title = re.sub(r"\s*-\s*xcavy(?:\.com)?\s*$", "", title, flags=re.I)

        formats = []
        seen = set()
        candidates = []
        for match in re.finditer(
                r"<(?:source|video)\b[^>]*\bsrc=[\"']([^\"']+)[\"']",
                webpage, re.I):
            candidates.append(match.group(1))
        for match in re.finditer(
                r"<a\b[^>]*href=[\"']([^\"']*/get_file/[^\"']+)[\"']",
                webpage, re.I):
            candidate = _html.unescape(match.group(1))
            if "download=true" in candidate:
                continue
            if not re.search(
                    r"\.(?:mp4|m4v|webm|mov|mkv)(?:[/?]|$)", candidate, re.I):
                continue
            candidates.append(candidate)

        for raw in candidates:
            format_url = urljoin(webpage_url, raw)
            if not format_url.startswith(("http://", "https://")):
                continue
            if format_url in seen:
                continue
            seen.add(format_url)
            ext = determine_ext(format_url)
            if ext == "unknown_video":
                ext = "mp4"
            fmt = {
                "url": format_url,
                "ext": ext,
                "http_headers": {"Referer": webpage_url},
            }
            resolution = parse_resolution(format_url)
            if resolution:
                fmt.update(resolution)
            if fmt.get("height"):
                fmt["format_id"] = f"{fmt['height']}p"
            else:
                fmt["format_id"] = "source"
            formats.append(fmt)

        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page", expected=True)

        thumbnail = None
        thumbs = video.get("thumbnailUrl")
        if isinstance(thumbs, list) and thumbs:
            thumbnail = _clean_text(thumbs[0])
        if not thumbnail:
            thumbnail = _meta(webpage, "og:image")
        if thumbnail:
            thumbnail = urljoin(webpage_url, thumbnail)

        duration = _parse_duration(video.get("duration"))
        if not duration:
            duration = _parse_duration(_meta(webpage, "video:duration"))
        upload_date = _upload_date(video.get("uploadDate"))
        if not upload_date:
            upload_date = _upload_date(_meta(webpage, "ya:ovs:upload_date"))

        description = _clean_text(video.get("description"))
        if description and re.search(
                r"(?i)^\s*view\s.+?\s+(?:as completely free|video)\b",
                description):
            description = None

        categories = _section_names(webpage, "Categories")
        tags = _section_names(webpage, "Tags")
        if not tags:
            tags = [
                part.strip()
                for part in (_meta(webpage, "video:tag") or "").split(",")
                if part.strip()
            ]

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        if duration:
            info["duration"] = duration
        if upload_date:
            info["upload_date"] = upload_date
        if description:
            info["description"] = description
        if categories:
            info["categories"] = categories
        if tags:
            info["tags"] = tags
        return info

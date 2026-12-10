"""yt-dlp extractor plugin for wapbold.net (legacy wapbold.com URLs are mapped).

WapBold publishes a schema.org ``VideoObject`` JSON-LD block containing the
direct MP4 ``contentUrl`` and the XVideos HLS ``embedUrl``.  Tags are in the
visible page markup.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/wapbold
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/wapbold/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["WapBoldIE"]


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


def _ld_objects(webpage):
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


def _ld_video(webpage):
    for item in _ld_objects(webpage):
        if str(item.get("@type", "")).casefold() == "videoobject":
            return item
    return {}


def _site_url(url):
    """Map legacy wapbold.com URLs to the live wapbold.net host."""
    parsed = urllib.parse.urlsplit(url)
    if (parsed.hostname or "").casefold() in {
            "wapbold.com", "www.wapbold.com"}:
        return urllib.parse.urlunsplit(parsed._replace(netloc="wapbold.net"))
    return url


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            match = re.search(
                r"\bhref\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
            if match:
                return urljoin(fallback, match.group(1))
    return fallback


class WapBoldIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?wapbold\.(?:com|net)"
        r"/download-sex-videos/(?P<id>[^/?#]+)"
    )
    _TESTS = [
        {
            "url": (
                "https://wapbold.com/download-sex-videos/olpfcdlf9cc/"
                "60221353/0/vem-de-um-relacionamento-safado-comecou-na-"
                "suruba-teve-o-video-do-sofa-e-quer-um-gang-bang-com-dez-"
                "homens-de-pau-duro-pra-comer-ela-e-gozar-muito-elo-cardone-"
                "watch-on-sheer-red"
            ),
            "info_dict": {
                "id": "olpfcdlf9cc",
                "ext": "mp4",
                "duration": 788,
                "upload_date": "20261204",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        url = _site_url(url)
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        video = _ld_video(webpage)
        webpage_url = _canonical(webpage, url)

        title = _clean_text(video.get("name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"
        title = re.sub(r"\s*-\s*WapBold\.Net\s*$", "", title, flags=re.I)

        formats = []
        seen = set()
        candidates = []
        content = video.get("contentUrl")
        if isinstance(content, str) and content.strip():
            candidates.append(content.strip())
        for match in re.finditer(
                r'<media-player\b[^>]*\bsrc="([^"]+\.m3u8[^"]*)"',
                webpage, re.I):
            candidates.append(_html.unescape(match.group(1)))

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
                "format_id": "hls" if ext == "m3u8" else "mp4",
                "http_headers": {"Referer": webpage_url},
            }
            if ext == "m3u8":
                fmt["protocol"] = "m3u8_native"
            formats.append(fmt)

        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page", expected=True)

        thumbs = video.get("thumbnailUrl")
        thumbnail = None
        if isinstance(thumbs, list) and thumbs:
            thumbnail = _clean_text(thumbs[0])
        elif isinstance(thumbs, str):
            thumbnail = _clean_text(thumbs)
        if thumbnail:
            thumbnail = urljoin(webpage_url, thumbnail)

        tag_block = re.search(
            r'<div class="tags">(.*?)</div>', webpage, re.S | re.I)
        tags = _dedupe(
            m.group(1) for m in re.finditer(
                r"<a\b[^>]*>(.*?)</a>", tag_block.group(1) if tag_block else "",
                re.S | re.I))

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
        if tags:
            info["tags"] = tags
        return info

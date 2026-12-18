"""yt-dlp extractor plugin for apornvideo.com.

Scene pages are Next.js pages whose React Server Components flight payload
contains the HLS master playlist and video metadata.  The HLS CDN serves the
master and media playlists with a Referer from the scene page.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/apornvideo
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/apornvideo/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["APornVideoIE"]


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _attr(tag, name):
    match = re.search(
        rf"(?<![\w-]){re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        tag or "", re.S | re.I)
    return _html.unescape(match.group(2)).strip() if match else None


def _og(webpage, prop):
    for tag in re.findall(r"<meta\b[^>]*>", webpage or "", re.I | re.S):
        if (_attr(tag, "property") or _attr(tag, "name") or "").casefold() == prop.casefold():
            value = _attr(tag, "content")
            if value:
                return value
    return None


def _flight_text(webpage):
    parts = []
    for match in re.finditer(
            r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)',
            webpage or "", re.S):
        try:
            value = json.loads(match.group(1))
        except ValueError:
            continue
        if isinstance(value, str):
            parts.append(value)
    return "".join(parts)


def _balanced_json(text, start):
    if start < 0 or start >= len(text) or text[start] not in "[{":
        return None
    opening = text[start]
    closing = "]" if opening == "[" else "}"
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def _video_object(flight):
    for match in re.finditer(r'"video"\s*:\s*\{', flight or ""):
        start = flight.find("{", match.start())
        raw = _balanced_json(flight, start)
        if not raw:
            continue
        try:
            value = json.loads(raw)
        except ValueError:
            continue
        if isinstance(value, dict) and value.get("title"):
            return value
    return {}


def _source(flight):
    match = re.search(r'"source"\s*:\s*\{', flight or "")
    if not match:
        return {}
    raw = _balanced_json(flight, flight.find("{", match.start()))
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _json_ld(webpage):
    for match in re.finditer(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            webpage or "", re.S | re.I):
        try:
            value = json.loads(match.group(1).strip())
        except ValueError:
            continue
        values = value if isinstance(value, list) else [value]
        for item in values:
            if not isinstance(item, dict):
                continue
            item_type = item.get("@type")
            types = item_type if isinstance(item_type, list) else [item_type]
            if any(str(entry or "").casefold() == "videoobject"
                   for entry in types):
                return item
    return {}


def _duration(value):
    if isinstance(value, (int, float)) and value > 0:
        return int(value)
    match = re.fullmatch(
        r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?",
        str(value or "").strip(), re.I)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    total = (
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + int(float(seconds or 0)))
    return total or None


class APornVideoIE(InfoExtractor):
    IE_NAME = "apornvideo"
    _VALID_URL = (
        r"https?://(?:www\.)?apornvideo\.com/(?:video|embed)/"
        r"(?P<id>[0-9a-f][0-9a-f-]{6,})(?:/[^?#]*)?"
        r"(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://www.apornvideo.com/video/"
                "11542c4a/lolly-luv-fingers-her-tight-asshole/"
            ),
            "info_dict": {
                "id": "11542c4a",
                "title": "Lolly Luv Shows Off Her Tight Ass",
                "ext": "mp4",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        flight = _flight_text(webpage)
        video = _video_object(flight)
        ld = _json_ld(webpage)
        source = _source(flight)

        title = (
            _clean_text(video.get("title"))
            or _clean_text(ld.get("name"))
            or _og(webpage, "og:title")
            or f"Video {video_id}"
        )
        title = re.sub(r"(?i)\s*\|\s*APornVideo\s*$", "", title).strip()

        thumbnail = (
            video.get("thumbnail")
            or _og(webpage, "og:image")
        )
        upload_date = (
            re.sub(r"[^0-9]", "", str(video.get("createdAt") or ""))[:8]
            or re.sub(r"[^0-9]", "", str(ld.get("uploadDate") or ""))[:8]
            or None
        )
        webpage_url = (
            str(video.get("path") or "").strip() and
            urljoin("https://www.apornvideo.com/", str(video.get("path")))
        ) or url
        headers = {"Referer": webpage_url}
        formats = []

        hls_url = source.get("hls")
        if isinstance(hls_url, str) and hls_url.startswith(("http://", "https://")):
            hls_formats = self._extract_m3u8_formats(
                hls_url, video_id, "mp4", entry_protocol="m3u8_native",
                m3u8_id="hls", headers=headers, fatal=False)
            for entry in hls_formats or []:
                entry.setdefault("http_headers", {}).update(headers)
                formats.append(entry)

        mp4_urls = source.get("mp4")
        if isinstance(mp4_urls, str):
            mp4_urls = [mp4_urls]
        if isinstance(mp4_urls, list):
            for raw_url in mp4_urls:
                if not isinstance(raw_url, str) or not raw_url:
                    continue
                format_url = urljoin(webpage_url, raw_url)
                if determine_ext(format_url) != "mp4":
                    continue
                formats.append({
                    "url": format_url,
                    "ext": "mp4",
                    "format_id": "mp4",
                    "http_headers": dict(headers),
                })

        if not formats:
            raise ExtractorError(
                "No downloadable HLS or MP4 source found", expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
            "http_headers": headers,
        }
        if thumbnail:
            info["thumbnail"] = urljoin(webpage_url, thumbnail)
        duration = _duration(video.get("durationSec") or video.get("duration"))
        if not duration:
            duration = _duration(ld.get("duration"))
        if duration:
            info["duration"] = duration
        if upload_date and len(upload_date) == 8:
            info["upload_date"] = upload_date
        model = _clean_text(video.get("model"))
        if model:
            info["uploader"] = model.replace("_", " ")
        tags = []
        marker = flight.find('"Video tags"')
        if marker >= 0:
            tags_at = flight.find('"tags":[', marker)
            if tags_at >= 0 and tags_at - marker < 4000:
                raw = _balanced_json(flight, flight.find("[", tags_at))
                if raw:
                    try:
                        values = json.loads(raw)
                    except ValueError:
                        values = []
                    if isinstance(values, list):
                        tags = [
                            str(item.get("label") or "") if isinstance(item, dict)
                            else str(item or "")
                            for item in values
                        ]
        if not tags:
            genre = ld.get("genre")
            if isinstance(genre, list):
                tags = [str(item) for item in genre if item]
            elif isinstance(genre, str):
                tags = [genre]
        tags = [tag for tag in tags if tag]
        if tags:
            info["tags"] = tags
        return info

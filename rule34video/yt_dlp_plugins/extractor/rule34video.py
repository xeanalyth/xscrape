"""Local yt-dlp extractor override for rule34video.com.

The bundled extractor still reads the pre-redesign download links and the old
``.col`` metadata blocks.  The 2026-10 redesign moved media URLs, categories,
tags and most metadata into the KVS player's ``flashvars`` object, so the
bundled extractor returns no formats.  This override reads ``flashvars`` first
and keeps the old download-link scan as a fallback.
"""

from __future__ import annotations

import html
import json
import re
from urllib.parse import urljoin

from yt_dlp.extractor.rule34video import Rule34VideoIE as _BuiltinRule34VideoIE
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    parse_duration,
    parse_iso8601,
    str_or_none,
    url_or_none,
)

BASE = "https://rule34video.com"
FLASHVARS_RE = re.compile(
    r"(?:var\s+)?flashvars\s*=\s*\{(?P<body>.*?)\}\s*;", re.S | re.I)
FLASHVALUE_RE = re.compile(
    r"(?P<key>[A-Za-z0-9_]+)\s*:\s*(?P<quote>['\"])"
    r"(?P<value>.*?)(?P=quote)", re.S)
ALT_KEYS = (
    "video_url",
    "video_alt_url",
    "video_alt_url2",
    "video_alt_url3",
    "video_alt_url4",
    "video_alt_url5",
    "video_alt_url6",
)


def _flashvars(webpage):
    match = FLASHVARS_RE.search(webpage or "")
    if not match:
        return {}
    values = {}
    for item in FLASHVALUE_RE.finditer(match.group("body")):
        values[item.group("key")] = html.unescape(item.group("value"))
    return values


def _list_value(value):
    text = str(value or "").strip()
    if not text:
        return []
    if text.startswith("[") and text.endswith("]"):
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            data = None
        if isinstance(data, list):
            return [str(item).strip() for item in data if str(item).strip()]
    return [
        part.strip().strip("'\"")
        for part in re.split(r"\s*[,;|]\s*", text)
        if part.strip().strip("'\"")
    ]


def _height(value):
    match = re.search(r"(\d{3,4})", str(value or ""))
    return int(match.group(1)) if match else None


def _url(value, page_url):
    value = str_or_none(value)
    if not value:
        return None
    return url_or_none(urljoin(page_url, value))


def _collect_formats(webpage, flash, page_url):
    formats = []
    seen = set()
    seen_paths = set()
    for key in ALT_KEYS:
        if not flash.get(key):
            continue
        format_url = _url(flash[key], page_url)
        if not format_url or format_url in seen:
            continue
        seen.add(format_url)
        seen_paths.add(format_url.split("?", 1)[0])
        quality = flash.get(f"{key}_text") or ""
        height = _height(quality)
        formats.append({
            "url": format_url,
            "format_id": quality or key,
            "ext": determine_ext(format_url.split("?", 1)[0], "mp4"),
            "height": height,
            "http_headers": {
                "Referer": page_url,
                "Origin": BASE,
            },
        })

    # Keep the old download=true anchors as a fallback.  The quality comes
    # from the download filename because the visible anchor text is no longer
    # a reliable format label.
    for match in re.finditer(
            r'<a[^>]+href="(?P<url>[^"]+download=true[^"]+)"', webpage or ""):
        format_url = _url(match.group("url"), page_url)
        if not format_url or format_url in seen:
            continue
        if format_url.split("?", 1)[0] in seen_paths:
            continue
        seen.add(format_url)
        filename = ""
        filename_match = re.search(
            r"download_filename=([^&\"']+)", format_url)
        if filename_match:
            filename = filename_match.group(1)
        height = _height(filename)
        formats.append({
            "url": format_url,
            "format_id": f"download-{height or 'source'}",
            "ext": determine_ext(format_url.split("?", 1)[0], "mp4"),
            "height": height,
            "http_headers": {
                "Referer": page_url,
                "Origin": BASE,
            },
        })
    return formats


def _upload_date(value):
    timestamp = parse_iso8601(str(value or ""))
    if timestamp is None:
        text = str(value or "").strip()
        if re.fullmatch(r"\d{9,11}", text):
            timestamp = int(text)
    if timestamp is None:
        return None, None
    import datetime

    moment = datetime.datetime.fromtimestamp(
        timestamp, datetime.timezone.utc)
    return moment.strftime("%Y%m%d"), timestamp


class Rule34VideoIE(_BuiltinRule34VideoIE, plugin_name="local"):
    _VALID_URL = _BuiltinRule34VideoIE._VALID_URL

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        flash = _flashvars(webpage)
        page_url = url

        json_ld = self._search_json_ld(
            webpage, video_id, default={}) or {}
        title = (
            str_or_none(flash.get("video_title"))
            or str_or_none(json_ld.get("title"))
            or self._html_extract_title(webpage)
        )
        if not title:
            raise ExtractorError("Could not find video title", expected=True)

        formats = _collect_formats(webpage, flash, page_url)
        if not formats:
            raise ExtractorError(
                "No video formats found; the page may be showing an age or "
                "verification page", expected=True)

        upload_date, timestamp = _upload_date(
            flash.get("video_date") or json_ld.get("uploadDate"))
        duration = (
            int_or_none(flash.get("video_duration"))
            or int_or_none(json_ld.get("duration"))
            or parse_duration(self._html_search_regex(
                r'"icon-clock"></i>\s+<span>((?:\d+:?)+)',
                webpage, "duration", default=None))
        )
        thumbnail = (
            str_or_none(flash.get("preview_url"))
            or str_or_none(json_ld.get("thumbnail"))
            or self._og_search_thumbnail(webpage, default=None)
        )
        if thumbnail:
            thumbnail = _url(thumbnail, page_url)

        categories = _list_value(flash.get("video_categories"))
        tags = _list_value(flash.get("video_tags"))
        models = _list_value(flash.get("video_models"))
        creators = models or None

        uploader = None
        uploader_url = None
        uploader_match = re.search(
            r'<div[^>]+class="[^"]*label[^"]*"[^>]*>\s*Uploaded\s+by\s*'
            r'</div>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            webpage, re.S | re.I)
        if uploader_match:
            uploader_url = _url(uploader_match.group(1), page_url)
            uploader = re.sub(
                r"<[^>]+>", " ", uploader_match.group(2))
            uploader = " ".join(html.unescape(uploader).split()) or None

        return {
            "id": video_id,
            "title": title,
            "description": (
                str_or_none(flash.get("video_description"))
                or str_or_none(json_ld.get("description"))
            ),
            "thumbnail": thumbnail,
            "duration": duration,
            "timestamp": timestamp,
            "upload_date": upload_date,
            "creators": creators,
            "uploader": uploader,
            "uploader_url": uploader_url,
            "categories": categories or None,
            "tags": tags or None,
            "age_limit": 18,
            "formats": formats,
        }

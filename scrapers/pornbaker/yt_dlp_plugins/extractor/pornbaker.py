"""yt-dlp extractor plugin for pornbaker.com.

pornbaker.com publishes a schema.org ``VideoObject`` JSON-LD graph on every
scene page.  The graph contains the direct CDN ``contentUrl``, title,
description, duration, upload date, actors and tags, so no browser is needed.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/pornbaker
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/pornbaker/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["PornBakerIE"]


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


def _ld_graph(webpage):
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


def _typed(graph, type_name):
    wanted = type_name.casefold()
    return [
        item for item in graph
        if str(item.get("@type", "")).casefold() == wanted
    ]


def _person_name(graph, actor):
    if isinstance(actor, dict):
        name = _clean_text(actor.get("name"))
        if name:
            return name
        actor = actor.get("@id")
    if not isinstance(actor, str):
        return None
    for person in _typed(graph, "Person"):
        if person.get("@id") == actor or person.get("url") == actor:
            name = _clean_text(person.get("name"))
            if name:
                return name
    return None


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = re.search(
                r"\bhref\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
            if href:
                return urljoin(fallback, href.group(1))
    return fallback


class PornBakerIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?pornbaker\.com/"
        r"(?:embed/)?(?P<id>\d+)(?:-[^/?#]+)?/?(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://pornbaker.com/"
                "123418-step-dad-punishes-in-dungeon/"
            ),
            "info_dict": {
                "id": "123418",
                "title": "Step Dad Punishes In Dungeon",
                "ext": "mp4",
                "duration": 837,
                "upload_date": "20230826",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://pornbaker.com/embed/123418",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(
            url, video_id, impersonate=True)
        webpage_url = _canonical(webpage, url)
        graph = _ld_graph(webpage)

        videos = _typed(graph, "VideoObject")
        if not videos:
            raise ExtractorError(
                "Unable to find VideoObject metadata", expected=True)
        video = videos[0]

        title = _clean_text(video.get("name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"

        formats = []
        urls = []
        for key in ("videoHigh", "videoLow"):
            match = re.search(
                rf"(?:var\s+)?{key}\s*=\s*[\"'](https?://[^\"']+)[\"']",
                webpage)
            if match:
                urls.append(match.group(1))

        if not urls:
            content = video.get("contentUrl")
            if isinstance(content, list):
                urls.extend(content)
            elif isinstance(content, str):
                urls.append(content)
            value = video.get("url")
            if isinstance(value, str) and value not in urls:
                urls.append(value)

        seen = set()
        for raw in urls:
            format_url = urljoin(webpage_url, raw)
            if not format_url.startswith(("http://", "https://")):
                continue
            if format_url in seen:
                continue
            seen.add(format_url)
            ext = determine_ext(format_url)
            if ext == "unknown_video":
                ext = "mp4"
            if "_high." in format_url:
                format_id = "high"
            elif "_low." in format_url:
                format_id = "low"
            elif len(urls) == 1:
                format_id = "source"
            else:
                format_id = f"source-{len(formats) + 1}"
            formats.append({
                "url": format_url,
                "ext": ext,
                "format_id": format_id,
                "http_headers": {"Referer": webpage_url},
            })

        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page", expected=True)

        thumbnail = None
        thumbs = video.get("thumbnailUrl")
        if isinstance(thumbs, list) and thumbs:
            thumbnail = _clean_text(thumbs[0])
        elif isinstance(thumbs, str):
            thumbnail = _clean_text(thumbs)
        if thumbnail:
            thumbnail = urljoin(webpage_url, thumbnail)

        actors = video.get("actor")
        if isinstance(actors, dict):
            actors = [actors]
        cast = [
            name for name in _dedupe(
                _person_name(graph, actor) for actor in (actors or []))
            if name
        ]

        about = video.get("about")
        if isinstance(about, dict):
            about = [about]
        tags = [
            _clean_text(item.get("name"))
            for item in (about or [])
            if isinstance(item, dict) and _clean_text(item.get("name"))
        ]
        if not tags:
            tags = [
                part.strip()
                for part in str(video.get("keywords") or "").split(",")
                if part.strip()
            ]
        cast_keys = {name.casefold() for name in cast}
        tags = [tag for tag in _dedupe(tags)
                if tag.casefold() not in cast_keys]

        description = _clean_text(video.get("description"))
        if description:
            description = re.sub(
                r"\s*Watch at pornbaker\.com\.?\s*$", "", description,
                flags=re.I).strip() or None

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
        if description:
            info["description"] = description
        if tags:
            info["tags"] = tags
        if cast:
            info["cast"] = cast
        return info

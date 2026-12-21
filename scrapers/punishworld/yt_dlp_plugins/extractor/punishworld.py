"""yt-dlp extractor plugin for punishworld.com.

punishworld.com publishes a schema.org ``VideoObject`` JSON-LD graph on every
scene page.  The graph contains the direct CDN ``contentUrl``, title,
description, duration, upload date, actors and tags.  The page also embeds the
player's high/low MP4 sources, so no browser is needed.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/punishworld
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/punishworld/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["PunishWorldIE"]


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


def _clean_description(value):
    text = _clean_text(value)
    if not text:
        return None
    text = re.sub(
        r"^(?:this\s+one[’']?s\s+hot|lust\s+unleashed|private\s+tape|hot\s+scene)"
        r"\s*:\s*", "", text, flags=re.I)
    text = re.sub(
        r"\s*(?:[–—-]\s*)?(?:on|click|now\s+at|at)\s+punishworld\.com\.?\s*$",
        "", text, flags=re.I)
    return _clean_text(text)


class PunishWorldIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?punishworld\.com/"
        r"(?:embed/)?(?P<id>\d+)(?:-[^/?#]+)?/?(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": (
                "https://punishworld.com/"
                "117496-sexy-amateur-bts-fitness-milf-riding-big-dick/"
            ),
            "info_dict": {
                "id": "117496",
                "title": (
                    "Sexy Amateur Bts Fitness Milf Riding Big Dick"),
                "ext": "mp4",
                "duration": 209,
                "upload_date": "20221010",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://punishworld.com/embed/117496",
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
        if not videos and webpage_url != url:
            # /embed/<id> pages only hold the player; the canonical URL is the
            # full scene page with the JSON-LD graph.
            webpage = self._download_webpage(
                webpage_url, video_id, impersonate=True)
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
        seen = set()

        def base_key(url):
            return re.sub(r"[?#].*$", "", url)

        for raw in re.findall(r"<source\b[^>]*>", webpage or "", re.I):
            source = re.search(
                r"\bsrc\s*=\s*([\"'])(.*?)\1", raw, re.S | re.I)
            if not source:
                continue
            format_url = urljoin(webpage_url, _html.unescape(source.group(2)))
            if not format_url.startswith(("http://", "https://")):
                continue
            key = base_key(format_url)
            if key in seen:
                continue
            seen.add(key)
            quality = re.search(
                r"\btitle\s*=\s*([\"'])(.*?)\1", raw, re.S | re.I)
            quality_text = _clean_text(quality.group(2)) if quality else None
            ext = determine_ext(format_url)
            if ext == "unknown_video":
                ext = "mp4"
            formats.append({
                "url": format_url,
                "ext": ext,
                "format_id": quality_text or None,
                "quality": {"high": 2, "low": 1}.get(
                    (quality_text or "").casefold()),
                "http_headers": {"Referer": webpage_url},
            })

        urls = []
        content = video.get("contentUrl")
        if isinstance(content, list):
            urls.extend(content)
        elif isinstance(content, str):
            urls.append(content)
        value = video.get("url")
        if isinstance(value, str) and value not in urls:
            urls.append(value)

        for raw in urls:
            format_url = urljoin(webpage_url, raw)
            if not format_url.startswith(("http://", "https://")):
                continue
            key = base_key(format_url)
            if key in seen:
                continue
            seen.add(key)
            ext = determine_ext(format_url)
            if ext == "unknown_video":
                ext = "mp4"
            quality = re.search(r"_(high|low)\.mp4$", key, re.I)
            formats.append({
                "url": format_url,
                "ext": ext,
                "format_id": quality.group(1).lower() if quality else "source",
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

        description = _clean_description(video.get("description"))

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

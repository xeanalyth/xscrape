"""yt-dlp extractor plugin for roccosiffredifilms.com.

The site is a Next.js front end.  Every scene page embeds the trailer as a
plain MP4 (usually a 4K file on ``trailers-fame.gammacdn.com``) plus a
schema.org ``VideoObject`` JSON-LD graph and a React Server Components payload
with duration, release date, cast and categories.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/roccosiffredifilms
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/roccosiffredifilms/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["RoccoSiffrediFilmsIE"]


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


def _rsc_text(webpage):
    chunks = []
    for match in re.finditer(
            r"self\.__next_f\.push\((\[.*?\])\)</script>",
            webpage or "", re.S):
        try:
            value = json.loads(match.group(1))
        except (ValueError, TypeError):
            continue
        if len(value) >= 2 and isinstance(value[1], str):
            chunks.append(value[1])
    return "".join(chunks)


def _rsc_object(webpage, key):
    text = _rsc_text(webpage)
    marker = f'"{key}":'
    start = text.find(marker)
    if start < 0:
        return {}
    try:
        value, _ = json.JSONDecoder().raw_decode(text, start + len(marker))
    except (ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = re.search(
                r"\bhref\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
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


class RoccoSiffrediFilmsIE(InfoExtractor):
    IE_NAME = "roccosiffredifilms"
    IE_DESC = "roccosiffredifilms.com"
    _VALID_URL = (
        r"https?://(?:www\.)?(?:roccosiffredifilms\.com|roccosiffredi\.fr)/"
        r"(?:[a-z]{2}/)?watch/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.roccosiffredifilms.com/watch/292641"
            ),
            "info_dict": {
                "id": "292641",
                "title": "Rocco and Kelly's Budapest Adventure",
                "ext": "mp4",
                "duration": 2616,
                "upload_date": "20261111",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.roccosiffredifilms.com/it/watch/292641",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        webpage_url = _canonical(webpage, url)

        clip = (_rsc_object(webpage, "clip")
                or _rsc_object(webpage, "scene") or {})
        graph = _ld_graph(webpage)
        videos = _typed(graph, "VideoObject")
        video = videos[0] if videos else {}

        title = _clean_text(clip.get("title") or video.get("name"))
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"

        sources = []
        for key in ("trailerUrl",):
            value = clip.get(key)
            if isinstance(value, str) and value:
                sources.append(value)
        content = video.get("contentUrl")
        if isinstance(content, list):
            sources.extend(item for item in content if isinstance(item, str))
        elif isinstance(content, str):
            sources.append(content)
        for match in re.finditer(
                r"<(?:video|source)\b[^>]*\bsrc=[\"']([^\"']+)[\"']",
                webpage, re.I):
            candidate = _html.unescape(match.group(1))
            # Actor hover previews are short model clips on pic.lu; only keep
            # the scene trailer player.
            if "trailers-" in candidate or "gammacdn.com" in candidate:
                sources.append(candidate)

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
            fmt = {
                "url": format_url,
                "ext": ext,
                "format_id": "trailer",
                "format_note": "trailer",
                "http_headers": {"Referer": webpage_url},
            }
            formats.append(fmt)

        if not formats:
            raise ExtractorError(
                "No downloadable trailer found on the page", expected=True)

        thumbnail = _image_url(
            clip.get("pictureUrl") or video.get("thumbnailUrl"), webpage_url)

        cast = []
        for actor in clip.get("actors") or []:
            if isinstance(actor, dict):
                name = _clean_text(actor.get("name"))
                if name:
                    cast.append(name)
        if not cast:
            for actor in video.get("actor") or []:
                if isinstance(actor, dict):
                    cast.append(_clean_text(actor.get("name")))
                else:
                    cast.append(_clean_text(actor))
        cast = _dedupe(name for name in cast if name)

        tags = [
            _clean_text(item.get("name"))
            for item in clip.get("categories") or []
            if isinstance(item, dict)
        ]
        if not tags:
            tags = [
                part.strip()
                for part in str(video.get("genre") or "").split(",")
                if part.strip()
            ]
        cast_keys = {name.casefold() for name in cast}
        tags = [tag for tag in _dedupe(tags)
                if tag.casefold() not in cast_keys]

        description = _clean_text(
            clip.get("description") or video.get("description"))
        if description:
            description = re.sub(
                r"^\s*Watch .*? on Rocco Siffredi Films\.\s*", "",
                description, flags=re.I).strip() or None

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        duration = _parse_duration(
            clip.get("length") or clip.get("duration")
            or video.get("duration"))
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(
            clip.get("release_date") or video.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        if description:
            info["description"] = description
        if tags:
            info["tags"] = tags
        if cast:
            info["cast"] = cast
        return info

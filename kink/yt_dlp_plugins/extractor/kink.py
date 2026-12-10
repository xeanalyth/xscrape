"""yt-dlp extractor plugin for kink.com and its network sites.

Kink (kink.com, kinkmen.com, kinktrans.com) publishes a schema.org
``VideoObject`` JSON-LD block plus a ``data-setup`` player configuration on
every shoot page.  Signed-out visitors get the free 1080p SFW trailer; members
or entitled sessions also get the full scene sources in ``video.sources``.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/kink
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/kink/yt_dlp_plugins
"""

from __future__ import annotations

import html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["KinkIE"]

_HEADERS = {
    "Accept-Language": "en-US,en;q=0.9",
}
_JSON_LD_RE = re.compile(
    r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
    r"(?P<json>.*?)</script>",
    re.S | re.I,
)
_SETUP_RE = re.compile(
    r"<div\b[^>]*\bclass=[\"'][^\"']*kvjs-container[^\"']*[\"'][^>]*"
    r"\bdata-setup=[\"'](?P<setup>[^\"']+)[\"']",
    re.S | re.I,
)


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", html.unescape(str(value))).strip() or None


def _json_ld_objects(webpage):
    objects = []
    for match in _JSON_LD_RE.finditer(webpage or ""):
        try:
            data = json.loads(html.unescape(match.group("json")).strip())
        except (TypeError, ValueError):
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            item = stack.pop()
            if not isinstance(item, dict):
                continue
            objects.append(item)
            graph = item.get("@graph")
            if isinstance(graph, list):
                stack.extend(graph)
    return objects


def _video_object(webpage):
    for item in _json_ld_objects(webpage):
        if str(item.get("@type", "")).casefold() == "videoobject":
            return item
    return {}


def _player_setup(webpage):
    match = _SETUP_RE.search(webpage or "")
    if not match:
        return {}
    try:
        data = json.loads(html.unescape(match.group("setup")))
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _upload_date(value):
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}{int(month):02d}{int(day):02d}"


def _duration(value):
    if value in (None, ""):
        return None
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


class KinkIE(InfoExtractor):
    IE_NAME = "kink"
    _VALID_URL = (
        r"https?://(?:www\.)?(?P<host>kink|kinkmen|kinktrans)\.com/"
        r"shoot/(?P<id>\d+)(?:/[^?#]*)?/?(?:[?#].*)?$"
    )
    _TESTS = [
        {
            "url": "https://www.kink.com/shoot/108524",
            "info_dict": {
                "id": "108524",
                "ext": "mp4",
                "title": "Cunt Fucking and Crying Orgasms",
                "upload_date": "20261209",
                "duration": 53,
                "age_limit": 18,
                "cast": ["Victoria Voxxx", "Ophelia Fae"],
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.kinkmen.com/shoot/108500",
            "only_matching": True,
        },
        {
            "url": "https://www.kinktrans.com/shoot/108643",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        headers = dict(_HEADERS)
        # Keep age-gated free access working while letting --cookies supply a
        # real member session (the explicit header would override the jar).
        if not self._get_cookies(url):
            headers["Cookie"] = "age_gate_accepted=1"
        webpage = self._download_webpage(
            url, video_id, headers=headers, note="Downloading shoot page")

        video_ld = _video_object(webpage)
        setup = _player_setup(webpage)

        title = (
            _clean_text(video_ld.get("name"))
            or _clean_text(setup.get("title"))
            or self._og_search_title(webpage, default=None)
        )
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        page_url = (
            self._search_regex(
                r'<link\b[^>]*\brel=["\']?canonical["\']?[^>]*'
                r'\bhref=["\']([^"\']+)["\']',
                webpage, "canonical URL", default=None, flags=re.I)
            or url)

        video_sources = (setup.get("video") or {}).get("sources") or []
        trailer_sources = (setup.get("trailer") or {}).get("sources") or []

        formats = []
        seen = set()
        for source in video_sources + trailer_sources:
            if not isinstance(source, dict):
                continue
            source_url = html.unescape(str(source.get("url") or "")).strip()
            if not source_url or source_url in seen:
                continue
            source_url = urljoin(page_url, source_url)
            seen.add(source_url)
            ext = determine_ext(source_url)
            if ext in ("unknown_video", ""):
                ext = "mp4"
            resolution = source.get("resolution")
            try:
                height = int(resolution) if resolution else None
            except (TypeError, ValueError):
                height = None
            fmt = {
                "url": source_url,
                "ext": ext,
                "http_headers": {
                    "Referer": page_url,
                },
            }
            if height:
                fmt["height"] = height
                fmt["format_id"] = f"{height}p"
            else:
                fmt["format_id"] = source.get("quality") or ext
            formats.append(fmt)

        if not formats:
            content_url = video_ld.get("contentUrl")
            if isinstance(content_url, list):
                content_url = content_url[0] if content_url else None
            content_url = html.unescape(str(content_url or "")).strip()
            if content_url:
                formats.append({
                    "url": urljoin(page_url, content_url),
                    "ext": determine_ext(content_url) or "mp4",
                    "format_id": "trailer",
                    "http_headers": {"Referer": page_url},
                })

        if not formats:
            raise ExtractorError(
                "No trailer or video sources found on the shoot page",
                expected=True)

        if not video_sources:
            self.report_warning(
                "Only the free SFW trailer is available; the full scene "
                "requires a Kink membership")

        thumbnail = (
            video_ld.get("thumbnailUrl")
            or setup.get("posterUrl")
            or setup.get("thumbnailUrl")
        )
        if isinstance(thumbnail, list):
            thumbnail = thumbnail[0] if thumbnail else None
        thumbnail = urljoin(page_url, html.unescape(str(thumbnail or "")).strip())

        cast = []
        actors = video_ld.get("actor") or []
        if isinstance(actors, dict):
            actors = [actors]
        for actor in actors:
            name = (
                _clean_text(actor.get("name"))
                if isinstance(actor, dict) else _clean_text(actor))
            if name:
                cast.append(name)

        tracking = setup.get("trackingData") or {}
        tags = [
            _clean_text(tag) for tag in tracking.get("tagIds") or []
            if _clean_text(tag)
        ]

        duration = _duration(video_ld.get("duration"))
        if video_sources:
            scene_duration = setup.get("duration")
            if isinstance(scene_duration, (int, float)) and scene_duration > 0:
                duration = int(scene_duration / 1000) or duration

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        description = _clean_text(video_ld.get("description"))
        if description:
            info["description"] = description
        upload_date = _upload_date(video_ld.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        if duration:
            info["duration"] = duration
        if cast:
            info["cast"] = cast
        if tags:
            info["tags"] = tags
        channel = _clean_text(setup.get("channelName"))
        if channel:
            info["uploader"] = channel
            info["uploader_id"] = channel
        return info

"""yt-dlp extractor plugin for bigvideo.net.

BigVideo is an index of videos hosted by other tubes. Its player page embeds a
source URL in ``video_data`` / ``play_u``; this plugin reads the source URL and
hands it to the matching yt-dlp extractor. For affiliate wrappers such as
``xh.partners`` it resolves the public embed URL through the player's own
``vp.privatez.link/data/<host>.json`` mapping.
"""

from __future__ import annotations

import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    parse_duration,
    url_or_none,
    urljoin,
)

__all__ = ["BigVideoIE"]

_JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
_VIDEO_DATA_RE = re.compile(
    r"var\s+video_data\s*=\s*'(\{.*?\})';", re.S)
_PLAY_U_RE = re.compile(
    r'var\s+play_u\s*=\s*"([^"]+)"', re.S)
_KNOWN_WRAPPERS = {"xh.partners"}


def _json_ld_items(webpage):
    items = []
    for match in _JSON_LD_RE.finditer(webpage):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        graph = data.get("@graph") if isinstance(data, dict) else None
        candidates = graph if isinstance(graph, list) else (
            data if isinstance(data, list) else [data])
        items.extend(item for item in candidates if isinstance(item, dict))
    return items


def _typed_item(webpage, wanted):
    return next(
        (item for item in _json_ld_items(webpage)
         if str(item.get("@type") or "").casefold() == wanted.casefold()),
        {},
    )


def _clean(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(text.split())


def _playback_data(webpage):
    match = _VIDEO_DATA_RE.search(webpage)
    if match:
        try:
            data = json.loads(match.group(1))
        except ValueError:
            data = {}
        if isinstance(data, dict):
            return data
    return {}


def _source_url(webpage, video_id):
    data = _playback_data(webpage)
    source = data.get("url") or ""
    if not source:
        match = _PLAY_U_RE.search(webpage)
        source = match.group(1) if match else ""
    if not source:
        raise ExtractorError("Unable to find the source video URL",
                             expected=True)
    return source


class BigVideoIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?bigvideo\.net/"
        r"(?:video-|embed/|amp/video-)(?P<id>[A-Za-z0-9]+)"
    )
    _TESTS = [
        {
            "url": (
                "https://bigvideo.net/video-jwvJs5efFwC/"
                "0-dollar-hun-2026-03-21-beautiful-whore/"
            ),
            "info_dict": {
                "id": "nSUtp8KGBjU",
                "title": "0$HUN 2026 03 21 Beautiful Whore",
                "ext": "mp4",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://bigvideo.net/embed/kOIaFYoGuRS",
            "only_matching": True,
        },
    ]

    def _resolve_wrapper(self, source_url, video_id):
        host = urllib.parse.urlsplit(source_url).hostname or ""
        if host not in _KNOWN_WRAPPERS:
            return source_url

        data = self._download_json(
            f"https://vp.privatez.link/data/{host}.json",
            video_id, note="Downloading source mapping", fatal=False)
        if isinstance(data, dict):
            split = urllib.parse.urlsplit(source_url)
            candidate = f"{split.path}{split.query}"
            for pattern in data.get("patterns") or []:
                if not isinstance(pattern, dict) or not pattern.get("re"):
                    continue
                match = re.search(pattern["re"], candidate, re.I)
                if not match:
                    continue
                groups = match.groupdict()
                value = groups.get("id") or (
                    match.group(1) if match.groups() else "")
                template = pattern.get("tpl") or ""
                if not template or not value:
                    continue
                resolved = template.replace("{id}", value)
                if url_or_none(resolved):
                    return resolved

        # Fallback for xh.partners' /x/<id> links.
        match = re.search(r"/x/([A-Za-z0-9]+)", source_url)
        if match:
            return f"https://xhamster.com/embed/{match.group(1)}"
        return source_url

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        page_url = self._og_search_url(webpage, default=None) or url

        video = _typed_item(webpage, "VideoObject")
        title = _clean(
            video.get("name")
            or self._og_search_title(webpage, default=None)
            or f"BigVideo {video_id}"
        )
        description = _clean(video.get("description") or "")
        description = re.sub(
            r"\s*Complete on Bigvideo\.(?:Net|net)\.\s*$", "",
            description).strip()
        if not description or _clean(description).casefold() == title.casefold():
            description = None

        upload_date = None
        match = re.match(
            r"(\d{4})-(\d{2})-(\d{2})", str(video.get("uploadDate") or ""))
        if match:
            upload_date = "".join(match.groups())

        thumbnail = video.get("thumbnailUrl")
        if isinstance(thumbnail, list):
            thumbnail = next((item for item in thumbnail if item), None)

        source_url = self._resolve_wrapper(
            _source_url(webpage, video_id), video_id)
        if urllib.parse.urlsplit(source_url).hostname in (
                "bigvideo.net", "www.bigvideo.net"):
            raise ExtractorError(
                "BigVideo page points back to itself", expected=True)

        return self.url_result(
            source_url,
            url_transparent=True,
            video_id=video_id,
            video_title=title,
            webpage_url=page_url,
            thumbnail=url_or_none(urljoin(page_url, thumbnail))
            if thumbnail else None,
            description=description,
            duration=parse_duration(video.get("duration")),
            upload_date=upload_date,
            age_limit=18,
        )

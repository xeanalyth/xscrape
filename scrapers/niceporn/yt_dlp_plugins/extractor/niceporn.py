"""yt-dlp extractor plugin for niceporn.tv.

NicePorn indexes videos hosted by other tube sites under ``/mov/`` and hosts a
smaller set of ``/xid/`` videos backed by XVideos.  Its scene pages embed the
source page URL in ``video_data`` / ``play_u`` or, on embed pages, in the
privatez iframe ``u`` parameter.  This plugin reads that source URL and hands
it to the matching yt-dlp extractor.  For affiliate wrappers such as
``xh.partners`` it resolves the public embed URL through the player's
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

__all__ = ["NicePornIE"]

_JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
_VIDEO_DATA_RE = re.compile(
    r"var\s+video_data\s*=\s*'(\{.*?\})';", re.S)
_PLAY_U_RE = re.compile(
    r'var\s+play_u\s*=\s*"([^"]+)"', re.S)
_IFRAME_RE = re.compile(
    r'<iframe\b[^>]*\bsrc=["\']([^"\']+)["\']', re.S | re.I)
_DOWNLOAD_U_RE = re.compile(
    r"var\s+download_url(?:_check)?\s*=\s*'([^']+)'", re.S)
_KNOWN_WRAPPERS = {"xh.partners"}
_GENERIC_DESCRIPTION_RE = re.compile(
    r"(?i)(?:live\s+on\s+niceporn|fresh\s+scenes\s+added\s+daily\s+to\s+"
    r"niceporn|quality\s+porn\s+on\s+niceporn\.tv)")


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


def _query_param(url, name):
    try:
        query = urllib.parse.parse_qs(
            urllib.parse.urlsplit(url).query, keep_blank_values=True)
    except ValueError:
        return ""
    return (query.get(name) or [""])[0]


def _decode_js_string(value):
    try:
        decoded = json.loads(f'"{value}"')
        if isinstance(decoded, str):
            return decoded
    except (TypeError, ValueError):
        pass
    return str(value or "").replace("\\/", "/")


def _source_url(webpage, video_id, is_xid=False):
    match = _PLAY_U_RE.search(webpage)
    source = _decode_js_string(match.group(1)) if match else ""
    if not source:
        data = _playback_data(webpage)
        source = data.get("url") or ""
    if source:
        return source

    for match in _DOWNLOAD_U_RE.finditer(webpage):
        candidate = _query_param(match.group(1), "u")
        if candidate:
            return candidate

    has_iframe = bool(_IFRAME_RE.search(webpage))
    for match in _IFRAME_RE.finditer(webpage):
        candidate = _query_param(match.group(1), "u")
        if candidate:
            return candidate

    if is_xid or has_iframe:
        return f"https://www.xvideos.com/video{video_id}/play"
    raise ExtractorError("Unable to find the source video URL", expected=True)


class NicePornIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?niceporn\.tv/"
        r"(?:mov|embed|embedx|xid)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://niceporn.tv/mov/107678303/"
                "bisexual-anal-sex-threesome-with-skinny-blode-girls/"
            ),
            "info_dict": {
                "id": "45385",
                "title": "Bisexual anal sex threesome with skinny blode girls",
                "ext": "mp4",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://niceporn.tv/xid/4061929/",
            "info_dict": {
                "id": "kdfaev28e9",
                "title": "Naughty bisexual hardcore sex",
                "ext": "mp4",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://niceporn.tv/embed/107678303/",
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

        match = re.search(r"/x/([A-Za-z0-9]+)", source_url)
        if match:
            return f"https://xhamster.com/embed/{match.group(1)}"
        return source_url

    def _real_extract(self, url):
        video_id = self._match_id(url)
        path = urllib.parse.urlsplit(url).path or ""
        is_xid = "/xid/" in path or "/embedx/" in path
        webpage = self._download_webpage(url, video_id)
        page_url = self._og_search_url(webpage, default=None) or url

        video = _typed_item(webpage, "VideoObject")
        title = _clean(
            video.get("name")
            or self._og_search_title(webpage, default=None)
            or f"NicePorn {video_id}"
        )
        description = _clean(video.get("description") or "")
        if _GENERIC_DESCRIPTION_RE.search(description):
            description = None
        elif not description or description.casefold() == title.casefold():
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
            _source_url(webpage, video_id, is_xid=is_xid), video_id)
        if urllib.parse.urlsplit(source_url).hostname in (
                "niceporn.tv", "www.niceporn.tv"):
            raise ExtractorError(
                "NicePorn page points back to itself", expected=True)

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

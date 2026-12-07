"""yt-dlp extractor plugin for zenporn.com.

ZenPorn embeds a partner KVS player. The page's schema.org JSON-LD gives the
embed host and numeric player id; the player host exposes:

* ``/api/json/video/<lifetime>/<slug>/<id>.json`` for metadata
* ``/api/videofile.php?video_id=<id>&lifetime=8640000`` for file URLs

The file URL is base64 with Cyrillic homoglyphs for A/B/C/E/M and ``.``/``,``/
``~`` standing in for ``+``/``/``/``=``.
"""

from __future__ import annotations

import base64
import binascii
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    parse_duration,
    parse_resolution,
    url_or_none,
    urljoin,
)

__all__ = ["ZenPornIE"]

_JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
_TRANSLATION = str.maketrans(
    "\u0410\u0412\u0421\u0415\u041c.,~", "ABCEM+/=")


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


def _duration(value):
    if value is None:
        return None
    text = str(value).strip()
    iso = re.fullmatch(
        r"P(?:(?P<days>\d+)D)?"
        r"(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?"
        r"(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?",
        text,
        re.I,
    )
    if iso and any(iso.groups()):
        parts = {key: float(val or 0) for key, val in iso.groupdict().items()}
        return int(
            parts["days"] * 86400 + parts["hours"] * 3600
            + parts["minutes"] * 60 + parts["seconds"]
        )
    return parse_duration(text)


def _decode_url(encoded):
    if not encoded:
        return None
    text = str(encoded).translate(_TRANSLATION)
    try:
        return base64.b64decode(text, validate=True).decode()
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None


class ZenPornIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?zenporn\.com/(?:[a-z]{2}/)?"
        r"video/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://zenporn.com/video/304/"
                "ilikeblackgirls-eric-masterson-daya-knight/"
            ),
            "info_dict": {
                "id": "17109559",
                "display_id": "304",
                "ext": "mp4",
                "title": "Ilikeblackgirls - Eric Masterson - Daya Knight",
                "upload_date": "20210314",
                "duration": 1441,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://zenporn.com/video/304",
            "only_matching": True,
        },
    ]

    @staticmethod
    def _info_url(host, video_id, lifetime=86400):
        video_id = int(video_id)
        path = "/".join(
            str(video_id // step * step) for step in (1_000_000, 1_000, 1))
        return f"https://{host}/api/json/video/{lifetime}/{path}.json"

    def _call_json(self, url, video_id, note, fatal=False):
        headers = {
            "Referer": f"https://zenporn.com/video/{video_id}/",
            "X-Requested-With": "XMLHttpRequest",
        }
        for attempt in range(3):
            data = self._download_json(
                url, video_id, note=note, fatal=False, headers=headers)
            if data:
                return data
            if attempt < 2:
                self._sleep(2, video_id)
        if fatal:
            raise ExtractorError(
                f"Unable to download {note.lower()}", expected=True)
        return {}

    def _real_extract(self, url):
        display_id = self._match_id(url)
        webpage = self._download_webpage(url, display_id)

        video = _typed_item(webpage, "VideoObject")
        embed_url = video.get("embedUrl") or self._search_regex(
            r"var\s+embed\s*=\s*['\"]([^'\"]+)['\"]",
            webpage, "embed URL", fatal=False,
        )
        if not embed_url:
            raise ExtractorError("Unable to find the embedded player URL",
                                 expected=True)

        embed_match = re.search(
            r"https?://(?P<host>[^/]+)/embed/(?P<id>\d+)", embed_url)
        if not embed_match:
            raise ExtractorError(
                f"Unsupported embedded player URL: {embed_url}", expected=True)
        embed_host, video_id = embed_match.group("host", "id")

        video_file = self._call_json(
            f"https://{embed_host}/api/videofile.php"
            f"?video_id={video_id}&lifetime=8640000",
            video_id, "Downloading video file info", fatal=True,
        )
        info_json = self._call_json(
            self._info_url(embed_host, video_id),
            video_id, "Downloading video info",
        )

        formats = []
        for index, item in enumerate(video_file if isinstance(video_file, list) else []):
            if not isinstance(item, dict):
                continue
            encoded = item.get("video_url")
            decoded = _decode_url(encoded)
            if not decoded:
                continue
            format_url = urljoin(f"https://{embed_host}", decoded)
            if not url_or_none(format_url):
                continue
            format_id = str(item.get("format") or f"format-{index}").strip("._")
            ext = determine_ext(format_id)
            if ext == "unknown_video":
                ext = determine_ext(format_url)
            fmt = {
                "url": format_url,
                "format_id": format_id,
                "ext": ext if ext != "unknown_video" else "mp4",
                "http_headers": {"Referer": embed_url},
            }
            resolution = (
                parse_resolution(format_id) or parse_resolution(format_url))
            if resolution:
                fmt.update(resolution)
            formats.append(fmt)

        if not formats:
            raise ExtractorError("No downloadable video files found",
                                 expected=True)

        info = info_json.get("video") if isinstance(info_json, dict) else {}
        if not isinstance(info, dict):
            info = {}

        title = _clean(
            info.get("title") or video.get("name")
            or self._og_search_title(webpage, default=None)
            or f"ZenPorn video {display_id}"
        )
        description = _clean(
            info.get("description") or video.get("description") or "")
        if not description or re.match(
                r"(?i)^watch\s+(?:free\s+porn\s+)?", description):
            description = None

        upload_date = None
        date_text = info.get("post_date") or video.get("uploadDate") or ""
        match = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(date_text))
        if match:
            upload_date = "".join(match.groups())

        cast = []
        for actor in video.get("actors") or []:
            name = _clean(actor.get("name") if isinstance(actor, dict) else actor)
            name = name.strip("` ")
            if name and name not in cast:
                cast.append(name)

        return {
            "id": video_id,
            "display_id": display_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
            "thumbnail": url_or_none(
                info.get("thumbsrc") or video.get("thumbnailUrl")),
            "description": description,
            "duration": (
                _duration(info.get("duration"))
                or _duration(video.get("duration"))),
            "upload_date": upload_date,
            "cast": cast or None,
            "view_count": int_or_none(
                info.get("statistics", {}).get("viewed")
                if isinstance(info.get("statistics"), dict) else None),
        }

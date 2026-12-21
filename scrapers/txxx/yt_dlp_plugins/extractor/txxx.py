"""yt-dlp extractor plugin for txxx.com (and the txxx.tube mirror), also
covering the hdzog.com/hdzog.tube and upornia.com/upornia.tube hosts that
share the same KVS API.

The page shell is client-rendered; the KVS API is still public:

* ``/api/videofile.php?video_id=<id>&lifetime=8640000``
* ``/api/json/video/<lifetime>/<bucket>/<id>.json``

File URLs are base64 with Cyrillic homoglyphs for a handful of letters and
``,``/``.``/``~`` standing in for ``/``/``+``/``=``.
"""

from __future__ import annotations

import base64
import binascii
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

__all__ = ["TxxxIE"]

_TRANSLATION = str.maketrans({
    "\u0405": "S",
    "\u0406": "I",
    "\u0408": "J",
    "\u0410": "A",
    "\u0412": "B",
    "\u0415": "E",
    "\u041a": "K",
    "\u041c": "M",
    "\u041d": "H",
    "\u041e": "O",
    "\u0420": "P",
    "\u0421": "C",
    "\u0425": "X",
    ",": "/",
    ".": "+",
    "~": "=",
})


def _decode_url(value):
    if not value:
        return None
    text = str(value)
    if text.startswith(("http://", "https://", "//", "/")):
        return text
    try:
        return base64.b64decode(text.translate(_TRANSLATION)).decode()
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None


def _clean(value):
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return " ".join(text.split())


class TxxxIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?(?:txxx\.(?:com|tube|me)|hdzog\.(?:com|tube)"
        r"|upornia\.(?:com|tube))/(?:videos?|embed2?)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://txxx.com/videos/16574965/"
                "digital-desire-malena-morgan/"
            ),
            "info_dict": {
                "id": "16574965",
                "display_id": "digital-desire-malena-morgan",
                "ext": "mp4",
                "title": "Digital Desire - Malena Morgan",
                "upload_date": "20200803",
                "duration": 694,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://txxx.com/embed/16574965",
            "only_matching": True,
        },
        {
            "url": "https://txxx.me/embed2/18779549/?promo=33991",
            "only_matching": True,
        },
        {
            "url": "https://txxx.tube/videos/16574965/slug/",
            "only_matching": True,
        },
        {
            "url": "https://txxx.me/videos/15360873/slug/",
            "only_matching": True,
        },
    ]

    @staticmethod
    def _info_url(host, video_id, lifetime=86400):
        numeric = int(video_id)
        path = "/".join(
            str(numeric // step * step) for step in (1_000_000, 1_000, 1))
        return f"https://{host}/api/json/video/{lifetime}/{path}.json"

    def _call_json(self, url, video_id, note, fatal=False):
        host = re.match(r"https?://([^/]+)", url).group(1)
        headers = {
            "Referer": f"https://{host}/videos/{video_id}/",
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
        match = self._match_valid_url(url)
        video_id = match.group("id")
        display_id = match.groupdict().get("display_id")
        host = re.match(r"https?://([^/]+)", url).group(1)

        video_file = self._call_json(
            f"https://{host}/api/videofile.php"
            f"?video_id={video_id}&lifetime=8640000",
            video_id, "Downloading video file info", fatal=True,
        )
        info_json = self._call_json(
            self._info_url(host, video_id),
            video_id, "Downloading video info",
        )
        info = info_json.get("video") if isinstance(info_json, dict) else {}
        if not isinstance(info, dict):
            info = {}

        formats = []
        for index, item in enumerate(video_file if isinstance(video_file, list) else []):
            if not isinstance(item, dict):
                continue
            decoded = _decode_url(item.get("video_url"))
            if not decoded:
                continue
            format_url = urljoin(f"https://{host}", decoded)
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
                "http_headers": {"Referer": url},
            }
            resolution = (
                parse_resolution(format_id) or parse_resolution(format_url))
            if resolution:
                fmt.update(resolution)
            formats.append(fmt)

        if not formats:
            raise ExtractorError("No downloadable video files found",
                                 expected=True)

        title = _clean(info.get("title")) or f"Video {video_id}"

        cast = []
        models = info.get("models")
        if isinstance(models, dict):
            for item in models.values():
                name = _clean(
                    item.get("title") if isinstance(item, dict) else item)
                if name and name not in cast:
                    cast.append(name)
        for item in info.get("models_suggested") or []:
            name = _clean(item)
            if name and name not in cast:
                cast.append(name)

        tags = []
        categories = info.get("categories")
        if isinstance(categories, dict):
            for item in categories.values():
                name = _clean(
                    item.get("title") if isinstance(item, dict) else item)
                if name and name not in tags:
                    tags.append(name)

        upload_date = None
        date_match = re.match(
            r"(\d{4})-(\d{2})-(\d{2})", str(info.get("post_date") or ""))
        if date_match:
            upload_date = "".join(date_match.groups())

        channel = info.get("channel")
        uploader = _clean(
            channel.get("title") if isinstance(channel, dict) else None)
        if not uploader:
            user = info.get("user")
            if isinstance(user, dict):
                uploader = _clean(user.get("username"))

        return {
            "id": video_id,
            "display_id": display_id or info.get("dir") or video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
            "thumbnail": url_or_none(
                info.get("thumbsrc") or info.get("thumb")),
            "description": _clean(info.get("description")) or None,
            "duration": parse_duration(info.get("duration")),
            "upload_date": upload_date,
            "cast": cast or None,
            "tags": tags or None,
            "uploader": uploader or None,
            "view_count": int_or_none(
                (info.get("statistics") or {}).get("viewed")
                if isinstance(info.get("statistics"), dict) else None),
        }

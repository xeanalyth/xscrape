"""yt-dlp extractor plugin for thegay.com (and the thegay.tube/thegay.cc
mirrors).

The page shell is client-rendered; the KVS API is public:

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

__all__ = ["TheGayIE"]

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

_IGNORED_STUDIOS = {
    "full video", "full videos", "get full video", "premium videos",
    "premium full video", "inplayerad",
}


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


class TheGayIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?(?P<host>thegay\.(?:com|tube|cc))/"
        r"(?:videos?|embed)/(?P<id>\d+)"
        r"(?:/(?P<display_id>[^/?#]+))?"
    )
    _TESTS = [
        {
            "url": (
                "https://thegay.com/videos/590301/"
                "bisexual-orgy-with-victoria-pure-and-nicole-sweet/"
            ),
            "info_dict": {
                "id": "590301",
                "display_id": (
                    "bisexual-orgy-with-victoria-pure-and-nicole-sweet"
                ),
                "ext": "mp4",
                "title": (
                    "Bisexual orgy with Victoria Pure and Nicole Sweet"
                ),
                "upload_date": "20191111",
                "duration": 340,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://thegay.com/embed/590301/",
            "only_matching": True,
        },
        {
            "url": "https://thegay.tube/videos/590301/slug/",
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
        host = match.group("host")
        display_id = match.groupdict().get("display_id")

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
        for index, item in enumerate(
                video_file if isinstance(video_file, list) else []):
            if not isinstance(item, dict):
                continue
            decoded = _decode_url(item.get("video_url"))
            if not decoded:
                continue
            format_url = urljoin(f"https://{host}", decoded)
            if not url_or_none(format_url):
                continue
            format_id = str(
                item.get("format") or f"format-{index}").strip("._")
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
            raise ExtractorError(
                "No downloadable video files found", expected=True)

        title = _clean(info.get("title")) or f"Video {video_id}"

        cast = []
        models = info.get("models")
        if isinstance(models, dict):
            for item in models.values():
                name = _clean(
                    item.get("title") if isinstance(item, dict) else item)
                if name and name not in cast:
                    cast.append(name)
        elif isinstance(models, str):
            for item in models.split(","):
                name = _clean(item)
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
        elif isinstance(categories, str):
            for item in categories.split(","):
                name = _clean(item)
                if name and name not in tags:
                    tags.append(name)

        upload_date = None
        date_match = re.match(
            r"(\d{4})-(\d{2})-(\d{2})", str(info.get("post_date") or ""))
        if date_match:
            upload_date = "".join(date_match.groups())

        uploader = None
        channel = info.get("channel")
        if isinstance(channel, dict):
            candidate = _clean(channel.get("title"))
            if candidate and candidate.casefold() not in _IGNORED_STUDIOS:
                uploader = candidate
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

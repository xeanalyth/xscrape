"""yt-dlp extractor plugin for inporn.com.

inporn runs a KVS player. The video page is a JavaScript app, so the plugin
reads the site's JSON API instead:

1. ``/api/json/video/...`` gives the title, date, duration, thumbnail, studio,
   performers and tags.
2. ``/api/videofile.php`` returns the download URL behind the player's custom
   ``base164_decode`` obfuscation. The decoded ``/get_file/...`` URL redirects
   to a short-lived CDN URL.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/inporn
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/inporn/yt_dlp_plugins
"""

from __future__ import annotations

import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    urljoin,
)

__all__ = ["InpornIE"]


# The player's custom base64 alphabet: positions 0, 1, 2, 4 and 12 are the
# Cyrillic letters А, В, С, Е and М, not the Latin ones.
_B64_ALPHABET = (
    "\u0410\u0412\u0421D\u0415FGHIJKL\u041cNOPQRSTUVWXYZ"
    "abcdefghijklmnopqrstuvwxyz0123456789.,~"
)

# Some servers emit plain ASCII for the homoglyph positions.
_HOMOGLYPHS = str.maketrans(
    {
        "A": "\u0410",
        "B": "\u0412",
        "C": "\u0421",
        "E": "\u0415",
        "M": "\u041c",
    }
)

# Clickbait placeholder channel, not a real studio.
_IGNORED_STUDIOS = {"full video", "get full video"}
_IGNORED_STUDIO_DIRS = {"full-premium-video"}


def _decode_video_url(value):
    """Decode the player's ``video_url`` value (base164 + percent-decoding)."""
    if not value:
        return None

    text = str(value)
    if text.startswith(("http://", "https://", "//", "/")):
        return text

    cleaned = "".join(
        char for char in text.translate(_HOMOGLYPHS) if char in _B64_ALPHABET
    )
    if not cleaned:
        return None

    decoded = bytearray()
    for offset in range(0, len(cleaned), 4):
        chunk = cleaned[offset : offset + 4]
        values = [_B64_ALPHABET.index(char) for char in chunk]
        values += [64] * (4 - len(values))
        first, second, third, fourth = values

        decoded.append((first << 2 | second >> 4) & 0xFF)
        if third != 64:
            decoded.append(((second & 0x0F) << 4 | third >> 2) & 0xFF)
        if fourth != 64:
            decoded.append(((third & 0x03) << 6 | fourth) & 0xFF)

    return urllib.parse.unquote(decoded.decode("utf-8", "replace"))


def _parse_duration(value):
    if not value:
        return None
    if isinstance(value, (int, float)):
        return int(value)

    total = 0
    for part in str(value).split(":"):
        try:
            total = total * 60 + int(part)
        except ValueError:
            return None
    return total or None


def _upload_date(value):
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "".join(match.groups()) if match else None


def _titles(value):
    """Return titles from an id-keyed object, a list or a CSV string."""
    if isinstance(value, dict):
        raw = [
            item.get("title") if isinstance(item, dict) else item
            for item in value.values()
        ]
    elif isinstance(value, list):
        raw = [
            item.get("title") if isinstance(item, dict) else item
            for item in value
        ]
    elif isinstance(value, str):
        raw = [part.strip() for part in value.split(",")]
    else:
        raw = []

    names = []
    seen = set()
    for item in raw:
        name = str(item or "").strip()
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)
    return names


def _suggested_names(value):
    if isinstance(value, dict):
        raw = value.values()
    elif isinstance(value, list):
        raw = value
    else:
        raw = []

    names = []
    seen = set()
    for item in raw:
        if isinstance(item, dict):
            item = item.get("title") or item.get("name")
        name = str(item or "").strip()
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)
    return names


def _format_sizes(video):
    """Map ``_lq.mp4`` style format names to (width, height, filesize)."""
    sizes = {}
    for match in re.finditer(
        r"\|([^|]+?\.(?:mp4|webm))\|(\d+)x(\d+)\|(\d+)\|(\d+)",
        str(video.get("file_formats") or ""),
    ):
        name, width, height, _bitrate, filesize = match.groups()
        sizes[name] = (int(width), int(height), int(filesize) or None)
    return sizes


class _KvsTubeIE(InfoExtractor):
    _SITE = None
    _VALID_URL = None

    def _real_extract(self, url):
        video_id = self._match_id(url)
        site = self._SITE
        base = f"https://{site}"

        video_id_int = int(video_id)
        bucket_m = (video_id_int // 1_000_000) * 1_000_000
        bucket_k = (video_id_int // 1_000) * 1_000

        data = self._download_json(
            f"{base}/api/json/video/86400/{bucket_m}/{bucket_k}/{video_id}.json",
            video_id,
            note="Downloading video metadata",
            headers={"Referer": f"{base}/"},
        )
        video = data.get("video") if isinstance(data, dict) else None
        if not isinstance(video, dict):
            raise ExtractorError(
                "Unable to extract video metadata", expected=True
            )

        directory = str(video.get("dir") or "").strip("/")
        page_url = (
            f"{base}/video/{video_id}/{directory}/"
            if directory
            else f"{base}/video/{video_id}/"
        )

        files = self._download_json(
            f"{base}/api/videofile.php?video_id={video_id}&lifetime=86400000",
            video_id,
            note="Downloading video file info",
            headers={"Referer": page_url},
        )
        if isinstance(files, dict):
            if files.get("error"):
                raise ExtractorError(
                    f"Site returned an error: {files['error']}", expected=True
                )
            files = files.get("files") or []

        format_sizes = _format_sizes(video)
        formats = []
        for index, item in enumerate(files):
            if not isinstance(item, dict):
                continue

            decoded = _decode_video_url(item.get("video_url"))
            if not decoded:
                continue

            format_url = urljoin(f"{base}/", decoded)
            raw_format = str(item.get("format") or "").strip()
            ext = (
                determine_ext(raw_format)
                or determine_ext(format_url)
                or "mp4"
            )
            format_id = raw_format.lstrip("._")
            if "." in format_id:
                format_id = format_id.rsplit(".", 1)[0]
            format_id = format_id or f"format-{index}"

            fmt = {
                "url": format_url,
                "ext": ext,
                "format_id": format_id,
                "http_headers": {"Referer": page_url},
            }
            if raw_format in format_sizes:
                width, height, filesize = format_sizes[raw_format]
                fmt.update({"width": width, "height": height})
                if filesize:
                    fmt["filesize"] = filesize
            formats.append(fmt)

        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True
            )

        dimensions = re.match(
            r"(\d+)x(\d+)", str(video.get("file_dimensions") or "")
        )
        if dimensions:
            width, height = int(dimensions.group(1)), int(dimensions.group(2))
            for fmt in formats:
                fmt.setdefault("width", width)
                fmt.setdefault("height", height)

        channel = video.get("channel")
        uploader = uploader_url = None
        if isinstance(channel, dict):
            name = str(channel.get("title") or "").strip()
            directory = str(channel.get("dir") or "").strip()
            if (
                name
                and name.casefold() not in _IGNORED_STUDIOS
                and directory.casefold() not in _IGNORED_STUDIO_DIRS
            ):
                uploader = name
                if directory:
                    uploader_url = f"{base}/pornsite/{directory}/"

        if not uploader:
            for name_key, dir_key in (
                ("content_source_name", "content_source_dir"),
                ("source_title", "source_dir"),
            ):
                name = str(video.get(name_key) or "").strip()
                directory = str(video.get(dir_key) or "").strip()
                if name and name.casefold() not in _IGNORED_STUDIOS:
                    uploader = name
                    if directory:
                        uploader_url = f"{base}/pornsite/{directory}/"
                    break

        categories = _titles(video.get("categories"))
        tags = categories + [
            name for name in _titles(video.get("tags"))
            if name.casefold() not in {tag.casefold() for tag in categories}
        ]
        cast = _titles(video.get("models")) or _suggested_names(
            video.get("models_suggested")
        )
        statistics = video.get("statistics") or {}

        info = {
            "id": str(video_id),
            "title": str(video.get("title") or f"Video {video_id}"),
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
            "thumbnail": video.get("thumb") or video.get("thumbsrc"),
            "description": video.get("description") or None,
            "duration": _parse_duration(video.get("duration")),
            "upload_date": _upload_date(video.get("post_date")),
            "view_count": int_or_none(statistics.get("viewed")),
            "like_count": int_or_none(statistics.get("likes")),
            "dislike_count": int_or_none(statistics.get("dislikes")),
            "comment_count": int_or_none(statistics.get("comments")),
            "cast": cast,
            "tags": tags,
        }
        if uploader:
            info["uploader"] = uploader
        if uploader_url:
            info["uploader_url"] = uploader_url
        return info


class InpornIE(_KvsTubeIE):
    _SITE = "inporn.com"
    _VALID_URL = (
        r"https?://(?:www\.)?inporn\.com/(?:video|videos|embed)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://inporn.com/video/1314319/"
                "watch-comely-and-porn-with-abella-dangers-"
                "abella-danger-and-manuel-ferrara/"
            ),
            "info_dict": {
                "id": "1314319",
                "ext": "mp4",
                "title": (
                    "Watch Comely And Porn With Abella Dangers, "
                    "Abella Danger And Manuel Ferrara"
                ),
                "upload_date": "20230303",
                "duration": 480,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://inporn.com/embed/1314319",
            "only_matching": True,
        },
    ]

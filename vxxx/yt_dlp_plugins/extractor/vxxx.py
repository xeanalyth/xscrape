"""yt-dlp extractor plugin for vxxx.com.

vxxx runs a KVS player. The video page is a JavaScript app, so the plugin
reads the site's JSON API instead:

1. ``/api/json/video/...`` gives the title, date, duration, thumbnail, studio.
2. ``/api/videofile.php`` returns the download URL behind the player's custom
   ``base164_decode`` obfuscation. The decoded ``/get_file/...`` URL redirects
   to a short-lived CDN URL.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/vxxx
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/vxxx/yt_dlp_plugins
"""

from __future__ import annotations

import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["VxxxIE"]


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
_IGNORED_STUDIOS = {"get full video", "full video"}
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


def _tag_names(value):
    """Read tag names from a dict, list or ``dir|id|Title,...`` string."""
    if isinstance(value, dict):
        return [
            str(item.get("title"))
            for item in value.values()
            if isinstance(item, dict) and item.get("title")
        ]
    if isinstance(value, list):
        return [
            str(item.get("title") if isinstance(item, dict) else item)
            for item in value
            if (isinstance(item, dict) and item.get("title")) or isinstance(item, str)
        ]
    if isinstance(value, str):
        names = []
        for part in value.split(","):
            part = part.strip()
            if part:
                names.append(part.rsplit("|", 1)[-1].strip())
        return names
    return []


def _tags(video):
    names = []
    for key in ("tags", "categories", "categories_data"):
        names.extend(_tag_names(video.get(key)))
    seen = set()
    result = []
    for name in names:
        name = name.strip()
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            result.append(name)
    return result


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

        # The site's router uses /video-<id>/ as the canonical scene page.
        page_url = f"{base}/video-{video_id}/"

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

        width = height = None
        dimensions = re.match(
            r"(\d+)x(\d+)", str(video.get("file_dimensions") or "")
        )
        if dimensions:
            width, height = int(dimensions.group(1)), int(dimensions.group(2))

        formats = []
        for index, item in enumerate(files):
            if not isinstance(item, dict):
                continue

            decoded = _decode_video_url(item.get("video_url"))
            if not decoded:
                continue

            format_url = urljoin(f"{base}/", decoded)
            raw_format = str(item.get("format") or "").lstrip("._")
            ext = determine_ext(format_url) or raw_format or "mp4"
            format_id = ext if index == 0 else f"{ext}-{index}"

            fmt = {
                "url": format_url,
                "ext": ext,
                "format_id": format_id,
                "http_headers": {"Referer": page_url},
            }
            if index == 0 and width and height:
                fmt["width"] = width
                fmt["height"] = height
            formats.append(fmt)

        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True
            )

        channel = video.get("channel")
        uploader = None
        if isinstance(channel, dict):
            name = str(channel.get("title") or "").strip()
            directory = str(channel.get("dir") or "").strip().casefold()
            if (
                name
                and name.casefold() not in _IGNORED_STUDIOS
                and directory not in _IGNORED_STUDIO_DIRS
            ):
                uploader = name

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
            "tags": _tags(video) or None,
        }
        if uploader:
            info["uploader"] = uploader
        return info


class VxxxIE(_KvsTubeIE):
    _SITE = "vxxx.com"
    _VALID_URL = (
        r"https?://(?:www\.)?vxxx\.com/"
        r"(?:video-|videos/|embed(?:-|/))(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": "https://vxxx.com/video-146609/",
            "info_dict": {
                "id": "146609",
                "ext": "mp4",
                "title": "A Positive Pregnancy Test",
                "upload_date": "20201103",
                "duration": 479,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://vxxx.com/videos/528237/hottie-kneels-to-pass-test/",
            "only_matching": True,
        },
        {
            "url": "https://vxxx.com/embed-528237/",
            "only_matching": True,
        },
    ]



